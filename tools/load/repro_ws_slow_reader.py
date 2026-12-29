#!/usr/bin/env python3
"""Reproduction (night 5, C6): one WebSocket that stops reading must not stall anyone else.

Before the fix, the hub awaited every recipient's socket. A socket whose owner stops reading fills its buffers, and
from then on everything that has an event for that person waits inside the send: the HTTP request of whoever writes
to them (holding a database connection), the socket handler of whoever types to them. It lasts until uvicorn's
keep-alive ping gives up on the socket (20 s interval + 20 s timeout), and the person can reconnect and do it again.
Enough stuck requests empty the connection pool and the whole server answers 503.

What this does, on 127.0.0.1 only, with a throwaway PostgreSQL database it creates and drops:
  1. seeds two connected people, Mallory and Victor, and starts one real uvicorn server (as server/Dockerfile runs it);
  2. Mallory opens the live socket with a tiny receive buffer and never reads from it;
  3. Mallory sends herself the largest allowed messages until her socket is backed up;
  4. Victor sends Mallory ONE small message, then --burst more at once, and somebody asks GET /api/health.
Exit 1: Victor was held up (the bug). Exit 0: Victor's messages went through at once and the server stayed healthy.

    python tools/load/repro_ws_slow_reader.py --port 8306

TEST TOOL: it drops and recreates --db. Never point it at a database you care about.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pg", default="postgres:devpassword@localhost:5432")
    ap.add_argument("--db", default="n5_c6_load")
    ap.add_argument("--port", type=int, default=8306)
    ap.add_argument("--dir", default="/tmp/n5/C6/slow")
    ap.add_argument("--burst", type=int, default=16, help="Victor's messages sent at once (pool is 5 + 10)")
    ap.add_argument("--fill", type=int, default=400, help="at most this many 64 KiB messages to back the socket up")
    args = ap.parse_args()
    if not any(w in args.db for w in ("load", "test", "bench")):
        raise SystemExit("refusing: --db must look like a test database name")

    import asyncpg  # noqa: PLC0415
    import httpx  # noqa: PLC0415

    user, rest = args.pg.split(":", 1)
    password, hostport = rest.split("@", 1)
    host, port = hostport.split(":")

    async def admin(sql: str) -> None:
        conn = await asyncpg.connect(user=user, password=password, host=host, port=int(port), database="postgres")
        await conn.execute(sql)
        await conn.close()

    asyncio.run(admin(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)'))
    asyncio.run(admin(f'CREATE DATABASE "{args.db}"'))
    Path(args.dir).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, DATABASE_URL=f"postgresql+asyncpg://{args.pg}/{args.db}", HEY_ENV="development",
               SECRET_KEY=secrets.token_urlsafe(48), DATA_DIR=f"{args.dir}/data", DEMO_OTP="true", REDIS_URL="",
               TWILIO_ACCOUNT_SID="", TWILIO_AUTH_TOKEN="", TWILIO_VERIFY_SID="")
    os.environ.update(env)
    sys.path.insert(0, str(REPO / "server"))
    sys.path.insert(0, str(HERE))
    import seed as seedmod  # noqa: PLC0415

    users = seedmod.make_users(2, 66, "slow")
    ns = argparse.Namespace(i_know_this_is_a_test_database=True)
    asyncio.run(seedmod.seed_db(ns, users, [(0, 1)], []))
    mallory, victor = users

    log = open(f"{args.dir}/server.log", "w")  # noqa: SIM115
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(args.port), "--log-level", "warning",
         "--ws-max-size", "1048576", "--ws-per-message-deflate", "false"],
        cwd=REPO / "server", env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{args.port}"
    verdict = 1
    raw = None
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{base}/api/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if server.poll() is not None:
                raise SystemExit(f"the server died: see {args.dir}/server.log")
            time.sleep(0.5)
        else:
            raise SystemExit("the server did not answer /api/health")

        # ---- 2. Mallory's socket: a tiny receive buffer, the upgrade by hand, and then never a read ----------------
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        raw.connect(("127.0.0.1", args.port))
        raw.sendall((f"GET /api/ws?token={mallory.token} HTTP/1.1\r\nHost: 127.0.0.1:{args.port}\r\nUpgrade: websocket\r\n"
                     f"Connection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n"
                     "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += raw.recv(1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise SystemExit(f"the socket was refused: {head[:80]!r}")
        t_open = time.monotonic()

        def message(sender, to: str, size: int) -> dict:
            devs = {to, sender.id}  # the seeded phone's device id is the person's id
            return {"to": to, "kind": "text", "client_id": secrets.token_hex(8), "envelopes": [
                {"dev": d, "from_dev": sender.id, "eph": b64u(os.urandom(32)), "spk": 1, "n": b64u(os.urandom(24)), "c": "A" * size}
                for d in devs]}

        def post(sender, to: str, size: int, timeout: float):
            t = time.monotonic()
            try:
                r = httpx.post(f"{base}/api/messages", json=message(sender, to, size), timeout=timeout,
                               headers={"Authorization": f"Bearer {sender.token}"})
                return r.status_code, time.monotonic() - t
            except httpx.TimeoutException:
                return None, time.monotonic() - t

        # ---- 3. back the socket up -------------------------------------------------------------------------------
        filled = None
        for i in range(args.fill):
            status, took = post(mallory, mallory.id, 65536, timeout=2.0)
            if status is None:
                filled = i
                break
            if status not in (200, 201):
                raise SystemExit(f"Mallory's message was refused: HTTP {status}")
        if filled is None:
            print(f"Mallory sent herself {args.fill} messages of 64 KiB without reading one; none of her requests was held up")
        else:
            print(f"Mallory's own request {filled + 1} hung: her socket is backed up after {filled} messages "
                  f"(about {filled * 65.6 / 1024:.1f} MiB unread), {time.monotonic() - t_open:.1f} s after she connected")

        # ---- 4. Victor writes to her ---------------------------------------------------------------------------
        status, took = post(victor, mallory.id, 64, timeout=60.0)
        print(f"Victor's message to Mallory: HTTP {status} after {took:.2f} s")
        results: list = []
        threads = [threading.Thread(target=lambda: results.append(post(victor, mallory.id, 64, timeout=60.0))) for _ in range(args.burst)]
        t = time.monotonic()
        for th in threads:
            th.start()
        time.sleep(1.0)
        try:
            h = httpx.get(f"{base}/api/health", timeout=30.0)
            health = (h.status_code, time.monotonic() - t - 1.0)
        except httpx.TimeoutException:
            health = (None, time.monotonic() - t - 1.0)
        for th in threads:
            th.join()
        slowest = max(r[1] for r in results)
        codes = sorted({str(r[0]) for r in results})
        print(f"Victor's next {args.burst} messages at once: slowest {slowest:.2f} s, HTTP {', '.join(codes)}")
        print(f"GET /api/health meanwhile: HTTP {health[0]} after {health[1]:.2f} s")
        held_up = took > 2.0 or slowest > 5.0 or health[0] != 200 or health[1] > 5.0
        load = os.getloadavg()
        print(f"load average {load[0]:.2f} {load[1]:.2f} {load[2]:.2f}")
        if held_up:
            print("BUG: one socket that does not read held other people's requests up")
        else:
            print("ok: nobody waited for the socket that does not read")
            verdict = 0
    finally:
        if raw is not None:
            raw.close()
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()
        asyncio.run(admin(f'DROP DATABASE IF EXISTS "{args.db}" WITH (FORCE)'))
    return verdict


if __name__ == "__main__":
    sys.exit(main())
