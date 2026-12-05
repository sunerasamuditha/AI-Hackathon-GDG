# Ellanga: one container serving the web app, the API, the A2A agent and the MCP server (Cloud Run ready).
# Stage 1 builds the React PWA; stage 2 installs the Python workspace from uv.lock and precomputes the
# scenario plans so the first visitor never waits for the optimiser.

FROM node:22-slim AS web
WORKDIR /web
RUN corepack enable && corepack prepare pnpm@10 --activate
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY apps/web/ ./
RUN pnpm build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PORT=8080 \
    ELLANGA_CACHE_DIR=/app/cache \
    ELLANGA_SQLITE_PATH=/tmp/ellanga_audit.db \
    PATH="/app/.venv/bin:${PATH}"
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.7.12 /uv /uvx /bin/

COPY pyproject.toml uv.lock .python-version ./
COPY packages/contracts ./packages/contracts
COPY packages/hydrology ./packages/hydrology
COPY packages/optimizer ./packages/optimizer
COPY apps/api/pyproject.toml ./apps/api/pyproject.toml
COPY apps/api/ellanga_api ./apps/api/ellanga_api
RUN uv sync --frozen --no-dev --all-packages

COPY pipeline/basin/data ./pipeline/basin/data
COPY evals/report.json ./evals/report.json
COPY --from=web /web/dist ./apps/web/dist

# Precompute both scenarios (simulation + CP-SAT + baselines) into the image's plan cache.
RUN GEMINI_API_KEY= GOOGLE_GENAI_USE_VERTEXAI=false python -c "\
from pathlib import Path; \
from ellanga_api.basin.service import BasinService; \
s = BasinService(Path('/app/pipeline/basin/data'), Path('/app/cache')); s.warm(); \
print('plans cached for', s.fingerprint)"

RUN useradd --create-home --uid 10001 ellanga && chown -R ellanga:ellanga /app
USER ellanga
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8080\")}/api/health', timeout=4)"]
CMD ["sh", "-c", "exec uvicorn ellanga_api.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
