#!/usr/bin/env python3
"""Hey load harness: simulated people on one Hey server, with latency, throughput, errors and server resources.

Each ACTIVE user, from a seed file (seed.py), does what the apps do:
  * opens its WebSocket (token as a subprotocol, as the apps do since night 2) and runs the app's start-up refresh
    burst — the same eight GETs HeyViewModel.refreshAll() makes (me, conversations, requests, calls, groups, sos,
    active call, people);
  * then loops: think (exponential, mean --think s), pick an action from the mix (--mix), do it;
  * receives its live events and measures DELIVERY latency: from the moment the sender started its POST to the
    moment the recipient's socket got the `message` / `group_message` event, matched by the envelope nonce;
  * opens a sample of what it receives (--open-ratio) with the real protocol and checks the sealed chat context
    (PROTOCOL.md §2.1), downloads a share of received photos (--download-ratio).
IDLE users (--idle) only open a socket and run the start-up burst once: online but not doing anything, which is what
most connected phones are at any moment.

Actions (default weights in DEFAULT_MIX): sealed 1:1 text; sealed group text; typing + 1:1 text; open a 1:1 chat
(GET its messages) and send the read receipt; open a group and mark it read; refresh the chat list; refresh the group
list; photo (encrypted blob upload + a sealed `image` message); people search; background/foreground (socket closed,
a pause, reconnect, the start-up burst again — this is the presence churn: every reconnect tells all contacts).

Key bundles are fetched once per contact/group and cached (the apps cache them too); a 400 "missing a device"
refreshes the cache and retries once, like the apps.

TEST TOOL — only against a local or staging server you own (docs/CAPACITY.md §5). Every run is capped at 120 s
unless --allow-long, and it refuses to start between 07:00 and 08:00 IST unless --no-time-guard (team rule).

    python tools/load/run.py --seed /tmp/do5/seed.json --server http://127.0.0.1:8205 --active 50 --think 5 \\
        --duration 90 --pid $(cat /tmp/do5/server.pid) --pg-db hey_do5 --out /tmp/do5/run-50.json
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import random
import sys
import time

import httpx
from websockets.asyncio.client import connect as ws_connect

import heyload as hl
from heyload import proto

DEFAULT_MIX = {
    "direct_text": 30, "group_text": 12, "typing_then_text": 6, "read_direct": 20, "read_group": 8,
    "conversations": 6, "groups_list": 3, "photo": 4, "search": 3, "background": 2,
}

START_BURST = [  # HeyViewModel.refreshAll() (android/app/src/main/java/co/peacehaven/hey/HeyViewModel.kt)
    ("GET", "/api/me", "GET /api/me"),
    ("GET", "/api/conversations", "GET /api/conversations"),
    ("GET", "/api/requests", "GET /api/requests"),
    ("GET", "/api/calls", "GET /api/calls"),
    ("GET", "/api/groups", "GET /api/groups"),
    ("GET", "/api/me/sos", "GET /api/me/sos"),
    ("GET", "/api/calls/active", "GET /api/calls/active"),
    ("GET", "/api/people?limit=30", "GET /api/people"),
]


class Ctx:
    def __init__(self, args, stats: hl.Stats, clients: list[httpx.AsyncClient]) -> None:
        self.args, self.stats, self.clients = args, stats, clients
        self.servers = [s.strip() for s in args.server.split(",")]
        self.ws_urls = [s.replace("http://", "ws://").replace("https://", "wss://").rstrip("/") + "/api/ws" for s in self.servers]
        self.pending: dict[str, tuple[float, str]] = {}  # envelope nonce -> (perf_counter at send start, "direct"|"group")
        self.online: set[str] = set()
        self.stop = False
        self.rng = random.Random(args.rng_seed)
        self.inflight = 0


class LoadUser:
    def __init__(self, su: hl.SeedUser, ctx: Ctx, active: bool) -> None:
        self.su, self.ctx, self.active = su, ctx, active
        self.keys = su.keys()
        self.dev = su.id  # the phone's device id is the user id (PROTOCOL.md §4.1)
        self.bundles: dict[str, list[dict]] = {}
        self.gkeys: dict[str, list[dict]] = {}
        self.read_upto: dict[str, int] = {}
        self.gread_upto: dict[str, int] = {}
        self.ws = None
        self.reader: asyncio.Task | None = None
        self.rng = random.Random(ctx.rng.random())
        # several servers (workers without a load balancer): each user sticks to one, by seed index
        self.home = su.idx % len(ctx.servers)

    # -- plumbing --
    async def call(self, method: str, path: str, op: str, **kw):
        return await hl.api(self.ctx.clients[self.home], method, path, self.su.token, stats=self.ctx.stats, op=op, **kw)

    async def connect_ws(self) -> None:
        st = self.ctx.stats
        with hl.Timer(st, "ws.connect"):
            try:
                self.ws = await ws_connect(self.ctx.ws_urls[self.home], subprotocols=["hey.v1", "hey.token." + self.su.token],
                                           open_timeout=30, ping_interval=None, close_timeout=2, max_size=2**20,
                                           compression=None if self.ctx.args.ws_compression == "none" else "deflate")
            except Exception as e:
                st.error("ws.connect", type(e).__name__, str(e))
                raise
        self.ctx.online.add(self.su.id)
        self.reader = asyncio.create_task(self.read_events())

    async def close_ws(self) -> None:
        self.ctx.online.discard(self.su.id)
        if self.ws is not None:
            try:
                await self.ws.close()
            except Exception:  # noqa: BLE001
                pass
        if self.reader:
            self.reader.cancel()
            try:
                await self.reader
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self.ws = self.reader = None

    async def read_events(self) -> None:
        st, ctx = self.ctx.stats, self.ctx
        try:
            async for raw in self.ws:
                now = time.perf_counter()
                try:
                    ev = json.loads(raw)
                except ValueError:
                    st.error("ws.event", "bad-json")
                    continue
                kind = ev.get("type", "?")
                st.counters[f"ws.{kind}"] += 1
                if kind in ("message", "group_message"):
                    m = ev.get("message") or {}
                    env = m.get("envelope")
                    if m.get("sender_id") == self.su.id or not env:
                        continue
                    sent = ctx.pending.pop(env.get("n"), None)
                    if sent:
                        st.add(f"deliver.{'direct' if kind == 'message' else 'group'}", st.now() - (now - sent[0]), (now - sent[0]) * 1000)
                    if self.rng.random() < ctx.args.open_ratio:
                        self.check_open(m, env, group=kind == "group_message")
                    if m.get("attachment_id") and self.rng.random() < ctx.args.download_ratio:
                        asyncio.create_task(self.download(m, group=kind == "group_message"))
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001  (closed by the server, reset…)
            if not ctx.stop:
                st.error("ws.drop", type(e).__name__, str(e))
        finally:
            ctx.online.discard(self.su.id)

    def check_open(self, m: dict, env: dict, group: bool) -> None:
        st = self.ctx.stats
        sender = m["sender_id"]
        try:
            sender_pk = proto.unb64u(next(d["sign_pk"] for d in self.cached_devices_of(sender) if d["device_id"] == env["from_dev"]))
        except StopIteration:
            st.counters["open.skipped_unknown_sender"] += 1
            return
        idx = proto.sodium.crypto_sign_ed25519_pk_to_curve25519(sender_pk)
        with hl.Timer(st, "client.open"):
            try:
                body = json.loads(proto.open_envelope(env, self.keys, idx))
            except Exception as e:  # noqa: BLE001
                st.error("client.open", type(e).__name__, str(e))
                return
        problem = proto.group_context_problem(body, m["group_id"]) if group else proto.chat_context_problem(body, m["recipient_id"])
        if problem:
            st.error("client.open", "context", problem)
        else:
            st.counters["open.ok"] += 1

    def cached_devices_of(self, user_id: str) -> list[dict]:
        if user_id in self.bundles:
            return self.bundles[user_id]
        for devs in self.gkeys.values():
            found = [d for d in devs if d.get("_user") == user_id]
            if found:
                return found
        return []

    async def download(self, m: dict, group: bool) -> None:
        try:
            path = (f"/api/groups/{m['group_id']}/attachments/{m['attachment_id']}" if group else f"/api/attachments/{m['attachment_id']}")
            await self.call("GET", path, "GET attachment (download)")
        except Exception:  # noqa: BLE001  (counted)
            pass

    # -- keys --
    async def devices_for(self, user_id: str, refresh: bool = False) -> list[dict]:
        if refresh or user_id not in self.bundles:
            b = await self.call("GET", f"/api/keys/{user_id}", "GET /api/keys/{user}")
            with hl.Timer(self.ctx.stats, "client.verify_bundle"):
                self.bundles[user_id] = hl.certified_devices(b)
        return self.bundles[user_id]

    async def group_devices(self, gid: str, refresh: bool = False) -> list[dict]:
        if refresh or gid not in self.gkeys:
            bundles = await self.call("GET", f"/api/groups/{gid}/keys", "GET /api/groups/{g}/keys")
            devs, seen = [], set()
            with hl.Timer(self.ctx.stats, "client.verify_bundle"):
                for b in bundles:
                    for d in hl.certified_devices(b):
                        if d["device_id"] not in seen:
                            seen.add(d["device_id"])
                            d["_user"] = b.get("user_id")
                            devs.append(d)
            self.gkeys[gid] = devs
        return self.gkeys[gid]

    # -- actions --
    async def start_burst(self) -> None:
        with hl.Timer(self.ctx.stats, "app.start_burst"):
            await asyncio.gather(*(self.call(m, p, op) for m, p, op in START_BURST), return_exceptions=True)

    def _track(self, envelopes: list[dict], recipients_online: bool, kind: str, t0: float) -> None:
        for e in envelopes:
            if e["dev"] != self.dev and recipients_online:
                self.ctx.pending[e["n"]] = (t0, kind)
                self.ctx.stats.counters[f"expected.{kind}"] += 1

    async def send_direct(self, to: str, kind: str = "text", attachment_id: str | None = None) -> None:
        plain = {"v": 1, "t": kind, "sent_at": int(time.time() * 1000), "to": to}
        if kind == "text":
            plain["text"] = "load " + "x" * self.rng.randint(5, 120)
        else:
            plain.update({"att": attachment_id, "key": proto.b64u(os.urandom(32))})
        raw = json.dumps(plain, separators=(",", ":")).encode()
        for attempt in (0, 1):
            devices = (await self.devices_for(to, refresh=attempt == 1)) + (await self.devices_for(self.su.id))
            with hl.Timer(self.ctx.stats, "client.seal_direct"):
                envs = hl.seal_for(raw, self.keys, self.dev, devices)
            body = {"to": to, "kind": kind, "envelopes": envs, "client_id": os.urandom(12).hex()}
            if attachment_id:
                body["attachment_id"] = attachment_id
            t0 = time.perf_counter()
            self._track(envs, to in self.ctx.online, "direct", t0)
            try:
                await self.call("POST", "/api/messages", f"POST /api/messages ({'text' if kind == 'text' else kind})", json_body=body)
                return
            except hl.HttpError as e:
                for x in envs:
                    self.ctx.pending.pop(x["n"], None)
                if e.status == 400 and "device" in e.detail.lower() and attempt == 0:
                    continue
                raise

    async def send_group(self, gid: str) -> None:
        plain = {"v": 1, "t": "text", "text": "group load " + "y" * self.rng.randint(5, 120), "sent_at": int(time.time() * 1000), "g": gid}
        raw = json.dumps(plain, separators=(",", ":")).encode()
        for attempt in (0, 1):
            devices = await self.group_devices(gid, refresh=attempt == 1)
            with hl.Timer(self.ctx.stats, "client.seal_group"):
                envs = hl.seal_for(raw, self.keys, self.dev, devices)
            t0 = time.perf_counter()
            for e, d in zip(envs, devices):
                if e["dev"] != self.dev and d.get("_user") in self.ctx.online:
                    self.ctx.pending[e["n"]] = (t0, "group")
                    self.ctx.stats.counters["expected.group"] += 1
            try:
                await self.call("POST", f"/api/groups/{gid}/messages", "POST /api/groups/{g}/messages",
                                json_body={"kind": "text", "envelopes": envs, "client_id": os.urandom(12).hex()})
                return
            except hl.HttpError as e:
                for x in envs:
                    self.ctx.pending.pop(x["n"], None)
                if e.status == 400 and "device" in e.detail.lower() and attempt == 0:
                    continue
                raise

    async def read_direct(self, other: str) -> None:
        msgs = await self.call("GET", f"/api/messages/{other}?limit=50", "GET /api/messages/{user}")
        newest = max((m["id"] for m in msgs if m["sender_id"] == other), default=0)
        if newest > self.read_upto.get(other, 0):
            self.read_upto[other] = newest
            await self.call("POST", "/api/messages/read", "POST /api/messages/read", json_body={"with_user": other, "up_to": newest})

    async def read_group(self, gid: str) -> None:
        msgs = await self.call("GET", f"/api/groups/{gid}/messages?limit=50", "GET /api/groups/{g}/messages")
        newest = max((m["id"] for m in msgs), default=0)
        if newest > self.gread_upto.get(gid, 0):
            self.gread_upto[gid] = newest
            await self.call("POST", f"/api/groups/{gid}/read?up_to={newest}", "POST /api/groups/{g}/read")

    async def photo(self, to: str) -> None:
        size = int(min(self.ctx.args.photo_max_kb, max(8, self.rng.lognormvariate(4.0, 0.7))) * 1024)  # median ≈ 55 KB
        data = os.urandom(size)
        att = await self.call("POST", "/api/attachments", "POST /api/attachments (upload)",
                              files={"file": ("photo.bin", data, "application/octet-stream")}, data={"to": to, "kind": "image"})
        self.ctx.stats.counters["upload.bytes"] += size
        await self.send_direct(to, kind="image", attachment_id=att["id"])

    async def typing(self, to: str) -> None:
        if self.ws is not None:
            await self.ws.send(json.dumps({"type": "typing", "to": to}))
            self.ctx.stats.counters["ws.sent.typing"] += 1

    async def background(self) -> None:
        await self.close_ws()
        await asyncio.sleep(self.rng.uniform(1, 5))
        if self.ctx.stop:
            return
        await self.connect_ws()
        await self.start_burst()

    async def act(self, action: str) -> None:
        su = self.su
        if action == "direct_text" and su.contacts:
            await self.send_direct(self.rng.choice(su.contacts))
        elif action == "typing_then_text" and su.contacts:
            to = self.rng.choice(su.contacts)
            await self.typing(to)
            await asyncio.sleep(self.rng.uniform(0.5, 2.0))
            await self.send_direct(to)
        elif action == "group_text" and su.groups:
            if self.ctx.args.group_pick == "largest":
                await self.send_group(max(su.groups, key=lambda g: self.ctx.group_sizes.get(g, 0)))
            else:
                await self.send_group(self.rng.choice(su.groups))
        elif action == "read_direct" and su.contacts:
            await self.read_direct(self.rng.choice(su.contacts))
        elif action == "read_group" and su.groups:
            await self.read_group(self.rng.choice(su.groups))
        elif action == "conversations":
            await self.call("GET", "/api/conversations", "GET /api/conversations")
        elif action == "groups_list":
            await self.call("GET", "/api/groups", "GET /api/groups")
        elif action == "photo" and su.contacts:
            await self.photo(self.rng.choice(su.contacts))
        elif action == "search":
            await self.call("GET", f"/api/people?q=load+user+{self.rng.randint(0, 99)}&limit=20", "GET /api/people?q=")
        elif action == "background":
            await self.background()

    async def life(self, start_delay: float, stop_at: float, mix: list[tuple[str, int]]) -> None:
        await asyncio.sleep(start_delay)
        if self.ctx.stop:
            return
        try:
            await self.connect_ws()
            if self.active or not self.ctx.args.idle_no_burst:
                await self.start_burst()
        except Exception:  # noqa: BLE001 (counted)
            return
        if not self.active:
            return  # an idle user: online, socket open, nothing else
        names, weights = [m for m, _ in mix], [w for _, w in mix]
        while not self.ctx.stop:
            await asyncio.sleep(max(0.05, self.rng.expovariate(1.0 / self.ctx.args.think)))
            if self.ctx.stop or time.monotonic() >= stop_at:
                break
            action = self.rng.choices(names, weights)[0]
            self.ctx.inflight += 1
            try:
                with hl.Timer(self.ctx.stats, f"action.{action}"):
                    await self.act(action)
            except Exception as e:  # noqa: BLE001  (already counted per request; this counts failed actions)
                self.ctx.stats.error(f"action.{action}", type(e).__name__ if not isinstance(e, hl.HttpError) else str(e.status), str(e))
            finally:
                self.ctx.inflight -= 1
            if self.ws is None and not self.ctx.stop:
                try:
                    await self.connect_ws()
                except Exception:  # noqa: BLE001
                    pass


def parse_mix(text: str | None, only: str | None = None) -> list[tuple[str, int]]:
    if only:
        if only not in DEFAULT_MIX:
            raise SystemExit(f"unknown action {only!r}; known: {', '.join(DEFAULT_MIX)}")
        return [(only, 1)]
    mix = dict(DEFAULT_MIX)
    if text:
        for part in text.split(","):
            k, v = part.split("=")
            if k.strip() not in DEFAULT_MIX:
                raise SystemExit(f"unknown action {k!r}; known: {', '.join(DEFAULT_MIX)}")
            mix[k.strip()] = int(v)
    return [(k, v) for k, v in mix.items() if v > 0]


def ist_guard(args) -> None:
    if args.no_time_guard:
        return
    ist = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    if 7 <= ist.hour < 8:
        raise SystemExit(f"refusing to load-test at {ist:%H:%M} IST (team rule: none 07:00–08:00). --no-time-guard overrides.")


def server_code_state() -> dict:
    """Which server code was measured: HEAD plus a hash of the uncommitted server/ diff (the team edits live)."""
    import hashlib  # noqa: PLC0415
    import subprocess  # noqa: PLC0415

    try:
        head = subprocess.run(["git", "-C", str(hl.REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
        diff = subprocess.run(["git", "-C", str(hl.REPO), "diff", "HEAD", "--", "server/app"], capture_output=True, timeout=20).stdout
        return {"head": head, "server_app_diff_sha": hashlib.sha256(diff).hexdigest()[:12], "diff_bytes": len(diff)}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def cpu_per_request(sampler: hl.Sampler, window, http_ops: dict) -> float | None:
    """Server CPU time per HTTP request in the window (ms) — the number that survives a noisy shared machine:
    other tenants change how much CPU the server GETS, not how much a request COSTS. WebSocket fan-out work done
    inside a request is included in that request."""
    rows = [r for r in sampler.rows if window[0] <= r["t"] < window[1] and isinstance(r.get("srv_cpu"), (int, float))]
    reqs = sum(v["per_s"] for v in http_ops.values())
    if not rows or not reqs:
        return None
    cpu_frac = sum(r["srv_cpu"] for r in rows) / len(rows) / 100
    return round(1000 * cpu_frac / reqs, 2)


def print_report(rep: dict) -> None:
    a = rep["config"]
    print(f"\n=== {a['active']} active + {a['idle']} idle users, think {a['think']} s, {a['duration']} s "
          f"(steady window {rep['window'][0]:.0f}–{rep['window'][1]:.0f} s) ===")
    print(f"{'operation':44s} {'n':>6s} {'/s':>7s} {'p50':>8s} {'p95':>8s} {'p99':>8s} {'max':>8s}  errors")
    for op, v in rep["ops"].items():
        if v["n"] == 0 and not v["errors"]:
            continue
        print(f"{op:44s} {v['n']:6d} {v['per_s']:7.1f} {v['p50']:8.1f} {v['p95']:8.1f} {v['p99']:8.1f} {v['max']:8.1f}  {v['errors'] or ''}")
    print(f"HTTP requests/s (steady): {rep['http_per_s']}   errors: {rep['http_errors']}   "
          f"deliveries {rep['delivered']} of {rep['expected']} expected   server CPU per request: {rep['srv_cpu_ms_per_request']} ms")
    print("resources:", json.dumps(rep["resources"]))
    if rep["error_examples"]:
        print("error examples:")
        for k, v in list(rep["error_examples"].items())[:12]:
            print(f"  {k}: {v}")


async def amain(args) -> int:
    meta, users, seed_groups = hl.load_seed(args.seed)
    need = args.active + args.idle
    if need > len(users):
        raise SystemExit(f"the seed has {len(users)} users; --active + --idle = {need}")
    stats = hl.Stats()
    limits = httpx.Limits(max_connections=args.http_conns, max_keepalive_connections=args.http_conns)
    clients = [httpx.AsyncClient(base_url=s.strip(), timeout=httpx.Timeout(args.timeout), limits=limits)
               for s in args.server.split(",")]
    ctx = Ctx(args, stats, clients)
    ctx.group_sizes = {g: len(m) for g, m in seed_groups.items()}
    mix = parse_mix(args.mix, args.only)
    # --spread contiguous (default): active users are neighbours on the ring, so most of their contacts and group
    # members are online too (a busy community). --spread even: every k-th user, so most contacts are offline
    # (messages then go to offline phones: stored, pushed, fetched later).
    order = list(range(len(users)))
    if args.spread == "even":
        step = max(1, len(users) // max(1, args.active))
        active_idx = order[::step][: args.active]
    else:
        active_idx = order[: args.active]
    chosen = set(active_idx)
    rest = [i for i in order if i not in chosen][: args.idle]
    sampler = hl.Sampler([int(p) for p in str(args.pid).split(",")] if args.pid else None, args.pg_dsn if args.pg_db else None, args.pg_db)
    sampler.start(stats)
    t_start = time.monotonic()
    stop_at = t_start + args.duration
    people = [LoadUser(users[i], ctx, True) for i in active_idx] + [LoadUser(users[i], ctx, False) for i in rest]
    random.Random(args.rng_seed).shuffle(people)
    tasks = [asyncio.create_task(p.life(args.ramp * n / max(1, len(people)), stop_at, mix)) for n, p in enumerate(people)]
    print(f"[run] {len(active_idx)} active + {len(rest)} idle users from {args.seed}; ramp {args.ramp} s, "
          f"think {args.think} s, {args.duration} s total", flush=True)
    while time.monotonic() < stop_at:
        await asyncio.sleep(min(10, max(0.1, stop_at - time.monotonic())))
        s = sampler.rows[-1] if sampler.rows else {}
        print(f"[run] t={stats.now():5.0f}s online={len(ctx.online)} inflight={ctx.inflight} srv_cpu={s.get('srv_cpu')}% "
              f"rss={s.get('srv_rss_mb')}MB pg={s.get('pg_states')} load1={s.get('load1')}", flush=True)
    ctx.stop = True
    window = (min(args.duration, args.ramp + args.settle), args.duration)
    done, pending = await asyncio.wait(tasks, timeout=15)
    for t in pending:
        t.cancel()
    await sampler.stop()
    ops = stats.summary(window)
    await asyncio.gather(*(p.close_ws() for p in people), return_exceptions=True)
    for c in clients:
        await c.aclose()
    http_ops = {k: v for k, v in ops.items() if k.split(" ")[0] in ("GET", "POST", "PATCH", "PUT", "DELETE")}
    rep = {
        "config": {k: v for k, v in vars(args).items()}, "seed_meta": meta, "code": server_code_state(), "window": window, "ops": ops,
        "http_per_s": round(sum(v["per_s"] for v in http_ops.values()), 1),
        "http_errors": sum(sum(v["errors"].values()) for v in http_ops.values()),
        "expected": stats.counters.get("expected.direct", 0) + stats.counters.get("expected.group", 0),
        "delivered": len(stats.samples.get("deliver.direct", [])) + len(stats.samples.get("deliver.group", [])),
        "counters": dict(stats.counters), "resources": sampler.summary(window),
        "srv_cpu_ms_per_request": cpu_per_request(sampler, window, http_ops), "samples": sampler.rows,
        "error_examples": stats.error_examples, "left_inflight": len(pending),
        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    print_report(rep)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1, default=str)
        print(f"[run] report: {args.out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", required=True)
    ap.add_argument("--server", default="http://127.0.0.1:8205",
                    help="comma-separated for several workers: user i talks to server i mod n (no load balancer)")
    ap.add_argument("--active", type=int, default=20)
    ap.add_argument("--idle", type=int, default=0)
    ap.add_argument("--idle-no-burst", action="store_true", help="idle users only open their socket (no start-up GETs)")
    ap.add_argument("--ws-compression", choices=("deflate", "none"), default="deflate",
                    help="offer permessage-deflate (OkHttp on Android does; the default here) or not")
    ap.add_argument("--think", type=float, default=5.0, help="mean seconds between one active user's actions")
    ap.add_argument("--mix", help="override action weights, e.g. photo=0,background=5")
    ap.add_argument("--only", help="every action is this one (cost of one action type), e.g. group_text")
    ap.add_argument("--group-pick", choices=("random", "largest"), default="random",
                    help="group_text goes to a random group of the user, or always to its largest (fan-out tests)")
    ap.add_argument("--duration", type=float, default=90)
    ap.add_argument("--ramp", type=float, default=15)
    ap.add_argument("--settle", type=float, default=5, help="seconds after the ramp before the measured window starts")
    ap.add_argument("--open-ratio", type=float, default=0.1)
    ap.add_argument("--download-ratio", type=float, default=0.5)
    ap.add_argument("--photo-max-kb", type=float, default=400)
    ap.add_argument("--http-conns", type=int, default=64, help="harness HTTP connection pool")
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--pid", help="server process id(s), comma-separated for several workers (CPU/RSS/fds summed)")
    ap.add_argument("--pg-db", help="the server's database name (backends, their CPU, pg_stat_activity)")
    ap.add_argument("--pg-dsn", default="postgresql://postgres:devpassword@localhost:5432/postgres")
    ap.add_argument("--spread", choices=("contiguous", "even"), default="contiguous")
    ap.add_argument("--rng-seed", type=int, default=5)
    ap.add_argument("--out")
    ap.add_argument("--allow-long", action="store_true")
    ap.add_argument("--no-time-guard", action="store_true")
    args = ap.parse_args()
    if args.duration > 120 and not args.allow_long:
        ap.error("runs are capped at 120 s on the shared machine (--allow-long on staging)")
    ist_guard(args)
    return asyncio.run(amain(args))


if __name__ == "__main__":
    sys.exit(main())
