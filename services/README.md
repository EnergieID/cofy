# services/ — the infrastructure COFY runs on, as code

Every service COFY depends on is configured in this repository and applied by script at deploy time —
never by hand on a server. The POC lost a safety rule to a hand-made change; these configs are the
fix for that.

| Service | Config | Posture |
|---|---|---|
| Mosquitto (the broker) | [`mosquitto/`](mosquitto/) | One TLS listener on 8883, no plaintext, no anonymous access, no dashboard; ACLs provisioned by COFY over the control topic, no superuser account. The POC's public 1883 and dashboard on 18084 are forbidden and named in the config's comments. |
| Postgres (the store) | [`postgres/`](postgres/) | Init script creates the hardened `grafana_reader` role (10 s query watchdog, read-only), password from `GRAFANA_READER_PASSWORD` — fail closed, never a value in the repo. Migrations run by hand as a one-off container, never at container startup. |
| Grafana (dashboards) | [`grafana/`](grafana/) | Snapshots, alerting, anonymous access and public dashboards off; provisioning as code. Per-community organisations are provisioned by the management API. |

[`apps/demo_dispatch`](../apps/demo_dispatch/) composes all of them into the runnable demo.
