#!/usr/bin/env bash
# Runs every local quality gate. Requires: .venv (uv sync), frontend dependencies (npm ci),
# GNU gettext, the development database (docker compose -f compose.yaml -f compose.dev.yaml up -d db db-init).
set -euo pipefail
cd "$(dirname "$0")/.."

PY=.venv/bin

echo "== Backend: messages, migrations, lint, types, tests =="
(cd backend && "../$PY/python" manage.py compilemessages -l es)
"$PY/python" backend/manage.py check --fail-level WARNING
"$PY/python" backend/manage.py makemigrations --check --dry-run
"$PY/ruff" check backend
"$PY/ruff" format --check backend
(cd backend && "../$PY/mypy" .)
"$PY/python" -m pytest -q

echo "== OpenAPI schema is current =="
"$PY/python" backend/manage.py spectacular --file /tmp/curman-schema.yaml --validate --fail-on-warn
diff -q /tmp/curman-schema.yaml openapi/schema.yaml \
  || { echo "openapi/schema.yaml is stale: run scripts/generate-api-types.sh" >&2; exit 1; }

echo "== Frontend: types, lint, format, tests, production build =="
(cd frontend && npm run check)
BUILD_DIR=$(mktemp -d)
trap 'rm -rf "$BUILD_DIR"' EXIT
(cd frontend && npx vite build --logLevel warn --outDir "$BUILD_DIR")

echo "== Deployment configuration =="
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  # Placeholder values only satisfy required-variable checks; nothing is started.
  POSTGRES_PASSWORD=check CURMAN_DB_PASSWORD=check DJANGO_SECRET_KEY=check docker compose -f compose.yaml config -q
else
  echo "docker compose not available: skipping compose validation" >&2
fi
