import logging
import streamlit as st
from core.store import Store
from core.rag import answer

logging.basicConfig(level=logging.INFO)
st.set_page_config(page_title="Document Q&A Assistant (RAG)")
st.title("Document Q&A Assistant (RAG)")
st.caption("Upload PDF or TXT files and ask questions answered only from them.")

@st.cache_resource(show_spinner="Loading embedding model...")
def get_store():
    return Store()

try:
    store = get_store()
except Exception as e:
    st.error(f"Could not start the embedding model or database: {e}")
    st.stop()
chat = st.session_state.setdefault("chat", [])

def show(r):
    st.text(r["answer"])
    for s in r["sources"]:
        with st.expander(f"{s['filename']} · {s['location']}"):
            st.text(s["text"])

with st.sidebar:
    files = st.file_uploader("Documents", type=["pdf", "txt"], accept_multiple_files=True)
    if st.button("Process documents", disabled=not files):
        for f in files:
            try:
                with st.spinner(f"Processing {f.name}"):
                    n = store.add(f.name, f.getvalue())
                if n:
                    st.success(f"{f.name}: {n} chunks")
                else:
                    st.info(f"{f.name}: already indexed")
            except Exception as e:
                st.error(str(e))
    docs = store.documents()
    st.metric("Documents", len(docs))
    st.metric("Chunks", sum(docs.values()))
    for name, n in docs.items():
        st.text(f"{name} ({n} chunks)")
        if st.button("Remove", key=name):
            store.remove(name)
            chat.clear()
            st.rerun()
    if st.button("Clear conversation"):
        chat.clear()
    if st.button("Clear vector database"):
        store.clear()
        chat.clear()
        st.rerun()

for q, r in chat:
    st.chat_message("user").text(q)
    with st.chat_message("assistant"):
        show(r)

if q := st.chat_input("Ask about your documents"):
    st.chat_message("user").text(q)
    with st.chat_message("assistant"):
        try:
            r = answer(store, q, [old for old, _ in chat])
            show(r)
            chat.append((q, r))
        except Exception as e:
            logging.exception("Question failed")
            st.error(f"Could not get an answer ({type(e).__name__}). Check your API key, model, network or rate limit.")
