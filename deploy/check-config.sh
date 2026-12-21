#!/usr/bin/env bash
# Check deploy/ without touching anything that runs: compose files (every profile), shell scripts, the monitoring
# configuration. Needs no running Docker daemon and pulls no image, so it works on a laptop or in CI too.
#
#   deploy/check-config.sh
#
# Uses a throwaway copy of deploy/ with a fake .env (fake values only), so your real .env is never read or printed.
# Prometheus/Alertmanager files are checked with promtool/amtool when they are installed, else only as YAML.
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

mkdir -p "$work/deploy/secrets" "$work/server"
# Neither the real .env nor deploy/secrets/ is copied.
tar -C "$here" --exclude=./.env --exclude=./secrets --exclude=./monitoring/generated -cf - . | tar -C "$work/deploy" -xf -
cat > "$work/deploy/.env" <<'EOF'
HEY_DOMAIN=hey.example.com
ACME_EMAIL=ops@example.com
POSTGRES_PASSWORD=0000000000000000fake0000000000000000000000000000
REDIS_PASSWORD=fake-redis-password
GRAFANA_ADMIN_PASSWORD=fake-grafana-password
EOF
touch "$work/deploy/secrets/metrics-token" "$work/deploy/secrets/alert-webhook-url"

fail=0
cd "$work/deploy"
for profiles in "" "monitoring" "scale" "pgbouncer" "monitoring,scale,pgbouncer"; do
  if COMPOSE_PROFILES="$profiles" docker compose config -q; then
    echo "ok    compose config (profiles: ${profiles:-none})"
  else
    echo "FAIL  compose config (profiles: ${profiles:-none})"; fail=1
  fi
done
if [ "$(COMPOSE_PROFILES='' docker compose config --services | sort | tr '\n' ' ')" != "caddy db hey " ]; then
  echo "FAIL  without a profile only db, hey and caddy may run"; fail=1
fi

if command -v shellcheck > /dev/null; then
  if shellcheck "$here"/*.sh "$here"/monitoring/*.sh; then echo "ok    shellcheck"; else echo "FAIL  shellcheck"; fail=1; fi
else
  echo "skip  shellcheck (not installed)"
fi

if command -v promtool > /dev/null; then
  promtool check rules "$here/monitoring/alerts.yml" || fail=1
else
  python3 -c 'import sys, yaml; [yaml.safe_load(open(p)) for p in sys.argv[1:]]' \
    "$here"/monitoring/*.yml || fail=1
  echo "ok    monitoring YAML parses (promtool not installed: rules not type-checked)"
fi
if command -v amtool > /dev/null; then
  amtool check-config "$here/monitoring/alertmanager.yml" || fail=1
fi

if [ "$fail" != 0 ]; then echo "deploy/ checks FAILED" >&2; exit 1; fi
echo "deploy/ checks passed"
