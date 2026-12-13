#!/usr/bin/env bash
# Backs up a running CurMan Compose deployment: the PostgreSQL database (pg_dump custom format)
# and the private evidence volume, with a manifest and SHA-256 checksums. Read-only for the
# deployment: nothing is stopped or modified.
#
# Usage: scripts/backup.sh [OUTPUT_PARENT_DIR]          (default: ./backups)
# Env:   CURMAN_COMPOSE_PROJECT  Compose project name (default: curman)
#        CURMAN_COMPOSE_FILE     Compose file          (default: compose.yaml next to this script)
#
# Backups contain personal data: store them encrypted, off the host, with restricted access,
# and apply the institution's retention policy (Law 1581/2012).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT="${CURMAN_COMPOSE_PROJECT:-curman}"
FILE="${CURMAN_COMPOSE_FILE:-$ROOT/compose.yaml}"
PARENT="${1:-$ROOT/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$PARENT/$PROJECT-$STAMP"
compose() { docker compose -p "$PROJECT" -f "$FILE" "$@"; }

for svc in db app; do
  if [ -z "$(compose ps --status running -q "$svc")" ]; then
    echo "Service '$svc' of project '$PROJECT' is not running." >&2
    exit 1
  fi
done

umask 077
mkdir -p "$OUT"
echo "Writing backup to $OUT"

compose exec -T db pg_dump -U postgres -d curman --format=custom --compress=6 > "$OUT/database.dump"
compose exec -T app tar -C /app/private -czf - . > "$OUT/private-files.tar.gz"

# A dump that pg_restore cannot list is not a backup.
compose exec -T db pg_restore --list < "$OUT/database.dump" > /dev/null

{
  echo "created_utc=$STAMP"
  echo "compose_project=$PROJECT"
  echo "git_commit=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "postgres=$(compose exec -T db postgres --version | tr -d '\r')"
  echo "last_migrations=$(compose exec -T db psql -U postgres -d curman -Atc \
    "SELECT string_agg(app || ':' || name, ',' ORDER BY app) FROM (SELECT DISTINCT ON (app) app, name FROM django_migrations ORDER BY app, id DESC) m" | tr -d '\r')"
} > "$OUT/manifest.txt"

(cd "$OUT" && sha256sum database.dump private-files.tar.gz manifest.txt > SHA256SUMS)

# Integrity and database <-> files consistency, using the deployment's own pg_restore.
CURMAN_PG_RESTORE="docker compose -p $PROJECT -f $FILE exec -T db pg_restore" \
  "$ROOT/scripts/verify-backup.sh" "$OUT"
echo "Backup complete:"
ls -l "$OUT"
