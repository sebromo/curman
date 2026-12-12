#!/usr/bin/env bash
# Regenerates the OpenAPI schema from the backend and the TypeScript types used by the frontend.
set -euo pipefail
cd "$(dirname "$0")/.."

.venv/bin/python backend/manage.py spectacular --file openapi/schema.yaml --validate --fail-on-warn
(cd frontend && npm run api:types)
