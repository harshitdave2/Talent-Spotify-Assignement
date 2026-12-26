import hashlib
import heapq
import json
import math
import os
import re
import tempfile
import threading
from pathlib import Path

import config
from core.db import database, Postgres
from core.documents import blocks, chunk

SCHEMA = """
CREATE TABLE IF NOT EXISTS rag_chunks (
    id TEXT PRIMARY KEY, filename TEXT NOT NULL, doc_id TEXT NOT NULL,
    body TEXT NOT NULL, metadata TEXT NOT NULL, vector TEXT);
CREATE INDEX IF NOT EXISTS rag_name ON rag_chunks(filename);
CREATE INDEX IF NOT EXISTS rag_hash ON rag_chunks(doc_id);
"""
STOP = set("the is a an for what which where when who how can i it do does in on at are of to and my".split())


def unit(v):
    norm = math.sqrt(sum(float(x)**2 for x in v)) or 1
    return [float(x) / norm for x in v]


class Store:
    def __init__(self, path=config.DB_DIR, embed=None):
        self.path = Path(path) / "index.sqlite3"
        if embed is None and os.getenv("RAG_EMBEDDINGS") == "minilm":
            from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
            embed = ONNXMiniLM_L6_V2()
        self.embed = embed
        self.model_lock = threading.Lock()
        with database(self.path) as db:
            db.executescript(SCHEMA)
            if isinstance(db, Postgres):
                db.execute("CREATE INDEX IF NOT EXISTS rag_ft ON rag_chunks USING gin(to_tsvector('simple',body))")
            else:
                db.executescript("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS rag_ft USING fts5(body, tokenize='porter unicode61');
                    CREATE TRIGGER IF NOT EXISTS rag_insert AFTER INSERT ON rag_chunks BEGIN
                        INSERT INTO rag_ft(rowid,body) VALUES (new.rowid,new.body);
                    END;
                    CREATE TRIGGER IF NOT EXISTS rag_delete AFTER DELETE ON rag_chunks BEGIN
                        DELETE FROM rag_ft WHERE rowid=old.rowid;
                    END;
                """)

    def vectors(self, texts):
        with self.model_lock:
            return [unit(v) for v in self.embed(texts)]

    def add(self, name, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input"
            path.write_bytes(data)
            return self.index(name, path)

    def index(self, name, path, report=lambda *args: None):
        if path.stat().st_size > config.MAX_MB * 1024**2:
            raise ValueError("Upload too large.")
        with path.open("rb") as src:
            doc = hashlib.file_digest(src, "sha256").hexdigest()
        with database(self.path) as db:
            if db.execute("SELECT 1 FROM rag_chunks WHERE doc_id=? LIMIT 1", (doc,)).fetchone():
                return 0
            # DELETE and all batches commit together, or all roll back.
            db.execute("DELETE FROM rag_chunks WHERE filename=?", (name,))
            count = 0
            for block in blocks(path, name, report):
                parts = chunk([block], config.CHUNK_SIZE, config.CHUNK_OVERLAP)
                if count + len(parts) > 5000:
                    raise ValueError("Split this document into smaller files (5000 chunks maximum).")
                for start in range(0, len(parts), 4):
                    batch = parts[start:start+4]
                    vectors = [None] * len(batch)
                    if self.embed:
                        report("embedding", count, 0)
                        vectors = self.vectors([c["text"] for c in batch])
                    report("storing", count, 0)
                    for part, vector in zip(batch, vectors, strict=True):
                        body = part.pop("text")
                        if part["section"] and part["page"] and start == 0 and part is batch[0]:
                            body = part["section"] + " " + body
                        part.update(chunk=count, filename=name, doc_id=doc)
                        db.execute("INSERT INTO rag_chunks VALUES (?,?,?,?,?,?)",
                                   (f"{doc}-{count}", name, doc, body, json.dumps(part),
                                    json.dumps(vector) if vector is not None else None))
                        count += 1
            if not count:
                raise ValueError("No readable text found. Try a clearer scan or a text PDF.")
        return count

    def search(self, query, k=config.TOP_K, max_distance=config.MAX_DISTANCE):
        with database(self.path) as db:
            if self.embed:
                q = self.vectors([query])[0]

                def scored():
                    cursor = db.execute("SELECT * FROM rag_chunks WHERE vector IS NOT NULL")
                    for row in cursor:
                        distance = 1 - sum(x*y for x,y in zip(q, json.loads(row["vector"]), strict=True))
                        if distance <= max_distance:
                            yield distance, row

                best = heapq.nsmallest(k, scored(), key=lambda pair: pair[0])
            else:
                words = list(dict.fromkeys(t for t in re.findall(r"[^\W_]+", query.lower())
                                           if t not in STOP))[:32]
                # Include joined product names such as "Example Cloud" / "ExampleCloud".
                words += [a+b for a,b in zip(words, words[1:]) if len(a) > 2 and len(b) > 2]
                if not words:
                    return []
                if isinstance(db, Postgres):
                    rows = db.execute("""SELECT c.*, -ts_rank(to_tsvector('simple',body),q) AS score
                        FROM rag_chunks c, to_tsquery('simple',?) q
                        WHERE to_tsvector('simple',body) @@ q ORDER BY score, id LIMIT ?""",
                                      (" | ".join(words), k))
                else:
                    rows = db.execute("""SELECT c.*, rank AS score FROM rag_ft
                        JOIN rag_chunks c ON c.rowid=rag_ft.rowid
                        WHERE rag_ft MATCH ? ORDER BY rank, c.rowid LIMIT ?""",
                                      (" OR ".join(f'"{w}"' for w in words), k))
                best = [(row["score"], row) for row in rows]
            return [dict(id=row["id"], text=row["body"], distance=d, **json.loads(row["metadata"]))
                    for d, row in best]

    def documents(self):
        with database(self.path) as db:
            return {r["filename"]: r["n"] for r in db.execute(
                "SELECT filename,count(*) AS n FROM rag_chunks GROUP BY filename")}

    def remove(self, name):
        with database(self.path) as db:
            db.execute("DELETE FROM rag_chunks WHERE filename=?", (name,))

    def clear(self):
        with database(self.path) as db:
            db.execute("DELETE FROM rag_chunks")
