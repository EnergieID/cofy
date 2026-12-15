# services/grafana — COFY's dashboards, hardened and provisioned as code

The Grafana config every deploy applies by mounting `grafana.ini` over `/etc/grafana/grafana.ini`,
`provisioning/` over `/etc/grafana/provisioning` (`GF_PATHS_PROVISIONING=/etc/grafana/provisioning`),
and `dashboards/` over `/var/lib/grafana/dashboards`:

- `grafana.ini` closes the dashboard POC's three hardening gaps in code: **snapshots off** (a public
  sharing vector), **alerting off** (alerts live on the ops monitoring, not per community), and no
  anonymous access, no self-signup, no public dashboards, no user-created organisations, no usage
  statistics phoned home. The third gap — the query watchdog — is enforced on the database side:
  the `grafana_reader` role gets `statement_timeout = 10s` in
  [`services/postgres/init.sql`](../postgres/init.sql), so a long dashboard query is cut at the
  source, wherever the datasource is pointed. Deploys set `GF_SECURITY_SECRET_KEY` (datasource
  secrets at rest) and serve Grafana behind TLS (`GF_SECURITY_COOKIE_SECURE=true`).
- `provisioning/datasources/postgres.yaml` wires the Postgres datasource as that read-only role,
  taking the password from `GRAFANA_READER_PASSWORD` (expanded from the environment) — the same
  variable `services/postgres/init.sh` creates the role with. Never a value in this repository.
- `provisioning/dashboards/dashboards.yaml` serves the locked `official` folder from
  `dashboards/official/`.

Per-community isolation (one organisation, one datasource on the community's schema-scoped role, a
locked official folder and an open community folder, removed again on community deletion) is
provisioned by the management API — chunk 12 — never by hand. The POC proved Grafana's defaults are
not tenant-safe; the isolation script from the POC gates this config.

The demo compose's admin password is a local default; a real deployment sets `GF_SECURITY_ADMIN_PASSWORD`
from its own secrets.
