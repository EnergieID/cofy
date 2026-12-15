# --- Build stage ---
FROM python:3.12-alpine AS builder

COPY --from=ghcr.io/astral-sh/uv:0.9.21 /uv /usr/local/bin/uv

WORKDIR /app

# Copy dependency files first (better layer caching)
COPY packages/api/pyproject.toml ./packages/api/pyproject.toml
COPY packages/api/uv.lock* ./packages/api/uv.lock
# cofy-api depends on cofy-store and cofy-dispatch-protocol through editable local paths, whose
# builds need their source trees before `uv sync` can resolve the locked dependencies
COPY packages/store ./packages/store
COPY packages/dispatch-protocol ./packages/dispatch-protocol

# install git, to get git dependencies
RUN apk add --no-cache git

# Install API package dependencies first for better layer caching
RUN uv sync --project packages/api --frozen --no-dev --all-extras --no-install-project

# Copy source code
COPY . .

# Install the project itself with the same extras used by the demo entrypoint
RUN uv sync --project packages/api --frozen --no-dev --all-extras \
    && find /app/packages/api/.venv -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

# --- Final stage (no uv, no build deps) ---
FROM python:3.12-alpine

WORKDIR /app

# Copy the entire virtual environment and source code from the builder
COPY --from=builder /app /app

ARG VERSION=dev
ENV APP_VERSION=${VERSION}

# Most cloud platforms inject a PORT env var — default to 8080 locally
CMD ["sh", "-c", "/app/packages/api/.venv/bin/uvicorn demo_cofy_api.main:cofy --app-dir apps --host 0.0.0.0 --port ${PORT:-8080}"]
