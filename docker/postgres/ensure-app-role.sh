#!/bin/sh
# Reconciles the application role and database without touching existing database contents.
set -eu

role_options="NOCREATEDB"
if [ "${CURMAN_DB_ALLOW_CREATEDB:-false}" = "true" ]; then
  role_options="CREATEDB"
fi

export PGPASSWORD="$POSTGRES_PASSWORD"
psql -v ON_ERROR_STOP=1 --host=db --username=postgres --dbname=postgres \
  -v app_password="$CURMAN_DB_PASSWORD" -v role_options="$role_options" <<'SQL'
SELECT 'CREATE ROLE curman LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'curman')
\gexec
ALTER ROLE curman WITH LOGIN :role_options PASSWORD :'app_password';
SELECT 'CREATE DATABASE curman OWNER curman ENCODING ''UTF8'''
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'curman')
\gexec
ALTER DATABASE curman OWNER TO curman;
SQL
