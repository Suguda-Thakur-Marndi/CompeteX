# Multi-stage production and development Dockerfile for CompeteX AI Backend
# Phase 13 optimizations:
# - Installs xmlsec1 for SAML 2.0 XML-DSig verification
# - Caches Python dependency & Playwright Chromium layers BEFORE copying app source
# - Gates startup Alembic migrations via RUN_MIGRATIONS_ON_STARTUP (false on multi-task ECS)

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
        sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources; \
    fi \
    && apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 xmlsec1 libxml2-utils \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1001 competex \
    && useradd --uid 1001 --gid competex --create-home --shell /bin/sh competex


FROM base AS production

# Dependency + Chromium layer cached strictly by pyproject.toml
COPY pyproject.toml ./
RUN mkdir -p app && touch app/__init__.py \
    && pip install --upgrade pip setuptools wheel \
    && pip install ".[cloud]" \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* app

# Application code copied after heavy dependency layer for rapid rebuilds
COPY app ./app
RUN pip install --no-deps --no-build-isolation .

COPY alembic.ini ./
COPY alembic ./alembic

RUN mkdir -p /app/storage/raw-evidence /app/backups \
    && chown -R competex:competex /app/storage /app/backups

USER competex
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]

CMD ["sh", "-c", "if [ \"${RUN_MIGRATIONS_ON_STARTUP:-true}\" = \"true\" ]; then alembic upgrade head; fi && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-2} --proxy-headers --forwarded-allow-ips='*'"]


FROM base AS development

COPY pyproject.toml ./
RUN mkdir -p app && touch app/__init__.py \
    && pip install --upgrade pip setuptools wheel \
    && pip install ".[dev]" \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* app

COPY app ./app
RUN pip install --no-deps --no-build-isolation .

COPY alembic.ini ./
COPY alembic ./alembic
COPY tests ./tests

EXPOSE 8000

CMD ["sh", "-c", "if [ \"${RUN_MIGRATIONS_ON_STARTUP:-true}\" = \"true\" ]; then alembic upgrade head; fi && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
