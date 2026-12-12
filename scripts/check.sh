#!/usr/bin/env bash
# Runs every local quality gate. Requires: .venv (uv sync), frontend dependencies (npm ci),
# GNU gettext, and the development database (docker compose -f compose.yaml -f compose.dev.yaml up -d db db-init).
set -euo pipefail
cd "$(dirname "$0")/.."

PY=.venv/bin

echo "== Backend: messages, migrations, lint, types, tests =="
(cd backend && "../$PY/python" manage.py compilemessages -l es)
"$PY/python" backend/manage.py makemigrations --check --dry-run
"$PY/ruff" check backend
"$PY/ruff" format --check backend
(cd backend && "../$PY/mypy" .)
"$PY/python" -m pytest -q

echo "== OpenAPI schema is current =="
"$PY/python" backend/manage.py spectacular --file /tmp/curman-schema.yaml --validate --fail-on-warn
diff -q /tmp/curman-schema.yaml openapi/schema.yaml \
  || { echo "openapi/schema.yaml is stale: run scripts/generate-api-types.sh" >&2; exit 1; }

echo "== Frontend: types, lint, format, tests =="
(cd frontend && npm run check)
