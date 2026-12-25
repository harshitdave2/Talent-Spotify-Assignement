import hashlib, logging
import chromadb
from chromadb.config import Settings
import config
from core.documents import load, chunk

log = logging.getLogger(__name__)

def local_embedder():
    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
    model = ONNXMiniLM_L6_V2()
    model(["warm up"])  # fail early; downloads once, then cached
    return model

class Store:
    def __init__(self, path=config.DB_DIR, embed=None):
        self.embed = embed or local_embedder()
        self.client = chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))
        self._open()

    def _open(self):
        self.col = self.client.get_or_create_collection("docs", embedding_function=None,
                                                        metadata={"hnsw:space": "cosine"})

    def _vectors(self, texts):
        return [[float(x) for x in v] for v in self.embed(texts)]

    def add(self, name, data):
        """Index a file. Returns chunk count, or 0 for an exact duplicate."""
        if len(data) > config.MAX_MB * 1024 * 1024:
            raise ValueError(f"{name} exceeds {config.MAX_MB} MB")
        doc_id = hashlib.sha256(data).hexdigest()[:16]
        if self.col.get(where={"doc_id": doc_id})["ids"]:
            return 0
        chunks = chunk(load(name, data), config.CHUNK_SIZE, config.CHUNK_OVERLAP)
        texts = [c["text"] for c in chunks]
        vectors = self._vectors(texts)
        self.col.delete(where={"filename": name})  # same name, new content: replace
        self.col.add(ids=[f"{doc_id}-{i}" for i in range(len(chunks))], documents=texts, embeddings=vectors,
                     metadatas=[{"filename": name, "doc_id": doc_id, "chunk": i, "location": c["location"],
                                 "page": c["page"], "section": c["section"]} for i, c in enumerate(chunks)])
        log.info("Indexed %s: %d chunks", name, len(chunks))
        return len(chunks)

    def search(self, query, k=config.TOP_K, max_distance=config.MAX_DISTANCE):
        if not self.col.count():
            return []
        r = self.col.query(query_embeddings=self._vectors([query]), n_results=min(k, self.col.count()))
        return [{"id": i, "text": t, "distance": d, **m} for i, t, m, d in
                zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0]) if d <= max_distance]

    def documents(self):
        docs = {}
        for m in self.col.get(include=["metadatas"])["metadatas"]:
            docs[m["filename"]] = docs.get(m["filename"], 0) + 1
        return docs

    def remove(self, name):
        self.col.delete(where={"filename": name})

    def clear(self):
        self.client.delete_collection("docs")
        self._open()
