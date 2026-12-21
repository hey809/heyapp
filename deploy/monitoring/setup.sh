#!/usr/bin/env bash
# One-time (and idempotent) setup for `docker compose --profile monitoring` and the /metrics endpoint.
#
#   sudo /opt/hey/deploy/monitoring/setup.sh [--webhook https://hooks.slack.com/services/…]
#
# 1. deploy/secrets/metrics-token: a random scrape token, owned root:10001, mode 0440 — readable by the server
#    (uid 10001) and Prometheus (runs as 65534 with group 10001), by nobody else. Never printed.
# 2. METRICS_TOKEN_FILE=/run/hey-secrets/metrics-token in deploy/.env, if no METRICS_TOKEN* line is there yet.
# 3. GRAFANA_ADMIN_PASSWORD in deploy/.env, if missing (not printed: read it from .env).
# 4. deploy/secrets/alert-webhook-url (from --webhook, or an empty placeholder you fill in later), mode 0440.
# 5. deploy/monitoring/generated/blackbox-targets.json: the public address to probe, from HEY_DOMAIN.
# 6. HEY_TEXTFILE_DIR for backup.sh's hey_backup.prom (created 0755).
#
# Then:  docker compose up -d hey && docker compose --profile monitoring up -d
# (or add COMPOSE_PROFILES=monitoring to .env so every plain `docker compose up -d` includes it).
set -euo pipefail
deploy="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
cd "$deploy"

webhook=""
if [ "${1:-}" = "--webhook" ]; then webhook="${2:?usage: setup.sh [--webhook <url>]}"; fi
[ -f .env ] || { echo "deploy/.env is missing: run python3 make_env.py first (deploy/README.md step 7)." >&2; exit 1; }

env_get() { sed -n "s/^$1=//p" .env | tail -1; }
env_add() {  # append KEY=VALUE unless KEY (or a commented-out KEY) is already there
  if ! grep -qE "^#? *$1=" .env; then printf '%s=%s\n' "$1" "$2" >> .env; echo "  .env: added $1"; fi
}
random() { python3 -c 'import secrets, sys; print(secrets.token_urlsafe(int(sys.argv[1])))' "$1"; }
secret_file() {  # $1 path, $2 content (only written when the file does not exist yet)
  if [ -d "$1" ]; then
    echo "$1 is a DIRECTORY (Docker made it because the file was missing when a container started)." >&2
    echo "Stop the monitoring containers, then: rmdir '$1' and run this again." >&2
    exit 1
  fi
  if [ ! -f "$1" ]; then
    (umask 077; printf '%s\n' "$2" > "$1")
    echo "  wrote $1"
  fi
  if [ "$(id -u)" = 0 ]; then chown 0:10001 "$1"; fi
  chmod 0440 "$1"
}

domain="$(env_get HEY_DOMAIN)"
[ -n "$domain" ] || { echo "HEY_DOMAIN is empty in deploy/.env." >&2; exit 1; }

echo "1/6 scrape token"
mkdir -p secrets
secret_file secrets/metrics-token "$(random 36)"

echo "2/6 server setting"
if ! grep -qE '^METRICS_TOKEN(_FILE)?=' .env; then env_add METRICS_TOKEN_FILE /run/hey-secrets/metrics-token; fi

echo "3/6 Grafana password"
if [ -z "$(env_get GRAFANA_ADMIN_PASSWORD)" ]; then
  sed -i '/^GRAFANA_ADMIN_PASSWORD=$/d' .env
  printf 'GRAFANA_ADMIN_PASSWORD=%s\n' "$(random 18)" >> .env
  echo "  .env: added GRAFANA_ADMIN_PASSWORD (Grafana user: admin). It applies at Grafana's FIRST start only."
fi

echo "4/6 alert webhook"
if [ -n "$webhook" ] && [ -f secrets/alert-webhook-url ]; then
  rm -f -- secrets/alert-webhook-url   # replaced below with the new URL
fi
secret_file secrets/alert-webhook-url "${webhook:-https://example.invalid/fill-in-your-webhook-url}"
if grep -q 'example.invalid' secrets/alert-webhook-url; then
  echo "  NOTE: no webhook yet — alerts are only visible at http://127.0.0.1:9093. Run again with --webhook <url>."
fi

echo "5/6 probe target"
mkdir -p monitoring/generated
printf '[{"targets": ["https://%s/api/health"], "labels": {"probe": "public"}}]\n' "$domain" > monitoring/generated/blackbox-targets.json
chmod 0644 monitoring/generated/blackbox-targets.json

echo "6/6 backup metrics directory"
textfile="$(env_get HEY_TEXTFILE_DIR)"
textfile="${textfile:-/var/lib/node_exporter/textfile_collector}"
mkdir -p "$textfile" && chmod 0755 "$textfile"

echo
echo "Done. Next:"
echo "  docker compose up -d hey                           # the server picks up METRICS_TOKEN_FILE"
echo "  docker compose --profile monitoring up -d          # Prometheus, Alertmanager, Grafana, exporters"
echo "  ssh -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 -L 9093:127.0.0.1:9093 root@<server>   # from your laptop"
echo "Then open http://127.0.0.1:3000 (dashboard 'Hey — production'), http://127.0.0.1:9090/targets (all UP)."
