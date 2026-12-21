"""Shared code for the Hey load harness (tools/load/): the social graph, the seed file, an async scripted user, the
metrics recorder and the server/PostgreSQL samplers.

The protocol code is NOT copied: sealing, opening and key handling come from server/tools/e2e_peer.py (the CI
peer), which is checked against PROTOCOL-vectors.json — the same bytes as the Android and iPhone apps. This module
only adds what a load test needs on top: asyncio + httpx + websockets, caches, timing.

TEST TOOL. It creates fake accounts and floods a server with traffic. Point it only at a local or staging server
that you own and that holds no real people (docs/CAPACITY.md §5).
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "server" / "tools"))

import e2e_peer as proto  # noqa: E402  (server/tools/e2e_peer.py: Keys, seal, open_envelope, b64u, unb64u, …)
import nacl.bindings as sodium  # noqa: E402
from nacl.signing import VerifyKey  # noqa: E402

TERMS_FALLBACK = None  # filled from GET /api/legal/version when seeding through the API


# ---- the social graph ----------------------------------------------------------------------------------------------

def ring_graph(n: int, contacts: int) -> list[tuple[int, int]]:
    """A ring lattice: user i is connected to the `contacts // 2` next users on each side (so `contacts` each).
    Deterministic, every user has the same degree, and groups built from neighbours are all mutual contacts."""
    half = max(1, contacts // 2)
    edges = set()
    for i in range(n):
        for d in range(1, half + 1):
            j = (i + d) % n
            if i != j:
                edges.add((min(i, j), max(i, j)))
    return sorted(edges)


def ring_groups(n: int, contacts: int, group_every: int) -> list[list[int]]:
    """One group per `group_every` users: the creator plus its `contacts // 2` neighbours on each side, i.e. all of
    the creator's contacts (the server only lets you add your own contacts). Size = contacts + 1."""
    if group_every <= 0:
        return []
    half = max(1, contacts // 2)
    out = []
    for c in range(0, n, group_every):
        members = [c] + [(c + d) % n for d in range(1, half + 1)] + [(c - d) % n for d in range(1, half + 1)]
        out.append(list(dict.fromkeys(members)))
    return out


# ---- the seed file -------------------------------------------------------------------------------------------------

@dataclass
class SeedUser:
    idx: int
    id: str
    token: str
    phone: str
    username: str
    name: str
    sign_seed: str  # b64url; the device keys are rebuilt from these, so the run can open what it receives
    spk_seed: str
    spk_id: int = 1
    contacts: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)

    def keys(self) -> proto.Keys:
        return proto.Keys(sign_seed=proto.unb64u(self.sign_seed), spk_seed=proto.unb64u(self.spk_seed), spk_id=self.spk_id)


def new_seeds() -> tuple[str, str]:
    return proto.b64u(os.urandom(32)), proto.b64u(os.urandom(32))


def device_registration(user_id: str, k: proto.Keys, name: str = "Load test") -> dict:
    """The body of POST /api/keys/device (PROTOCOL.md §4.1), exactly as e2e_peer.Peer.sign_up sends it."""
    return {"kind": "phone", "name": name, "sign_pk": proto.b64u(k.sign_pk), "spk_id": k.spk_id,
            "spk_pk": proto.b64u(k.spk_pk), "spk_sig": k.spk_sig(), "cert": k.cert(user_id)}


def save_seed(path: str, meta: dict, users: list[SeedUser], groups: dict[str, list[str]]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "users": [u.__dict__ for u in users], "groups": groups}, f)
    os.replace(tmp, path)


def load_seed(path: str) -> tuple[dict, list[SeedUser], dict[str, list[str]]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return raw["meta"], [SeedUser(**u) for u in raw["users"]], raw["groups"]


# ---- metrics -------------------------------------------------------------------------------------------------------

def pct(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return float("nan")
    k = (len(sorted_vals) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return sorted_vals[lo] if lo == hi else sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


class Stats:
    """Latency samples (start time, ms) per operation, errors per operation and status, plain counters."""

    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.samples: dict[str, list[tuple[float, float]]] = defaultdict(list)
        self.errors: dict[str, Counter] = defaultdict(Counter)
        self.error_examples: dict[str, str] = {}
        self.counters: Counter = Counter()

    def now(self) -> float:
        return time.monotonic() - self.t0

    def add(self, op: str, started: float, ms: float) -> None:
        self.samples[op].append((started, ms))

    def error(self, op: str, kind: str, example: str = "") -> None:
        self.errors[op][kind] += 1
        key = f"{op} {kind}"
        if example and key not in self.error_examples:
            self.error_examples[key] = example[:300]

    def summary(self, window: tuple[float, float] | None = None) -> dict:
        lo, hi = window or (0.0, float("inf"))
        dur = (min(hi, self.now()) - lo) if window else self.now()
        out = {}
        for op in sorted(set(self.samples) | set(self.errors)):
            vals = sorted(ms for t, ms in self.samples.get(op, []) if lo <= t < hi)
            errs = dict(self.errors.get(op, {}))
            out[op] = {
                "n": len(vals), "per_s": round(len(vals) / dur, 2) if dur > 0 else 0.0,
                "p50": round(pct(vals, 0.50), 1), "p95": round(pct(vals, 0.95), 1), "p99": round(pct(vals, 0.99), 1),
                "max": round(vals[-1], 1) if vals else float("nan"), "errors": errs,
            }
        return out


class Timer:
    def __init__(self, stats: Stats, op: str) -> None:
        self.stats, self.op = stats, op

    def __enter__(self):
        self.t = self.stats.now()
        self.p = time.perf_counter()
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            self.stats.add(self.op, self.t, (time.perf_counter() - self.p) * 1000)
        return False


# ---- process + database samplers -----------------------------------------------------------------------------------

CLK = os.sysconf("SC_CLK_TCK")


def proc_cpu_seconds(pid: int) -> float | None:
    try:
        with open(f"/proc/{pid}/stat") as f:
            parts = f.read().rsplit(")", 1)[1].split()
        return (int(parts[11]) + int(parts[12])) / CLK  # utime + stime
    except (OSError, IndexError, ValueError):
        return None


def proc_rss_mb(pid: int) -> float | None:
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        return None
    return None


def proc_fds(pid: int) -> int | None:
    try:
        return len(os.listdir(f"/proc/{pid}/fd"))
    except OSError:
        return None


def pg_backend_pids(dbname: str) -> list[int]:
    """PostgreSQL backends serving `dbname` (their process title is 'postgres: <user> <db> <client> <state>')."""
    out = []
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            with open(f"/proc/{p}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if cmd.startswith("postgres: ") and f" {dbname} " in cmd:
            out.append(int(p))
    return out


class Sampler:
    """Once a second: CPU % and RSS of the server process (and of this harness), its open fds, the PostgreSQL
    backends of the load database (count by state, their CPU), and the host load average."""

    def __init__(self, server_pid, pg_dsn: str | None, pg_db: str | None, interval: float = 1.0) -> None:
        # server_pid: one pid, or a list (several workers: CPU, RSS and fds are summed)
        pids = server_pid if isinstance(server_pid, list) else ([server_pid] if server_pid else [])
        self.pids = pids
        self.pid = pids[0] if pids else None
        self.pg_dsn, self.pg_db, self.interval = pg_dsn, pg_db, interval
        self.rows: list[dict] = []
        self._task: asyncio.Task | None = None
        self._pg_cpu_prev: dict[int, float] = {}
        self.held_queries: Counter = Counter()  # last statement of connections idle in transaction ≥ 0.5 s

    async def _pg_states(self, conn) -> dict:
        rows = await conn.fetch("SELECT coalesce(state, '?') AS s, count(*) AS n FROM pg_stat_activity WHERE datname = $1 "
                                "AND pid <> pg_backend_pid() GROUP BY 1", self.pg_db)
        return {r["s"]: r["n"] for r in rows}

    async def run(self, stats: Stats) -> None:
        conn = None
        if self.pg_dsn:
            try:
                import asyncpg  # noqa: PLC0415

                conn = await asyncpg.connect(self.pg_dsn)
            except Exception as e:  # noqa: BLE001
                print(f"[sampler] no PostgreSQL stats: {e}", flush=True)
        me = os.getpid()
        prev_t = time.monotonic()
        def srv_cpu():
            v = [proc_cpu_seconds(p) for p in self.pids]
            return None if not v or None in v else sum(v)

        def srv_sum(fn):
            v = [fn(p) for p in self.pids]
            return None if not v or None in v else sum(v)

        prev_srv = srv_cpu()
        prev_me = proc_cpu_seconds(me)
        try:
            while True:
                await asyncio.sleep(self.interval)
                t = time.monotonic()
                dt = t - prev_t
                prev_t = t
                row: dict = {"t": round(stats.now(), 1), "load1": round(os.getloadavg()[0], 2)}
                if self.pids:
                    c = srv_cpu()
                    if c is not None and prev_srv is not None:
                        row["srv_cpu"] = round(100 * (c - prev_srv) / dt, 1)
                    prev_srv = c
                    row["srv_rss_mb"] = srv_sum(proc_rss_mb)
                    row["srv_fds"] = srv_sum(proc_fds)
                c = proc_cpu_seconds(me)
                if c is not None and prev_me is not None:
                    row["harness_cpu"] = round(100 * (c - prev_me) / dt, 1)
                prev_me = c
                if self.pg_db:
                    total, now_cpu = 0.0, {}
                    for p in pg_backend_pids(self.pg_db):
                        v = proc_cpu_seconds(p)
                        if v is None:
                            continue
                        now_cpu[p] = v
                        total += v - self._pg_cpu_prev.get(p, v)
                    self._pg_cpu_prev = now_cpu
                    row["pg_cpu"] = round(100 * total / dt, 1)
                    row["pg_backends"] = len(now_cpu)
                if conn is not None:
                    try:
                        row["pg_states"] = await self._pg_states(conn)
                        # Connections held open by the app while it does something else (waits for the event loop,
                        # sends on sockets…): how long, and the last statement each ran — that names the code path.
                        held = await conn.fetch(
                            "SELECT extract(epoch FROM now() - state_change) AS age, left(query, 160) AS q "
                            "FROM pg_stat_activity WHERE datname = $1 AND state = 'idle in transaction'", self.pg_db)
                        if held:
                            row["iit_max_s"] = round(max(float(h["age"]) for h in held), 2)
                            for h in held:
                                if float(h["age"]) >= 0.5:
                                    self.held_queries[" ".join(h["q"].split())] += 1
                    except Exception:  # noqa: BLE001
                        pass
                self.rows.append(row)
        finally:
            if conn is not None:
                await conn.close()

    def start(self, stats: Stats) -> None:
        self._task = asyncio.create_task(self.run(stats))

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def summary(self, window: tuple[float, float] | None = None) -> dict:
        lo, hi = window or (0.0, float("inf"))
        rows = [r for r in self.rows if lo <= r["t"] < hi] or self.rows

        def agg(key):
            v = sorted(r[key] for r in rows if isinstance(r.get(key), (int, float)))
            return {"mean": round(sum(v) / len(v), 1), "p95": round(pct(v, 0.95), 1), "max": round(v[-1], 1)} if v else None

        active = sorted(r.get("pg_states", {}).get("active", 0) for r in rows)
        total = sorted(sum(r.get("pg_states", {}).values()) for r in rows)
        return {"srv_cpu_pct": agg("srv_cpu"), "srv_rss_mb": agg("srv_rss_mb"), "srv_fds": agg("srv_fds"),
                "harness_cpu_pct": agg("harness_cpu"), "pg_cpu_pct": agg("pg_cpu"), "load1": agg("load1"),
                "idle_in_txn_max_s": agg("iit_max_s"),
                "held_ge_0_5s_last_query": dict(self.held_queries.most_common(8)),
                "pg_conns_total": {"mean": round(sum(total) / len(total), 1), "max": total[-1]} if total else None,
                "pg_conns_active": {"mean": round(sum(active) / len(active), 1), "max": active[-1]} if active else None}


# ---- HTTP helper ---------------------------------------------------------------------------------------------------

class HttpError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"HTTP {status}: {detail}")
        self.status, self.detail = status, detail


async def api(client: httpx.AsyncClient, method: str, path: str, token: str | None = None, *, json_body=None,
              stats: Stats | None = None, op: str | None = None, **kw):
    """One request. With `stats`, the latency goes under `op` (default "METHOD /path-template") and failures are
    counted by status (or exception class)."""
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    op = op or f"{method} {path}"
    t = stats.now() if stats else 0.0
    p = time.perf_counter()
    try:
        r = await client.request(method, path, json=json_body, headers=headers, **kw)
    except Exception as e:  # noqa: BLE001  (timeouts, resets: counted, then raised)
        if stats:
            stats.error(op, type(e).__name__, str(e))
        raise
    ms = (time.perf_counter() - p) * 1000
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:  # noqa: BLE001
            detail = r.text
        if stats:
            stats.error(op, str(r.status_code), str(detail))
        raise HttpError(r.status_code, str(detail)[:300])
    if stats:
        stats.add(op, t, ms)
    return r.json() if r.content else None


def certified_devices(bundle: dict) -> list[dict]:
    """PROTOCOL.md §1.2, as e2e_peer.Peer.certified_devices: only devices whose cert and prekey signature verify."""
    out = []
    ident = proto.unb64u(bundle["identity_pk"]) if bundle.get("identity_pk") else None
    if ident is None:
        return out
    for d in bundle.get("devices", []):
        try:
            sign_pk = proto.unb64u(d["sign_pk"])
            VerifyKey(ident).verify(b"HeyDevice/v1" + d["device_id"].encode() + sign_pk, proto.unb64u(d["cert"]))
            VerifyKey(sign_pk).verify(b"HeySPK/v1" + int(d["spk_id"]).to_bytes(4, "big") + proto.unb64u(d["spk_pk"]),
                                      proto.unb64u(d["spk_sig"]))
            d = dict(d)
            d["_idx"] = sodium.crypto_sign_ed25519_pk_to_curve25519(sign_pk)
            out.append(d)
        except Exception:  # noqa: BLE001
            continue
    return out


def seal_for(plaintext: bytes, keys: proto.Keys, from_dev: str, devices: list[dict]) -> list[dict]:
    return [proto.seal(plaintext, keys, from_dev, d["device_id"], d["_idx"], proto.unb64u(d["spk_pk"]), int(d["spk_id"]))
            for d in devices]
