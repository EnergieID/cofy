# services/postgres — COFY's database, as code

The Postgres init script every deploy applies: `init.sql`, mounted into `/docker-entrypoint-initdb.d/`
so it runs once, when the data volume is first initialised. It creates the hardened `grafana_reader`
role — the query watchdog (`statement_timeout = 10s`, so a long dashboard query is cut, not waited
out) and read-only transactions — while the application connects as `POSTGRES_USER` and owns the
schema the store's migrations create.

The migrations themselves are never run by a container at startup: `cofy-store-migrate` is run by
hand as a one-off (`docker compose run --rm migrate`), with services running — see
[`packages/store/README.md`](../../packages/store/README.md#run-the-migrations) for the
expand/contract protocol. Retention (`DROP TABLE` of old partitions) is likewise a documented manual
step, never automated in a container.

The dev password in the demo compose is a local default only; a real deployment sets
`POSTGRES_PASSWORD` from its own secrets.
