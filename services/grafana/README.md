# services/grafana — COFY's dashboards, hardened and provisioned as code

The Grafana config every deploy applies by mounting this directory over Grafana's provisioning path
(`GF_PATHS_PROVISIONING=/etc/grafana/provisioning`) and `grafana.ini` over `/etc/grafana/grafana.ini`:

- `grafana.ini` closes the dashboard POC's three hardening gaps in code: **snapshots off** (a public
  sharing vector), **alerting off** (alerts live on the ops monitoring, not per community), and no
  anonymous access, no self-signup, no public dashboards, no user-created organisations. The third
  gap — the query watchdog — is enforced on the database side: the `grafana_reader` role gets
  `statement_timeout = 10s` in [`services/postgres/init.sql`](../postgres/init.sql), so a long
  dashboard query is cut at the source, wherever the datasource is pointed.
- `provisioning/datasources/postgres.yaml` wires the Postgres datasource as that read-only role.
- `provisioning/dashboards/dashboards.yaml` serves the locked `official` folder.

Per-community isolation (one organisation, one datasource on the community's schema-scoped role, a
locked official folder and an open community folder, removed again on community deletion) is
provisioned by the management API — chunk 12 — never by hand. The POC proved Grafana's defaults are
not tenant-safe; the isolation script from the POC gates this config.

The dev passwords here (`grafana-dev`, admin password from the compose environment) are local
defaults; a real deployment sets them from its own secrets.
