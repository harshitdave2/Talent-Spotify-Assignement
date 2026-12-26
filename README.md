**Deployed project link**
https://document-qanda-assistant-rag.onrender.com

# Document Q&A Assistant (RAG)
Ask questions about your own PDF and TXT files and get answers with sources, or exactly `I don't know.`
Problem addressed: general chatbots guess; this answers only from retrieved passages.

**Features:** multi-file upload, duplicate handling, remove/clear documents, persistent index, **FastAPI REST backend**,
**persistent chat history with per-chat memory and retention**, **Docker setup**, Streamlit UI, ten-question evaluation.
**Stack:** Python 3.12, FastAPI + Uvicorn, Streamlit, Poppler, Tesseract, SQLite FTS5 or PostgreSQL, Groq, pytest, Docker.

## Architecture
```mermaid
flowchart LR
  UI[Streamlit UI] -- HTTP --> API[FastAPI api.py]
  API --> H[(Chat history)]
  API --> S[(Search index)]
  API --> P[core/rag.py]
  P --> R[rewrite follow-up from this chat's earlier questions] --> S
  S --> T{passages found?}
  T -- no --> X[I don't know.]
  T -- yes --> G[Groq model] --> V{valid ids and numbers?}
  V -- no --> X
  V -- yes --> A[answer + citations from stored metadata]
```
Layout: `app.py` (UI client), `api.py` (REST), `config.py`, `core/` (`documents`, `store`, `rag`, `history`),
`tests/`, `evaluation/`, `sample_documents/`, `Dockerfile`, `docker-compose.yml`.

## Run locally (Windows PowerShell, Python 3.12)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env        # put your Groq key in .env
uvicorn api:app --port 8000        # terminal 1: backend (API docs at http://localhost:8000/docs)
streamlit run app.py               # terminal 2: UI
pytest
python evaluation/run_evaluation.py
```
Get a key at console.groq.com. PDF support requires pdfinfo, pdftotext, pdftocairo, Tesseract with English data and (on Linux) prlimit on PATH. Docker includes them.

## Run with Docker
```powershell
Copy-Item .env.example .env        # set GROQ_API_KEY
docker compose up --build
```
UI: http://localhost:8501, API: http://localhost:8000/docs. In Compose,
documents and chats persist in the `appdata` volume. Run a single API worker only (jobs use one local queue).

## REST API
| Method and path | Purpose |
|---|---|
| `GET /health` | liveness (never needs a key) |
| `GET/POST/DELETE /documents`, `DELETE /documents/{name}` | list, upload (multipart `files`), clear, remove |
| `GET/POST /chats`, `GET/DELETE /chats/{id}` | list, create, read with messages, delete |
| `DELETE /chats/{id}/messages` | clear one conversation |
| `POST /chats/{id}/ask` `{"question": "..."}` | answer with sources, saved to the chat |

If `APP_API_KEY` is set, every endpoint except `/health` requires an `X-API-Key` header (the UI sends it automatically).

## Chat history and memory
Chats and messages (including each answer's sources) use PostgreSQL when configured, otherwise SQLite (`HISTORY_DB`). Memory is per chat:
a follow-up such as "how many of them?" is rewritten into a standalone question using that chat's last three user questions,
then retrieval runs again on the documents. Model answers are never reused as evidence, and other chats never leak in.
Retention: chats untouched for `RETENTION_DAYS` (default 90, 0 = forever) are deleted when the API starts.

## How it works
- Ingestion: PDFs page by page; TXT keeps `#` headings and line ranges. Chunks pack whole sentences (700 chars, 120 overlap) and never cross a page or section.
- The default search ranks matching words with SQLite FTS5 or PostgreSQL full-text search. Paraphrases without shared terms may be missed. Groq uses only retrieved passages and returns source IDs. The application rejects unknown citations and unsupported numbers.
- Optional semantic mode on a larger machine requires installing chromadb==1.5.9 and tokenizers==0.21.4 and setting RAG_EMBEDDINGS=minilm before indexing. This uses MiniLM in batches of four and stores vectors alongside passages. MAX_DISTANCE applies only to semantic search. Use a fresh index and re-upload documents when changing modes. Existing Chroma collections are left untouched and are not imported.

## Render
Use the Dockerfile default command, a single instance, API_URL=http://127.0.0.1:8000 and a valid GROQ_API_KEY. Set APP_API_KEY to protect the internal API. The public UI still shares all documents and chat history between visitors. Use only non-sensitive demo files unless you add access controls.

POST /jobs accepts one multipart file under the field file and returns HTTP 202 with an id. Poll GET /jobs/{id} until completed or failed. The queue holds five uploads including the active job. Pending jobs are lost on restart. The synchronous POST /documents remains available. The UI allows five files and 10 MiB combined by default. PDFs are limited to 300 pages and 5000 chunks. English OCR runs only on pages without extracted text and can be slow. Failed replacements roll back.

### Persistence
Set RAG_DATABASE_URL as a Render secret to a dedicated PostgreSQL database with permission to create tables and indexes. Use TLS for external connections. The application creates its schema on startup. Leave the variable unset for SQLite. On paid Render with a writable disk mounted at /app/data, set RAG_DISK=1 to acknowledge the mount. The flag alone provides no storage. Render Free loses local files on restart, redeploy or spin-down. Switching storage does not migrate prior data. Keep production database settings out of tests and evaluation.

When Groq authentication fails, the configured model rejects a request or Groq is unavailable, the sidebar indicates document-only mode. Local extraction looks for explicit names, definitions and relevant bullet points. It cannot reason over the full document. Set GROQ_API_KEY in Render for generated answers. The ask response includes mode. Logs show provider exception classes without recording questions or keys.
