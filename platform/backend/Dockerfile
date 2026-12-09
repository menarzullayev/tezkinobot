# Backend Dockerfile — build context is the REPO ROOT (the image needs BOTH platform/backend/app AND core/src/core).
# `core` is a local package (not on PyPI); the platform imports `core.*` (identity/resume/catalog), so it
# must be copied into the image alongside `app`. Build via docker-compose (context: .., dockerfile: this file).
FROM python:3.14-slim

WORKDIR /app

# Build tools (TgCrypto/pyrotgfork have C extensions)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Python dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/usr/local UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
COPY platform/backend/pyproject.toml platform/backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache --no-install-project

# Application + the transport-independent core domain package
COPY platform/backend/app/ ./app/
# init_db() runs Alembic from /app/alembic.ini (H4-f), so the migrations ship in the image too.
COPY platform/backend/alembic.ini ./alembic.ini
COPY platform/backend/alembic/ ./alembic/
# core: the package (src/core) becomes /app/core; its alembic.ini + alembic/ stay next to it (core_store.py
# looks for <root>/core/alembic.ini, and alembic.ini's prepend_sys_path points at its own src/).
COPY core/src/core/ ./core/
COPY core/alembic.ini ./core/alembic.ini
COPY core/alembic/ ./core/alembic/
COPY platform/backend/data/ ./data/

# Directory for Telegram sessions
RUN mkdir -p /app/session

EXPOSE 8000

# Liveness probe for orchestrators (compose/k8s). /livez has no dependencies; stdlib only (no curl needed).
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/livez', timeout=3).status==200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
