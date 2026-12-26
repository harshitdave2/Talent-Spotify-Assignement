import time

import pytest
from fastapi.testclient import TestClient

from api import create_app
from core.history import History
from core.store import Store
from test_app import pdf


def test_atomic_batches(tmp_path):
    calls = []

    def embed(texts):
        calls.append(len(texts))
        if len(calls) == 3:
            raise RuntimeError("forced failure")
        return [[1, 0]] * len(texts)

    store = Store(tmp_path, embed)
    store.add("example.txt", b"original")
    with pytest.raises(RuntimeError):
        store.add("example.txt", b"replacement. " * 600)
    assert max(calls) == 4
    assert store.search("original")[0]["text"] == "original"


def test_jobs(tmp_path, monkeypatch):
    monkeypatch.delenv("RAG_EMBEDDINGS", raising=False)
    store = Store(tmp_path)
    with TestClient(create_app(store, History(str(tmp_path / "history.db")))) as client:
        for data, expected in [(pdf("Saturn has rings."), "completed"), (b"invalid", "failed")]:
            response = client.post("/jobs", files={"file": ("sample.pdf", data)})
            assert response.status_code == 202
            for _ in range(200):
                result = client.get("/jobs/" + response.json()["id"]).json()
                if result["status"] in ("failed", "completed"):
                    break
                time.sleep(.05)
            assert result["status"] == expected
        assert client.get("/jobs/missing").status_code == 404
        assert client.post("/documents", files=[("files", ("x.txt", b"x"))]*6).status_code == 413
        assert Store(tmp_path).search("Saturn")[0]["page"] == 1
        store.clear()
        assert not store.search("Saturn")


def test_ui_polling(tmp_path, monkeypatch):
    import httpx
    from streamlit.testing.v1 import AppTest

    with TestClient(create_app(Store(tmp_path), History(str(tmp_path / "history.db")))) as client:
        monkeypatch.setattr(httpx, "Client", lambda **kw: client)
        ui = AppTest.from_file("../app.py", default_timeout=30).run()
        ui.file_uploader[0].set_value([("notes.txt", b"Saturn rings", "text/plain")]).run()
        next(b for b in ui.button if b.label == "Process documents").click().run()
        assert not ui.exception
        assert client.get("/documents").json()["chunks"] == 1
        assert ui.success[0].value == "notes.txt: 1 chunks"


def test_auth_error(tmp_path):
    class Rejected(Exception):
        status_code = 401

    def reject(*args, **kwargs):
        raise Rejected("sensitive provider response")

    with TestClient(create_app(Store(tmp_path), History(str(tmp_path / "history.db")), reject)) as client:
        cid = client.post("/chats").json()["id"]
        client.post("/documents", files={"files": ("sample.txt", b"Saturn rings")})
        r = client.post(f"/chats/{cid}/ask", json={"question": "Saturn"})
        assert r.status_code == 200 and r.json()["mode"] == "local_auth"
        assert "Groq authentication failed" not in r.text
        assert "sensitive" not in r.text and r.json()["answer"].endswith("Saturn rings")
        assert r.json()["sources"][0]["filename"] == "sample.txt"
        unknown = client.post(f"/chats/{cid}/ask", json={"question": "Jupiter"})
        assert unknown.json()["answer"] == "I don't know."
        assert not unknown.json()["sources"]
