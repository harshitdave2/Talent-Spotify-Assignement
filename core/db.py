"""One application instance. Each operation owns its transaction."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Postgres:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, args=()):
        return self.conn.execute(sql.replace("?", "%s"), args)

    def executescript(self, sql):
        for statement in sql.split(";"):
            if statement.strip():
                self.execute(statement.replace("INTEGER PRIMARY KEY AUTOINCREMENT",
                                               "BIGSERIAL PRIMARY KEY").replace(" REAL", " DOUBLE PRECISION"))


@contextmanager
def database(path):
    url = os.getenv("RAG_DATABASE_URL")
    if url:
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(url, row_factory=dict_row, connect_timeout=8) as conn:
            yield Postgres(conn)
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA cache_size=-1024")
        with conn:
            yield conn
    finally:
        conn.close()
