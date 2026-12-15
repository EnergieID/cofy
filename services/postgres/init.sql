-- COFY's Postgres, provisioned as code: run once, when the data volume is first initialised, by
-- init.sh (which the postgres image's entrypoint executes from /docker-entrypoint-initdb.d/).
-- Deploys apply it by mounting services/postgres as described in services/postgres/README.md -
-- nothing is configured by hand on a server.
--
-- The application connects as POSTGRES_USER (cofy) and owns the schema the migrations create;
-- the only other role is the dashboard reader, hardened here. Its password is the psql variable
-- grafana_reader_password, passed by init.sh from the GRAFANA_READER_PASSWORD environment
-- variable - never written into this repository.

-- The dashboard reader: dashboards query through it, so its reads are capped (the query watchdog -
-- a dashboard query that runs long is cut, not waited out) and it can never write.
CREATE ROLE grafana_reader LOGIN PASSWORD :'grafana_reader_password';
ALTER ROLE grafana_reader SET statement_timeout = '10s';
ALTER ROLE grafana_reader SET default_transaction_read_only = on;
-- Dashboards only ever read the community schemas the migrations grant it, table by table; the grant
-- itself lands with the per-community provisioning (chunk 12), not in this global file.
