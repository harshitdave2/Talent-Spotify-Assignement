"""Persistent chat history (SQLite). Each chat keeps its own memory: follow-up
questions are resolved only from earlier questions of the same chat."""
import json, os, sqlite3, time, uuid
from contextlib import contextmanager
import config

DEFAULT_TITLE = "New chat"
SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  role TEXT NOT NULL, content TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]', created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);
"""

class History:
    def __init__(self, path=None):
        self.path = path or config.HISTORY_DB
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with self._db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:  # commit or roll back
                yield db
        finally:
            db.close()

    def create(self):
        now, cid = time.time(), uuid.uuid4().hex
        with self._db() as db:
            db.execute("INSERT INTO chats VALUES (?,?,?,?)", (cid, DEFAULT_TITLE, now, now))
        return {"id": cid, "title": DEFAULT_TITLE, "created": now, "updated": now}

    def list(self):
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM chats ORDER BY updated DESC")]

    def get(self, cid):
        with self._db() as db:
            chat = db.execute("SELECT * FROM chats WHERE id=?", (cid,)).fetchone()
            if not chat:
                return None
            rows = db.execute("SELECT role, content, sources, created FROM messages WHERE chat_id=? ORDER BY id",
                              (cid,)).fetchall()
        return {**dict(chat), "messages": [{**dict(r), "sources": json.loads(r["sources"])} for r in rows]}

    def add(self, cid, role, content, sources=None):
        now = time.time()
        with self._db() as db:
            if not db.execute("SELECT 1 FROM chats WHERE id=?", (cid,)).fetchone():
                raise KeyError(cid)
            db.execute("INSERT INTO messages (chat_id, role, content, sources, created) VALUES (?,?,?,?,?)",
                       (cid, role, content, json.dumps(sources or []), now))
            db.execute("UPDATE chats SET updated=? WHERE id=?", (now, cid))
            if role == "user":
                text = " ".join(content.split())
                title = text if len(text) <= 60 else text[:57] + "..."
                db.execute("UPDATE chats SET title=? WHERE id=? AND title=?", (title, cid, DEFAULT_TITLE))

    def questions(self, cid, n=3):
        """The last n user questions of this chat, oldest first (never model answers)."""
        with self._db() as db:
            rows = db.execute("SELECT content FROM messages WHERE chat_id=? AND role='user' "
                              "ORDER BY id DESC LIMIT ?", (cid, n)).fetchall()
        return [r["content"] for r in reversed(rows)]

    def clear_messages(self, cid):
        with self._db() as db:
            db.execute("DELETE FROM messages WHERE chat_id=?", (cid,))
            return db.execute("UPDATE chats SET title=? WHERE id=?", (DEFAULT_TITLE, cid)).rowcount > 0

    def delete(self, cid):
        with self._db() as db:
            return db.execute("DELETE FROM chats WHERE id=?", (cid,)).rowcount > 0

    def purge(self, days):
        """Retention: delete chats not touched for `days` days. 0 disables."""
        if days <= 0:
            return 0
        with self._db() as db:
            return db.execute("DELETE FROM chats WHERE updated<?", (time.time() - days * 86400,)).rowcount
