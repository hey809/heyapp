#!/usr/bin/env bash
# Upgrade the Hey server to what is checked out, with a backup first, a health gate, and the old image kept for
# rollback.
#
#   cd /opt/hey && sudo deploy/upgrade.sh --pull                  fetch, check the signature, fast-forward, upgrade
#   cd /opt/hey && git pull && sudo deploy/upgrade.sh            rolling: no downtime (the default)
#   sudo deploy/upgrade.sh --recreate                             stop the old one, then start the new one
#   sudo deploy/upgrade.sh --rollback <previous tag>              (tags: docker image ls hey-server)
#   sudo deploy/upgrade.sh --skip-backup …                        only when a backup ran minutes ago
#
# Rolling (health-gated, docs/RUNBOOK.md "Upgrade"): the new image starts NEXT TO the running replicas; only once
# every new replica passes its health check (/api/health: the server answers and its database works) are the old
# ones stopped, gracefully (30 s to finish what they are doing). Caddy sends traffic to whichever replicas are up
# (deploy/Caddyfile, dynamic upstreams), so phones see no gap. If the new image never gets healthy it is removed and
# the old replicas never stopped serving: a broken release cannot take the service down.
#   Without REDIS_URL the old and the new process do not share live events for those few seconds: a message sent
#   through one is stored and pushed as usual but its live socket event reaches only phones on the same process
#   (the others fetch it when their socket reconnects, at most seconds later). Use --recreate for a strict switch.
#
# Database changes are additive only (new tables and columns with defaults, app/db.py), so the previous image runs
# against an upgraded database: rolling back is just starting the old image again. If a future release ever ships
# a destructive migration, its release notes will say so; use --recreate for it and a rollback means restore.sh --live.
# shellcheck disable=SC2329  # rolling and recreate are called as "$mode", and they call the helpers
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

HEALTH_TRIES=45   # x 4 s = 3 minutes

env_get() { sed -n "s/^$1=//p" .env | tail -1; }
replicas="$(env_get HEY_REPLICAS)"; replicas="${replicas:-1}"
case "$replicas" in ''|*[!0-9]*|0) echo "HEY_REPLICAS=$replicas in .env must be a whole number, 1 or more." >&2; exit 2 ;; esac
if [ "$replicas" -gt 1 ] && [ -z "$(env_get REDIS_URL)" ]; then
  echo "HEY_REPLICAS=$replicas needs REDIS_URL in .env (docs/SCALING.md): without it every replica keeps its own" >&2
  echo "sockets and rate limits, and messages stop arriving live. Set HEY_REPLICAS=1 or configure Redis." >&2
  exit 2
fi

# Night 3 (DO5): PostgreSQL must take every replica's pool twice over (old + new overlap while rolling) plus a few.
pool="$(env_get DB_POOL_SIZE)"; overflow="$(env_get DB_MAX_OVERFLOW)"; maxconn="$(env_get PG_MAX_CONNECTIONS)"
pool="${pool:-30}"; overflow="${overflow:-10}"; maxconn="${maxconn:-100}"
case "$pool$overflow$maxconn" in *[!0-9]*) ;; *)
  need=$(( 2 * replicas * (pool + overflow) + 10 ))
  if [ "$need" -gt "$maxconn" ]; then
    echo "Warning: PG_MAX_CONNECTIONS=$maxconn is below $need (2 x $replicas replica(s) x ($pool + $overflow) + 10)." >&2
    echo "Under load, requests may wait for a connection. Raise PG_MAX_CONNECTIONS in .env (docs/RUNBOOK.md, Scaling)." >&2
  fi ;;
esac

# Night 3: the published network gained IPv6 (docker-compose.yml, N3-I4). Docker cannot change that on a live
# network, and `compose up` would refuse half way; say what to do before anything is touched.
v6="$(docker network inspect hey_frontend --format '{{ .EnableIPv6 }}' 2>/dev/null || echo absent)"
if [ "$v6" = false ]; then
  echo "One-time step for this release: the frontend network now carries IPv6, which needs it recreated." >&2
  echo "That means a short outage (about a minute), once:" >&2
  echo "  ./backup.sh && docker compose down && HEY_VERSION=\$(git -C .. rev-parse --short HEAD) docker compose up -d --build" >&2
  echo "Every later upgrade is rolling again. (Nothing was changed.)" >&2
  exit 3
fi

# Container ids of the hey service, oldest first.
hey_ids() { docker compose ps -q hey 2>/dev/null || true; }

health_of() { docker inspect --format '{{ if .State.Health }}{{ .State.Health.Status }}{{ else }}none{{ end }}' "$1" 2>/dev/null || echo gone; }

# Wait until every container given is healthy. Fails fast if one exits or turns unhealthy for good.
wait_healthy() {
  local id state all
  for _ in $(seq 1 "$HEALTH_TRIES"); do
    all=1
    for id in "$@"; do
      state="$(health_of "$id")"
      case "$state" in
        healthy) ;;
        gone|exited|dead) return 1 ;;
        *) all=0 ;;
      esac
      if [ "$(docker inspect --format '{{ .State.Status }}' "$id" 2>/dev/null || echo gone)" = exited ]; then return 1; fi
    done
    [ "$all" = 1 ] && return 0
    sleep 4
  done
  return 1
}

# Keep the running tag in .env, so a plain `docker compose up -d` later (reboot, config change) stays on it.
set_version() {
  if grep -q '^HEY_VERSION=' .env; then sed -i "s/^HEY_VERSION=.*/HEY_VERSION=$1/" .env; else echo "HEY_VERSION=$1" >> .env; fi
}

# Give Caddy the checked-out deploy/Caddyfile, validated first; a reload is graceful (open connections stay).
# Fed through stdin on purpose: `git pull` replaces the file (new inode), and a single-file bind mount keeps showing
# the old one until the container is recreated.
reload_caddy() {
  [ -n "$(docker compose ps -q caddy 2>/dev/null || true)" ] || return 0
  if docker compose exec -T caddy caddy validate --config /dev/stdin --adapter caddyfile < Caddyfile > /dev/null 2>&1; then
    if docker compose exec -T caddy caddy reload --config /dev/stdin --adapter caddyfile < Caddyfile > /dev/null 2>&1; then
      echo "  Caddy reloaded with deploy/Caddyfile"
    else
      echo "  (Caddy reload failed; it keeps its previous config)" >&2
    fi
  else
    echo "  deploy/Caddyfile does not validate; Caddy keeps its previous config:" >&2
    docker compose exec -T caddy caddy validate --config /dev/stdin --adapter caddyfile < Caddyfile >&2 || true
  fi
}

# Start `$replicas` containers of image tag $1 next to the old ones, wait for them, then retire the old ones.
rolling() {
  local tag="$1" id n old_ids new_ids ids
  mapfile -t old_ids < <(hey_ids)
  if [ "${#old_ids[@]}" = 0 ]; then
    HEY_VERSION="$tag" docker compose up -d --no-build --scale "hey=$replicas" hey
    mapfile -t new_ids < <(hey_ids)
  else
    n=$(( ${#old_ids[@]} + replicas ))
    HEY_VERSION="$tag" docker compose up -d --no-build --no-deps --no-recreate --scale "hey=$n" hey
    mapfile -t new_ids < <(hey_ids | grep -v -x -F -f <(printf '%s\n' "${old_ids[@]}") || true)
  fi
  if [ "${#new_ids[@]}" = 0 ]; then echo "No new container started." >&2; return 1; fi
  echo "  waiting for ${#new_ids[@]} new replica(s) to pass the health check…"
  if ! wait_healthy "${new_ids[@]}"; then
    echo "The new replica(s) did not become healthy. Their last log lines:" >&2
    for id in "${new_ids[@]}"; do docker logs --tail 40 "$id" >&2 || true; done
    if [ "${#old_ids[@]}" -gt 0 ]; then
      echo "Removing them; the old replica(s) kept serving the whole time." >&2
      docker rm -f "${new_ids[@]}" > /dev/null
    fi
    return 1
  fi
  if [ "${#old_ids[@]}" -gt 0 ]; then
    echo "  healthy; retiring ${#old_ids[@]} old replica(s) (30 s each to finish in-flight requests)…"
    docker stop -t 30 "${old_ids[@]}" > /dev/null
    docker rm "${old_ids[@]}" > /dev/null
  fi
  set_version "$tag"
  # Re-align compose with what runs now (no container is recreated: they already match the config).
  HEY_VERSION="$tag" docker compose up -d --no-build --no-deps --no-recreate --scale "hey=$replicas" hey > /dev/null 2>&1 || true
}

# Stop everything of the old version, then start the new one (a short outage; the old behaviour).
recreate() {
  local tag="$1" ids
  HEY_VERSION="$tag" docker compose up -d --no-build --force-recreate --scale "hey=$replicas" hey
  set_version "$tag"
  mapfile -t ids < <(hey_ids)
  wait_healthy "${ids[@]}"
}

mode=rolling skip_backup=0 rollback="" pull=0
args=("$@")
while [ $# -gt 0 ]; do
  case "$1" in
    --recreate) mode=recreate ;;
    --pull) pull=1 ;;
    --skip-backup) skip_backup=1 ;;
    --rollback) rollback="${2:?usage: upgrade.sh --rollback <tag>   (docker image ls hey-server)}"; shift ;;
    *) sed -n '2,25p' "$0"; exit 2 ;;
  esac
  shift
done

if [ -n "$rollback" ]; then
  docker image inspect "hey-server:$rollback" > /dev/null
  echo "Rolling back to hey-server:$rollback ($mode)"
  if "$mode" "$rollback"; then echo "Rolled back to hey-server:$rollback and healthy."; exit 0; fi
  echo "hey-server:$rollback did not become healthy: docker compose logs --tail 100 hey" >&2; exit 1
fi

# Night 5 (N5-A9-1, closes N3-I9): build only code signed by a key the owner named in .env (RELEASE_SIGNING_KEYS;
# verify-release.sh explains). --pull fetches and checks the signature with THIS copy of the scripts, which is
# already trusted, and only then fast-forwards and hands over to the upgrade.sh that came with the release. After a
# plain `git pull` the check below still runs, but it is then the pulled code checking itself.
if [ ! -x ./verify-release.sh ]; then
  echo "deploy/verify-release.sh is missing or not executable: not building code that cannot be checked." >&2; exit 1
fi
if [ "$pull" = 1 ]; then
  ./verify-release.sh --pull
  rest=()
  for a in "${args[@]}"; do [ "$a" = --pull ] || rest+=("$a"); done
  exec "$(readlink -f "$0")" ${rest[@]+"${rest[@]}"}
fi
./verify-release.sh

new_tag="$(git -C .. rev-parse --short HEAD)"
old_tag=""
first="$(hey_ids | head -1)"
[ -n "$first" ] && old_tag="$(docker inspect --format '{{ .Config.Image }}' "$first" | sed 's/^hey-server://')"
echo "Upgrading hey-server ${old_tag:-<none>} -> $new_tag ($mode, $replicas replica(s))"

echo "1/4 backup"
if [ "$skip_backup" = 1 ]; then echo "  skipped (--skip-backup)"; else ./backup.sh; fi

echo "2/4 build"
HEY_VERSION="$new_tag" docker compose build --pull hey

echo "3/4 start"
reload_caddy
if "$mode" "$new_tag"; then
  echo "4/4 healthy on $new_tag. Now: docker compose exec hey python -m app.tools.ready"
  [ -n "$old_tag" ] && [ "$old_tag" != "$new_tag" ] && echo "If anything is wrong: sudo deploy/upgrade.sh --rollback $old_tag"
  exit 0
fi
echo "4/4 NOT healthy on $new_tag. docker compose logs --tail 100 hey" >&2
if [ "$mode" = rolling ] && [ -n "$old_tag" ]; then
  echo "Nothing changed for users: hey-server:$old_tag is still the one serving." >&2
elif [ -n "$old_tag" ]; then
  echo "Roll back with: sudo deploy/upgrade.sh --rollback $old_tag" >&2
fi
exit 1
