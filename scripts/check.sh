#!/usr/bin/env bash
# Runs every local quality gate. Requires: .venv (uv sync), frontend dependencies (npm ci),
# the development database (docker compose -f compose.yaml -f compose.dev.yaml up -d db db-init).
# GNU gettext is optional here: translation catalogues are always compiled and checked in CI
# (.github/workflows/translations.yml), and locally whenever msgfmt is installed.
set -euo pipefail
cd "$(dirname "$0")/.."

PY=.venv/bin

echo "== Backend: messages, migrations, lint, types, tests =="
if command -v msgfmt >/dev/null 2>&1; then
  (cd backend && "../$PY/python" manage.py compilemessages -l es)
else
  echo "msgfmt not found: translation catalogues are not compiled here; CI compiles and checks" \
    "them (.github/workflows/translations.yml). Tests use the existing compiled catalogue, if any." >&2
fi
"$PY/python" backend/manage.py check --fail-level WARNING
"$PY/python" backend/manage.py makemigrations --check --dry-run
"$PY/ruff" check backend
"$PY/ruff" format --check backend
(cd backend && "../$PY/mypy" .)
# Branch coverage is measured on every run; critical modules must not fall below their
# reviewed floors (backend/coverage-baseline.json).
"$PY/python" -m pytest -q --cov --cov-branch --cov-report= --cov-report=json:/tmp/curman-coverage.json
"$PY/python" scripts/coverage-gate.py /tmp/curman-coverage.json

echo "== OpenAPI schema is current =="
"$PY/python" backend/manage.py spectacular --file /tmp/curman-schema.yaml --validate --fail-on-warn
diff -q /tmp/curman-schema.yaml openapi/schema.yaml \
  || { echo "openapi/schema.yaml is stale: run scripts/generate-api-types.sh" >&2; exit 1; }
"$PY/python" scripts/ordering-fields.py openapi/schema.yaml /tmp/curman-ordering.json
(cd frontend && npx prettier --stdin-filepath ordering.json < /tmp/curman-ordering.json) \
  | diff -q - frontend/src/shared/api/ordering.json >/dev/null \
  || { echo "frontend/src/shared/api/ordering.json is stale: run scripts/generate-api-types.sh" >&2; exit 1; }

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
