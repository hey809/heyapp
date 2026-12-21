#!/usr/bin/env bash
# Restore a Hey backup made by backup.sh.
#
#   sudo ./restore.sh --drill /var/backups/hey/db/hey-2027-01-05T0330Z.dump
#       Restores into a scratch database (hey_restore_drill) next to the live one, counts the rows, drops it again.
#       Touches nothing live. Run it once after the first backup and then monthly: a backup nobody has restored is
#       a hope, not a backup.
#
#   sudo ./restore.sh --live /var/backups/hey/db/hey-2027-01-05T0330Z.dump
#       Replaces the LIVE database with the dump and puts the attachments mirror back. Everything written since the
#       dump is lost. Asks you to type the domain first. Use it for disaster recovery only. The dump is restored
#       into a new database first; the old one is renamed, not dropped (needs free disk for both).
#
# Needs the same deploy/.env the backup was made with: VERIFY_KEY opens the face templates in it, SECRET_KEY keeps
# everyone signed in.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

mode="${1:-}"; dump="${2:-}"
if [ -z "$dump" ] || [ ! -f "$dump" ] || { [ "$mode" != "--drill" ] && [ "$mode" != "--live" ]; }; then
  sed -n '2,15p' "$0"; exit 2
fi
BACKUP_DIR="${BACKUP_DIR:-/var/backups/hey}"
psql() { docker compose exec -T db psql -U hey -d "$1" -v ON_ERROR_STOP=1 -qAt -c "$2"; }

if [ "$mode" = "--drill" ]; then
  echo "Restore drill: $dump -> hey_restore_drill (the live database is not touched)"
  psql hey "DROP DATABASE IF EXISTS hey_restore_drill;"
  psql hey "CREATE DATABASE hey_restore_drill;"
  docker compose exec -T db pg_restore -U hey -d hey_restore_drill --no-owner --exit-on-error < "$dump"
  for t in users messages envelopes group_messages attachments devices; do
    printf '  %-16s live %-8s restored %s\n' "$t" "$(psql hey "SELECT count(*) FROM $t;" 2>/dev/null || echo -)" \
      "$(psql hey_restore_drill "SELECT count(*) FROM $t;" 2>/dev/null || echo -)"
  done
  psql hey "DROP DATABASE hey_restore_drill;"
  echo "Drill passed: the dump restores cleanly. (Counts differ by whatever changed since the dump.)"
  exit 0
fi

domain="$(sed -n 's/^HEY_DOMAIN=//p' .env | tail -1)"
echo "This REPLACES the live database of $domain with $dump."
echo "Everything written since that dump (messages, sign-ups, deletions) is lost."
read -r -p "Type the domain to go on: " answer
[ "$answer" = "$domain" ] || { echo "Not confirmed; nothing changed."; exit 1; }

# N3-I10: restore into a NEW database while the live one keeps serving; only a complete restore is swapped in, and
# the old database is kept (renamed) until you drop it. A truncated or wrong dump changes nothing.
stamp="$(date -u +%Y%m%d%H%M%S)"
fresh="hey_restore_$stamp"
kept="hey_before_restore_$stamp"
echo "Restoring into $fresh (the live database keeps serving meanwhile)…"
psql postgres "CREATE DATABASE $fresh;"
if ! docker compose exec -T db pg_restore -U hey -d "$fresh" --no-owner --exit-on-error < "$dump"; then
  echo "The dump did not restore cleanly; the live database was not touched." >&2
  psql postgres "DROP DATABASE IF EXISTS $fresh;"
  exit 1
fi
echo "Restored completely. Stopping the server for the swap (Caddy stays up and answers 502 for a few seconds)…"
docker compose stop hey
psql postgres "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'hey' AND pid <> pg_backend_pid();" > /dev/null
if [ "$(psql postgres "SELECT count(*) FROM pg_database WHERE datname = 'hey';")" = 1 ]; then
  psql postgres "ALTER DATABASE hey RENAME TO $kept;"
else
  kept=""   # the live database was already gone (the disaster this is for)
fi
psql postgres "ALTER DATABASE $fresh RENAME TO hey;"
if [ -d "$BACKUP_DIR/attachments" ]; then
  vol="$(docker volume inspect --format '{{ .Mountpoint }}' hey_hey-data)"
  rsync -a --delete "$BACKUP_DIR/attachments/" "$vol/attachments/"
  chown -R 10001:10001 "$vol/attachments"
fi
docker compose start hey
if [ -n "$kept" ]; then
  echo "The previous database is kept as $kept. Once you are sure, free its space with:"
  echo "  docker compose exec db psql -U hey -d postgres -c 'DROP DATABASE $kept;'"
  echo "To undo the swap instead: stop hey, rename hey -> something else and $kept -> hey, start hey."
fi
echo "Restored. Waiting for the health check…"
for _ in $(seq 1 30); do
  # By container id: after a rolling upgrade the replica is not necessarily number 1, which `compose exec` assumes.
  cid="$(docker compose ps -q hey 2>/dev/null | head -1)"
  if [ -n "$cid" ] && docker exec "$cid" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5)" 2>/dev/null; then
    echo "Healthy. Check https://$domain/api/health from a phone."; exit 0
  fi
  sleep 4
done
echo "The server did not report healthy within 2 minutes: docker compose logs --tail 100 hey" >&2
exit 1
