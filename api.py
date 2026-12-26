"""FastAPI backend. Run: uvicorn api:app  (use a single worker: one local job queue)."""
import hmac, logging, os, threading
from contextlib import asynccontextmanager
from fastapi import APIRouter, Depends, FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
import config
from core.jobs import Jobs, validate, LIMIT
from core.history import History
from core.rag import answer as rag_answer, groq_llm
from core.extract import extract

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
        try:
            yield
        finally:
            jobs.pool.shutdown(wait=True)

    app = FastAPI(title="Document Q&A Assistant API", lifespan=lifespan)
    app.state.store, app.state.history, app.state.llm = store, history, llm or groq_llm
    lock = threading.Lock()  # serialise index writes
    jobs = Jobs(app, lock)

    @app.middleware("http")
    async def limit_upload(request, call_next):
        from fastapi.responses import JSONResponse
        if request.method == "POST" and request.url.path.rstrip("/") in ("/documents", "/jobs"):
            size = request.headers.get("content-length", "")
            if not size.isdecimal() or len(size) > 12 or int(size) > LIMIT + 65536:
                return JSONResponse({"detail": "Missing length or upload too large."}, status_code=413)
        return await call_next(request)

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

    @r.post("/jobs", status_code=202)
    def enqueue(file: UploadFile = File(...)):
        return jobs.submit(file)

    @r.get("/jobs/{key}")
    def status(key: str):
        return jobs.get(key)

    @r.post("/documents")
    def upload(files: list[UploadFile] = File(...)):
        validate(files)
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
            except Exception as exc:
                log.error("Index failed (%s)", type(exc).__name__)
                out.append({"filename": name, "status": "error", "detail": "Indexing failed."})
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
        mode = "generated"
        try:
            res = rag_answer(app.state.store, q, prior, llm=app.state.llm)
        except Exception as e:
            log.error("Answer generation failed (%s)", type(e).__name__)
            status = getattr(e, "status_code", None)
            if status == 401 or (llm is None and not config.API_KEY):
                mode = "local_auth"
            elif status == 429 or (status and status >= 500) or type(e).__name__ in (
                "APIConnectionError", "APITimeoutError"
            ):
                mode = "local_unavailable"
            elif status in (400, 403, 404, 422):
                mode = "local_model"
            else:
                raise HTTPException(502, "Answer generation failed. Check the model or network.")
            res = extract(app.state.store, q)
        log.info("Answer mode=%s sources=%d", mode, len(res["sources"]))
        sources = [{"filename": s["filename"], "location": s["location"], "text": s["text"]}
                   for s in res["sources"]]
        app.state.history.add(cid, "user", q)
        app.state.history.add(cid, "assistant", res["answer"], sources)
        return {"answer": res["answer"], "sources": sources, "query": res["query"], "mode": mode}

    app.include_router(r)
    return app

app = create_app()
