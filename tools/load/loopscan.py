#!/usr/bin/env python3
"""Night 5 (C7): which operations hold the server's event loop, and for how long?  TEST TOOL.

One event loop serves every request and socket of a Hey process, so a handler that blocks it (file work, hashing, a
synchronous network call inside `async def`) freezes everybody for as long as it runs. This tool puts a number on it.
The probe and the spy themselves live in ONE place, server/tests/looplag.py (the tests use them too); this file only
runs them inside a real server and drives it.

    loopscan.py serve --port 8307       the real app (app.main:app) under uvicorn, as serve.sh runs it, plus:
                                          * LoopLag, the loop-lag probe, on the server's own loop,
                                          * LoopThreadSpy on the usual blocking calls (file reads / writes /
                                            deletes, folder listings, PBKDF2, DNS): the ones made ON the loop
                                            thread, how long each took, and the app line that made it,
                                          * GET /__lag[?reset=1] (this wrapper only, never the app): both as JSON,
                                            plus resident memory and thread count.
    loopscan.py scan --server http://127.0.0.1:8307 [--big-mb 59]
                                        signs two people up (DEMO_OTP), then runs one operation at a time and
                                        prints, per operation: request time, the worst loop hold, ticks later than
                                        5 ms, and the blocking calls seen on the loop thread.

    loopscan.py sweep --sos 20000 --expired 20000 --unsent 3000 [--passes 3]
                                        the background sweeper (app/lifecycle.py sweep_once) on a BIG workload, in
                                        this process, under the probe: adds --sos people with the emergency wipe
                                        switched on (none due), --expired disappearing messages that are past their
                                        time (2 envelopes each, every 10th with a file on disk) and --unsent
                                        day-old uploads never sent (with files), to the PostgreSQL database in
                                        DATABASE_URL (its name must contain n5_, load, test or bench), then prints
                                        per pass: time, worst loop hold, SQL statements, rows turned into ORM
                                        objects, and peak memory growth. --no-fill measures what is there.

Environment for `serve` and `sweep` is the server's own (DATABASE_URL, SECRET_KEY, DATA_DIR, DEMO_OTP=true ...): see serve.sh.
Numbers from a shared machine are for before/after comparison only. Never point this at a server with real people.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = HERE.parents[1] / "server"

# (owner module path, attribute, label): the blocking calls worth knowing about when made on the loop thread
WATCHED = [
    ("pathlib:Path", "write_bytes", "write_bytes"), ("pathlib:Path", "read_bytes", "read_bytes"),
    ("pathlib:Path", "write_text", "write_text"), ("pathlib:Path", "read_text", "read_text"),
    ("pathlib:Path", "unlink", "unlink"), ("pathlib:Path", "exists", "exists"),
    ("pathlib:Path", "is_file", "is_file"), ("pathlib:Path", "is_dir", "is_dir"),
    ("pathlib:Path", "resolve", "resolve"), ("pathlib:Path", "stat", "stat"),
    ("os", "scandir", "scandir"), ("os", "listdir", "listdir"),
    ("shutil", "disk_usage", "disk_usage"), ("hashlib", "pbkdf2_hmac", "pbkdf2_hmac"),
    ("socket", "getaddrinfo", "getaddrinfo"), ("time", "sleep", "time.sleep"),
]


def _resolve(spec: str):
    module, _, attr = spec.partition(":")
    obj = __import__(module)
    return getattr(obj, attr) if attr else obj


def _rss_mb() -> float:
    with open("/proc/self/statm", encoding="ascii") as f:
        return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6


def serve(args) -> int:
    sys.path.insert(0, str(SERVER))
    sys.path.insert(0, str(SERVER / "tests"))
    import threading  # noqa: PLC0415

    import uvicorn  # noqa: PLC0415
    from looplag import LoopLag, LoopThreadSpy  # noqa: PLC0415  (server/tests: the one home of both)

    t0 = time.perf_counter()
    from app.main import app  # noqa: PLC0415

    import_s = time.perf_counter() - t0
    probe = LoopLag(interval=args.interval / 1000)
    spy = LoopThreadSpy(keep_calls=False)
    if not args.no_spy:
        for spec, name, label in WATCHED:
            spy.watch(_resolve(spec), name, label)
    started: dict[str, float] = {}

    async def wrapper(scope, receive, send):
        if probe._task is None:  # noqa: SLF001  first scope (the lifespan): the server's loop is running now
            probe.start()
        if scope["type"] == "http" and scope["path"] == "/__lag":
            body = json.dumps({**probe.summary(), "blocking_on_loop": spy.held_rows()[:12], "rss_mb": round(_rss_mb(), 1),
                               "threads": threading.active_count(), "import_s": round(import_s, 3),
                               "startup_s": started.get("s")}).encode()
            if b"reset" in scope.get("query_string", b""):
                probe.reset()
                spy.clear()
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        if scope["type"] == "lifespan":
            async def send_timed(message):
                if message["type"] == "lifespan.startup.complete":
                    started["s"] = round(time.perf_counter() - t0, 3)  # import + init_db: ready to take requests
                await send(message)

            await app(scope, receive, send_timed)
            return
        await app(scope, receive, send)

    uvicorn.run(wrapper, host="127.0.0.1", port=args.port, log_level="warning", ws_max_size=1048576,
                timeout_graceful_shutdown=5)
    return 0


# ---- the scan client ---------------------------------------------------------------------------------------------

def scan(args) -> int:
    sys.path.insert(0, str(SERVER / "tests"))
    import httpx  # noqa: PLC0415
    from e2ee_helpers import DeviceKeys, envelopes_from_bundles  # noqa: PLC0415

    base = args.server.rstrip("/")
    http = httpx.Client(base_url=base, timeout=120)
    rows: list[tuple] = []

    def lag(reset: bool = False) -> dict:
        return http.get("/__lag", params={"reset": 1} if reset else None).json()

    def measure(name: str, fn, repeat: int = 1):
        """Run `fn` with the probe reset before it; one row: name, request ms, worst hold, late ticks, blockers."""
        lag(reset=True)
        t = time.perf_counter()
        out = None
        for _ in range(repeat):
            out = fn()
        took = (time.perf_counter() - t) * 1000 / repeat
        seen = lag()
        status = getattr(out, "status_code", "")
        blockers = "; ".join(f"{b['call']} @ {b['at']} x{b['n']} {b['total_ms']:.1f} ms" for b in seen["blocking_on_loop"][:3])
        rows.append((name, status, took, seen["max_ms"], seen["late_5ms"], seen["total_ms"], blockers))
        return out

    def sign_in(phone: str, name: str, username: str):
        code = http.post("/api/auth/start", json={"phone": phone}).json()["demo_code"]
        tok = http.post("/api/auth/verify", json={"phone": phone, "code": code}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        me = http.get("/api/me", headers=h).json()["id"]
        keys = DeviceKeys()
        r = http.post("/api/keys/device", json={"kind": "phone", "name": "scan", **keys.public(), "cert": keys.self_cert(me)}, headers=h)
        r.raise_for_status()
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        http.patch("/api/me", json={"name": name, "username": username, "dob": "1990-05-17"}, headers=h).raise_for_status()
        return h, me, r.json()["device"]["id"]

    tag = str(int(time.time()))[-7:]
    measure("GET /api/health x20", lambda: http.get("/api/health"), repeat=20)
    box = {}
    measure("sign-in (start, verify, device, profile)", lambda: box.setdefault("a", sign_in(f"+9163{tag}01", "Lag Alice", f"laga{tag}")))
    ha, a, a_dev = box["a"]
    hb, b, _ = sign_in(f"+9163{tag}02", "Lag Bob", f"lagb{tag}")
    http.post("/api/requests", json={"to": b}, headers=ha).raise_for_status()
    rid = http.get("/api/requests", headers=hb).json()["incoming"][0]["id"]
    http.post(f"/api/requests/{rid}/accept", headers=hb).raise_for_status()

    jpg = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")
    photo = jpg + os.urandom(1024) * (args.photo_mb * 1024 - 1)
    big = os.urandom(1024 * 1024) * args.big_mb
    small = os.urandom(64 * 1024)

    def upload(data: bytes, to: str = b):
        return http.post("/api/attachments", files={"file": ("f.bin", data, "application/octet-stream")},
                         data={"to": to, "kind": "file"}, headers=ha)

    measure(f"POST /api/me/avatar ({args.photo_mb} MB)", lambda: http.post("/api/me/avatar", files={"file": ("me.jpg", photo, "image/jpeg")}, headers=ha))
    measure("GET /api/users/{id}/avatar", lambda: http.get(f"/api/users/{a}/avatar", headers=ha))
    measure("POST /api/attachments (64 KB) x10", lambda: upload(small), repeat=10)
    up = measure(f"POST /api/attachments ({args.big_mb} MB)", lambda: upload(big))
    att = up.json().get("id") if up.status_code == 201 else None

    def send(attachment_id=None, kind="text"):
        bundles = [http.get(f"/api/keys/{uid}", headers=ha).json() for uid in (b, a)]
        return http.post("/api/messages", json={"to": b, "kind": kind, "attachment_id": attachment_id,
                                                "envelopes": envelopes_from_bundles(bundles, a_dev)}, headers=ha)

    measure("POST /api/messages (text) x10", send, repeat=10)
    if att:
        measure("POST /api/messages (file)", lambda: send(att, "file"))
        measure(f"GET /api/attachments/{{id}} ({args.big_mb} MB)", lambda: http.get(f"/api/attachments/{att}", headers=hb))
    measure("GET /api/messages/{user} x10", lambda: http.get(f"/api/messages/{b}", headers=ha), repeat=10)
    measure("GET /api/conversations x10", lambda: http.get("/api/conversations", headers=ha), repeat=10)
    g = http.post("/api/groups", json={"name": "Lag group", "member_ids": [b]}, headers=ha)
    if g.status_code == 201:
        gid = g.json()["id"]
        measure(f"POST /api/groups/{{id}}/avatar ({args.photo_mb} MB)", lambda: http.post(f"/api/groups/{gid}/avatar", files={"file": ("g.jpg", photo, "image/jpeg")}, headers=ha))
        measure(f"POST /api/groups/{{id}}/attachments ({args.big_mb} MB)", lambda: http.post(
            f"/api/groups/{gid}/attachments", files={"file": ("f.bin", big, "application/octet-stream")}, data={"kind": "file"}, headers=ha))
    measure("GET / (web app shell) x20", lambda: http.get("/"), repeat=20)
    measure("GET /chats/x (web route) x20", lambda: http.get("/chats/x"), repeat=20)
    measure("GET /legal/privacy x10", lambda: http.get("/legal/privacy"), repeat=10)
    measure("GET /api/legal/version x20", lambda: http.get("/api/legal/version"), repeat=20)
    if os.getenv("METRICS_TOKEN"):
        measure("GET /metrics x10", lambda: http.get("/metrics", headers={"Authorization": f"Bearer {os.environ['METRICS_TOKEN']}"}), repeat=10)
    # many small files, then delete the account: the blob deletions after the commit
    made = 0
    for _ in range(args.blobs):
        if upload(b"x" * 2048).status_code == 201:
            made += 1
    measure(f"DELETE /api/me ({made} small blobs + the big ones)", lambda: http.request("DELETE", "/api/me", json={"confirm": "DELETE"}, headers=ha))

    end = lag()
    print(f"\nserver: import {end['import_s']} s, ready after {end['startup_s']} s, rss now {end['rss_mb']} MB, threads {end['threads']}")
    print(f"\n{'operation':52} {'http':>4} {'req ms':>8} {'worst hold ms':>13} {'ticks>5ms':>9} {'held ms':>8}  blocking calls on the loop thread")
    for name, status, took, worst, late, total, blockers in rows:
        print(f"{name:52} {status!s:>4} {took:8.1f} {worst:13.1f} {late:9d} {total:8.1f}  {blockers}")
    if args.out:
        Path(args.out).write_text(json.dumps([dict(zip(("op", "status", "req_ms", "worst_hold_ms", "late_5ms", "held_ms", "blockers"), r)) for r in rows], indent=1))
    return 0


# ---- the sweeper on a big workload ---------------------------------------------------------------------------------

async def _sweep(args) -> int:
    sys.path.insert(0, str(SERVER))
    sys.path.insert(0, str(SERVER / "tests"))
    import asyncio  # noqa: PLC0415

    import asyncpg  # noqa: PLC0415
    from looplag import LoopLag, LoopThreadSpy  # noqa: PLC0415
    from sqlalchemy import event  # noqa: PLC0415
    from sqlalchemy.engine import make_url  # noqa: PLC0415
    from sqlalchemy.orm import Mapper  # noqa: PLC0415

    from app import lifecycle  # noqa: PLC0415
    from app.config import settings  # noqa: PLC0415
    from app.db import engine, init_db  # noqa: PLC0415

    url = make_url(settings.database_url)
    name = url.database or ""
    if not url.drivername.startswith("postgresql") or not any(w in name for w in ("n5_", "load", "test", "bench")):
        raise SystemExit("refusing: DATABASE_URL must be a PostgreSQL TEST database (name with n5_, load, test or bench)")
    await init_db()
    raw = await asyncpg.connect(user=url.username, password=url.password, host=url.host or "localhost", port=url.port or 5432, database=name)
    tag = str(int(time.time()))
    if not args.no_fill:
        t = time.perf_counter()
        cols = [r["column_name"] for r in await raw.fetch(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'users' ORDER BY ordinal_position")]
        over = {"id": f"md5('sos{tag}' || g.i)", "phone": f"'+1999' || lpad(g.i::text, 9, '0') || '{tag[-4:]}'",
                "username": f"'sos{tag[-6:]}_' || g.i", "alias_code": "NULL", "name": "'Sos ' || g.i", "avatar_id": "NULL",
                "sos_after_seconds": "604800", "last_sent_at": "now()", "sos_warned_at": "NULL", "sos_wiped_at": "NULL",
                "self_pinned_message_id": "NULL", "identity_pk": "NULL"}
        await raw.execute(f"INSERT INTO users ({', '.join(cols)}) SELECT {', '.join(over.get(c, 't.' + c) for c in cols)} "
                          "FROM (SELECT * FROM users LIMIT 1) t, generate_series(1, $1) g(i)", args.sos)
        # expired 1:1 messages spread over 1000 pairs; every 10th has an attachment row (and a file, below)
        await raw.execute("CREATE TEMP TABLE lag_u AS SELECT id, row_number() OVER (ORDER BY id) - 1 AS rn FROM "
                          "(SELECT id FROM users ORDER BY id LIMIT 1000) x")
        n_att = args.expired // 10
        await raw.execute(
            f"INSERT INTO attachments (id, owner_id, recipient_id, size, content_type, filename, duration_ms, purpose, used, deleted, created_at) "
            f"SELECT md5('exp{tag}' || g.i), a.id, b.id, 2048, 'application/octet-stream', '', 0, 'message', true, false, now() - interval '1 hour' "
            "FROM generate_series(1, $1) g(i) JOIN lag_u a ON a.rn = g.i % 1000 JOIN lag_u b ON b.rn = (g.i + 1) % 1000", n_att)
        first = await raw.fetchval("SELECT nextval('messages_id_seq')")
        await raw.execute(
            f"INSERT INTO messages (sender_id, recipient_id, kind, created_at, expires_at, attachment_id) "
            f"SELECT a.id, b.id, CASE WHEN g.i % 10 = 0 THEN 'file' ELSE 'text' END, now() - interval '1 hour', now() - interval '1 minute', "
            f"CASE WHEN g.i % 10 = 0 THEN md5('exp{tag}' || (g.i / 10)) END "
            "FROM generate_series(1, $1) g(i) JOIN lag_u a ON a.rn = g.i % 1000 JOIN lag_u b ON b.rn = (g.i + 1) % 1000", args.expired)
        await raw.execute(
            "INSERT INTO envelopes (message_id, device_id, from_device_id, eph, spk_id, nonce, ciphertext) "
            "SELECT m.id, 'dev' || k, 'dev0', 'e', 1, 'n', repeat('c', 300) FROM messages m, generate_series(1, 2) k "
            "WHERE m.id > $1 AND m.expires_at IS NOT NULL AND m.expires_at <= now()", first)
        await raw.execute(
            f"INSERT INTO attachments (id, owner_id, recipient_id, size, content_type, filename, duration_ms, purpose, used, deleted, created_at) "
            f"SELECT md5('uns{tag}' || g.i), a.id, b.id, 2048, 'application/octet-stream', '', 0, 'message', false, false, now() - interval '2 days' "
            "FROM generate_series(1, $1) g(i) JOIN lag_u a ON a.rn = g.i % 1000 JOIN lag_u b ON b.rn = (g.i + 1) % 1000", args.unsent)
        ids = [r[0] for r in await raw.fetch("SELECT id FROM attachments WHERE created_at < now() - interval '30 minutes'")]
        for att_id in ids:
            (settings.attachments_dir / att_id).write_bytes(b"x" * 2048)
        await raw.execute("ANALYZE users; ANALYZE messages; ANALYZE envelopes; ANALYZE attachments")
        print(f"filled in {time.perf_counter() - t:.1f} s: +{args.sos} SOS people, +{args.expired} expired messages, "
              f"+{n_att + args.unsent} attachments with files", flush=True)
    counts = {r["t"]: r["n"] for r in await raw.fetch(
        "SELECT 'users' t, count(*) n FROM users UNION ALL SELECT 'sos on', count(*) FROM users WHERE sos_after_seconds > 0 "
        "UNION ALL SELECT 'messages', count(*) FROM messages UNION ALL SELECT 'expired now', count(*) FROM messages WHERE expires_at <= now() "
        "UNION ALL SELECT 'unsent uploads (1 day+)', count(*) FROM attachments WHERE NOT used AND created_at < now() - interval '1 day'")}
    print("database:", counts, flush=True)

    stmts = [0]
    loaded = [0]

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, params, context, executemany):
        stmts[0] += 1

    @event.listens_for(Mapper, "load")
    def _loaded(target, context):
        loaded[0] += 1

    spy = LoopThreadSpy(keep_calls=False)
    for spec, attr, label in WATCHED:
        spy.watch(_resolve(spec), attr, label)

    def hwm_mb() -> float:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmHWM"):
                    return int(line.split()[1]) / 1024
        return 0.0

    print(f"\n{'pass':>4} {'ms':>9} {'worst hold ms':>13} {'ticks>50ms':>10} {'SQL':>6} {'ORM rows':>9} {'peak MB +':>9}  result / blocking calls on the loop thread")
    for i in range(args.passes):
        lifecycle._last_orphan_pass = None  # noqa: SLF001  include the 5-minute orphan pass in every measured pass
        stmts[0] = loaded[0] = 0
        spy.clear()
        before = hwm_mb()
        async with LoopLag() as lag:
            t = time.perf_counter()
            stats = await lifecycle.sweep_once()
            took = (time.perf_counter() - t) * 1000
        blockers = "; ".join(f"{b['call']} @ {b['at']} x{b['n']} {b['total_ms']:.0f} ms" for b in spy.held_rows()[:3])
        shown = {k: v for k, v in stats.items() if v and k != "verify"}
        print(f"{i + 1:>4} {took:9.0f} {lag.max_ms:13.0f} {lag.late(50):10d} {stmts[0]:6d} {loaded[0]:9d} {hwm_mb() - before:9.0f}  {shown} {blockers}", flush=True)
    await raw.close()
    await engine.dispose()
    return 0


def sweep(args) -> int:
    import asyncio  # noqa: PLC0415

    return asyncio.run(_sweep(args))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8307)
    s.add_argument("--interval", type=float, default=2.0, help="probe tick in ms")
    s.add_argument("--no-spy", action="store_true", help="the lag probe only (no patched file calls)")
    c = sub.add_parser("scan")
    c.add_argument("--server", default="http://127.0.0.1:8307")
    c.add_argument("--big-mb", type=int, default=59)
    c.add_argument("--photo-mb", type=int, default=9)
    c.add_argument("--blobs", type=int, default=40, help="small uploads made before the account is deleted (60 per 10 min allowed)")
    c.add_argument("--out", default="")
    w = sub.add_parser("sweep")
    w.add_argument("--sos", type=int, default=20000)
    w.add_argument("--expired", type=int, default=20000)
    w.add_argument("--unsent", type=int, default=3000)
    w.add_argument("--passes", type=int, default=3)
    w.add_argument("--no-fill", action="store_true")
    args = ap.parse_args()
    return {"serve": serve, "scan": scan, "sweep": sweep}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
