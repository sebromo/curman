#!/bin/sh
# Runs once, when the database volume is first created. The PostgreSQL superuser stays inside
# this container; the application connects with a dedicated role that owns only its database.
set -eu

role_options="LOGIN"
if [ "${CURMAN_DB_ALLOW_CREATEDB:-false}" = "true" ]; then
  # Development only: pytest creates a throw-away test database.
  role_options="LOGIN CREATEDB"
fi

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v app_user="$CURMAN_DB_USER" -v app_password="$CURMAN_DB_PASSWORD" \
  -v app_db="$CURMAN_DB_NAME" -v role_options="$role_options" <<'SQL'
CREATE ROLE :"app_user" :role_options PASSWORD :'app_password';
CREATE DATABASE :"app_db" OWNER :"app_user" ENCODING 'UTF8';
SQL
