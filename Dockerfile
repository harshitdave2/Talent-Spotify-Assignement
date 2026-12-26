FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 OMP_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
WORKDIR /app
RUN useradd -m app && mkdir -p data && chown app:app /app/data
COPY requirements.txt .
RUN pip install -r requirements.txt
USER app
# Download the embedding model at build time so containers start without internet access to it
RUN python -c "from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2 as M; M()(['warm up'])"
COPY --chown=app:app . .
RUN sed -i 's/\r$//' start.sh
EXPOSE 8000 8501
# One worker only: ChromaDB is an embedded local store
CMD ["sh", "start.sh"]
