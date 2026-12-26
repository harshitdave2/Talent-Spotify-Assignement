FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false MALLOC_ARENA_MAX=2
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils util-linux tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/* \
    && useradd -m app && mkdir -p data && chown -R app:app /app
COPY requirements.txt .
RUN pip install -r requirements.txt
USER app
COPY --chown=app:app . .
RUN sed -i 's/\r$//' start.sh
EXPOSE 8000 8501
CMD ["bash", "start.sh"]
