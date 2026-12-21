#!/usr/bin/env python3
"""Per-endpoint cost table: SQL statements, pool checkouts (= pre-ping round trips), transactions, and server CPU
time per request — measured in-process, one request at a time, so there is no queueing and no contention noise.

The app runs inside this process (httpx ASGITransport) against a PostgreSQL TEST database that this tool creates and
drops (default hey_do5q). Users, keys, connections and groups come from seed.py's test-only database seeder. CPU is
time.process_time() around each request (this process only; PostgreSQL's own CPU is not included), median of
--repeat calls. WebSocket fan-out is included where an endpoint pushes events, but no sockets are open here, so it is
the "nobody online" cost (see run.py for fan-out under load).

    python tools/load/querycount.py --pg postgres:devpassword@localhost:5432 --db hey_do5q

TEST TOOL: it drops and recreates --db. Never point it at a database you care about.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


async def amain(args) -> int:
    import asyncpg  # noqa: PLC0415

    user, rest = args.pg.split(":", 1)
    password, hostport = rest.split("@", 1)
    host, port = hostport.split(":")
    if not any(w in args.db for w in ("load", "test", "do5", "bench")):
        raise SystemExit("refusing: --db must look like a test database name")
    admin = await asyncpg.connect(user=user, password=password, host=host, port=int(port), database="postgres")
    await admin.execute(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)')
    await admin.execute(f'CREATE DATABASE "{args.db}"')
    await admin.close()
    os.environ.update(DATABASE_URL=f"postgresql+asyncpg://{args.pg}/{args.db}", HEY_ENV="development",
                      SECRET_KEY=os.environ.get("SECRET_KEY") or "querycount-" + "x" * 40,
                      DATA_DIR=f"/tmp/do5q-{os.getpid()}")
    sys.path.insert(0, str(REPO / "server"))
    sys.path.insert(0, str(HERE))
    import httpx  # noqa: PLC0415
    from sqlalchemy import event  # noqa: PLC0415

    import heyload as hl  # noqa: PLC0415
    import seed as seedmod  # noqa: PLC0415

    ns = argparse.Namespace(i_know_this_is_a_test_database=True)
    users = seedmod.make_users(args.users, 7, "q")
    edges = hl.ring_graph(args.users, args.contacts)
    groups_idx = hl.ring_groups(args.users, args.contacts, 3) + [list(range(50))]  # last: a 50-member group
    groups, _ = await seedmod.seed_db(ns, users, edges, groups_idx)
    for i, j in edges:
        users[i].contacts.append(users[j].id)
        users[j].contacts.append(users[i].id)
    for gid, members in groups.items():
        for m in members:
            next(u for u in users if u.id == m).groups.append(gid)

    from app.db import engine, init_db  # noqa: PLC0415
    from app.main import app  # noqa: PLC0415

    await init_db()
    counts = {"stmt": 0, "checkout": 0, "begin": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _stmt(*_a, **_k):
        counts["stmt"] += 1

    @event.listens_for(engine.sync_engine.pool, "checkout")
    def _co(*_a, **_k):
        counts["checkout"] += 1

    @event.listens_for(engine.sync_engine, "begin")
    def _begin(*_a, **_k):
        counts["begin"] += 1

    a, b = users[0], next(u for u in users if u.id == users[0].contacts[0])
    gid = a.groups[0]
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 50000)), base_url="http://test")
    rows = []

    async def measure(name: str, method: str, path: str, who=None, body_fn=None, files_fn=None, repeat=None):
        who = who or a
        cpu, stmts, cos, begins, status = [], [], [], [], None
        for _ in range(repeat or args.repeat):
            kw = {}
            if body_fn:
                kw["json"] = await body_fn() if asyncio.iscoroutinefunction(body_fn) else body_fn()
            if files_fn:
                kw.update(files_fn())
            for k in counts:
                counts[k] = 0
            t = time.process_time()
            r = await client.request(method, path, headers={"Authorization": f"Bearer {who.token}"}, **kw)
            cpu.append((time.process_time() - t) * 1000)
            stmts.append(counts["stmt"])
            cos.append(counts["checkout"])
            begins.append(counts["begin"])
            status = r.status_code
            if r.status_code >= 400:
                print(f"  {name}: HTTP {r.status_code} {r.text[:200]}")
                break
        rows.append((name, status, statistics.median(stmts), statistics.median(cos), statistics.median(begins), statistics.median(cpu)))

    # Sealing is client work: done once per body outside the timed request.
    keys_a = a.keys()
    devs = {}

    async def bundle(uid):
        if uid not in devs:
            r = await client.get(f"/api/keys/{uid}", headers={"Authorization": f"Bearer {a.token}"})
            devs[uid] = hl.certified_devices(r.json())
        return devs[uid]

    await bundle(b.id)
    await bundle(a.id)
    gr = await client.get(f"/api/groups/{gid}/keys", headers={"Authorization": f"Bearer {a.token}"})
    gdevs = [d for bnd in gr.json() for d in hl.certified_devices(bnd)]

    def direct_body():
        env = hl.seal_for(b'{"v":1,"t":"text","text":"q","to":"%s"}' % b.id.encode(), keys_a, a.id, devs[b.id] + devs[a.id])
        return {"to": b.id, "kind": "text", "envelopes": env, "client_id": os.urandom(8).hex()}

    def group_body():
        env = hl.seal_for(b'{"v":1,"t":"text","text":"q","g":"%s"}' % gid.encode(), keys_a, a.id, gdevs)
        return {"kind": "text", "envelopes": env, "client_id": os.urandom(8).hex()}

    await measure("GET /api/health (no auth, 1 query)", "GET", "/api/health")
    await measure("GET /api/me", "GET", "/api/me")
    await measure("GET /api/conversations (8 contacts)", "GET", "/api/conversations")
    await measure("GET /api/requests", "GET", "/api/requests")
    await measure("GET /api/calls", "GET", "/api/calls")
    await measure(f"GET /api/groups ({len(a.groups)} groups)", "GET", "/api/groups")
    await measure("GET /api/me/sos", "GET", "/api/me/sos")
    await measure("GET /api/calls/active", "GET", "/api/calls/active")
    await measure("GET /api/people?limit=30", "GET", "/api/people?limit=30")
    await measure("GET /api/people?q=…", "GET", "/api/people?q=load+user+5&limit=20")
    await measure("GET /api/keys/{user}", "GET", f"/api/keys/{b.id}")
    await measure("POST /api/messages (text, 2 envelopes)", "POST", "/api/messages", body_fn=direct_body)
    await measure("GET /api/messages/{user} (limit 50)", "GET", f"/api/messages/{a.id}?limit=50", who=b)
    await measure("POST /api/messages/read", "POST", "/api/messages/read", who=b,
                  body_fn=lambda: {"with_user": a.id, "up_to": 2**31 - 1})
    await measure(f"GET /api/groups/{{g}}/keys ({args.contacts + 1} members)", "GET", f"/api/groups/{gid}/keys")
    await measure(f"POST /api/groups/{{g}}/messages ({len(gdevs)} envelopes)", "POST", f"/api/groups/{gid}/messages", body_fn=group_body)
    await measure("GET /api/groups/{g}/messages (limit 50)", "GET", f"/api/groups/{gid}/messages?limit=50")
    await measure("POST /api/groups/{g}/read", "POST", f"/api/groups/{gid}/read?up_to=1")
    big = list(groups)[-1]
    br = await client.get(f"/api/groups/{big}/keys", headers={"Authorization": f"Bearer {a.token}"})
    bdevs = [d for bnd in br.json() for d in hl.certified_devices(bnd)]

    def big_body():
        env = hl.seal_for(b'{"v":1,"t":"text","text":"q","g":"%s"}' % big.encode(), keys_a, a.id, bdevs)
        return {"kind": "text", "envelopes": env, "client_id": os.urandom(8).hex()}

    await measure("GET /api/groups/{g}/keys (50 members)", "GET", f"/api/groups/{big}/keys")
    await measure(f"POST /api/groups/{{g}}/messages ({len(bdevs)} envelopes)", "POST", f"/api/groups/{big}/messages", body_fn=big_body)
    await measure("GET /api/groups/{g}/messages (50 members, limit 50)", "GET", f"/api/groups/{big}/messages?limit=50")
    await measure("POST /api/attachments (60 KB)", "POST", "/api/attachments",
                  files_fn=lambda: {"files": {"file": ("p.bin", os.urandom(60_000), "application/octet-stream")},
                                    "data": {"to": b.id, "kind": "image"}})

    # GET /api/groups grows with the number of groups: put user 0 into more groups and measure again.
    from app.db import SessionLocal  # noqa: PLC0415
    from app.models import Group, GroupMember, GroupMessage  # noqa: PLC0415

    for extra in (20, 50):
        async with SessionLocal() as s:
            have = len(a.groups)
            for n in range(extra - have):
                g = Group(name=f"extra {n}", kind="group", created_by=a.id)
                s.add(g)
                await s.flush()
                s.add(GroupMember(group_id=g.id, user_id=a.id, role="admin"))
                s.add(GroupMessage(group_id=g.id, sender_id=None, kind="system", text="made"))
                a.groups.append(g.id)
            await s.commit()
        await measure(f"GET /api/groups ({len(a.groups)} groups)", "GET", "/api/groups")

    await client.aclose()
    await engine.dispose()
    print(f"\n{'endpoint':52s} {'HTTP':>4s} {'SQL':>5s} {'conn':>5s} {'txn':>4s} {'CPU ms':>7s}")
    for name, st, s_, c_, b_, cpu in rows:
        print(f"{name:52s} {st:4d} {s_:5.0f} {c_:5.0f} {b_:4.0f} {cpu:7.2f}")
    print("\nSQL = statements through SQLAlchemy; conn = pool checkouts (each one also costs a pre-ping round trip);"
          "\ntxn = transactions begun; CPU = this process, median of", args.repeat)
    if not args.keep:
        admin = await asyncpg.connect(user=user, password=password, host=host, port=int(port), database="postgres")
        await admin.execute(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)')
        await admin.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pg", default="postgres:devpassword@localhost:5432")
    ap.add_argument("--db", default="hey_do5q")
    ap.add_argument("--users", type=int, default=60)
    ap.add_argument("--contacts", type=int, default=8)
    ap.add_argument("--repeat", type=int, default=15)
    ap.add_argument("--keep", action="store_true")
    return asyncio.run(amain(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
