# cofy-dispatcher

The dispatch loop as a process: **one dispatcher per community**, holding a Postgres advisory lock, woken by the store's `LISTEN/NOTIFY` and ticking on a cadence regardless.

The loop itself — leases, twins, overrides, the decision computation — is host-agnostic and lives in [`cofy-dispatch`](../dispatch). This package is only the process wrapper around it:

- the advisory lock (`pg_try_advisory_lock` on a key derived from the community schema), so a second dispatcher for the same community exits at once instead of commanding beside a live one;
- the wake-ups: `LISTEN` on the store's `cofy_dispatch` channel (the API notifies it when an override is requested) with the polling tick as the fallback, so a missed notification only delays a tick;
- reading the signals the strategies watch from the series store — each signal column's latest row at or before now; a column with no row is left out, never read as zero.

## Running

```sh
cofy-dispatcher community.yaml --signal p50=forecast/price --tick PT15S
```

- `community.yaml` is the same settings file the runner serves; the store comes from `COFY_STORE_DSN` / `COFY_STORE_SCHEMA`, the secrets' decryption key from `COFY_DISPATCHER_SECRETS_DECRYPTION_KEY`.
- `--signal COLUMN=SERIES_ID` maps a signal column (as a strategy names it, e.g. `p50`) to the series id it is stored under (e.g. `forecast/price`, as `forecast_push` stores it); repeatable.
- Until the broker integration lands, `--channel simulate` (the default and only choice) runs a simulated device per asset, each falling back to its default state when its lease expires — the demo and the failure tests.

The schema the store uses must exist and be migrated first (`cofy-store-migrate`); the dispatcher never migrates.
