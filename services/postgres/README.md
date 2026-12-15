# services/postgres — COFY's database, as code

The Postgres init every deploy applies — mounted in, it runs once, when the data volume is first
initialised, as the bootstrap superuser:

```yaml
volumes:
  - ./services/postgres/init.sh:/docker-entrypoint-initdb.d/init.sh:ro
  - ./services/postgres/init.sql:/docker-entrypoint-initdb.d/sql/init.sql:ro
environment:
  GRAFANA_READER_PASSWORD: ${GRAFANA_READER_PASSWORD:?}   # from the deployment's secrets; never a default
```

`init.sh` fails closed when `GRAFANA_READER_PASSWORD` is unset and hands it to `init.sql` as a psql
variable, so the dashboard reader's password never appears in this repository. The script creates
the hardened `grafana_reader` role — the query watchdog (`statement_timeout = 10s`, so a long
dashboard query is cut, not waited out) and read-only transactions — while the application connects
as `POSTGRES_USER` and owns the schema the store's migrations create.

The migrations themselves are never run by a container at startup: `cofy-store-migrate` is run by
hand as a one-off (`docker compose run --rm migrate`), with services running — see
[`packages/store/README.md`](../../packages/store/README.md#run-the-migrations) for the
expand/contract protocol. Retention (`DROP TABLE` of old partitions) is likewise a documented manual
step, never automated in a container.

`POSTGRES_PASSWORD` likewise comes from the deployment's secrets; the demo compose's `cofy-dev`
is a local default only.
