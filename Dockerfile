# =============================================================================
# Ellanga — 2-Stage Production Dockerfile (Cloud Run Gen2 + Local Docker Ready)
# Stage 1: React 19 + TypeScript + Vite PWA build (`apps/web/dist`)
# Stage 2: Python 3.12 + uv workspace API (`ellanga_api.main:app`) on port 8080
# =============================================================================

# -----------------------------------------------------------------------------
# Stage 1: Frontend Web PWA Builder
# -----------------------------------------------------------------------------
FROM node:22-slim AS web-builder

WORKDIR /web

RUN corepack enable && corepack prepare pnpm@10 --activate

COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY apps/web/ ./
RUN pnpm build

# -----------------------------------------------------------------------------
# Stage 2: Python 3.12 Runtime (Single-Origin FastAPI + ADK + FastMCP + SPA)
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PORT=8080 \
    ELLANGA_HOST=0.0.0.0 \
    ELLANGA_PORT=8080 \
    ELLANGA_SQLITE_PATH=/tmp/ellanga_audit.db \
    PATH="/app/.venv/bin:${PATH}"

WORKDIR /app

# Official Astral uv binary (no curl/apt overhead)
COPY --from=ghcr.io/astral-sh/uv:0.7.12 /uv /uvx /bin/

# Copy workspace manifests & source packages
COPY pyproject.toml uv.lock .python-version ./
COPY packages/contracts ./packages/contracts
COPY packages/hydrology ./packages/hydrology
COPY packages/optimizer ./packages/optimizer
COPY apps/api/pyproject.toml ./apps/api/pyproject.toml
COPY apps/api/ellanga_api ./apps/api/ellanga_api

# Install production workspace dependencies deterministically from uv.lock
RUN uv sync --frozen --no-dev --all-packages

# Copy verified geospatial datasets, live evals benchmark report, and built SPA
COPY pipeline/geo/data ./pipeline/geo/data
COPY evals/latest_report.json ./evals/latest_report.json
COPY --from=web-builder /web/dist ./apps/web/dist

# Run as dedicated non-root user for Cloud Run & container hardening
RUN useradd --create-home --uid 10001 ellanga \
    && chown -R ellanga:ellanga /app

USER ellanga

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["/app/.venv/bin/python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8080\")}/api/health', timeout=4)"]

CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn ellanga_api.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
