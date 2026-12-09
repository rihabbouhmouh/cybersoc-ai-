FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements-rag.txt requirements-vector.txt ./
RUN pip install --no-cache-dir -r requirements-vector.txt \
    && groupadd --system app \
    && useradd --system --gid app --create-home --home-dir /home/app app \
    && mkdir -p /app/.cache/embeddings \
    && chown -R app:app /app/.cache

COPY rag/ ./rag/
COPY knowledge_graph/ ./knowledge_graph/
COPY evaluation/ ./evaluation/
COPY datasets/ ./datasets/

USER app

ENTRYPOINT ["python", "-m", "rag.cli"]
