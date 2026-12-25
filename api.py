"""FastAPI backend. Run: uvicorn api:app  (use a single worker: ChromaDB is a local store)."""
import hmac, logging, os, threading
from contextlib import asynccontextmanager
from fastapi import APIRouter, Depends, FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
import config
from core.history import History
from core.rag import answer as rag_answer, groq_llm

log = logging.getLogger("api")

class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

def auth(x_api_key: str = Header(default="")):
    if config.APP_API_KEY and not hmac.compare_digest(x_api_key, config.APP_API_KEY):
        raise HTTPException(401, "Invalid or missing X-API-Key")

def create_app(store=None, history=None, llm=None):
    @asynccontextmanager
    async def lifespan(app):
        if app.state.store is None:
            from core.store import Store
            app.state.store = Store()
        if app.state.history is None:
            app.state.history = History()
            removed = app.state.history.purge(config.RETENTION_DAYS)
            if removed:
                log.info("Retention: removed %d old chats", removed)
        yield

    app = FastAPI(title="Document Q&A Assistant API", lifespan=lifespan)
    app.state.store, app.state.history, app.state.llm = store, history, llm or groq_llm
    lock = threading.Lock()  # serialise index writes
    r = APIRouter(dependencies=[Depends(auth)])

    def chat_or_404(cid):
        chat = app.state.history.get(cid)
        if not chat:
            raise HTTPException(404, "Chat not found")
        return chat

    @app.get("/health")
    def health():
        return {"status": "ok"}

    # ---- documents -------------------------------------------------------
    @r.get("/documents")
    def documents():
        docs = app.state.store.documents()
        return {"documents": docs, "chunks": sum(docs.values())}

    @r.post("/documents")
    def upload(files: list[UploadFile] = File(...)):
        out = []
        for f in files:
            name = os.path.basename(f.filename or "")
            try:
                data = f.file.read(config.MAX_MB * 1024 * 1024 + 1)
                with lock:
                    n = app.state.store.add(name, data)
                out.append({"filename": name, "status": "indexed" if n else "duplicate", "chunks": n})
            except ValueError as e:
                out.append({"filename": name, "status": "error", "detail": str(e)})
        return out

    @r.delete("/documents/{name}")
    def remove_document(name: str):
        with lock:
            app.state.store.remove(name)
        return {"removed": name}

    @r.delete("/documents")
    def clear_documents():
        with lock:
            app.state.store.clear()
        return {"cleared": True}

    # ---- chats -----------------------------------------------------------
    @r.get("/chats")
    def chats():
        return app.state.history.list()

    @r.post("/chats")
    def new_chat():
        return app.state.history.create()

    @r.get("/chats/{cid}")
    def get_chat(cid: str):
        return chat_or_404(cid)

    @r.delete("/chats/{cid}")
    def delete_chat(cid: str):
        if not app.state.history.delete(cid):
            raise HTTPException(404, "Chat not found")
        return {"deleted": cid}

    @r.delete("/chats/{cid}/messages")
    def clear_chat(cid: str):
        if not app.state.history.clear_messages(cid):
            raise HTTPException(404, "Chat not found")
        return {"cleared": cid}

    @r.post("/chats/{cid}/ask")
    def ask(cid: str, body: Ask):
        chat_or_404(cid)
        q = body.question.strip()
        if not q:
            raise HTTPException(422, "Question is empty")
        prior = app.state.history.questions(cid, 3)  # this chat's memory only
        try:
            res = rag_answer(app.state.store, q, prior, llm=app.state.llm)
        except Exception as e:
            log.exception("Answer generation failed")
            raise HTTPException(502, f"Answer generation failed ({type(e).__name__}). "
                                     "Check the API key, model, network or rate limit.")
        sources = [{"filename": s["filename"], "location": s["location"], "text": s["text"]}
                   for s in res["sources"]]
        app.state.history.add(cid, "user", q)
        app.state.history.add(cid, "assistant", res["answer"], sources)
        return {"answer": res["answer"], "sources": sources, "query": res["query"]}

    app.include_router(r)
    return app

app = create_app()
