#!/usr/bin/env bash
# Creates .env from .env.example with freshly generated secrets. Never overwrites an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -e .env ]; then
  echo ".env already exists; leaving it untouched." >&2
  exit 0
fi

random() { python3 -c "import secrets; print(secrets.token_urlsafe($1))"; }

secret_key="$(random 64)"
db_password="$(random 32)"
postgres_password="$(random 32)"
secrets_key="$(random 48)"

umask 077
sed \
  -e "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=${secret_key}|" \
  -e "s|^CURMAN_DB_PASSWORD=.*|CURMAN_DB_PASSWORD=${db_password}|" \
  -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${postgres_password}|" \
  -e "s|^CURMAN_SECRETS_KEY=.*|CURMAN_SECRETS_KEY=${secrets_key}|" \
  .env.example > .env

echo "Created .env with generated secrets. Review the host/origin settings before deploying."
