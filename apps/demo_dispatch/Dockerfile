# --- Build stage ---
FROM python:3.12-alpine AS builder

COPY --from=ghcr.io/astral-sh/uv:0.9.21 /uv /usr/local/bin/uv

WORKDIR /app

# install git, to get git dependencies
RUN apk add --no-cache git

# The runner and the dispatcher are separate projects, each with its own frozen lockfile, so each gets
# its own venv - mixing them into one would leave one lockfile's resolution unfrozen. All package
# sources are needed before `uv sync` can resolve the editable local paths between them.
COPY packages/api ./packages/api
COPY packages/store ./packages/store
COPY packages/dispatch ./packages/dispatch
COPY packages/dispatch-protocol ./packages/dispatch-protocol
COPY packages/dispatcher ./packages/dispatcher
COPY packages/runner ./packages/runner

RUN uv sync --project packages/runner --frozen --no-dev \
    && uv sync --project packages/dispatcher --frozen --no-dev \
    && find /app/packages -path '*/.venv/*' -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

# --- Runtime stage ---
FROM python:3.12-alpine AS runtime

WORKDIR /app

ARG VERSION=dev
ENV APP_VERSION=${VERSION}

# The community configs are mounted in from the host, read-only; the image brings none of its own.
ENV COFY_RUNNER_DIRECTORY=/communities
VOLUME /communities

# uvicorn reads each of its options from a UVICORN_* variable, so a deployment overrides any of
# these the same way: UVICORN_PORT, or UVICORN_ROOT_PATH when a proxy serves the communities
# under a path prefix it strips.
ENV UVICORN_HOST=0.0.0.0 \
    UVICORN_PORT=8080 \
    # Trust X-Forwarded-For only from the loopback proxy; a deployment behind a proxy on another
    # address overrides this with that address - never with *, or clients can spoof their origin.
    UVICORN_FORWARDED_ALLOW_IPS=127.0.0.1
HEALTHCHECK --interval=5s --timeout=3s --start-period=120s CMD nc -z 127.0.0.1 "$UVICORN_PORT"
CMD ["/app/packages/runner/.venv/bin/uvicorn", "cofy.runner.main:app"]

# --- Final stage (no uv, no build deps) ---
FROM runtime

# Copies the whole builder tree, not just the venvs: the packages are installed editable, so the
# venvs resolve them through paths back to the sources at the same absolute locations.
COPY --from=builder /app /app
