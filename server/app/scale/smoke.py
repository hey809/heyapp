"""Cross-worker smoke test for a running multi-worker Hey (docs/SCALING.md §6). Development / staging only.

    python -m app.scale.smoke --a http://127.0.0.1:8001 --b http://127.0.0.1:8002 [--pairs 8]

`--a` and `--b` must reach two DIFFERENT worker processes (two ports, two machines — not the load balancer). The
server must run with DEMO_OTP=true (it signs up throwaway accounts with the demo code), so never point it at
production. For each pair, person Y opens a socket on B and person X sends Y a connection request through A; the
time until Y's socket gets `requests_changed` is the cross-worker latency. Then the same the other way round.
Exit code 0 only if every event arrived."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import statistics
import sys
import time

import httpx


async def _person(http: httpx.AsyncClient, base: str, tag: str) -> tuple[str, str]:
    phone = "+9194" + "".join(secrets.choice("0123456789") for _ in range(8))
    start = (await http.post(f"{base}/api/auth/start", json={"phone": phone})).json()
    code = start.get("demo_code")
    if not code:
        raise SystemExit(f"{base} gave no demo code: run the workers with DEMO_OTP=true (development only)")
    out = (await http.post(f"{base}/api/auth/verify", json={"phone": phone, "code": code})).json()
    token = out["token"]
    h = {"Authorization": f"Bearer {token}"}
    r = await http.patch(f"{base}/api/me", json={"name": f"Smoke {tag}", "username": f"smoke_{tag}_{secrets.token_hex(3)}",
                                                  "dob": "1990-01-01"}, headers=h)
    r.raise_for_status()
    me = (await http.get(f"{base}/api/me", headers=h)).json()
    return token, me["id"]


async def _one(http, send_base: str, sock_base: str, tag: str, timeout: float) -> float | None:
    from websockets.asyncio.client import connect  # noqa: PLC0415  (in requirements.txt)

    x_token, _ = await _person(http, send_base, f"{tag}x")
    y_token, y_id = await _person(http, send_base, f"{tag}y")
    ws_url = sock_base.replace("http", "ws", 1) + "/api/ws"
    async with connect(ws_url, subprotocols=["hey.v1", f"hey.token.{y_token}"]) as ws:
        await asyncio.sleep(0.3)  # the other workers learn that Y is online here
        t0 = time.perf_counter()
        r = await http.post(f"{send_base}/api/requests", json={"to": y_id}, headers={"Authorization": f"Bearer {x_token}"})
        if r.status_code != 201:
            print(f"  request failed: {r.status_code} {r.text[:200]}")
            return None
        end = t0 + timeout
        while time.perf_counter() < end:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.01, end - time.perf_counter()))
            except asyncio.TimeoutError:
                break
            if json.loads(raw).get("type") == "requests_changed":
                return (time.perf_counter() - t0) * 1000
    return None


async def main(a: str, b: str, pairs: int, timeout: float) -> int:
    ok = True
    async with httpx.AsyncClient(timeout=20) as http:
        for name, send_base, sock_base in (("A -> socket on B", a, b), ("B -> socket on A", b, a)):
            times = []
            for i in range(pairs):
                ms = await _one(http, send_base, sock_base, f"{name[0].lower()}{i}", timeout)
                if ms is None:
                    ok = False
                    print(f"  {name}: pair {i}: event NOT received within {timeout}s")
                else:
                    times.append(ms)
            if times:
                print(f"{name}: {len(times)}/{pairs} delivered; ms p50 {statistics.median(times):.1f}  max {max(times):.1f}")
    return 0 if ok else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.add_argument("--pairs", type=int, default=8, help="per direction; keep it under the sign-in limits (20 per 5 min per address)")
    p.add_argument("--timeout", type=float, default=5.0)
    args = p.parse_args()
    sys.exit(asyncio.run(main(args.a.rstrip("/"), args.b.rstrip("/"), args.pairs, args.timeout)))
