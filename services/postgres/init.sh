#!/bin/sh
# COFY's Postgres init, executed once by the postgres image's entrypoint when the data volume is
# first initialised (the entrypoint sources this file with `set -e` active, so a failure here fails
# the init). Mount it into /docker-entrypoint-initdb.d/ and init.sql next to it under sql/ -
# see services/postgres/README.md.
#
# Fail closed: the dashboard reader's password comes from the environment, never from this repo.
: "${GRAFANA_READER_PASSWORD:?set GRAFANA_READER_PASSWORD - the grafana_reader role's password (see services/postgres/README.md)}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v grafana_reader_password="$GRAFANA_READER_PASSWORD" \
    -f /docker-entrypoint-initdb.d/sql/init.sql
