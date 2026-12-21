#!/usr/bin/env bash
# A throwaway local Hey server for load tests: PostgreSQL database $LOAD_DB (default hey_do5) on port $LOAD_PORT
# (default 8205), DEMO_OTP on, data under $LOAD_DIR (default /tmp/do5). TEST ONLY — never for real people.
#
#   tools/load/serve.sh start      # starts uvicorn in the background, waits for /api/health, writes $LOAD_DIR/server.pid
#   tools/load/serve.sh stop
#   tools/load/serve.sh reset-db   # drop + recreate the database (server must be stopped)
#   tools/load/serve.sh env        # prints the DATABASE_URL / SECRET_KEY exports seed.py --mode db needs
#
# The server runs exactly like deploy/ runs it (server/Dockerfile CMD): one uvicorn process, no --workers, plain
# asyncio loop + h11 (requirements.txt has no uvloop/httptools), --ws-max-size 1 MiB. Extra uvicorn flags can be
# passed in $LOAD_UVICORN_ARGS (e.g. "--loop uvloop --http httptools" if they are installed).
# On the shared team machine, wrap load sessions in `flock -o /tmp/load.lock …` (-o: the server must not inherit
# the lock) and stop the server when you are done.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY="${LOAD_PYTHON:-/home/claude/venv/bin/python}"
DB="${LOAD_DB:-hey_do5}"
PORT="${LOAD_PORT:-8205}"
DIR="${LOAD_DIR:-/tmp/do5}"
PGURL="${LOAD_PG:-postgres:devpassword@localhost:5432}"
mkdir -p "$DIR"
# Several workers (docs/SCALING.md) must share the secret and the attachments folder: LOAD_SECRET_FILE, LOAD_DATA.
SECRET_FILE="${LOAD_SECRET_FILE:-$DIR/secret}"
DATA="${LOAD_DATA:-$DIR/data}"
[ -f "$SECRET_FILE" ] || "$PY" -c 'import secrets; print(secrets.token_urlsafe(48))' > "$SECRET_FILE"
SECRET="$(cat "$SECRET_FILE")"
DBURL="postgresql+asyncpg://$PGURL/$DB"

case "${1:-}" in
  env)
    echo "export DATABASE_URL='$DBURL' SECRET_KEY='$SECRET' HEY_ENV=development DATA_DIR='$DATA'"
    ;;
  start)
    if [ -f "$DIR/server.pid" ] && kill -0 "$(cat "$DIR/server.pid")" 2>/dev/null; then
      echo "already running: pid $(cat "$DIR/server.pid")"; exit 0
    fi
    mkdir -p "$DATA"
    cd "$REPO/server"
    if [ -n "${LOAD_PROFILE:-}" ]; then
      # the sampling profiler (tools/load/profile_server.py); its table lands in $DIR/profile.txt on stop
      CMD=("$PY" "$HERE/profile_server.py" --port "$PORT" --out "$DIR/profile.txt" --mode "${LOAD_PROFILE_MODE:-cprofile}")
    else
      # shellcheck disable=SC2206
      CMD=("$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning
           --ws-max-size 1048576 --timeout-graceful-shutdown 5 ${LOAD_UVICORN_ARGS:-})
    fi
    DATABASE_URL="$DBURL" SECRET_KEY="$SECRET" HEY_ENV=development DEMO_OTP=true DATA_DIR="$DATA" \
      nohup "${CMD[@]}" > "$DIR/server.log" 2>&1 < /dev/null &
    echo $! > "$DIR/server.pid"
    for _ in $(seq 1 90); do
      if curl -fsS "http://127.0.0.1:$PORT/api/health" > /dev/null 2>&1; then
        echo "server up: pid $(cat "$DIR/server.pid"), http://127.0.0.1:$PORT, db $DB"; exit 0
      fi
      kill -0 "$(cat "$DIR/server.pid")" 2>/dev/null || { echo "server died:"; tail -20 "$DIR/server.log"; exit 1; }
      sleep 1
    done
    echo "server did not answer /api/health in 90 s"; tail -20 "$DIR/server.log"; exit 1
    ;;
  stop)
    if [ -f "$DIR/server.pid" ]; then
      PID="$(cat "$DIR/server.pid")"
      kill "$PID" 2>/dev/null || true
      for _ in $(seq 1 60); do kill -0 "$PID" 2>/dev/null || break; sleep 0.5; done
      kill -9 "$PID" 2>/dev/null || true
      rm -f "$DIR/server.pid"
      echo "stopped $PID"
    fi
    ;;
  reset-db)
    PGPASSWORD="${PGURL#*:}"; PGPASSWORD="${PGPASSWORD%@*}"
    PGHOST="${PGURL#*@}"; PGHOST="${PGHOST%:*}"
    export PGPASSWORD
    psql -h "$PGHOST" -U postgres -qc "DROP DATABASE IF EXISTS \"$DB\" WITH (FORCE)"
    psql -h "$PGHOST" -U postgres -qc "CREATE DATABASE \"$DB\""
    rm -rf "$DATA"
    echo "database $DB recreated"
    ;;
  *)
    echo "usage: $0 start|stop|reset-db|env"; exit 2
    ;;
esac
