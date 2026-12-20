#!/usr/bin/env bash
# Nightly backup of the Hey database and uploaded files.  Run by /etc/cron.d/hey-backup (see hey-backup.cron).
#
#   sudo /opt/hey/deploy/backup.sh
#
# - PostgreSQL: one pg_dump (custom format) per run in $BACKUP_DIR/db/, checked with pg_restore --list before it is
#   kept. Dumps older than BACKUP_DAYS (deploy/.env; the privacy policy prints the same number) are deleted, so a
#   deleted account really is gone from the backups after that many days.
# - Files: $BACKUP_DIR/attachments/ is a mirror of the server's attachments (profile, group and chat files;
#   chat files are end-to-end encrypted, profile and group photos are not). Mirrored with --delete, so a file
#   deleted on the server disappears from the copy at the next run.
#   data/verify/ (sealed ID images awaiting review, kept 7 days at most) is deliberately NOT backed up.
# - Never backed up here: deploy/.env (it holds VERIFY_KEY). Keep it apart from the backups — a dump without the
#   key cannot reveal face data; together they can.
#
# Exit status is non-zero on any failure, so cron mails it (if mail is set up) and the log says what broke.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/hey}"
DAYS="$(sed -n 's/^BACKUP_DAYS=\([0-9][0-9]*\).*/\1/p' .env 2>/dev/null | tail -1)"
DAYS="${DAYS:-14}"
if [ "$DAYS" -lt 1 ] || [ "$DAYS" -gt 30 ]; then
  echo "BACKUP_DAYS=$DAYS in deploy/.env: must be 1-30 (the privacy policy promises deletion within 30 days)" >&2
  exit 1
fi

umask 077
mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/attachments"
chmod 700 "$BACKUP_DIR"
stamp="$(date -u +%Y-%m-%dT%H%MZ)"
dump="$BACKUP_DIR/db/hey-$stamp.dump"

echo "$(date -u +%FT%TZ) backup start -> $BACKUP_DIR (keep $DAYS days)"

# 1. the database, written under a temporary name and renamed only once it is complete and readable
docker compose exec -T db pg_dump -U hey -d hey --format=custom --compress=6 > "$dump.partial"
docker compose exec -T db pg_restore --list < "$dump.partial" > /dev/null
mv "$dump.partial" "$dump"
echo "  database: $(du -h "$dump" | cut -f1)  $dump"

# 2. the files, straight from the volume (no container needed, nothing is stopped)
vol="$(docker volume inspect --format '{{ .Mountpoint }}' hey_hey-data)"
rsync -a --delete "$vol/attachments/" "$BACKUP_DIR/attachments/"
echo "  attachments: $(du -sh "$BACKUP_DIR/attachments" | cut -f1)"

# 3. retention: a dump is deleted on the day it becomes older than BACKUP_DAYS
find "$BACKUP_DIR/db" -name 'hey-*.dump' -type f -mtime "+$((DAYS - 1))" -print -delete | sed 's/^/  expired: /'
find "$BACKUP_DIR/db" -name 'hey-*.dump.partial' -type f -mmin +120 -delete

echo "$(date -u +%FT%TZ) backup done ($(find "$BACKUP_DIR/db" -name 'hey-*.dump' | wc -l) dumps kept)"
