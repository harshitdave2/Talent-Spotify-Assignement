"""Bounded, single-worker ingestion. Jobs are transient, completed indexes transactional."""
import logging
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import HTTPException
import config

LIMIT = config.MAX_MB * 1024**2
log = logging.getLogger(__name__)


def validate(files):
    if not 1 <= len(files) <= 5 or sum(f.size or 0 for f in files) > LIMIT:
        raise HTTPException(413, f"Upload up to 5 files and {config.MAX_MB} MiB total.")


class Jobs:
    def __init__(self, app, lock):
        self.app, self.lock = app, lock
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.slots = threading.BoundedSemaphore(5)
        self.guard = threading.Lock()
        self.records = {}

    def get(self, key):
        with self.guard:
            if key not in self.records:
                raise HTTPException(404, "Job expired or server restarted. Check indexed files before retrying.")
            return self.records[key].copy()

    def submit(self, f):
        validate([f])
        if not self.slots.acquire(False):
            raise HTTPException(429, "Upload queue full. Try again shortly.")
        key = uuid.uuid4().hex
        folder = None
        try:
            folder = tempfile.TemporaryDirectory()
            path = Path(folder.name) / "input"
            with path.open("wb") as dest:
                while data := f.file.read(65536):
                    if dest.tell() + len(data) > LIMIT:
                        raise HTTPException(413, "Upload too large.")
                    dest.write(data)
            name = Path((f.filename or "").replace(chr(92), "/")).name
            with self.guard:
                if len(self.records) >= 100:
                    old = next(k for k,v in self.records.items() if v["status"] in ("completed","failed"))
                    del self.records[old]
                self.records[key] = dict(filename=name, status="queued", current=0, total=0)
            self.pool.submit(self.run, key, folder, name, path)
            return {"id": key}
        except Exception:
            self.slots.release()
            if folder:
                folder.cleanup()
            with self.guard:
                self.records.pop(key, None)
            raise

    def run(self, key, folder, name, path):
        def report(status, current=0, total=0, **extra):
            with self.guard:
                self.records[key].update(status=status, current=current, total=total, **extra)
        try:
            with folder, self.lock:
                report("extracting")
                count = self.app.state.store.index(name, path, report)
            report("completed", chunks=count)
        except ValueError as exc:
            report("failed", detail=str(exc))
        except Exception as exc:
            log.error("Index job %s failed (%s)", key, type(exc).__name__)
            report("failed", detail="Indexing failed. The previous document was preserved.")
        finally:
            self.slots.release()
