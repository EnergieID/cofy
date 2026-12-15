-- COFY's Postgres, provisioned as code: this runs once, when the data volume is first initialised,
-- as the bootstrap superuser. Deploys apply it by mounting this file into
-- /docker-entrypoint-initdb.d/ - nothing is configured by hand on a server.
--
-- The application connects as POSTGRES_USER (cofy) and owns the schema the migrations create;
-- the only other role is the dashboard reader, hardened here.

-- The dashboard reader: dashboards query through it, so its reads are capped (the query watchdog -
-- a dashboard query that runs long is cut, not waited out) and it can never write.
CREATE ROLE grafana_reader LOGIN PASSWORD 'grafana-dev';
ALTER ROLE grafana_reader SET statement_timeout = '10s';
ALTER ROLE grafana_reader SET default_transaction_read_only = on;
-- Dashboards only ever read the community schemas the migrations grant it, table by table; the grant
-- itself lands with the per-community provisioning (chunk 12), not in this global file.
