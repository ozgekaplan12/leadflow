#!/bin/sh
# A login that can only read, used by the dashboard and the MCP server. Safe to run again.
# Without READONLY_PASSWORD in .env the role is not created.
# The parentheses matter: Postgres may source this file instead of running it, and must go on afterwards.
(
set -eu
if [ -z "${READONLY_PASSWORD:-}" ]; then
  echo "READONLY_PASSWORD is empty, skipping the read-only role"
  exit 0
fi

psql -v ON_ERROR_STOP=1 -v pw="$READONLY_PASSWORD" -U "$POSTGRES_USER" -d leadflow <<'SQL'
SELECT 'CREATE ROLE leadflow_ro LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'leadflow_ro') \gexec
ALTER ROLE leadflow_ro PASSWORD :'pw';
ALTER ROLE leadflow_ro SET default_transaction_read_only = on;
ALTER ROLE leadflow_ro SET statement_timeout = '5s';
GRANT CONNECT ON DATABASE leadflow TO leadflow_ro;
GRANT USAGE ON SCHEMA public TO leadflow_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO leadflow_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO leadflow_ro;
SQL
)
