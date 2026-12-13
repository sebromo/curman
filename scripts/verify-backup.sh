#!/usr/bin/env bash
# Verifies a backup made by scripts/backup.sh without touching any deployment.
#
# Checks, in order:
#   1. the expected files exist and are not empty, and SHA256SUMS covers exactly them;
#   2. every checksum matches;
#   3. the manifest has its required fields, and (with --max-age-hours) the backup is recent;
#   4. the database dump is a PostgreSQL custom-format archive that pg_restore can list;
#   5. the private-files archive is a readable gzip tarball;
#   6. consistency: every stored file referenced by the database (evidence versions, regulatory
#      source documents) is present in the private-files archive.
#
# A backup that passes is intact and internally consistent. It is not proven recoverable until
# it has been restored into an isolated environment (see docs/DEVELOPMENT.md).
#
# Usage: scripts/verify-backup.sh BACKUP_DIR [--max-age-hours N]
# Env:   CURMAN_PG_RESTORE  command used to run pg_restore, reading the dump from stdin.
#                           Default: a local pg_restore if it can read the dump, otherwise
#                           `docker run --rm -i --network none postgres:18-alpine pg_restore`.
# Exit:  0 verified, 1 verification failed, 2 usage error.
set -euo pipefail

usage() { echo "Usage: $0 BACKUP_DIR [--max-age-hours N]" >&2; exit 2; }
fail() { echo "FAILED: $*" >&2; exit 1; }
ok() { echo "ok: $*"; }

BACKUP="${1:-}"
[ -n "$BACKUP" ] || usage
shift
MAX_AGE_HOURS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --max-age-hours)
      [ $# -ge 2 ] && [[ "$2" =~ ^[0-9]+$ ]] || usage
      MAX_AGE_HOURS="$2"
      shift 2
      ;;
    *) usage ;;
  esac
done
[ -d "$BACKUP" ] || fail "$BACKUP is not a directory"
BACKUP="$(cd "$BACKUP" && pwd)"

FILES=(database.dump private-files.tar.gz manifest.txt)

# 1. Presence and checksum coverage.
for name in "${FILES[@]}" SHA256SUMS; do
  [ -s "$BACKUP/$name" ] || fail "$name is missing or empty"
done
listed="$(awk '{sub(/^\*/, "", $2); print $2}' "$BACKUP/SHA256SUMS" | sort | tr '\n' ' ')"
expected="$(printf '%s\n' "${FILES[@]}" | sort | tr '\n' ' ')"
[ "$listed" = "$expected" ] || fail "SHA256SUMS lists '$listed', expected '$expected'"
ok "all files present and covered by SHA256SUMS"

# 2. Checksums.
(cd "$BACKUP" && sha256sum --check --quiet --strict SHA256SUMS) || fail "checksum mismatch"
ok "checksums match"

# 3. Manifest.
manifest_value() { sed -n "s/^$1=//p" "$BACKUP/manifest.txt" | head -n 1; }
for key in created_utc compose_project git_commit postgres last_migrations; do
  [ -n "$(manifest_value "$key")" ] || fail "manifest has no $key"
done
created="$(manifest_value created_utc)"
[[ "$created" =~ ^([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})Z$ ]] \
  || fail "manifest created_utc '$created' is not YYYYMMDDTHHMMSSZ"
created_epoch="$(date -u -d "${BASH_REMATCH[1]}-${BASH_REMATCH[2]}-${BASH_REMATCH[3]} \
${BASH_REMATCH[4]}:${BASH_REMATCH[5]}:${BASH_REMATCH[6]}" +%s)"
age_hours=$(( ($(date -u +%s) - created_epoch) / 3600 ))
if [ -n "$MAX_AGE_HOURS" ] && [ "$age_hours" -gt "$MAX_AGE_HOURS" ]; then
  fail "backup is $age_hours hours old (limit $MAX_AGE_HOURS)"
fi
ok "manifest complete (created $created, $age_hours hours ago)"

# 4. Database dump.
[ "$(head -c 5 "$BACKUP/database.dump")" = "PGDMP" ] \
  || fail "database.dump is not a PostgreSQL custom-format archive"
if [ -n "${CURMAN_PG_RESTORE:-}" ]; then
  read -r -a PG_RESTORE <<< "$CURMAN_PG_RESTORE"
elif command -v pg_restore > /dev/null \
  && pg_restore --list < "$BACKUP/database.dump" > /dev/null 2>&1; then
  PG_RESTORE=(pg_restore)
else
  PG_RESTORE=(docker run --rm -i --network none postgres:18-alpine pg_restore)
fi
"${PG_RESTORE[@]}" --list < "$BACKUP/database.dump" > /dev/null \
  || fail "pg_restore cannot read database.dump"
ok "database dump readable by pg_restore"

# 5. Private files.
archived="$(mktemp)"
trap 'rm -f "$archived"' EXIT
tar -tzf "$BACKUP/private-files.tar.gz" | sed 's|^\./||' | sort -u > "$archived" \
  || fail "private-files.tar.gz is not a readable gzip tarball"
ok "private-files archive readable ($(grep -cvE '(^|/)$' "$archived" || true) files)"

# 6. Database <-> files consistency. Reads the table data from the dump (COPY format) and takes
# the storage_path column by name, so column order does not matter.
stored_paths() {
  local table="$1"
  "${PG_RESTORE[@]}" --data-only --table="$table" -f - < "$BACKUP/database.dump" | awk -F'\t' '
    /^COPY / {
      header = $0
      sub(/^[^(]*\(/, "", header); sub(/\).*$/, "", header)
      n = split(header, cols, ", ")
      for (i = 1; i <= n; i++) if (cols[i] == "storage_path") col = i
      copying = 1; next
    }
    copying && $0 == "\\." { copying = 0; next }
    copying && col { print $col }
  '
}
missing=0
referenced=0
for table in evidence_evidenceversion regulatory_framework_instrumentdocument; do
  while IFS= read -r path; do
    [ -n "$path" ] || continue
    referenced=$((referenced + 1))
    if ! grep -qxF "$path" "$archived"; then
      echo "missing from private-files: $path ($table)" >&2
      missing=$((missing + 1))
    fi
  done < <(stored_paths "$table")
done
[ "$missing" -eq 0 ] || fail "$missing stored file(s) referenced by the database are missing"
ok "all $referenced stored files referenced by the database are in the archive"

echo "Backup verified: $BACKUP"
