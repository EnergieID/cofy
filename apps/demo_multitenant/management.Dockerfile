# --- Frontend build stage ---
# `web-components` and the console resolve their `@cofy/*` dependencies through `file:` paths
# to the sibling packages' build output, so the three are installed and built in that order -
# matching `task build`.
FROM node:24-alpine AS frontend-builder
WORKDIR /app

COPY tsconfig.base.json ./
COPY packages/frontend-sdk/package.json packages/frontend-sdk/package-lock.json ./packages/frontend-sdk/
RUN cd packages/frontend-sdk && npm ci
COPY packages/frontend-sdk ./packages/frontend-sdk
RUN cd packages/frontend-sdk && npm run build

COPY packages/web-components/package.json packages/web-components/package-lock.json ./packages/web-components/
RUN cd packages/web-components && npm ci
COPY packages/web-components ./packages/web-components
RUN cd packages/web-components && npm run build

COPY apps/management-web/package.json apps/management-web/package-lock.json ./apps/management-web/
RUN cd apps/management-web && npm ci
COPY apps/management-web ./apps/management-web
RUN cd apps/management-web && npm run build

# --- API build stage ---
FROM python:3.12-alpine AS api-builder

COPY --from=ghcr.io/astral-sh/uv:0.9.21 /uv /usr/local/bin/uv

WORKDIR /app

# install git, to get git dependencies
RUN apk add --no-cache git

# `cofy-management-api` depends on `cofy-api` through an editable local path, and `cofy-api` on
# `cofy-store` and `cofy-dispatch-protocol` the same way, so all package sources are needed before
# `uv sync` can resolve them - there is no dependency-only layer to cache separately here.
COPY packages/api ./packages/api
COPY packages/store ./packages/store
COPY packages/dispatch-protocol ./packages/dispatch-protocol
COPY packages/management-api ./packages/management-api

RUN uv sync --project packages/management-api --frozen --no-dev \
    && find /app/packages -path '*/.venv/*' -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

# --- Runtime stage: everything but the Python environment ---
# A deployment that installs its own environment builds this stage (`--target runtime`) and adds it on top, so the
# image doesn't also carry this one's.
FROM python:3.12-alpine AS runtime

WORKDIR /app

COPY --from=frontend-builder /app/apps/management-web/dist /app/console

ARG VERSION=dev
ENV APP_VERSION=${VERSION}

# The console's own API client defaults to same-origin requests, so serving it from the same
# FastAPI app it talks to needs no CORS setup and no base URL to configure - see
# packages/management-api/src/cofy/management/main.py.
ENV COFY_MANAGEMENT_STATIC_DIR=/app/console

# The data and the community configs are mounted in from the host, which provides them; the
# image brings no data of its own.
ENV COFY_MANAGEMENT_DATA_DIR=/data
ENV COFY_MANAGEMENT_COMMUNITIES_DIR=/communities
VOLUME /data /communities

# uvicorn reads each of its options from a UVICORN_* variable, so a deployment overrides any of
# these the same way, e.g. UVICORN_PORT. Behind a TLS-terminating proxy, the forwarded headers
# are what make the login callback URL an https:// one on the public host; only the proxy can
# reach this port.
ENV UVICORN_HOST=0.0.0.0 \
    UVICORN_PORT=8080 \
    UVICORN_FORWARDED_ALLOW_IPS=*
# Healthy once uvicorn listens, which it only does once the app has started: what a zero-downtime deploy waits for
# before it stops the container this one replaces.
HEALTHCHECK --interval=5s --timeout=3s --start-period=120s CMD nc -z 127.0.0.1 "$UVICORN_PORT"
CMD ["/app/packages/management-api/.venv/bin/uvicorn", "cofy.management.main:app"]

# --- Final stage (no uv, no build deps, no node) ---
FROM runtime

# Copies the whole builder tree, not just the venv: `cofy-api` is installed editable, so the
# venv resolves it through a path back to packages/api/src at the same absolute location.
COPY --from=api-builder /app /app
