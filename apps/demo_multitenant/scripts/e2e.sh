#!/usr/bin/env bash
# End-to-end test of the multitenant demo's containers: build them, run them beside the dev identity
# provider, and check them with a real browser logging in - the same steps locally (`task
# demo-multitenant-e2e`) and in CI (test-container-management.yml calls this script).
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(git rev-parse --show-toplevel)}"
cd "$ROOT_DIR"

docker build -t cofy-management-demo:latest -f apps/demo_multitenant/management.Dockerfile .
docker build -t cofy-runner-demo:latest -f apps/demo_multitenant/runner.Dockerfile .

# The same identity provider as in development, waited on until its health check passes.
docker compose -f apps/dev_idp/docker-compose.yml up -d --wait

# The image brings no data, so the demo's seed is provided on disk, as a server's data would be.
DATA_DIR=$(mktemp -d)
cp -r apps/demo_multitenant/seed/. "$DATA_DIR"/

CONTAINER_NAME=cofy-management-demo-test
RUNNER_NAME=cofy-runner-demo-test
cleanup() {
    status=$?
    echo "Step exit status: $status"
    echo "--- docker ps -a ---"
    docker ps -a || true
    echo "--- container logs ---"
    docker logs "$CONTAINER_NAME" || true
    echo "--- runner logs ---"
    docker logs "$RUNNER_NAME" || true
    echo "--- identity provider logs ---"
    docker compose -f apps/dev_idp/docker-compose.yml logs --tail 50 || true
    docker stop "$CONTAINER_NAME" >/dev/null 2>&1 || true
    docker rm "$CONTAINER_NAME" >/dev/null 2>&1 || true
    docker stop "$RUNNER_NAME" >/dev/null 2>&1 || true
    docker rm "$RUNNER_NAME" >/dev/null 2>&1 || true
    docker compose -f apps/dev_idp/docker-compose.yml down || true
    rm -rf "$DATA_DIR"
    exit $status
}
trap cleanup EXIT

# On the host network, so the API reaches the identity provider at the same address the test's
# browser does: the issuer has to be the same for both. The login settings are the dev ones.
docker run -d \
    --name "$CONTAINER_NAME" \
    --network host \
    -v "$DATA_DIR/management:/data" \
    -v "$DATA_DIR/communities:/communities" \
    --env-file .env.example \
    -e COFY_MANAGEMENT_DATA_DIR=/data \
    -e COFY_MANAGEMENT_COMMUNITIES_DIR=/communities \
    cofy-management-demo:latest

# On the port .env.example points the management API at, reading the communities only.
docker run -d \
    --name "$RUNNER_NAME" \
    --network host \
    -v "$DATA_DIR/communities:/communities:ro" \
    -e UVICORN_PORT=8001 \
    cofy-runner-demo:latest

for i in {1..15}; do
    echo "Health check attempt $i"
    if curl -sS -o /dev/null http://localhost:8080/; then
        break
    fi
    sleep 2
done

for i in {1..15}; do
    echo "Runner health check attempt $i"
    if curl -sSf http://localhost:8001/demo/health; then
        break
    fi
    sleep 2
done
curl -sSf http://localhost:8001/demo/health | grep -q '"status":"ok"'

# The browser the login test drives. --with-deps needs root, which CI has; locally the system's
# libraries are usually enough already.
TESTS_DIR="$ROOT_DIR/apps/demo_multitenant/tests"
env -u VIRTUAL_ENV uv run --project "$TESTS_DIR" playwright install --with-deps chromium \
    || env -u VIRTUAL_ENV uv run --project "$TESTS_DIR" playwright install chromium

E2E_API_URL=http://localhost:8080 E2E_RUNNER_URL=http://localhost:8001 E2E_IDP_URL=http://localhost:8081 \
    env -u VIRTUAL_ENV uv run --project "$TESTS_DIR" --directory "$TESTS_DIR" pytest -q
