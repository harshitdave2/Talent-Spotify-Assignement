"""Unit tests. The embedder and LLM are fakes: no model or API is exercised."""
import json, re, zlib
import pytest
from core.documents import load, chunk
from core.store import Store
from core.rag import answer, FALLBACK

def fake_embed(texts):
    out = []
    for t in texts:
        v = [1e-6] * 256
        for w in re.findall(r"\w+", t.lower()):
            v[zlib.crc32(w.encode()) % 256] += 1
        out.append(v)
    return out

def pdf(text):
    s = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET"
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            f"<</Length {len(s)}>>stream\n{s}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj{o}endobj\n"
    table = "".join(f"{o:010d} 00000 n \n" for o in offsets)
    return (out + f"xref\n0 6\n0000000000 65535 f \n{table}trailer<</Size 6/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF").encode()

@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path), fake_embed)
    s.add("leave.txt", b"# Leave\nAnnual leave is 24 days.")
    return s

def model(reply):
    return lambda system, user, json_mode=False: reply if json_mode else "How many annual leave days?"

def cite(text):
    def llm(system, user, json_mode=False):
        return json.dumps({"answer": text, "sources": [re.search(r'"id": "([^"]+)"', user)[1]]})
    return llm

def test_pdf_page_and_txt_metadata():
    assert chunk(load("a.pdf", pdf("Hello world.")))[0]["location"] == "page 1"
    assert chunk(load("a.txt", b"# Rules\nOne. Two."))[0]["location"] == "Rules, lines 2-2"

def test_chunk_size():
    parts = chunk(load("a.txt", ("Some sentence here. " * 30).encode()), 100, 30)
    assert len(parts) > 1 and all(len(p["text"]) <= 100 for p in parts)

def test_bad_files():
    for name, data in [("a.txt", b""), ("a.pdf", b"junk"), ("a.doc", b"x")]:
        with pytest.raises(ValueError):
            load(name, data)

def test_duplicate_remove_persist(store, tmp_path):
    assert store.add("leave.txt", b"# Leave\nAnnual leave is 24 days.") == 0
    assert Store(str(tmp_path), fake_embed).documents() == {"leave.txt": 1}
    store.remove("leave.txt")
    store.remove("missing.txt")
    assert store.search("annual leave") == []

def test_citation(store):
    r = answer(store, "annual leave days", llm=cite("24 days"))
    assert r["sources"][0]["filename"] == "leave.txt"

@pytest.mark.parametrize("reply", ['{"answer":"I don\'t know.","sources":[]}', "not json",
                                   '{"answer":"24","sources":["fake"]}'])
def test_fallback(store, reply):
    r = answer(store, "annual leave days", llm=model(reply))
    assert r["answer"] == FALLBACK and r["sources"] == []

def test_unsupported_number_and_unrelated(store):
    assert answer(store, "annual leave days", llm=cite("99 days"))["answer"] == FALLBACK
    assert answer(store, "zebra volcano", llm=cite("x"))["answer"] == FALLBACK

def test_follow_up_is_rewritten(store):
    r = answer(store, "How many?", ["What is annual leave?"], llm=model("{}"))
    assert r["query"] == "How many annual leave days?"
