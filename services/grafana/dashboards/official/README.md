# The locked `official` dashboard folder

`services/grafana/provisioning/dashboards/dashboards.yaml` serves this directory read-only
(`allowUiUpdates: false`, `disableDeletion: true`) as org 1's `official` folder: COFY's starter
set lands here, per deploy, from the deploy's own files - never by hand in the Grafana UI.

Per-community folders (one Grafana organisation per community, its datasource on that community's
read-only role, its own open folder next to a locked copy of `official`) are provisioned by the
management API — chunk 12. Until a deploy drops JSON dashboards into this folder it stays empty.
