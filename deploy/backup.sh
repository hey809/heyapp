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
#
# Monitoring (docs/RUNBOOK.md "Monitoring"): every run writes hey_backup.prom into HEY_TEXTFILE_DIR
# (default /var/lib/node_exporter/textfile_collector) for node-exporter — the time of the last good backup, its size,
# and whether this run failed. Times and sizes only. The HeyBackupTooOld alert fires when the last good one is >26 h old.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/hey}"
DAYS="$(sed -n 's/^BACKUP_DAYS=\([0-9][0-9]*\).*/\1/p' .env 2>/dev/null | tail -1)"
DAYS="${DAYS:-14}"
if [ "$DAYS" -lt 1 ] || [ "$DAYS" -gt 30 ]; then
  echo "BACKUP_DAYS=$DAYS in deploy/.env: must be 1-30 (the privacy policy promises deletion within 30 days)" >&2
  exit 1
fi

TEXTFILE_DIR="${HEY_TEXTFILE_DIR:-$(sed -n 's/^HEY_TEXTFILE_DIR=//p' .env 2>/dev/null | tail -1)}"
TEXTFILE_DIR="${TEXTFILE_DIR:-/var/lib/node_exporter/textfile_collector}"
# Written atomically (temp file + rename) so node-exporter never reads half a file. The last success time is kept
# from the previous file when this run fails, so a failing backup shows up as "too old", not as "never ran".
write_metrics() {  # $1 = 1 if this run succeeded, $2 = dump size in bytes (0 on failure)
  mkdir -p "$TEXTFILE_DIR" 2>/dev/null && chmod 755 "$TEXTFILE_DIR" || return 0
  local prom="$TEXTFILE_DIR/hey_backup.prom" last now
  now="$(date +%s)"
  last=""
  if [ -f "$prom" ]; then last="$(sed -n 's/^hey_backup_last_success_timestamp_seconds //p' "$prom" | tail -1)"; fi
  if [ "$1" = 1 ]; then last="$now"; fi
  {
    echo "# HELP hey_backup_last_run_timestamp_seconds When backup.sh last ran."
    echo "# TYPE hey_backup_last_run_timestamp_seconds gauge"
    echo "hey_backup_last_run_timestamp_seconds $now"
    echo "# HELP hey_backup_last_run_failed 1 if the last run of backup.sh failed."
    echo "# TYPE hey_backup_last_run_failed gauge"
    echo "hey_backup_last_run_failed $((1 - $1))"
    if [ -n "$last" ]; then
      echo "# HELP hey_backup_last_success_timestamp_seconds When backup.sh last finished a verified dump."
      echo "# TYPE hey_backup_last_success_timestamp_seconds gauge"
      echo "hey_backup_last_success_timestamp_seconds $last"
    fi
    if [ "$1" = 1 ]; then
      echo "# HELP hey_backup_size_bytes Size of the last good database dump."
      echo "# TYPE hey_backup_size_bytes gauge"
      echo "hey_backup_size_bytes $2"
    fi
  } > "$prom.$$"
  chmod 644 "$prom.$$"   # world-readable on purpose: node-exporter runs as nobody, and it holds no secret
  mv -f "$prom.$$" "$prom"
}
trap 'write_metrics 0 0' ERR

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

# 3. the OFF-SITE copy, encrypted (N3-I7). With BACKUP_AGE_RECIPIENT (an `age` public key, "age1…", whose private
#    half is NOT on this server) in .env, the dump and an archive of the attachments are encrypted into
#    $BACKUP_DIR/offsite/ — ship ONLY that folder off the VPS (rsync/restic/rclone). The plaintext copies above stay
#    on this disk, next to the live database they mirror, so the restore drill keeps working here.
recipient="$(sed -n 's/^BACKUP_AGE_RECIPIENT=//p' .env 2>/dev/null | tail -1)"
if [ -n "$recipient" ]; then
  command -v age > /dev/null || { echo "BACKUP_AGE_RECIPIENT is set but 'age' is not installed: apt install age" >&2; exit 1; }
  mkdir -p "$BACKUP_DIR/offsite"
  age -r "$recipient" -o "$BACKUP_DIR/offsite/hey-$stamp.dump.age.partial" "$dump"
  mv "$BACKUP_DIR/offsite/hey-$stamp.dump.age.partial" "$BACKUP_DIR/offsite/hey-$stamp.dump.age"
  tar -C "$BACKUP_DIR" -cf - attachments | age -r "$recipient" -o "$BACKUP_DIR/offsite/attachments-$stamp.tar.age.partial"
  mv "$BACKUP_DIR/offsite/attachments-$stamp.tar.age.partial" "$BACKUP_DIR/offsite/attachments-$stamp.tar.age"
  # Only the newest attachments archive is kept: it is a full copy, and old ones would keep deleted files alive.
  find "$BACKUP_DIR/offsite" -name 'attachments-*.tar.age' -type f ! -name "attachments-$stamp.tar.age" -delete
  echo "  off-site (encrypted): $(du -sh "$BACKUP_DIR/offsite" | cut -f1)  $BACKUP_DIR/offsite/"
else
  echo "  off-site: NOT encrypted — set BACKUP_AGE_RECIPIENT in .env before copying backups off this server"
fi

# 4. retention: a dump is deleted on the day it becomes older than BACKUP_DAYS (encrypted copies too)
find "$BACKUP_DIR/db" -name 'hey-*.dump' -type f -mtime "+$((DAYS - 1))" -print -delete | sed 's/^/  expired: /'
find "$BACKUP_DIR/db" -name 'hey-*.dump.partial' -type f -mmin +120 -delete
if [ -d "$BACKUP_DIR/offsite" ]; then
  find "$BACKUP_DIR/offsite" -name 'hey-*.dump.age' -type f -mtime "+$((DAYS - 1))" -delete
  find "$BACKUP_DIR/offsite" -name '*.partial' -type f -mmin +120 -delete
fi

trap - ERR
write_metrics 1 "$(stat -c %s "$dump")"
echo "$(date -u +%FT%TZ) backup done ($(find "$BACKUP_DIR/db" -name 'hey-*.dump' | wc -l) dumps kept)"
