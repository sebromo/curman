#!/usr/bin/env bash
# Runs the backend for the browser end-to-end tests (frontend/e2e) on a disposable database.
#
# Recreates the database $CURMAN_DB_NAME (default curman_e2e; it must end in "_e2e"), applies the
# migrations, seeds deterministic data (backend/tests_e2e/browser_seed.py), and serves Django on
# 127.0.0.1:${E2E_API_PORT:-8001} until stopped. Playwright starts it (frontend/playwright.config.ts).
#
# Requires the development database server (docker compose -f compose.yaml -f compose.dev.yaml
# up -d db db-init) or any PostgreSQL where the curman role may create databases, reachable with
# CURMAN_DB_HOST/CURMAN_DB_PORT/CURMAN_DB_PASSWORD (read from .env when present).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .env ]; then
  # Only the database connection settings; nothing else from .env applies to this stack.
  eval "$(grep -E '^CURMAN_DB_(PASSWORD|HOST|PORT)=' .env | sed 's/^/export /')"
fi
export CURMAN_DB_NAME="${CURMAN_DB_NAME:-curman_e2e}"
export DJANGO_SETTINGS_MODULE=config.settings.e2e
export CURMAN_PRIVATE_STORAGE_ROOT="${CURMAN_PRIVATE_STORAGE_ROOT:-${TMPDIR:-/tmp}/curman-e2e-private}"
case "$CURMAN_DB_NAME" in
  *_e2e) ;;
  *) echo "CURMAN_DB_NAME must end in _e2e (it is dropped and recreated)." >&2; exit 2 ;;
esac

PY="$PWD/.venv/bin/python"
cd backend
"$PY" - <<'PYTHON'
import os

import psycopg

name = os.environ["CURMAN_DB_NAME"]
assert name.endswith("_e2e")
with psycopg.connect(
    dbname="postgres",
    user="curman",
    password=os.environ.get("CURMAN_DB_PASSWORD", ""),
    host=os.environ.get("CURMAN_DB_HOST", "localhost"),
    port=os.environ.get("CURMAN_DB_PORT", "5433"),
    autocommit=True,
) as conn:
    conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    conn.execute(f'CREATE DATABASE "{name}" OWNER curman ENCODING \'UTF8\'')
PYTHON
case "$CURMAN_PRIVATE_STORAGE_ROOT" in *e2e*) rm -rf -- "$CURMAN_PRIVATE_STORAGE_ROOT" ;; esac
"$PY" manage.py migrate --noinput -v 0
"$PY" -m tests_e2e.browser_seed
exec "$PY" manage.py runserver "127.0.0.1:${E2E_API_PORT:-8001}" --noreload
