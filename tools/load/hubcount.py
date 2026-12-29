#!/usr/bin/env python3
"""Realtime hub cost table (night 5, C6): what ONE event costs when it goes to many sockets, counted, not timed.

The app runs inside this process (Starlette TestClient: real HTTP and WebSocket routes, real hub) against a PostgreSQL
TEST database that this tool creates and drops (default n5_c6_bench). The "other people's sockets" are real Starlette
WebSocket objects whose ASGI `send` counts frames and bytes instead of writing to a network, so everything above the
transport is the production code path. Counted per scenario:

  sql      SQL statements
  encodes  json.dumps calls on an event (a dict with "type")
  builds   group/direct message events built (model -> dict)
  frames   WebSocket frames handed to the transport, and their bytes
  tasks    asyncio tasks created
  cpu ms   time.process_time() of this process, median of --repeat (only good for before/after on the same rig)

Scenarios:
  A  a person with --contacts contacts signs in (first socket) and leaves, with all / none of the contacts online
  B  one message to a --group member group, with all / none of the members online
  C  Hub.send_many of one small event to --contacts people, all / none online (no database)

    python tools/load/hubcount.py --pg postgres:devpassword@localhost:5432 --db n5_c6_bench

TEST TOOL: it drops and recreates --db. Never point it at a database you care about.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pg", default="postgres:devpassword@localhost:5432")
    ap.add_argument("--db", default="n5_c6_bench")
    ap.add_argument("--contacts", type=int, default=500)
    ap.add_argument("--group", type=int, default=250)
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--json", default="", help="also write the rows to this file")
    args = ap.parse_args()
    if not any(w in args.db for w in ("load", "test", "bench")):
        raise SystemExit("refusing: --db must look like a test database name")

    import asyncpg  # noqa: PLC0415

    user, rest = args.pg.split(":", 1)
    password, hostport = rest.split("@", 1)
    host, port = hostport.split(":")

    async def recreate() -> None:
        admin = await asyncpg.connect(user=user, password=password, host=host, port=int(port), database="postgres")
        await admin.execute(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)')
        await admin.execute(f'CREATE DATABASE "{args.db}"')
        await admin.close()

    asyncio.run(recreate())
    os.environ.update(DATABASE_URL=f"postgresql+asyncpg://{args.pg}/{args.db}", HEY_ENV="development",
                      SECRET_KEY=os.environ.get("SECRET_KEY") or "hubcount-" + "x" * 40,
                      DATA_DIR=f"/tmp/n5/C6/hubcount-{os.getpid()}", DEMO_OTP="true")
    for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SID", "REDIS_URL"):
        os.environ[k] = ""
    sys.path.insert(0, str(REPO / "server"))
    sys.path.insert(0, str(HERE))

    import heyload as hl  # noqa: PLC0415
    import seed as seedmod  # noqa: PLC0415

    n = max(args.contacts + 1, args.group)
    users = seedmod.make_users(n, 6, "hc")
    edges = [(0, j) for j in range(1, args.contacts + 1)]  # a star: user 0 has --contacts contacts
    ns = argparse.Namespace(i_know_this_is_a_test_database=True)
    groups, _ = asyncio.run(seedmod.seed_db(ns, users, edges, [list(range(args.group))]))
    gid = next(iter(groups))
    me = users[0]

    from sqlalchemy import event  # noqa: PLC0415
    from starlette.testclient import TestClient  # noqa: PLC0415
    from starlette.websockets import WebSocket, WebSocketState  # noqa: PLC0415

    from app.db import engine  # noqa: PLC0415
    from app.main import app  # noqa: PLC0415
    from app.realtime import hub  # noqa: PLC0415
    from app.routers import groups as groups_mod  # noqa: PLC0415

    c = {"sql": 0, "encodes": 0, "builds": 0, "frames": 0, "bytes": 0, "tasks": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _stmt(*_a, **_k):
        c["sql"] += 1

    real_dumps = json.dumps

    def counting_dumps(obj, *a, **k):
        if isinstance(obj, dict) and "type" in obj:
            c["encodes"] += 1
        return real_dumps(obj, *a, **k)

    json.dumps = counting_dumps
    real_msg_out = groups_mod._msg_out

    def counting_msg_out(*a, **k):
        c["builds"] += 1
        return real_msg_out(*a, **k)

    groups_mod._msg_out = counting_msg_out

    def standin() -> WebSocket:
        async def receive():
            await asyncio.Event().wait()

        async def send(message):
            c["frames"] += 1
            c["bytes"] += len(message.get("text") or message.get("bytes") or b"")

        ws = WebSocket({"type": "websocket", "path": "/api/ws", "headers": [], "query_string": b"", "subprotocols": [],
                        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80), "scheme": "ws", "root_path": ""}, receive, send)
        ws.client_state = ws.application_state = WebSocketState.CONNECTED
        return ws

    rows: list[dict] = []

    def reset() -> None:
        for k in c:
            c[k] = 0

    def wait(cond, what: str, timeout: float = 20.0) -> None:
        end = time.monotonic() + timeout
        while not cond():
            if time.monotonic() > end:
                raise SystemExit(f"timed out waiting for {what}: {c}")
            time.sleep(0.002)

    def record(name: str, cpus: list[float], snap: dict) -> None:
        rows.append({"scenario": name, **snap, "cpu_ms": round(statistics.median(cpus), 2)})

    with TestClient(app) as client:
        async def install() -> None:
            loop = asyncio.get_running_loop()

            def factory(loop_, coro, **kw):
                c["tasks"] += 1
                return asyncio.Task(coro, loop=loop_, **kw)

            loop.set_task_factory(factory)

        client.portal.call(install)
        online: dict[str, WebSocket] = {}

        async def bring_online(ids) -> None:
            for uid in ids:
                if uid not in online:
                    online[uid] = ws = standin()
                    await hub.add(uid, ws, uid)  # the seeded phone's device id is the user id

        async def all_offline() -> None:
            for uid, ws in list(online.items()):
                await hub.remove(uid, ws)
            online.clear()

        H = {"Authorization": f"Bearer {me.token}"}
        contacts = [u.id for u in users[1:args.contacts + 1]]
        members = [u.id for u in users[:args.group]]

        # ---- A: a person with many contacts signs in, then leaves ----------------------------------------------------
        for label, ids in (("all online", contacts), ("none online", [])):
            client.portal.call(all_offline)
            client.portal.call(bring_online, ids)
            on_cpu, off_cpu, on_snap, off_snap = [], [], {}, {}
            for _ in range(args.repeat):
                reset()
                t = time.process_time()
                with client.websocket_connect(f"/api/ws?token={me.token}") as ws:
                    ws.send_json({"type": "ping"})
                    assert ws.receive_json() == {"type": "pong"}  # the handler is past the "came online" work
                    wait(lambda: c["frames"] >= len(ids), "the online presence events")
                    on_cpu.append((time.process_time() - t) * 1000)
                    on_snap = dict(c)
                    reset()
                    t = time.process_time()
                wait(lambda: not hub.is_online(me.id) and c["frames"] >= len(ids) and c["sql"] >= 1, "the offline presence events")
                time.sleep(0.05)  # let the handler's last statements finish
                off_cpu.append((time.process_time() - t) * 1000)
                off_snap = dict(c)
            record(f"A sign-in, {args.contacts} contacts, {label}", on_cpu, on_snap)
            record(f"A leave,   {args.contacts} contacts, {label}", off_cpu, off_snap)

        # ---- B: one message to a big group ---------------------------------------------------------------------------
        r = client.get(f"/api/groups/{gid}/keys", headers=H)
        assert r.status_code == 200, r.text
        gdevs = [d for bundle in r.json() for d in hl.certified_devices(bundle)]
        keys = me.keys()

        def group_body() -> dict:
            env = hl.seal_for(b'{"v":1,"t":"text","text":"q","g":"%s"}' % gid.encode(), keys, me.id, gdevs)
            return {"kind": "text", "envelopes": env, "client_id": os.urandom(8).hex()}

        for label, ids in (("all online", members), ("none online", [])):
            client.portal.call(all_offline)
            client.portal.call(bring_online, ids)
            cpus, snap = [], {}
            for _ in range(args.repeat):
                body = group_body()  # sealing is client work, outside the count
                reset()
                t = time.process_time()
                r = client.post(f"/api/groups/{gid}/messages", json=body, headers=H)
                cpus.append((time.process_time() - t) * 1000)
                assert r.status_code in (200, 201), r.text
                wait(lambda: c["frames"] >= len(ids), "the group_message events")
                snap = dict(c)
            record(f"B group message, {args.group} members, {label}", cpus, snap)

        # ---- C: the hub alone: one small event to many people --------------------------------------------------------
        ev = {"type": "presence", "user": me.id, "online": True}

        async def send_many_once() -> None:
            await hub.send_many(contacts, ev)

        for label, ids in (("all online", contacts), ("none online", [])):
            client.portal.call(all_offline)
            client.portal.call(bring_online, ids)
            cpus, snap = [], {}
            for _ in range(max(args.repeat, 20)):
                reset()
                t = time.process_time()
                client.portal.call(send_many_once)
                cpus.append((time.process_time() - t) * 1000)
                wait(lambda: c["frames"] >= len(ids), "the events")
                snap = dict(c)
            record(f"C send_many, {args.contacts} people, {label}", cpus, snap)
        client.portal.call(all_offline)
        client.portal.call(engine.dispose)  # its connections belong to this loop

    json.dumps = real_dumps
    groups_mod._msg_out = real_msg_out
    load = os.getloadavg()
    print(f"\nload average {load[0]:.2f} {load[1]:.2f} {load[2]:.2f}   python {sys.version.split()[0]}   "
          f"contacts {args.contacts}   group {args.group}   repeat {args.repeat}")
    head = f"{'scenario':<48} {'sql':>5} {'encodes':>8} {'builds':>7} {'frames':>7} {'bytes':>8} {'tasks':>6} {'cpu ms':>8}"
    print(head)
    print("-" * len(head))
    for r_ in rows:
        print(f"{r_['scenario']:<48} {r_['sql']:>5} {r_['encodes']:>8} {r_['builds']:>7} {r_['frames']:>7} {r_['bytes']:>8} "
              f"{r_['tasks']:>6} {r_['cpu_ms']:>8}")
    if args.json:
        Path(args.json).write_text(real_dumps({"load": load, "rows": rows}, indent=1))

    async def drop() -> None:
        admin = await asyncpg.connect(user=user, password=password, host=host, port=int(port), database="postgres")
        await admin.execute(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)')
        await admin.close()

    asyncio.run(drop())
    return 0


if __name__ == "__main__":
    sys.exit(main())
