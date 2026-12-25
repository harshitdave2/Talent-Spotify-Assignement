"""API, history and UI tests. Embedder and LLM are fakes; no network is used."""
import json, re
from pathlib import Path
import httpx, pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest
import config
from api import create_app
from core.history import History
from core.store import Store
from test_app import fake_embed

DOC = b"# Leave\nAnnual leave is 24 days."

def fake_llm(system, user, json_mode=False):
    if json_mode:
        return json.dumps({"answer": "24 days", "sources": [re.search(r'"id": "([^"]+)"', user)[1]]})
    return "annual leave days"  # the follow-up rewrite

@pytest.fixture
def env(tmp_path):
    store, hist = Store(str(tmp_path / "chroma"), fake_embed), History(str(tmp_path / "h.db"))
    return TestClient(create_app(store, hist, fake_llm)), hist, tmp_path

@pytest.fixture
def api(env):
    return env[0]

def upload(api, name="leave.txt", data=DOC):
    return api.post("/documents", files=[("files", (name, data, "text/plain"))]).json()[0]

def test_documents_lifecycle(api):
    assert upload(api)["status"] == "indexed"
    assert upload(api)["status"] == "duplicate"
    assert api.get("/documents").json() == {"documents": {"leave.txt": 1}, "chunks": 1}
    api.delete("/documents/leave.txt")
    assert api.get("/documents").json()["chunks"] == 0
    upload(api)
    api.delete("/documents")
    assert api.get("/documents").json()["documents"] == {}

def test_invalid_uploads_report_errors(api):
    assert upload(api, "empty.txt", b"")["status"] == "error"
    assert upload(api, "x.doc", b"hi")["status"] == "error"

def test_ask_saves_history_with_sources(api):
    upload(api)
    cid = api.post("/chats").json()["id"]
    r = api.post(f"/chats/{cid}/ask", json={"question": "annual leave days"}).json()
    assert r["answer"] == "24 days" and r["sources"][0]["filename"] == "leave.txt"
    chat = api.get(f"/chats/{cid}").json()
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]
    assert chat["messages"][1]["sources"][0]["location"] == "Leave, lines 2-2"
    assert chat["title"] == "annual leave days"

def test_unrelated_question_gets_fallback_and_no_sources(api):
    upload(api)
    cid = api.post("/chats").json()["id"]
    r = api.post(f"/chats/{cid}/ask", json={"question": "zebra volcano"}).json()
    assert r["answer"] == "I don't know." and r["sources"] == []

def test_memory_is_per_chat_and_survives_restart(env):
    api, hist, tmp = env
    upload(api)
    a, b = api.post("/chats").json()["id"], api.post("/chats").json()["id"]
    api.post(f"/chats/{a}/ask", json={"question": "annual leave days"})
    follow = api.post(f"/chats/{a}/ask", json={"question": "how many?"}).json()
    assert follow["query"] == "annual leave days"  # rewritten using chat a's earlier question
    assert api.post(f"/chats/{b}/ask", json={"question": "how many?"}).json()["query"] == "how many?"
    reopened = History(str(tmp / "h.db"))  # simulates an application restart
    assert len(reopened.get(a)["messages"]) == 4 and reopened.questions(a) == ["annual leave days", "how many?"]

def test_llm_failure_returns_502_and_saves_nothing(tmp_path):
    def broken(system, user, json_mode=False):
        raise RuntimeError("rate limit")
    store, hist = Store(str(tmp_path / "c"), fake_embed), History(str(tmp_path / "h.db"))
    store.add("leave.txt", DOC)
    api = TestClient(create_app(store, hist, broken))
    cid = api.post("/chats").json()["id"]
    r = api.post(f"/chats/{cid}/ask", json={"question": "annual leave days"})
    assert r.status_code == 502 and api.get(f"/chats/{cid}").json()["messages"] == []

def test_chat_errors_clear_and_delete(api):
    assert api.get("/chats/nope").status_code == 404
    assert api.delete("/chats/nope").status_code == 404
    cid = api.post("/chats").json()["id"]
    assert api.post(f"/chats/{cid}/ask", json={"question": "   "}).status_code == 422
    assert api.post("/chats/nope/ask", json={"question": "hi"}).status_code == 404
    api.post(f"/chats/{cid}/ask", json={"question": "zebra volcano"})
    api.delete(f"/chats/{cid}/messages")
    assert api.get(f"/chats/{cid}").json()["messages"] == []
    api.delete(f"/chats/{cid}")
    assert api.get("/chats").json() == []

def test_retention_purge(env):
    _, hist, _ = env
    old, new = hist.create()["id"], hist.create()["id"]
    with hist._db() as db:
        db.execute("UPDATE chats SET updated=0 WHERE id=?", (old,))
    assert hist.purge(0) == 0 and hist.purge(30) == 1
    assert [c["id"] for c in hist.list()] == [new]

def test_optional_api_key(api, monkeypatch):
    monkeypatch.setattr(config, "APP_API_KEY", "secret")
    assert api.get("/health").status_code == 200
    assert api.get("/chats").status_code == 401
    assert api.get("/chats", headers={"X-API-Key": "secret"}).status_code == 200

def test_streamlit_ui_end_to_end(env, monkeypatch):
    tc, hist, _ = env
    upload(tc)
    monkeypatch.setattr(httpx, "Client", lambda **kw: tc)
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
    assert not at.exception
    at.chat_input[0].set_value("annual leave days").run()
    assert not at.exception
    chat = hist.get(hist.list()[0]["id"])
    assert [m["content"] for m in chat["messages"]] == ["annual leave days", "24 days"]
    assert any("24 days" in t.value for t in at.text)
