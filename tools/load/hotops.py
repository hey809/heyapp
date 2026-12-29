#!/usr/bin/env python3
"""The hot-operations baseline: message history for a seed.py database, and one cost table for the hottest requests.

    history   Adds what seed.py leaves out, with bulk SQL (seconds, not minutes): one "heavy" person (user 0) with
              --heavy-chats chats, a deep chat of --deep messages between user 0 and user 1, --per-chat messages in
              every 1:1 chat, --per-group messages in every group (--per-big-group in groups of 50), two envelopes
              per 1:1 message and one per member per group message, one unread message per chat, then ANALYZE.
              Envelope fields have the sizes of a real sealed text (made once with the real protocol code); the
              server never opens them, so every row repeats the same bytes with its own nonce.
    measure   Runs each hot request in-process (httpx ASGITransport, like querycount.py), one at a time, against the
              seeded database, and prints: SQL statements, wall-clock ms (median and p95), CPU ms of this process
              (PostgreSQL's own CPU is not in it) and response bytes. No sockets are open, so pushes cost the
              "nobody online" price. Sends and read receipts write a few rows; nothing is dropped.

Both need the SAME environment as seed.py --mode db: DATABASE_URL, SECRET_KEY, HEY_ENV=development, DATA_DIR.
TEST TOOL: never point it at a database with real people in it.

    python tools/load/hotops.py history --seed /tmp/n5/XX/seed.json
    python tools/load/hotops.py measure --seed /tmp/n5/XX/seed.json --json /tmp/n5/XX/hotops.json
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
sys.path.insert(0, str(REPO / "server"))
sys.path.insert(0, str(HERE))


def _need_env() -> None:
    for k in ("DATABASE_URL", "SECRET_KEY"):
        if not os.environ.get(k):
            sys.exit(f"{k} is not set: use the same environment as seed.py --mode db")
    if os.environ.get("HEY_ENV", "development").strip().lower() == "production":
        sys.exit("refusing: HEY_ENV=production")
    from sqlalchemy.engine import make_url  # noqa: PLC0415

    u = make_url(os.environ["DATABASE_URL"])
    if (u.host or "localhost") not in ("localhost", "127.0.0.1", "::1"):
        sys.exit(f"refusing: database host {u.host!r} is not local")


# ---- history -------------------------------------------------------------------------------------------------------

async def history(args) -> int:
    _need_env()
    from sqlalchemy import text  # noqa: PLC0415

    import heyload as hl  # noqa: PLC0415
    from app.db import SessionLocal, engine, init_db  # noqa: PLC0415
    from app.services import connect, get_connection  # noqa: PLC0415

    _meta, users, _groups = hl.load_seed(args.seed)
    await init_db()
    t0 = time.perf_counter()
    async with SessionLocal() as s:
        have = (await s.execute(text("SELECT count(*) FROM messages"))).scalar_one()
        if have > 1000 and not args.force:
            sys.exit(f"refusing: this database already has {have} messages (history was run before); --force adds more")
        heavy, deep_peer = users[0], users[1]
        added = 0
        for u in users[1:args.heavy_chats + 1]:
            if await get_connection(s, heavy.id, u.id) is None:
                await connect(s, heavy.id, u.id, via="search")
                added += 1
        await s.commit()
        print(f"heavy user {heavy.username}: +{added} connections ({time.perf_counter() - t0:.1f}s)", flush=True)

        # One real sealed text gives the field sizes; the nonce differs per row.
        k = heavy.keys()
        dev = {"device_id": deep_peer.id, "spk_pk": hl.proto.b64u(deep_peer.keys().spk_pk), "spk_id": 1,
               "_idx": hl.sodium.crypto_sign_ed25519_pk_to_curve25519(deep_peer.keys().sign_pk)}
        plain = ('{"v":1,"t":"text","text":"See you at the station at half past six, bring the tickets","to":"%s"}' % deep_peer.id).encode()
        env = hl.seal_for(plain, k, heavy.id, [dev])[0]
        p = {"eph": env["eph"], "ct": env["c"], "per": args.per_chat, "deep": args.deep, "a": heavy.id,
             "b": deep_peer.id, "gper": args.per_group, "big": args.per_big_group}

        t = time.perf_counter()
        await s.execute(text(
            "INSERT INTO messages (sender_id, recipient_id, kind, created_at, read_at, client_id) "
            "SELECT CASE WHEN n % 2 = 1 THEN :a ELSE :b END, CASE WHEN n % 2 = 1 THEN :b ELSE :a END, 'text', "
            "now() - make_interval(secs => (:deep - n) * 30 + 7200), now() - make_interval(secs => (:deep - n) * 30 + 7100), "
            "'d' || n FROM generate_series(1, :deep) AS g(n) ORDER BY n"), p)
        await s.execute(text(
            "INSERT INTO messages (sender_id, recipient_id, kind, created_at, read_at, client_id) "
            "SELECT CASE WHEN g.n % 2 = 1 THEN c.user_low ELSE c.user_high END, "
            "CASE WHEN g.n % 2 = 1 THEN c.user_high ELSE c.user_low END, 'text', "
            "now() - make_interval(mins => (:per - g.n) * 7 + 5), "
            "CASE WHEN g.n < :per THEN now() - make_interval(mins => (:per - g.n) * 7) END, "
            "'h' || substr(md5(c.id || ':' || g.n), 1, 20) "
            "FROM connections c CROSS JOIN generate_series(1, :per) AS g(n) ORDER BY g.n, c.id"), p)
        await s.execute(text(
            "INSERT INTO envelopes (message_id, device_id, from_device_id, eph, spk_id, nonce, ciphertext) "
            "SELECT m.id, d.dev, m.sender_id, :eph, 1, substr(md5(m.id::text || d.dev), 1, 32), :ct "
            "FROM messages m CROSS JOIN LATERAL (VALUES (m.recipient_id), (m.sender_id)) AS d(dev) "
            "WHERE NOT EXISTS (SELECT 1 FROM envelopes e WHERE e.message_id = m.id) ORDER BY m.id"), p)
        await s.commit()
        print(f"1:1 messages and envelopes: {time.perf_counter() - t:.1f}s", flush=True)

        t = time.perf_counter()
        await s.execute(text(
            "INSERT INTO group_messages (group_id, sender_id, kind, created_at, client_id) "
            "SELECT x.group_id, x.user_id, 'text', now() - make_interval(mins => (x.per - x.n) * 11 + 2), "
            "'g' || substr(md5(x.group_id || ':' || x.n), 1, 20) FROM ("
            " SELECT g.id AS group_id, s.n, t.per, (SELECT gm.user_id FROM group_members gm WHERE gm.group_id = g.id "
            "   ORDER BY gm.id OFFSET (s.n % t.cnt) LIMIT 1) AS user_id"
            " FROM groups g"
            " JOIN LATERAL (SELECT count(*) AS cnt FROM group_members gm WHERE gm.group_id = g.id) c ON true"
            " JOIN LATERAL (SELECT CASE WHEN c.cnt >= 50 THEN CAST(:big AS int) ELSE CAST(:gper AS int) END AS per, c.cnt) t ON true"
            " JOIN LATERAL generate_series(1, t.per) AS s(n) ON true WHERE c.cnt > 0) x ORDER BY x.n, x.group_id"), p)
        await s.execute(text(
            "INSERT INTO envelopes (group_message_id, device_id, from_device_id, eph, spk_id, nonce, ciphertext) "
            "SELECT m.id, gm.user_id, m.sender_id, :eph, 1, substr(md5(m.id::text || gm.user_id), 1, 32), :ct "
            "FROM group_messages m JOIN group_members gm ON gm.group_id = m.group_id "
            "WHERE m.kind = 'text' AND m.sender_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM envelopes e WHERE e.group_message_id = m.id) ORDER BY m.id"), p)
        # everyone has read all but the two newest messages of each group
        await s.execute(text(
            "UPDATE group_members gm SET last_read_id = COALESCE((SELECT m.id FROM group_messages m "
            "WHERE m.group_id = gm.group_id ORDER BY m.id DESC OFFSET 2 LIMIT 1), 0)"))
        await s.commit()
        print(f"group messages and envelopes: {time.perf_counter() - t:.1f}s", flush=True)
    async with engine.connect() as c:
        c = await c.execution_options(isolation_level="AUTOCOMMIT")
        await c.execute(text("VACUUM ANALYZE"))
        rows = (await c.execute(text(
            "SELECT 'users', count(*) FROM users UNION ALL SELECT 'connections', count(*) FROM connections "
            "UNION ALL SELECT 'groups', count(*) FROM groups UNION ALL SELECT 'group_members', count(*) FROM group_members "
            "UNION ALL SELECT 'messages', count(*) FROM messages UNION ALL SELECT 'group_messages', count(*) FROM group_messages "
            "UNION ALL SELECT 'envelopes', count(*) FROM envelopes"))).all()
        size = (await c.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))"))).scalar_one()
    await engine.dispose()
    print("rows: " + ", ".join(f"{n} {c}" for n, c in rows) + f"; database {size}; total {time.perf_counter() - t0:.1f}s")
    return 0


# ---- measure -------------------------------------------------------------------------------------------------------

async def measure(args) -> int:
    _need_env()
    import httpx  # noqa: PLC0415
    from sqlalchemy import event, text  # noqa: PLC0415

    import heyload as hl  # noqa: PLC0415
    from app.db import SessionLocal, engine, init_db  # noqa: PLC0415
    from app.main import app  # noqa: PLC0415

    _meta, users, groups = hl.load_seed(args.seed)
    await init_db()
    counts = {"stmt": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _stmt(*_a, **_k):
        counts["stmt"] += 1

    by_id = {u.id: u for u in users}
    heavy, deep_peer = users[0], users[1]
    reg = users[len(users) // 2]                       # an ordinary person: --contacts chats, a handful of groups
    peer = by_id[reg.contacts[0]]                      # the chat the sends and read receipts go to (it grows)
    quiet = by_id[reg.contacts[1]]                     # a chat nothing here writes to: the same page on every run
    small_gid = reg.groups[0]
    big_gid = next((g for g, m in groups.items() if len(m) >= 50 and heavy.id in m), None)
    async with SessionLocal() as s:
        heavy_chats = (await s.execute(text("SELECT count(*) FROM connections WHERE user_low = :u OR user_high = :u"), {"u": heavy.id})).scalar_one()
        deep_n = (await s.execute(text(
            "SELECT count(*) FROM messages WHERE (sender_id = :a AND recipient_id = :b) OR (sender_id = :b AND recipient_id = :a)"),
            {"a": heavy.id, "b": deep_peer.id})).scalar_one()
        big_msgs = (await s.execute(text("SELECT count(*) FROM group_messages WHERE group_id = :g"), {"g": big_gid})).scalar_one() if big_gid else 0

    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 50000)), base_url="http://test")

    def auth(u):
        return {"Authorization": f"Bearer {u.token}"}

    async def devices_of(uid):
        return hl.certified_devices((await client.get(f"/api/keys/{uid}", headers=auth(reg))).json())

    async def group_devices(gid, who):
        return [d for b in (await client.get(f"/api/groups/{gid}/keys", headers=auth(who))).json() for d in hl.certified_devices(b)]

    reg_keys, peer_keys, heavy_keys = reg.keys(), peer.keys(), heavy.keys()
    pair_devs = await devices_of(peer.id) + await devices_of(reg.id)
    small_devs = await group_devices(small_gid, reg)
    big_devs = await group_devices(big_gid, heavy) if big_gid else []
    small_other = by_id[next(m for m in groups[small_gid] if m != reg.id)]
    last = {}

    def direct_body(sender_keys, sender, to):
        env = hl.seal_for(b'{"v":1,"t":"text","text":"On my way, ten minutes","to":"%s"}' % to.id.encode(), sender_keys, sender.id, pair_devs)
        return {"to": to.id, "kind": "text", "envelopes": env, "client_id": os.urandom(8).hex()}

    def group_body(gid, sender_keys, sender, devs):
        env = hl.seal_for(b'{"v":1,"t":"text","text":"On my way, ten minutes","g":"%s"}' % gid.encode(), sender_keys, sender.id, devs)
        return {"kind": "text", "envelopes": env, "client_id": os.urandom(8).hex()}

    async def unread_direct():        # untimed: `peer` writes to `reg`, so the read receipt has one message to mark
        r = await client.post("/api/messages", headers=auth(peer), json=direct_body(peer_keys, peer, reg))
        last["direct"] = r.json()["id"]

    async def unread_group():         # untimed: another member writes, so the group read has something to move past
        r = await client.post(f"/api/groups/{small_gid}/messages", headers=auth(small_other),
                              json=group_body(small_gid, small_other.keys(), small_other, small_devs))
        last["group"] = r.json()["id"]

    rows = []

    async def op(n, name, method, path_fn, who, body_fn=None, before=None):
        ms, cpu, stmts, size, status = [], [], [], 0, None
        for i in range(args.warm + args.repeat):
            if before:
                await before()
            kw = {"json": body_fn()} if body_fn else {}
            path = path_fn() if callable(path_fn) else path_fn
            counts["stmt"] = 0
            c0, t0 = time.process_time(), time.perf_counter()
            r = await client.request(method, path, headers=auth(who), **kw)
            t1, c1 = time.perf_counter(), time.process_time()
            status, size = r.status_code, len(r.content)
            if r.status_code >= 400:
                print(f"  {name}: HTTP {r.status_code} {r.text[:200]}", flush=True)
                break
            if i >= args.warm:
                ms.append((t1 - t0) * 1000)
                cpu.append((c1 - c0) * 1000)
                stmts.append(counts["stmt"])
        if ms:
            rows.append({"n": n, "op": name, "http": status, "sql": statistics.median(stmts), "sql_max": max(stmts),
                         "ms_p50": round(statistics.median(ms), 2), "ms_p95": round(hl.pct(sorted(ms), 0.95), 2),
                         "cpu_ms": round(statistics.median(cpu), 2), "bytes": size})
        else:
            rows.append({"n": n, "op": name, "http": status, "sql": -1, "sql_max": -1, "ms_p50": -1, "ms_p95": -1, "cpu_ms": -1, "bytes": size})

    ng = len(reg.groups)
    load_before = os.getloadavg()
    t_all = time.perf_counter()
    await op("1", "POST /api/messages (text, 2 envelopes)", "POST", "/api/messages", reg, lambda: direct_body(reg_keys, reg, peer))
    await op("2a", "GET /api/messages/{u}?limit=50 (short chat, 5 msgs)", "GET", f"/api/messages/{quiet.id}?limit=50", reg)
    await op("2b", f"GET /api/messages/{{u}}?limit=50 ({deep_n} msg chat, newest)", "GET", f"/api/messages/{deep_peer.id}?limit=50", heavy)
    async with SessionLocal() as s:
        mid = (await s.execute(text(
            "SELECT id FROM messages WHERE sender_id = :a AND recipient_id = :b ORDER BY id OFFSET :o LIMIT 1"),
            {"a": heavy.id, "b": deep_peer.id, "o": max(0, deep_n // 4)})).scalar_one_or_none()
    if mid:
        await op("2c", f"GET /api/messages/{{u}}?limit=50&before= ({deep_n} msg chat, middle)", "GET",
                 f"/api/messages/{deep_peer.id}?limit=50&before={mid}", heavy)
    await op("3", "POST /api/messages/read (1 unread)", "POST", "/api/messages/read", reg,
             lambda: {"with_user": peer.id, "up_to": last["direct"]}, before=unread_direct)
    await op("4a", f"POST /api/groups/{{g}}/messages ({len(small_devs)} envelopes)", "POST", f"/api/groups/{small_gid}/messages", reg,
             lambda: group_body(small_gid, reg_keys, reg, small_devs))
    if big_gid:
        await op("4b", f"POST /api/groups/{{g}}/messages ({len(big_devs)} envelopes)", "POST", f"/api/groups/{big_gid}/messages", heavy,
                 lambda: group_body(big_gid, heavy_keys, heavy, big_devs))
        await op("5", f"GET /api/groups/{{g}}/messages?limit=50 (50 members, {big_msgs}+ msgs)", "GET", f"/api/groups/{big_gid}/messages?limit=50", heavy)
    await op("6", "POST /api/groups/{g}/read (1 unread)", "POST", lambda: f"/api/groups/{small_gid}/read?up_to={last['group']}", reg,
             before=unread_group)
    await op("7a", f"GET /api/conversations ({len(reg.contacts)} chats)", "GET", "/api/conversations", reg)
    await op("7b", f"GET /api/conversations ({heavy_chats} chats)", "GET", "/api/conversations", heavy)
    await op("8", f"GET /api/groups ({ng} groups)", "GET", "/api/groups", reg)
    await op("9a", "GET /api/keys/{user}", "GET", f"/api/keys/{peer.id}", reg)
    if big_gid:
        await op("9b", "GET /api/groups/{g}/keys (50 members)", "GET", f"/api/groups/{big_gid}/keys", heavy)
    await op("10", "GET /api/me", "GET", "/api/me", reg)
    await op("+", "GET /api/people?limit=30", "GET", "/api/people?limit=30", reg)
    await op("+", "GET /api/people?q=load+user+5", "GET", "/api/people?q=load+user+5&limit=20", reg)
    await op("+", "GET /api/contacts", "GET", "/api/contacts", reg)
    await op("+", f"GET /api/contacts ({heavy_chats} chats)", "GET", "/api/contacts", heavy)
    await op("+", "GET /api/requests", "GET", "/api/requests", reg)
    await op("+", "GET /api/calls", "GET", "/api/calls", reg)
    total_s = time.perf_counter() - t_all
    load_after = os.getloadavg()
    await client.aclose()
    await engine.dispose()

    print(f"\n{'#':>3s} {'operation':66s} {'HTTP':>4s} {'SQL':>4s} {'ms p50':>8s} {'ms p95':>8s} {'CPU ms':>7s} {'bytes':>8s}")
    for r in rows:
        sql = f"{r['sql']:.0f}" + ("*" if r["sql_max"] != r["sql"] else "")
        print(f"{r['n']:>3s} {r['op']:66s} {r['http']:4d} {sql:>4s} {r['ms_p50']:8.2f} {r['ms_p95']:8.2f} {r['cpu_ms']:7.2f} {r['bytes']:8d}")
    print(f"\nSQL = statements per request (median; * = not the same every time). ms = wall clock in-process, median and"
          f"\np95 of {args.repeat} after {args.warm} warm-up calls. CPU ms = this Python process only. bytes = response body."
          f"\nload average before {load_before[0]:.2f}, after {load_after[0]:.2f}; measuring took {total_s:.1f}s")
    if args.json:
        Path(args.json).write_text(json.dumps({"load_before": load_before, "load_after": load_after, "seconds": round(total_s, 1),
                                               "repeat": args.repeat, "warm": args.warm, "rows": rows}, indent=1), encoding="utf-8")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("history")
    h.add_argument("--seed", required=True, help="the seed file seed.py wrote")
    h.add_argument("--heavy-chats", type=int, default=500)
    h.add_argument("--deep", type=int, default=50_000)
    h.add_argument("--per-chat", type=int, default=5)
    h.add_argument("--per-group", type=int, default=10)
    h.add_argument("--per-big-group", type=int, default=200)
    h.add_argument("--force", action="store_true")
    m = sub.add_parser("measure")
    m.add_argument("--seed", required=True)
    m.add_argument("--repeat", type=int, default=15)
    m.add_argument("--warm", type=int, default=7, help="calls before timing starts (PostgreSQL may switch to a generic plan from the sixth)")
    m.add_argument("--json")
    args = ap.parse_args()
    return asyncio.run(history(args) if args.cmd == "history" else measure(args))


if __name__ == "__main__":
    sys.exit(main())
