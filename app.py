"""Streamlit client for the FastAPI backend (start the API first: uvicorn api:app)."""
import httpx
import streamlit as st
import config

st.set_page_config(page_title="Document Q&A Assistant (RAG)", layout="wide")
st.title("Document Q&A Assistant (RAG)")
st.caption("Upload PDF or TXT files and ask questions answered only from them.")

if "client" not in st.session_state:
    headers = {"X-API-Key": config.APP_API_KEY} if config.APP_API_KEY else {}
    st.session_state.client = httpx.Client(base_url=config.API_URL, timeout=120, headers=headers)
client = st.session_state.client

class ApiError(Exception):
    pass

def call(method, path, **kw):
    try:
        r = client.request(method, path, **kw)
    except httpx.HTTPError:
        st.error(f"Cannot reach the API at {config.API_URL}. Start it with: uvicorn api:app")
        st.stop()
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ApiError(str(detail))
    return r.json()

def show_sources(sources):
    for s in sources:
        with st.expander(f"{s['filename']} · {s['location']}"):
            st.text(s["text"])

chats = call("GET", "/chats")
ids = [c["id"] for c in chats]
if st.session_state.get("chat_id") not in ids:
    if ids:
        st.session_state.chat_id = ids[0]
    else:
        st.session_state.chat_id = call("POST", "/chats")["id"]
        chats = call("GET", "/chats")
chat_id = st.session_state.chat_id

with st.sidebar:
    st.header("Chats")
    if st.button("New chat"):
        st.session_state.chat_id = call("POST", "/chats")["id"]
        st.rerun()
    for c in chats:
        left, right = st.columns([5, 1])
        if left.button(c["title"], key=f"open-{c['id']}", type="primary" if c["id"] == chat_id else "secondary"):
            st.session_state.chat_id = c["id"]
            st.rerun()
        if right.button("✕", key=f"del-{c['id']}", help="Delete this chat"):
            call("DELETE", f"/chats/{c['id']}")
            st.rerun()
    if st.button("Clear this conversation"):
        call("DELETE", f"/chats/{chat_id}/messages")
        st.rerun()

    st.divider()
    st.header("Documents")
    files = st.file_uploader("Upload PDF or TXT", type=["pdf", "txt"], accept_multiple_files=True)
    if st.button("Process documents", disabled=not files):
        with st.spinner("Processing..."):
            results = call("POST", "/documents",
                           files=[("files", (f.name, f.getvalue(), "application/octet-stream")) for f in files])
        for r in results:
            if r["status"] == "indexed":
                st.success(f"{r['filename']}: {r['chunks']} chunks")
            elif r["status"] == "duplicate":
                st.info(f"{r['filename']}: already indexed")
            else:
                st.error(f"{r['filename']}: {r['detail']}")
    info = call("GET", "/documents")
    st.metric("Indexed documents", len(info["documents"]))
    st.metric("Indexed chunks", info["chunks"])
    for name, n in info["documents"].items():
        st.text(f"{name} ({n} chunks)")
        if st.button("Remove", key=f"rm-{name}"):
            call("DELETE", f"/documents/{name}")
            st.rerun()
    if st.button("Clear vector database"):
        call("DELETE", "/documents")
        st.rerun()

if not info["documents"]:
    st.info("Upload and process at least one document to start asking questions.")

for m in call("GET", f"/chats/{chat_id}")["messages"]:
    with st.chat_message(m["role"]):
        st.text(m["content"])
        show_sources(m["sources"])

if q := st.chat_input("Ask about your documents"):
    with st.chat_message("user"):
        st.text(q)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Searching your documents..."):
                call("POST", f"/chats/{chat_id}/ask", json={"question": q})
            st.rerun()
        except ApiError as e:
            st.error(str(e))
