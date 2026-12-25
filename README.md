# Document Q&A Assistant (RAG)
Ask questions about your own PDF and TXT files and get answers with sources, or exactly `I don't know.`
The problem it addresses: general chatbots guess; this answers only from retrieved passages.

Features: multi-file upload, duplicate handling, removal and reset, persistent index, follow-up questions.
Stack: Python, Streamlit, pypdf, ChromaDB, ONNX all-MiniLM-L6-v2 (CPU), Groq, pytest.

## Architecture
```mermaid
flowchart LR
  U[PDF / TXT] --> L[documents.py: parse and chunk] --> E[local embeddings] --> C[(ChromaDB)]
  Q[Question] --> R[rewrite follow-up] --> C --> T{within distance threshold?}
  T -- no --> X[I don't know.]
  T -- yes --> G[Groq model] --> V{valid ids and numbers?}
  V -- no --> X
  V -- yes --> A[answer + citations from metadata]
```
Layout: `app.py` (UI), `config.py`, `core/` (documents, store, rag), `tests/`, `evaluation/`, `sample_documents/`.

## Windows PowerShell setup (Python 3.12)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then put your Groq key in .env
streamlit run app.py
pytest
python evaluation/run_evaluation.py
```
Create a key at console.groq.com. The first run downloads the embedding model once.

## How it works
- Ingestion: PDFs are read page by page; TXT keeps `#` headings and line ranges. Chunks pack whole sentences (700 characters, 120 overlap) and never cross a page or section.
- Embeddings turn text into vectors, so similar meanings are close. ChromaDB stores them on disk with filename, ID, page and section.
- Retrieval: top 5 by cosine distance, dropping those above `MAX_DISTANCE`.
- Hallucination control: threshold, strict prompt, JSON output, cited IDs must be retrieved, numbers must appear in the evidence. These reduce errors but cannot prove an answer is supported.
- Citations come from stored metadata; the model only picks which retrieved IDs it used.
- Memory: the last 3 user questions rewrite a follow-up; model answers are never reused as evidence.

## Limitations and future work
No OCR; only `#` lines count as TXT sections; the threshold needs calibration on your documents; one shared index for all sessions (run it for a single user).
Future: reranking, hybrid search, an entailment check.
