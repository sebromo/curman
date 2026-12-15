#!/usr/bin/env bash
# Serves CurMan for a load test, as production runs it (gunicorn, production settings), on a
# disposable database with synthetic data (backend/tests_load/seed.py).
#
#   scripts/load-stack.sh [--scale N]     then, in another terminal:  scripts/load-test.py
#
# Recreates the database $CURMAN_DB_NAME (default curman_load; it must end in "_load"), applies the
# migrations, seeds it and runs gunicorn on 127.0.0.1:${LOAD_PORT:-8002} with ${WEB_CONCURRENCY:-3}
# workers until stopped. Database connection settings come from .env, like scripts/e2e-stack.sh.
# Plain HTTP on the loopback address only; never point it at a real database.
set -euo pipefail
cd "$(dirname "$0")/.."

scale=1
if [ "${1:-}" = "--scale" ]; then scale="${2:?--scale needs a number}"; fi

if [ -f .env ]; then
  eval "$(grep -E '^CURMAN_DB_(PASSWORD|HOST|PORT)=' .env | sed 's/^/export /')"
fi
export CURMAN_DB_NAME="${CURMAN_DB_NAME:-curman_load}"
case "$CURMAN_DB_NAME" in
  *_load) ;;
  *) echo "CURMAN_DB_NAME must end in _load (it is dropped and recreated)." >&2; exit 2 ;;
esac
port="${LOAD_PORT:-8002}"
export DJANGO_SETTINGS_MODULE=config.settings.load
export DJANGO_SECRET_KEY="load-$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')"
export DJANGO_ALLOWED_HOSTS="127.0.0.1,localhost"
export DJANGO_CSRF_TRUSTED_ORIGINS="http://127.0.0.1:$port,http://localhost:$port"
export CURMAN_PUBLIC_ORIGIN="http://127.0.0.1:$port"
export CURMAN_ALLOW_INSECURE_HTTP=true
export CURMAN_PRIVATE_STORAGE_ROOT="${TMPDIR:-/tmp}/curman-load-private"
export CURMAN_DB_STATEMENT_TIMEOUT_MS="${CURMAN_DB_STATEMENT_TIMEOUT_MS:-30000}"

PY="$PWD/.venv/bin/python"
cd backend
"$PY" - <<'PYTHON'
import os

import psycopg

name = os.environ["CURMAN_DB_NAME"]
assert name.endswith("_load")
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
"$PY" manage.py migrate --noinput -v 0
"$PY" -m tests_load.seed --scale "$scale"
"$PY" manage.py collectstatic --noinput -v 0
exec "$PWD/../.venv/bin/gunicorn" config.wsgi:application \
  --bind "127.0.0.1:$port" --workers "${WEB_CONCURRENCY:-3}" --log-level warning
