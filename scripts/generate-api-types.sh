#!/usr/bin/env bash
# Regenerates the OpenAPI schema from the backend and the TypeScript types used by the frontend.
set -euo pipefail
cd "$(dirname "$0")/.."

.venv/bin/python backend/manage.py spectacular --file openapi/schema.yaml --validate --fail-on-warn
(cd frontend && npm run api:types)
.venv/bin/python scripts/ordering-fields.py openapi/schema.yaml frontend/src/shared/api/ordering.json
(cd frontend && npx prettier --write src/shared/api/ordering.json >/dev/null)
