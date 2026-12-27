<div align="center">

# Document Q&A Assistant

**Ask questions about PDFs and text files. Check each answer against the original passage.**

[![Live demo](https://img.shields.io/badge/Open_live_demo-Render-166534?style=for-the-badge)](https://document-qanda-assistant-rag.onrender.com/)
[![Python](https://img.shields.io/badge/Python-3.12-326994?style=for-the-badge&logo=python&logoColor=white)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-007F73?style=for-the-badge&logo=fastapi&logoColor=white)](api.py)
[![Streamlit](https://img.shields.io/badge/Streamlit-B42334?style=for-the-badge&logo=streamlit&logoColor=white)](app.py)
[![Docker](https://img.shields.io/badge/Docker-1759AA?style=for-the-badge&logo=docker&logoColor=white)](Dockerfile)

[Try an example](#try-an-example) · [Quick start](#quick-start) · [Architecture](#architecture) · [API](#api) · [Evaluation](#evaluation) · [Troubleshooting](#troubleshooting)

</div>

This retrieval-augmented generation (RAG) application helps readers find specific facts in long documents. It searches indexed passages, asks Groq to answer from the relevant evidence, and links the response to a PDF page or a section and line range in a text file.

> [!IMPORTANT]
> The [public demo](https://document-qanda-assistant-rag.onrender.com/) shares documents and conversations across visitors. Use the sample files or other non-sensitive material. Retrieved passages are sent to Groq for answer generation.

## Try an example

1. Save the [sample employee handbook](sample_documents/employee_handbook.txt) as a text file.
2. Open the demo, choose **Upload**, and select **Process documents**.
3. Once the document is indexed, ask the first question below. Keep the same chat open for the follow-up.
4. Expand the source under the answer and compare it with the **Leave** section on line 4.

| Question | Expected answer from the handbook |
| --- | --- |
| How much paid annual leave do full-time employees receive? | Full-time employees receive 24 days of paid annual leave. |
| How many of those days can I carry forward? | Up to 8 unused days can carry forward to the next year. |
| How long is parental leave? | I don't know. |

The handbook specifies annual and sick leave but gives no parental leave duration. The last question checks whether the assistant recognizes missing evidence.

**More sample files** · [Company policy](sample_documents/company_policy.txt) · [Technical operations](sample_documents/technical_operations.txt)

## Quick start

### Run with Docker Compose

Docker packages Python, Poppler, Tesseract with English language data, and the Linux utilities used to limit PDF processing.

```bash
git clone https://github.com/harshitdave2/Talent-Spotify-Assignement.git
cd Talent-Spotify-Assignement
cp .env.example .env
```

On Windows PowerShell, use `Copy-Item .env.example .env` for the last step. Set `GROQ_API_KEY` in `.env` using a [Groq API key](https://console.groq.com/keys). Keep the file out of version control.

```bash
docker compose up --build
```

| Local service | URL | Purpose |
| --- | --- | --- |
| Streamlit | [localhost:8501](http://localhost:8501) | Upload documents, manage chats, and inspect sources |
| FastAPI | [localhost:8000/docs](http://localhost:8000/docs) | Explore and try the REST endpoints |
| Health check | [localhost:8000/health](http://localhost:8000/health) | Check that the API responds |

Run `docker compose down` to stop both services. The named `appdata` volume retains local indexes and chat history between runs.

<details>
<summary><strong>Run directly with Python 3.12</strong></summary>

From the cloned repository, install Poppler (`pdfinfo`, `pdftotext`, `pdftocairo`) and Tesseract with English data. Linux also needs `prlimit`. On Debian or Ubuntu, install the system packages with the following command.

```bash
sudo apt-get install poppler-utils tesseract-ocr tesseract-ocr-eng util-linux
```

**macOS or Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` in `.env`. Activate the same virtual environment in two terminals. Start the API first.

```bash
# Terminal 1
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

```bash
# Terminal 2
python -m streamlit run app.py
```

</details>

## Architecture

```mermaid
flowchart TD
    UI["Streamlit"] --> API["FastAPI"]
    API -->|Upload| Queue["Single ingestion worker"]
    Queue --> Parse["Extract text or run English OCR"]
    Parse --> Chunk["Chunk by page or section"]
    Chunk --> Index[("Search index")]
    API -->|Question| Search["Retrieve relevant passages"]
    History[("Chat history")] -->|Prior questions| Search
    Index --> Search
    Search -->|Evidence found| LLM["Groq chat completion"]
    Search -->|No matches| Unknown["I don't know."]
    LLM --> Validate{"Valid sources and numbers?"}
    Validate -->|Yes| Answer["Answer with citations"]
    Validate -->|No| Unknown
    LLM -->|Provider unavailable| Local["Local document extraction"]
    Answer --> History
```

### From upload to answer

| Stage | What happens |
| --- | --- |
| **Ingestion** | The UI submits one file per job and polls for progress. PDF pages are processed individually. Pages without extracted text go through English OCR. |
| **Indexing** | Chunks retain the filename, page or text section, and source location. Identical content is skipped. A failed replacement rolls back so the previous version stays searchable. |
| **Retrieval** | SQLite FTS5 or PostgreSQL full-text search ranks matching passages. The default is five results. Follow-ups can use the last three user questions from the same chat. |
| **Generation** | Groq receives the question and retrieved passages. It returns a direct answer, supporting details when available, and passage IDs. |
| **Verification** | The backend checks cited IDs and numerical claims, then builds citations from stored metadata. Missing evidence or invalid output can produce `I don't know.` |
| **Fallback** | If authentication, model access, rate limits, or availability prevent generation, the app can extract a short answer locally. The sidebar indicates document-only mode. |

Full-text search keeps the default deployment lightweight. It can miss paraphrases with little vocabulary in common. Citation and number checks reduce errors but cannot establish that every statement follows from the source. Review the cited passage when accuracy matters.

## API

The examples target the local FastAPI service. If `APP_API_KEY` is set, include the `X-API-Key` header on application routes other than `/health`.

### Ask a question from Python

Run this from the repository root with the Python dependencies installed and the local API running. It uses the synchronous upload endpoint for the small sample file.

```python
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()
key = os.getenv("APP_API_KEY")
headers = {"X-API-Key": key} if key else {}
sample = Path("sample_documents/employee_handbook.txt")

with httpx.Client(base_url="http://localhost:8000", headers=headers, timeout=120) as api:
    with sample.open("rb") as file:
        upload = api.post("/documents", files={"files": (sample.name, file, "text/plain")})
    result = upload.raise_for_status().json()[0]
    if result["status"] == "error":
        raise RuntimeError(result["detail"])

    chat_id = api.post("/chats").raise_for_status().json()["id"]
    response = api.post(
        f"/chats/{chat_id}/ask",
        json={"question": "How many unused leave days can carry forward?"},
    ).raise_for_status().json()

    print(response["answer"])
    for source in response["sources"]:
        print(source["filename"], source["location"])
```

For longer PDFs, submit a multipart `file` to `POST /jobs`. The API returns HTTP 202 and an `id`. Poll `GET /jobs/{id}` until the status is `completed` or `failed`. A completed job with zero new chunks indicates duplicate content.

<details>
<summary><strong>All application endpoints</strong></summary>

| Method | Path | Action |
| --- | --- | --- |
| GET | `/health` | Check API liveness |
| POST | `/jobs` | Queue one file |
| GET | `/jobs/{id}` | Read progress or failure details |
| GET | `/documents` | List indexed files and chunk counts |
| POST | `/documents` | Index multipart `files` synchronously |
| DELETE | `/documents/{name}` | Remove a named document |
| DELETE | `/documents` | Clear the shared index |
| GET / POST | `/chats` | List chats or create a chat |
| GET / DELETE | `/chats/{id}` | Read or delete one conversation |
| DELETE | `/chats/{id}/messages` | Clear messages while keeping the chat |
| POST | `/chats/{id}/ask` | Ask a question and save the exchange |

The ask response contains `answer`, `sources`, `query`, and `mode`. Each source provides `filename`, `location`, and `text`. Inspect `mode` to distinguish the normal generation path from `local_auth`, `local_model`, and `local_unavailable`.

</details>

## Configuration

Start with [`.env.example`](.env.example). The complete defaults are in [`config.py`](config.py).

| Variable | Default | Purpose |
| --- | --- | --- |
| `GROQ_API_KEY` | Unset | Enables generated answers and follow-up rewriting |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Selects the Groq chat model |
| `APP_API_KEY` | Unset | Shared secret between UI and API |
| `API_URL` | `http://localhost:8000` | Backend address used by Streamlit |
| `RAG_DATABASE_URL` | Unset | PostgreSQL connection string for documents and chats |
| `DB_DIR` | `data/chroma_db` | Legacy directory name for the local SQLite index |
| `HISTORY_DB` | `data/history.db` | Local SQLite chat database |
| `RETENTION_DAYS` | `90` | Delete inactive chats at API startup. Set to `0` to disable cleanup |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `700` / `120` | Target chunk length and overlap in characters |
| `TOP_K` | `5` | Maximum passages retrieved for generation |
| `MAX_MB` | `10` | Combined upload limit in MiB |

**Default limits** · 5 files per selection · 5 queued or active jobs combined · 300 pages per PDF · 5,000 chunks per document.

<details>
<summary><strong>Optional semantic retrieval</strong></summary>

On a machine with additional memory, install `chromadb==1.5.9` and `tokenizers==0.21.4` alongside the application dependencies. Set `RAG_EMBEDDINGS=minilm` before indexing. The embedding function processes up to four chunks per batch. Vectors are stored alongside the text in the configured database.

`MAX_DISTANCE` defaults to `0.75` and filters cosine distance in semantic mode. Use a fresh index and re-upload files when switching modes. Existing Chroma collections are not imported automatically.

</details>

## Deploy on Render

The [Dockerfile](Dockerfile) and [startup script](start.sh) run the UI and API in one web service. Docker Compose runs them as separate services for local development.

1. Connect this repository to a Docker web service and use the default image command.
2. Set `GROQ_API_KEY`, `APP_API_KEY`, and `API_URL=http://127.0.0.1:8000` in the service environment.
3. Keep one instance and one API worker. The job queue and progress records live in the API process.
4. Deploy and open the public URL. Streamlit listens on `PORT` after the internal API responds to `/health`.
5. Upload a sample file, ask a question, and open its citation. A successful health check alone does not verify Groq credentials.

> [!WARNING]
> Render Free uses temporary local storage. Restarts, spin-downs, and deployments can erase the local index and chats. For durable storage, configure a dedicated PostgreSQL database through `RAG_DATABASE_URL` or attach a writable disk at `/app/data` on a supported plan. Set `RAG_DISK=1` only after mounting the disk. The flag only controls the warning.

Use TLS for an external database and allow the application to create tables and indexes. Switching storage backends does not migrate existing records. Pending jobs are lost on restart even with persistent storage. Add user authentication and per-user data isolation before handling private documents.

## Evaluation

```bash
python -m pytest -q
python evaluation/run_evaluation.py
```

| Check | What it covers |
| --- | --- |
| [Automated tests](tests/) | Parsing, retrieval, duplicate detection, rollback, background jobs, API authentication, chat history, Streamlit, and simulated Groq requests |
| [Ten-question evaluation](evaluation/run_evaluation.py) | Sample-document questions, source filenames, follow-ups, and questions with no supporting evidence |

The evaluation uses the configured Groq account and writes [evaluation_results.csv](evaluation/evaluation_results.csv). Review `FAIL (review)` rows against their citations. `BLOCKED` means the evaluation could not complete that case. Keyword checks can miss valid paraphrases, so inspect the actual answer as well.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Document-only mode** | Check the API response mode. For `local_auth`, replace the Groq key in the service environment and deploy the saved settings. For `local_model`, verify model access. |
| **Upload stuck or job expired** | Check the indexed file list before retrying. OCR can take longer on scans. A restart clears job status. |
| **No readable PDF text** | Check password protection, scan quality, Poppler, and the English Tesseract language data. |
| **Unexpected “I don't know.”** | Confirm the file has indexed chunks. Try exact terms from the source and check whether the relevant page contains selectable text. |
| **API returns 401** | Match the client's `X-API-Key` header to `APP_API_KEY`. Groq credentials are configured separately. |
| **Documents disappear** | Check the Compose volume, disk mount, or PostgreSQL connection. |

## Code map

| Area | Files |
| --- | --- |
| Interface and routes | [Streamlit](app.py) · [FastAPI](api.py) · [Settings](config.py) |
| Document processing | [Jobs](core/jobs.py) · [Extraction and chunking](core/documents.py) · [Search](core/store.py) |
| Answers and persistence | [Groq and validation](core/rag.py) · [Local extraction](core/extract.py) · [History](core/history.py) · [Database](core/db.py) |
| Operations | [Dockerfile](Dockerfile) · [Compose](docker-compose.yml) · [Startup](start.sh) · [Dependencies](requirements.txt) |

[Back to top](#document-qa-assistant)
