FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN useradd -m app && mkdir -p data && chown app:app /app/data
COPY requirements.txt .
RUN pip install -r requirements.txt
USER app
# Download the embedding model at build time so containers start without internet access to it
RUN python -c "from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2 as M; M()(['warm up'])"
COPY --chown=app:app . .
EXPOSE 8000 8501
# One worker only: ChromaDB is an embedded local store
CMD ["sh", "-c", "uvicorn api:app --host 127.0.0.1 --port 8000 & exec streamlit run app.py --server.port ${PORT:-8501} --server.address 0.0.0.0 --server.headless true"]