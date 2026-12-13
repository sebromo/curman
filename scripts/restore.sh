#!/usr/bin/env bash
# Restores a backup made by scripts/backup.sh into a CurMan Compose deployment.
#
# Non-destructive by design: the current database is renamed to curman_pre_restore_<UTC stamp>
# (not dropped) and the current private files are moved to /app/private/.pre-restore-<stamp>/.
# Remove those manually once the restored system has been verified.
#
# Usage: scripts/restore.sh BACKUP_DIR --confirm PROJECT_NAME
#   The --confirm value must equal the target Compose project name, as a guard against
#   restoring into the wrong deployment.
# Env:   CURMAN_COMPOSE_PROJECT (default: curman), CURMAN_COMPOSE_FILE (default: compose.yaml)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT="${CURMAN_COMPOSE_PROJECT:-curman}"
FILE="${CURMAN_COMPOSE_FILE:-$ROOT/compose.yaml}"
compose() { docker compose -p "$PROJECT" -f "$FILE" "$@"; }

BACKUP="${1:-}"
if [ -z "$BACKUP" ] || [ "${2:-}" != "--confirm" ] || [ "${3:-}" != "$PROJECT" ]; then
  echo "Usage: $0 BACKUP_DIR --confirm $PROJECT" >&2
  exit 2
fi
BACKUP="$(cd "$BACKUP" && pwd)"
(cd "$BACKUP" && sha256sum --check --quiet SHA256SUMS) || {
  echo "Checksum verification failed: refusing to restore." >&2
  exit 1
}
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
KEEP_DB="curman_pre_restore_${STAMP,,}"  # PostgreSQL folds unquoted names to lower case

echo "Restoring $BACKUP into project '$PROJECT'"
compose up -d db
compose stop web app >/dev/null 2>&1 || true

psql_admin() { compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d postgres "$@"; }

echo "Loading the dump into a staging database"
psql_admin -c "DROP DATABASE IF EXISTS curman_restore_staging" >/dev/null
psql_admin -c "CREATE DATABASE curman_restore_staging OWNER curman ENCODING 'UTF8'" >/dev/null
compose exec -T db pg_restore -U postgres -d curman_restore_staging --exit-on-error \
  < "$BACKUP/database.dump"

echo "Swapping databases (previous one kept as $KEEP_DB)"
psql_admin <<SQL >/dev/null
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'curman' AND pid <> pg_backend_pid();
ALTER DATABASE curman RENAME TO $KEEP_DB;
ALTER DATABASE curman_restore_staging RENAME TO curman;
SQL

echo "Restoring private files (previous ones kept in .pre-restore-$STAMP)"
compose run --rm --no-deps -T --entrypoint sh app -c "
  set -e
  cd /app/private
  mkdir .pre-restore-$STAMP
  find . -mindepth 1 -maxdepth 1 ! -name '.pre-restore-*' -exec mv {} .pre-restore-$STAMP/ \;
  tar -xzf - -C /app/private
" < "$BACKUP/private-files.tar.gz"

echo "Applying any newer migrations and starting the application"
compose up -d
echo "Restore finished. Verify the application, then drop $KEEP_DB and remove .pre-restore-$STAMP when satisfied."
