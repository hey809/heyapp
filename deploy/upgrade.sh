#!/usr/bin/env bash
# Upgrade the Hey server to what is checked out, with a backup first and the old image kept for rollback.
#
#   cd /opt/hey && git pull && sudo deploy/upgrade.sh
#   sudo deploy/upgrade.sh --rollback <previous tag>     (tags: docker image ls hey-server)
#
# Database changes are additive only (new tables and columns with defaults, app/db.py), so the previous image runs
# against an upgraded database: rolling back is just starting the old image again. If a future release ever ships
# a destructive migration, its release notes will say so and a rollback then means restore.sh --live.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

wait_healthy() {
  for _ in $(seq 1 45); do
    state="$(docker inspect --format '{{ .State.Health.Status }}' "$(docker compose ps -q hey)" 2>/dev/null || true)"
    [ "$state" = "healthy" ] && return 0
    sleep 4
  done
  return 1
}

# Keep the running tag in .env, so a plain `docker compose up -d` later (reboot, config change) stays on it.
set_version() {
  if grep -q '^HEY_VERSION=' .env; then sed -i "s/^HEY_VERSION=.*/HEY_VERSION=$1/" .env; else echo "HEY_VERSION=$1" >> .env; fi
}

if [ "${1:-}" = "--rollback" ]; then
  tag="${2:?usage: upgrade.sh --rollback <tag>   (docker image ls hey-server)}"
  docker image inspect "hey-server:$tag" > /dev/null
  HEY_VERSION="$tag" docker compose up -d --no-build hey
  set_version "$tag"
  wait_healthy && echo "Rolled back to hey-server:$tag and healthy." && exit 0
  echo "hey-server:$tag did not become healthy: docker compose logs --tail 100 hey" >&2; exit 1
fi

new="$(git -C .. rev-parse --short HEAD)"
running="$(docker compose ps -q hey 2>/dev/null || true)"
old=""
[ -n "$running" ] && old="$(docker inspect --format '{{ .Config.Image }}' "$running" | sed 's/^hey-server://')"
echo "Upgrading hey-server ${old:-<none>} -> $new"

echo "1/4 backup"
./backup.sh

echo "2/4 build"
HEY_VERSION="$new" docker compose build --pull hey

echo "3/4 start"
HEY_VERSION="$new" docker compose up -d hey
set_version "$new"

echo "4/4 health"
if wait_healthy; then
  echo "Healthy on $new. Now: docker compose exec hey python -m app.tools.ready"
  [ -n "$old" ] && echo "If anything is wrong: sudo deploy/upgrade.sh --rollback $old"
  exit 0
fi
echo "NOT healthy after 3 minutes. docker compose logs --tail 100 hey" >&2
[ -n "$old" ] && echo "Roll back with: sudo deploy/upgrade.sh --rollback $old" >&2
exit 1
