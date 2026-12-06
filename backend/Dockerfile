# syntax=docker/dockerfile:1
# CyberSOC AI backend (Student 4).
# Build from the REPOSITORY ROOT, because the backend imports the shared `contracts` package:
#   docker build -f backend/Dockerfile -t cybersoc-backend .
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so this layer is reused when only the code changes.
# --default-timeout / --retries: PyPI downloads can be slow on some networks; fail less eagerly.
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --default-timeout=100 --retries 10 -r backend/requirements.txt

# Only what the server needs: no tests, no .env, no frontend (see Dockerfile.dockerignore).
# rag/ and threat_intel/ are required too: contracts/models.py imports Evidence from rag.contracts.
COPY backend backend
COPY contracts contracts
COPY rag rag
COPY threat_intel threat_intel

# A Windows checkout may turn line endings into CRLF, which breaks a shell script.
RUN sed -i 's/\r$//' backend/docker-entrypoint.sh \
    && chmod +x backend/docker-entrypoint.sh \
    && useradd --system --uid 10001 --no-create-home soc \
    && chown -R soc:soc /app

USER soc
EXPOSE 8000

# Liveness only: answers 200 when the API is up (the body says "degraded" if the database is down).
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"

ENTRYPOINT ["backend/docker-entrypoint.sh"]
