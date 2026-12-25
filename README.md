# Document Q&A Assistant (RAG)
Ask questions about your own PDF and TXT files and get answers with sources, or exactly `I don't know.`
Problem addressed: general chatbots guess; this answers only from retrieved passages.

**Features:** multi-file upload, duplicate handling, remove/clear documents, persistent index, **FastAPI REST backend**,
**persistent chat history with per-chat memory and retention**, **Docker setup**, Streamlit UI, ten-question evaluation.
**Stack:** Python 3.12, FastAPI + Uvicorn, Streamlit, pypdf, ChromaDB, ONNX all-MiniLM-L6-v2 (CPU), SQLite, Groq, pytest, Docker.

## Architecture
```mermaid
flowchart LR
  UI[Streamlit UI] -- HTTP --> API[FastAPI api.py]
  API --> H[(SQLite chat history)]
  API --> S[(ChromaDB)]
  API --> P[core/rag.py]
  P --> R[rewrite follow-up from this chat's earlier questions] --> S
  S --> T{within distance threshold?}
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
Get a key at console.groq.com. The embedding model downloads once on first start.

## Run with Docker
```powershell
Copy-Item .env.example .env        # set GROQ_API_KEY
docker compose up --build
```
UI: http://localhost:8501, API: http://localhost:8000/docs. The image downloads the embedding model at build time;
documents and chats persist in the `appdata` volume. Run a single API worker only (ChromaDB is an embedded store).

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
Chats and messages (including each answer's sources) live in SQLite (`HISTORY_DB`), so they survive restarts. Memory is per chat:
a follow-up such as "how many of them?" is rewritten into a standalone question using that chat's last three user questions,
then retrieval runs again on the documents. Model answers are never reused as evidence, and other chats never leak in.
Retention: chats untouched for `RETENTION_DAYS` (default 90, 0 = forever) are deleted when the API starts.

## How it works
- Ingestion: PDFs page by page; TXT keeps `#` headings and line ranges. Chunks pack whole sentences (700 chars, 120 overlap) and never cross a page or section.
- Embeddings map text to vectors so similar meanings are close; ChromaDB stores them on disk with filename, ID, page and section.
- Retrieval: top 5 by cosine distance, dropping those above `MAX_DISTANCE`.
- Hallucination control: threshold, strict prompt, JSON output, cited IDs must be retrieved, numbers must appear in the evidence. These reduce errors but cannot prove an answer is supported.
- Citations come from stored metadata; the model only picks which retrieved IDs it used.

## Cloud deployment (prepared, not performed)
The Docker image can run on any container host: deploy it twice (API on port 8000 with start command `uvicorn api:app --host 0.0.0.0 --port 8000`;
UI with `streamlit run app.py --server.port 8501 --server.address 0.0.0.0` and `API_URL` pointing at the API), attach a persistent
volume at `/app/data`, and set `GROQ_API_KEY` and `APP_API_KEY`. Without a persistent volume the index and chats are lost on restart.
This has not been deployed or tested by the author; no live URL exists.

## Limitations and future work
No OCR; only `#` lines count as TXT sections; the distance threshold needs calibration on your documents; one shared document index
for all users and no user accounts (chats are not private per user); the API key is a single shared secret.
Future: user accounts, reranking, hybrid search, an entailment check.
