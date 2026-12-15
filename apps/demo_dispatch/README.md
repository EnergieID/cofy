# Dispatch demo

The whole COFY Dispatch stack in one compose file: Postgres (the store), Mosquitto (the broker,
provisioned by COFY's `cofy_broker` integration on every settings build), Grafana (hardened
dashboards), the runner (serving the community's own API), the dispatcher (the loop), and a
simulator pushing a price forecast so the threshold strategy curtails and releases on its own.

Every service's config comes from `services/` or this directory, applied by script — nothing is
configured by hand. The compose defaults are the template a self-hoster copies, so all ports bind
to the host's loopback and all credentials are public dev defaults, never for a deployment.

## Running

```sh
docker compose run --rm migrate   # once, first run only: apply the store's migrations
                                   # (back up with pg_dump first; services keep running)
docker compose up                  # the stack
```

- Community API: <http://localhost:8001/demo/> — API key `demo` (`?token=demo` works in the docs URL).
  Its dispatch endpoints: `/demo/dispatch/default/v1/twins`, `/live` (NDJSON stream), `/overrides`,
  `/decisions`.
- Grafana: <http://localhost:3000/> — admin / `admin-dev`, datasource `COFY Postgres` as the
  read-only `grafana_reader` role.
- Console fleet view: run the multitenant demo's console (`task demo-multitenant-web`, log in as
  `demo-admin`), then `/console/communities/demo/dispatch` — twins stream live as the dispatcher
  curtails `pv-1` when the simulated price drops below -50 EUR/MWh. Overrides at
  `/console/communities/demo/dispatch/overrides`.
- Broker: `127.0.0.1:1885` (plaintext, demo only — production is the TLS listener on 8883 from
  `services/mosquitto/`). The runner provisions the fleet's ACLs onto it from
  `communities/demo.yaml`; the bootstrap account is dropped on first provisioning.

## What runs what

| Service | Image/command | Notes |
|---|---|---|
| `postgres` | `postgres:17` + `services/postgres/init.sql` | Creates the `grafana_reader` role (10 s watchdog, read-only). |
| `migrate` | demo image, `cofy-store-migrate` | Profile `migrate`, one-off: `docker compose run --rm migrate`. Containers never migrate at startup. |
| `mosquitto` | `eclipse-mosquitto:2` + `mosquitto/` | Demo-only plaintext listener; `dynamic-security.json` ships the bootstrap and provisioner dev accounts. |
| `grafana` | `grafana/grafana-oss:11` + `services/grafana/` | Hardened ini + provisioning as code. |
| `runner` | demo image, uvicorn `cofy.runner.main:app` | Serves `/demo/` from `communities/demo.yaml`; its `cofy_broker` integration provisions and verifies the broker's ACLs. |
| `dispatcher` | demo image, `cofy-dispatcher /communities/demo.yaml --channel simulate --signal p50=forecast/price --tick PT15S` | The loop in its own process. `simulate` runs one simulated device per asset; `--channel broker` commands real devices over MQTT once a device integration exists. |
| `simulator` | demo image, `python simulator.py ...` | Pushes the synthetic forecast to `/demo/ingest/forecast` every minute. |

## Failure tests

The chunk-7 failure tests (kill the dispatcher mid-lease, drop Postgres mid-lease, ...) run against
this compose: `docker compose up -d`, then the dispatcher suite's failure tests with `COFY_STORE_DSN`
pointing at `127.0.0.1:5433`. See `packages/dispatcher` tests.
