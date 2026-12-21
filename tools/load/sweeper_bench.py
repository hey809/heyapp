#!/usr/bin/env python3
"""How long does one sweeper pass (app/lifecycle.py sweep_once, every 30 s) take on a BIG database, and which of its
statements scan whole tables?

Creates a throwaway PostgreSQL database (default hey_do5big), lets the app create its schema, then multiplies one
template row per table with INSERT … SELECT generate_series (fast, no Python per row): --users users, as many calls
and attachments (all finished/sent, like a mature server), --messages 1:1 messages, group messages, and verify_state
rows for 10 % of the users. Then it runs sweep_once() a few times with a timer on every SQL statement, and EXPLAINs
the slow ones. Drops the database afterwards unless --keep.

    python tools/load/sweeper_bench.py --users 300000 --messages 1000000

TEST TOOL: drops and recreates --db.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


async def clone(conn, table: str, n: int, overrides: dict[str, str], source: str = "generate_series(1, $1) AS g(i)") -> None:
    """Insert n copies of the table's first row, with `overrides` (column -> SQL expression using g.i)."""
    cols = [r["column_name"] for r in await conn.fetch(
        "SELECT column_name FROM information_schema.columns WHERE table_name = $1 ORDER BY ordinal_position", table)]
    sel = ", ".join(overrides.get(c, f"t.{c}") for c in cols)
    collist = ", ".join(cols)
    sql = f"INSERT INTO {table} ({collist}) SELECT {sel} FROM (SELECT * FROM {table} LIMIT 1) t, {source}"
    t = time.perf_counter()
    if "$1" in source:
        await conn.execute(sql, n)
    else:
        await conn.execute(sql)
    print(f"  {table}: +{n} rows in {time.perf_counter() - t:.1f}s", flush=True)


async def amain(args) -> int:
    import asyncpg  # noqa: PLC0415

    if not any(w in args.db for w in ("load", "test", "do5", "bench")):
        raise SystemExit("refusing: --db must look like a test database name")
    dsn_admin = f"postgresql://{args.pg}/postgres"
    admin = await asyncpg.connect(dsn_admin)
    await admin.execute(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)')
    await admin.execute(f'CREATE DATABASE "{args.db}"')
    await admin.close()
    os.environ.update(DATABASE_URL=f"postgresql+asyncpg://{args.pg}/{args.db}", HEY_ENV="development",
                      SECRET_KEY="sweeper-bench-" + "x" * 40, DATA_DIR=f"/tmp/do5big-{os.getpid()}")
    sys.path.insert(0, str(REPO / "server"))
    sys.path.insert(0, str(HERE))
    import seed as seedmod  # noqa: PLC0415

    import heyload as hl  # noqa: PLC0415

    # a few real rows (users, devices, connections, groups) as templates
    ns = argparse.Namespace(i_know_this_is_a_test_database=True)
    users = seedmod.make_users(12, 3, "t")
    await seedmod.seed_db(ns, users, hl.ring_graph(12, 4), hl.ring_groups(12, 4, 3))
    from datetime import timedelta  # noqa: PLC0415

    from app.db import SessionLocal, engine, utcnow  # noqa: PLC0415
    from app.models import Attachment, Call, GroupMessage, Message, VerifyState  # noqa: PLC0415

    gid = None
    async with SessionLocal() as s:
        a, b = users[0].id, users[1].id
        att = Attachment(owner_id=a, recipient_id=b, size=50_000, used=True, purpose="message")
        s.add(att)
        s.add(Call(caller_id=a, callee_id=b, kind="audio", status="ended", created_at=utcnow() - timedelta(days=3)))
        s.add(Message(sender_id=a, recipient_id=b, kind="text", created_at=utcnow() - timedelta(days=2)))
        from app.models import Group  # noqa: PLC0415
        from sqlalchemy import select  # noqa: PLC0415

        gid = (await s.execute(select(Group.id).limit(1))).scalar_one()
        s.add(GroupMessage(group_id=gid, sender_id=a, kind="text", created_at=utcnow() - timedelta(days=2)))
        s.add(VerifyState(user_id=a))
        await s.commit()
    raw = await asyncpg.connect(f"postgresql://{args.pg}/{args.db}")
    print("filling:", flush=True)
    t0 = time.perf_counter()
    await clone(raw, "users", args.users, {"id": "md5('u' || g.i)", "phone": "'+1555' || lpad(g.i::text, 9, '0')",
                                            "username": "'bu' || g.i", "alias_code": "NULL", "name": "'Bench ' || g.i"})
    await clone(raw, "calls", args.users, {"id": "md5('c' || g.i)"})
    await clone(raw, "attachments", args.users, {"id": "md5('a' || g.i)"})
    await clone(raw, "messages", args.messages, {"id": "nextval('messages_id_seq')", "attachment_id": "NULL", "client_id": "NULL"})
    await clone(raw, "group_messages", args.messages // 3, {"id": "nextval('group_messages_id_seq')", "attachment_id": "NULL", "client_id": "NULL"})
    await clone(raw, "verify_state", args.users // 10, {"user_id": "u.id"},
                source=f"(SELECT id FROM users WHERE id NOT IN (SELECT user_id FROM verify_state) ORDER BY id LIMIT {args.users // 10}) u")
    await raw.execute("ANALYZE")
    print(f"filled in {time.perf_counter() - t0:.0f}s", flush=True)

    from sqlalchemy import event  # noqa: PLC0415

    from app import lifecycle  # noqa: PLC0415

    timings: dict[str, list[float]] = defaultdict(list)

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _b(conn, cursor, statement, params, context, executemany):
        conn.info["t"] = time.perf_counter()

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def _a(conn, cursor, statement, params, context, executemany):
        timings[" ".join(statement.split())].append((time.perf_counter() - conn.info.get("t", time.perf_counter())) * 1000)

    passes = []
    for _ in range(args.passes):
        lifecycle._last_orphan_pass = None  # include the 5-minute orphan pass every time
        t = time.perf_counter()
        await lifecycle.sweep_once()
        passes.append((time.perf_counter() - t) * 1000)
    print(f"\nsweep_once on {args.users} users / {args.messages} messages: "
          f"median {statistics.median(passes):.0f} ms, all {[round(p) for p in passes]}")
    print("\nslowest statements (median ms per pass):")
    worst = sorted(timings.items(), key=lambda kv: -statistics.median(kv[1]))[:8]
    for stmt, ms in worst:
        print(f"  {statistics.median(ms):8.1f} ms  ×{len(ms) // args.passes}/pass  {stmt[:180]}")
    print("\nplans of the slowest three:")
    for stmt, _ in worst[:3]:
        if "$" in stmt or "%(" in stmt:
            # parameters: EXPLAIN without values isn't possible generically; show the statement only
            pass
        try:
            q = stmt
            import re  # noqa: PLC0415

            q = re.sub(r"\$\d+(::[A-Z ]+(\([^)]*\))?)?", "now()", q) if "$" in q else q
            plan = await raw.fetch("EXPLAIN " + q)
            print("  " + stmt[:120])
            for r in plan[:6]:
                print("     ", r[0])
        except Exception as e:  # noqa: BLE001
            print(f"  (no plan: {type(e).__name__}: {str(e)[:100]})")
    sizes = await raw.fetch("SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY n_live_tup DESC LIMIT 6")
    print("\nrows:", {r["relname"]: r["n_live_tup"] for r in sizes})
    await raw.close()
    await engine.dispose()
    if not args.keep:
        admin = await asyncpg.connect(dsn_admin)
        await admin.execute(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)')
        await admin.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pg", default="postgres:devpassword@localhost:5432")
    ap.add_argument("--db", default="hey_do5big")
    ap.add_argument("--users", type=int, default=300_000)
    ap.add_argument("--messages", type=int, default=1_000_000)
    ap.add_argument("--passes", type=int, default=3)
    ap.add_argument("--keep", action="store_true")
    return asyncio.run(amain(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
