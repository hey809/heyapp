#!/bin/bash
# The reset tool against a REAL PostgreSQL. Usage:
#   verifytests/test_reset_postgres.sh postgresql+asyncpg://postgres:PASSWORD@127.0.0.1:5432/hey_reset_test [python]
# Use a THROW-AWAY database name: everything in it is deleted. Exits 0 when every check passed.
set -euo pipefail
URL="$1"; PY="${2:-python3}"
cd "$(dirname "$0")/.."
DATA="$(mktemp -d)"
export DATABASE_URL="$URL" DATA_DIR="$DATA" SECRET_KEY="reset-test-secret-0123456789-0123456789" VERIFY_KEY="dGVzdC1vbmx5LXZlcmlmeS1rZXktMzItYnl0ZXMhISE="
count() { "$PY" - "$1" <<'PY'
import asyncio, sys
from sqlalchemy import text
from app.db import engine
async def go():
    async with engine.connect() as c:
        print((await c.execute(text(sys.argv[1]))).scalar_one())
    await engine.dispose()
asyncio.run(go())
PY
}
"$PY" - <<'PY'
import asyncio
from sqlalchemy import text
from app.db import init_db, SessionLocal, engine
from app.models import User, VerifyState, Message
async def go():
    await init_db()   # creates the database itself if it is missing
    async with SessionLocal() as s:
        a, b = User(phone="+10000000091", name="Gone Soon"), User(phone="+10000000092", name="Also Gone")
        s.add_all([a, b]); await s.flush()
        s.add(VerifyState(user_id=a.id, face_status="passed", id_status="none", face_template="v1.x"))
        s.add(Message(sender_id=a.id, recipient_id=b.id, kind="text"))
        await s.execute(text("CREATE TABLE leftover_from_an_old_version (x int)"))
        await s.commit()
    await engine.dispose()
asyncio.run(go())
PY
mkdir -p "$DATA/attachments" "$DATA/verify"; echo avatar > "$DATA/attachments/abc"; echo sealed > "$DATA/verify/r1.bin"
[ "$(count 'select count(*) from users')" = 2 ] || { echo "FAIL seed"; exit 1; }
"$PY" -m app.tools.reset_db > /dev/null && { echo "FAIL: ran without the flag"; exit 1; } || true
[ "$(count 'select count(*) from users')" = 2 ] || { echo "FAIL: changed without the flag"; exit 1; }
# a second connection stands in for the running server: the tool must refuse
"$PY" - <<'PY' &
import asyncio, os
from sqlalchemy.engine import make_url
import asyncpg
async def go():
    u = make_url(os.environ["DATABASE_URL"])
    c = await asyncpg.connect(user=u.username, password=u.password, host=u.host, port=u.port, database=u.database)
    await asyncio.sleep(6); await c.close()
asyncio.run(go())
PY
sleep 2
if "$PY" -m app.tools.reset_db --yes-delete-everything > "$DATA/../refuse.$$" 2>&1; then echo "FAIL: did not refuse while another connection was open"; exit 1; fi
grep -q "still running" "$DATA/../refuse.$$" || { echo "FAIL: wrong refusal message"; cat "$DATA/../refuse.$$"; exit 1; }
rm -f "$DATA/../refuse.$$"
[ "$(count 'select count(*) from users')" = 2 ] || { echo "FAIL: changed although refused"; exit 1; }
wait
"$PY" -m app.tools.reset_db --yes-delete-everything
[ "$(count 'select count(*) from users')" = 0 ] || { echo "FAIL users"; exit 1; }
[ "$(count 'select count(*) from verify_state')" = 0 ] || { echo "FAIL verify_state"; exit 1; }
[ "$(count "select count(*) from information_schema.tables where table_schema='public' and table_name='leftover_from_an_old_version'")" = 0 ] || { echo "FAIL leftover table"; exit 1; }
N=$(count "select count(*) from information_schema.tables where table_schema='public'")
[ "$N" -ge 20 ] || { echo "FAIL: only $N tables recreated"; exit 1; }
[ ! -e "$DATA/attachments/abc" ] && [ ! -e "$DATA/verify" ] && [ -d "$DATA/attachments" ] || { echo "FAIL files"; exit 1; }
"$PY" -m app.tools.reset_db --yes-delete-everything > /dev/null   # again, on the empty database
echo "OK: reset on PostgreSQL verified ($N empty tables recreated, files deleted, refusal while connected works)"
