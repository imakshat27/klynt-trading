#!/usr/bin/env bash
# Dump the production database to $KLYNT_BACKUP_DIR and keep the newest $KLYNT_BACKUP_KEEP dumps.
#
#   scripts/backup.sh                 # run by deploy.sh before every deploy, and nightly by cron
#
# Restore (stop api/worker first; see docs/deployment.md):
#   docker exec -i klynt-postgres-1 sh -c \
#     'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < <dump file>
set -euo pipefail

backup_dir="${KLYNT_BACKUP_DIR:-/opt/klynt/backups}"
keep="${KLYNT_BACKUP_KEEP:-14}"
container="${KLYNT_POSTGRES_CONTAINER:-klynt-postgres-1}"

mkdir -p "$backup_dir"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$backup_dir/klynt-$stamp.dump"

# Write to a temporary name first so a failed dump never looks like a good backup.
docker exec "$container" sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
  > "$target.partial"
mv "$target.partial" "$target"
echo "Backup written: $target ($(du -h "$target" | cut -f1))"

# Retention: delete everything but the newest $keep dumps.
ls -1t "$backup_dir"/klynt-*.dump 2>/dev/null | tail -n +"$((keep + 1))" | while read -r old; do
  rm -f -- "$old"
  echo "Removed old backup: $old"
done
