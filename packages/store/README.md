# cofy-store

State that outlives a request: timeseries with issue time, in Postgres.
SQLite is not supported — the store only exists where a real database does.

```python
from cofy.store import PostgresSeriesRepository, SeriesRecorder, StoreSettings

repo = PostgresSeriesRepository(StoreSettings.from_env())
recorder = SeriesRecorder(repo)
await recorder.save("elia/ods162", frame)  # narwhals frame -> rows
frame = await recorder.read("elia/ods162", as_of=known_at)
```

- **Issue time** is the moment a value became known (a forecast's publication,
  the reception of a measurement). Reading with `as_of=` reconstructs what was
  known at that instant; without it, the latest issue per timestamp wins.
- **Columns are wide**: a row holds the whole frame row's named columns as
  JSONB. Re-saving the same timestamp with the same issue time replaces that
  row's columns wholesale — one revision is one full write. Reads return every
  column name the returned revisions used, `None` where a revision did not
  name it.
- The table is RANGE-partitioned by month (`TIMESERIES_PARTITION_MONTHS`); a
  partition covering a write is created on demand (races are handled).

Run the migrations with `cofy-store-migrate` (a thin `alembic upgrade head`).
The app never migrates: run it as a one-off container against the mounted
database — `docker compose run --rm migrate` — **while the services keep
running**. Backup first (`pg_dump`); the backup is the rollback.

## Migration protocol

Some services don't take downtime well, so migrations never require a stop.
The schema leads the code (expand/contract): every migration must be
compatible with the release that is running when it is applied.

- **Expand first**: add nullable/default columns and new tables; the running
  release ignores them. **Contract later**: drop the old shape, `SET NOT NULL`
  via `ADD CONSTRAINT ... NOT VALID` + `VALIDATE CONSTRAINT` (a plain
  `SET NOT NULL` takes a full-table lock). Destructive changes span two
  releases; mark each revision expand/switch/contract in its docstring.
- **Fail fast, retry, never wait**: sessions set `lock_timeout = 5s` and
  `statement_timeout = 60s` (see `migrations/env.py`). A migration that cannot
  get its lock fails immediately; retry it — a queued lock behind a long
  migration is the outage.
- **`CREATE INDEX CONCURRENTLY` only** on live tables, in an autocommit block
  (`op.execute` outside the transaction — see env `transaction_per_migration`
  notes; Alembic runs in a transaction by default, so use
  `with op.get_context().autocommit_block():`). No in-place renames and no
  `ALTER COLUMN TYPE` on live tables: add a column, dual-write, copy, switch,
  drop.
- **Backfills are batched, resumable and idempotent** (progress keyed on the
  data, not the migration state). Anything big enough to hold locks for long
  is a job you run separately, not a migration step.
- Runbook: `pg_dump` → `compose run --rm migrate` with services running →
  roll the services. No stop-before-migrate. Purely additive changes and the
  contract phase follow the same runbook.

## Conventions

- One schema per deployment (default `cofy`), set with `COFY_STORE_SCHEMA`;
  the alembic version table lives in the same schema.
- Tests apply the migrations from empty and run against a real Postgres
  (`docker compose up postgres` or any DSN in `COFY_STORE_TEST_DSN`); they
  skip when no database is reachable.
