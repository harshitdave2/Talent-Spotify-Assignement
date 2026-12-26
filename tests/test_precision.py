import json
import httpx
import pytest
import config
from core.extract import extract
from core.store import Store
from core.rag import answer, groq_llm, SYSTEM, REWRITE, FALLBACK


@pytest.fixture
def profile(tmp_path):
    store = Store(tmp_path)
    store.add("ExampleCloud_Profile.txt", (
        "Leadership • Alex Taylor, Founder & CEO: oversees product strategy. "
        "Its AI agent NORA reviews goals and suggests improvements. "
        "• Team retention was 91.1% • Growth was 30% "
        "• NORA also tracks changes."
    ).encode())
    return store


def test_specific_answers(profile):
    for query in ("CEO?", "CEO of Example Cloud?", "Who is the CEO of ExampleCloud?"):
        assert extract(profile, query)["answer"] == "Alex Taylor is the Founder and CEO."
    assert extract(profile, "ceo of another firm?")["answer"] == FALLBACK
    assert extract(profile, "NORA")["answer"] == "The AI agent NORA reviews goals and suggests improvements."
    assert extract(profile, "team retention rate?")["answer"] == "Team retention was 91.1%"


def test_no_unnecessary_rewrite(profile):
    def llm(system, user, json_mode):
        assert json_mode and "NORA" in user
        return json.dumps({"answer": "NORA reviews goals.", "sources": [1]})
    assert answer(profile, "NORA", ["CEO?"], llm)["answer"] == "NORA reviews goals."


def test_groq_http_contract(monkeypatch):
    # Exercise the installed Groq SDK without network calls or real credentials.
    monkeypatch.setattr(config, "API_KEY", config.clean_key(' "Bearer synthetic" '))
    monkeypatch.delenv("GROQ_BASE_URL", raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")
    requests = []

    def send(self, request, **kwargs):
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer synthetic"
        requests.append(json.loads(request.content))
        return httpx.Response(200, request=request, json={
            "id": "mock", "object": "chat.completion", "model": config.MODEL, "created": 42,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "ok"}}]})
    monkeypatch.setattr(httpx.Client, "send", send)
    assert groq_llm(REWRITE, "what about it?") == "ok"
    assert groq_llm(SYSTEM, "example", True) == "ok"
    assert "response_format" not in requests[0]
    assert requests[1]["response_format"] == {"type": "json_object"}


def test_multi_sentence_answer_keeps_evidence(profile):
    message = ("Alex Taylor is the Founder and CEO of ExampleCloud. "
               "Taylor oversees product strategy.")

    def generate(system, user, json_mode):
        return json.dumps({"answer": message, "sources": ["1"]})

    result = answer(profile, "Who is the CEO of Example Cloud?", llm=generate)
    assert result["answer"] == message
    assert result["sources"][0]["filename"] == "ExampleCloud_Profile.txt"
