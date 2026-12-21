"""Night 3 (docs/SCALING.md): several worker processes behind one load balancer.

Two (or three) `Hub` instances — each one a worker — are joined through a bus, and every test proves something a
single process got for free: an event made on worker A reaches a socket held by worker B, presence is the same
everywhere, closing a revoked token's sockets reaches every worker, a lost bus message is repaired, a dead worker's
users go offline once, and rate limits / pending-socket slots / leases are shared.

Each test runs against every bus available here:
  - "memory": MemoryBus — always (no dependency);
  - "fakeredis": RedisBus on fakeredis — when `fakeredis` is installed (it is not in requirements.txt);
  - "redis": RedisBus on a real Redis — when REDIS_TEST_URL is set (e.g. redis://127.0.0.1:6379/15).
"""

import asyncio
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

from app import scale
from app.realtime import Hub
from app.scale.bus import MemoryBroker, MemoryBus

BACKENDS = ["memory"]
try:
    import fakeredis  # noqa: F401

    BACKENDS.append("fakeredis")
except ImportError:
    pass
if os.getenv("REDIS_TEST_URL"):
    BACKENDS.append("redis")


class Backend:
    """Makes buses that share one broker (one MemoryBroker, one fake server, or one real Redis + key prefix)."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.prefix = f"t{secrets.token_hex(4)}"
        self.broker = MemoryBroker() if kind == "memory" else None
        self.server = None
        if kind == "fakeredis":
            import fakeredis  # noqa: PLC0415

            self.server = fakeredis.FakeServer()

    def bus(self, worker_id: str):
        if self.kind == "memory":
            return MemoryBus(self.broker, worker_id)
        from app.scale.redis_bus import RedisBus  # noqa: PLC0415

        if self.kind == "fakeredis":
            import fakeredis  # noqa: PLC0415

            client = fakeredis.FakeAsyncRedis(server=self.server, decode_responses=True)
            return RedisBus("", worker_id, prefix=self.prefix, client=client)
        return RedisBus(os.environ["REDIS_TEST_URL"], worker_id, prefix=self.prefix)


@pytest.fixture(params=BACKENDS)
def backend(request):
    yield Backend(request.param)
    scale.activate(None)


class FakeSocket:
    def __init__(self) -> None:
        self.got: list[dict] = []
        self.closed: int | None = None

    async def send_json(self, event: dict) -> None:
        if self.closed is not None:
            raise RuntimeError("closed")
        self.got.append(event)

    async def close(self, code: int = 1000) -> None:
        self.closed = code


async def until(cond, timeout: float = 10.0, what: str = "condition") -> None:
    end = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > end:
            raise AssertionError(f"timed out waiting for {what}")
        await asyncio.sleep(0.005)


async def workers(backend: Backend, *names: str) -> list[Hub]:
    hubs = []
    for n in names:
        h = Hub()
        await h.start(backend.bus(n))
        hubs.append(h)
    # everyone knows everyone (snapshots answered, heartbeats exchanged)
    for h in hubs:
        await h.tick()
    await until(lambda: all(set(h.remote) == {o.worker_id for o in hubs if o is not h} for h in hubs), what="replicas")
    return hubs


async def stop(*hubs: Hub) -> None:
    for h in hubs:
        await h.stop()


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, timeout=30))


# ---- delivery across workers ----------------------------------------------------------------------------------

def test_an_event_sent_on_worker_a_reaches_a_socket_on_worker_b(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        sock = FakeSocket()
        await b.add("u1", sock, "dev1")
        await until(lambda: a.is_online("u1"), what="A to see u1 online")
        event = {"type": "message", "message": {"id": 7, "text": "héllo"}}
        await a.send("u1", event)
        await until(lambda: sock.got == [event], what="B's socket to get A's event")
        assert not a.sockets.get("u1"), "A holds no socket of u1: the event travelled over the bus"
        await stop(a, b)

    run(go())


def test_presence_is_the_same_on_every_worker(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        s1, s2 = FakeSocket(), FakeSocket()
        assert await b.add("u1", s1, "phone") is True  # first socket anywhere: they just came online
        await until(lambda: a.is_online("u1"))
        assert a.connected_devices("u1") == {"phone"}
        assert await a.add("u1", s2, "web") is False  # already online (through B)
        await until(lambda: b.connected_devices("u1") == {"phone", "web"})
        assert "u1" in a.online_user_ids() and "u1" in b.online_user_ids()
        assert await a.remove("u1", s2) is False  # still on B: not offline
        await until(lambda: b.connected_devices("u1") == {"phone"})
        assert await b.remove("u1", s1) is True  # the last socket anywhere
        await until(lambda: not a.is_online("u1"), what="A to see u1 offline")
        await stop(a, b)

    run(go())


def test_send_many_is_one_bus_message_per_worker_not_per_user(backend):
    async def go():
        a, b, c = await workers(backend, "w-a", "w-b", "w-c")
        socks = {}
        for i, h in enumerate((a, b, b, b, c)):
            socks[f"m{i}"] = s = FakeSocket()
            await h.add(f"m{i}", s, f"d{i}")
        await until(lambda: all(a.is_online(u) for u in socks), what="A to see every member")
        sent: list = []
        real = a.bus.publish

        async def counting(batch):
            sent.extend(batch)
            return await real(batch)

        a.bus.publish = counting
        event = {"type": "groups_changed"}
        await a.send_many(list(socks) + ["nobody"], event)
        await until(lambda: all(s.got == [event] for s in socks.values()), what="every member's socket")
        sends = [(t, m) for t, m in sent if m["op"] == "send"]
        assert sorted(t for t, _ in sends) == ["w-b", "w-c"], sends
        assert next(m for t, m in sends if t == "w-b")["us"] == ["m1", "m2", "m3"]
        await stop(a, b, c)

    run(go())


def test_each_remote_device_gets_its_own_envelope(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        phone, web, old = FakeSocket(), FakeSocket(), FakeSocket()
        await b.add("u1", phone, "phone")
        await b.add("u1", web, "web")
        await b.add("u1", old, None)  # a pre-v5 phone socket: no device
        here = FakeSocket()
        await a.add("u1", here, "web")  # the same device open on A too
        await until(lambda: a.connected_devices("u1") == {"phone", "web", None})
        built: list = []

        def build(dev):
            built.append(dev)
            return {"type": "message", "envelope": f"for-{dev}"}

        await a.send_envelopes("u1", build)
        await until(lambda: phone.got and web.got and old.got)
        assert phone.got == [{"type": "message", "envelope": "for-phone"}]
        assert web.got == [{"type": "message", "envelope": "for-web"}]
        assert old.got == [{"type": "message", "envelope": "for-None"}]
        assert here.got == [{"type": "message", "envelope": "for-web"}]
        assert sorted(built, key=str) == sorted(["phone", "web", None], key=str), "each envelope built once"
        await a.send_device("u1", "phone", {"type": "only-phone"})
        await until(lambda: len(phone.got) == 2)
        assert phone.got[-1] == {"type": "only-phone"} and len(web.got) == 1 and len(here.got) == 1
        await stop(a, b)

    run(go())


# ---- closing sockets everywhere (revoked tokens) --------------------------------------------------------------

def test_closing_a_users_sockets_reaches_every_worker(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        keep, lose, other = FakeSocket(), FakeSocket(), FakeSocket()
        await b.add("u1", keep, "phone")
        await b.add("u1", lose, "web")
        await b.add("u2", other, "phone")
        await until(lambda: a.connected_devices("u1") == {"phone", "web"})
        await a.close_user("u1", 4401, keep_device="phone")
        await until(lambda: lose.closed == 4401)
        assert keep.closed is None and other.closed is None
        await a.close_user("u1", 4403)
        await until(lambda: keep.closed == 4403)
        assert other.closed is None
        await stop(a, b)

    run(go())


def test_closing_one_device_and_stale_phone_sessions_reaches_every_worker(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        laptop, old_phone, new_phone = FakeSocket(), FakeSocket(), FakeSocket()
        await b.add("u1", laptop, "laptop")
        await b.add("u1", old_phone, "u1", phone_version=3)
        await b.add("u1", new_phone, "u1", phone_version=4)
        await until(lambda: a.connected_devices("u1") == {"laptop", "u1"})
        await a.close_device("u1", "laptop")
        await until(lambda: laptop.closed == 4401)
        await a.close_stale_phone("u1", 4)
        await until(lambda: old_phone.closed == 4401)
        assert new_phone.closed is None
        await stop(a, b)

    run(go())


def test_closing_does_not_trust_the_replica(backend):
    """A socket the replica does not know about yet (a message lost or late) is still closed: closes go to every
    worker, not only to the ones the replica names."""
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        s = FakeSocket()
        await b.add("u1", s, "phone")
        await until(lambda: a.is_online("u1"))
        a._set_remote("w-b", "u1", frozenset())  # A's replica lost it
        assert not a.is_online("u1")
        await a.close_user("u1")
        await until(lambda: s.closed == 4401)
        await stop(a, b)

    run(go())


# ---- repair and failure -------------------------------------------------------------------------------------

def test_a_wrong_replica_is_repaired_by_the_next_heartbeat(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        s = FakeSocket()
        await b.add("real", s, "phone")
        await until(lambda: a.is_online("real"))
        # A's picture of B goes wrong both ways (as if two presence messages were lost)
        a._set_remote("w-b", "ghost", frozenset({"x"}))
        a._set_remote("w-b", "real", frozenset())
        assert a.is_online("ghost") and not a.is_online("real")
        await b.tick()  # B's digest no longer matches A's replica: A asks, B sends a snapshot
        await until(lambda: a.is_online("real") and not a.is_online("ghost"), what="repair")
        assert a.remote_digest["w-b"] == b._digest
        await stop(a, b)

    run(go())


def test_lost_presence_messages_are_repaired(backend):
    if backend.kind != "memory":
        pytest.skip("message loss is injected through the in-memory broker")

    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        backend.broker.drop = lambda wid, msg: msg.get("op") == "p"  # every presence message is lost
        s = FakeSocket()
        await b.add("u1", s, "phone")
        await b.flush()
        await asyncio.sleep(0.02)
        assert not a.is_online("u1")
        backend.broker.drop = None
        await b.tick()
        await until(lambda: a.is_online("u1"), what="repair after loss")
        await stop(a, b)

    run(go())


def test_a_dead_worker_is_dropped_and_its_users_go_offline_once(backend):
    async def go():
        a, b, c = await workers(backend, "w-a", "w-b", "w-c")
        gone_calls: list[tuple[str, list[str]]] = []
        for h in (a, b):
            h.on_gone = (lambda name: (lambda users: _record(gone_calls, name, users)))(h.worker_id)
        await c.add("only-on-c", FakeSocket(), "phone")
        await c.add("also-on-a", FakeSocket(), "phone")
        await a.add("also-on-a", FakeSocket(), "web")
        await until(lambda: b.is_online("only-on-c") and b.connected_devices("also-on-a") == {"phone", "web"})
        # C crashes: no "bye", its heartbeats just stop
        for t in c._tasks:
            t.cancel()
        await c.bus.stop()
        c.bus = None
        for h in (a, b):
            h.clock = lambda: 10**9  # long after C was last heard from (A and B heard each other just now)
        a.remote_seen["w-b"] = b.remote_seen["w-a"] = 10**9
        await a.tick()
        await b.tick()
        assert "w-c" not in a.remote and "w-c" not in b.remote
        assert not a.is_online("only-on-c") and not b.is_online("only-on-c")
        assert a.is_online("also-on-a") and b.is_online("also-on-a")
        assert gone_calls == [("w-a", ["only-on-c"])], gone_calls  # once, from the smallest surviving id
        await stop(a, b)

    run(go())


async def _record(calls, name, users):
    calls.append((name, sorted(users)))


def test_a_clean_shutdown_says_goodbye(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        await b.add("u1", FakeSocket(), "phone")
        await until(lambda: a.is_online("u1"))
        await b.stop()
        await until(lambda: "w-b" not in a.remote and not a.is_online("u1"), what="A to forget B")
        await stop(a)

    run(go())


def test_a_late_joiner_gets_everyones_snapshot(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        await a.add("ua", FakeSocket(), "phone")
        await b.add("ub", FakeSocket(), "phone")
        c = Hub()
        await c.start(backend.bus("w-c"))
        await until(lambda: c.is_online("ua") and c.is_online("ub"), what="the newcomer's replica")
        await a.tick()
        await until(lambda: "w-c" in a.remote_seen)
        await stop(a, b, c)

    run(go())


def test_a_failing_bus_does_not_break_local_delivery(backend):
    async def go():
        a, b = await workers(backend, "w-a", "w-b")
        await b.add("u1", FakeSocket(), "phone")
        local = FakeSocket()
        await a.add("u1", local, "web")
        await until(lambda: a.connected_devices("u1") == {"phone", "web"})

        async def broken(batch):
            raise ConnectionError("redis is down")

        a.bus.publish = broken
        await a.send("u1", {"type": "x"})  # must not raise into the HTTP request that sent it
        assert local.got == [{"type": "x"}]
        assert await a.flush(timeout=2.0)
        await stop(a, b)

    run(go())


# ---- shared counters ----------------------------------------------------------------------------------------

def test_rate_limit_windows_are_shared(backend):
    async def go():
        a, b = backend.bus("w-a"), backend.bus("w-b")
        assert await a.window_hit("auth:1.2.3.4", 3, 60)
        assert await b.window_hit("auth:1.2.3.4", 3, 60)
        assert await a.window_hit("auth:1.2.3.4", 3, 60)
        assert not await b.window_hit("auth:1.2.3.4", 3, 60), "the 4th hit, on another worker, is refused"
        assert not await a.window_hit("auth:1.2.3.4", 3, 60)
        assert await b.window_hit("auth:5.6.7.8", 3, 60), "keys are separate"
        assert await a.window_hit("short", 1, 0.2)
        assert not await b.window_hit("short", 1, 0.2)
        await asyncio.sleep(0.3)
        assert await b.window_hit("short", 1, 0.2), "the window slides"

    run(go())


def test_slots_are_shared_released_and_free_themselves_when_stale(backend):
    async def go():
        a, b = backend.bus("w-a"), backend.bus("w-b")
        t1 = await a.slot_take("wsp:9.9.9.9", 2, 60)
        t2 = await b.slot_take("wsp:9.9.9.9", 2, 60)
        assert t1 and t2 and t1 != t2
        assert await a.slot_take("wsp:9.9.9.9", 2, 60) is None
        await b.slot_release("wsp:9.9.9.9", t2)
        assert await a.slot_take("wsp:9.9.9.9", 2, 60)
        # a worker that dies holding a slot: it frees itself after `stale`
        assert await a.slot_take("crash", 1, 0.2)
        assert await b.slot_take("crash", 1, 0.2) is None
        await asyncio.sleep(0.3)
        assert await b.slot_take("crash", 1, 0.2)

    run(go())


def test_a_lease_has_one_holder_at_a_time(backend):
    async def go():
        a, b = backend.bus("w-a"), backend.bus("w-b")
        assert await a.lead("sweeper", 0.3)
        assert not await b.lead("sweeper", 0.3)
        assert await a.lead("sweeper", 0.3), "the holder renews"
        await asyncio.sleep(0.45)
        assert await b.lead("sweeper", 0.3), "an expired lease is taken over"
        assert not await a.lead("sweeper", 0.3)

    run(go())


def test_the_scale_helpers_fall_back_to_local_counting(backend):
    async def go():
        assert await scale.shared_hit("k", 1, 60) is None, "no shared backend: the caller counts locally"
        assert await scale.take_slot("k", 1, 60) is None
        assert await scale.lead("job", 30) is True, "one process always leads"
        bus = backend.bus("w-a")
        scale.activate(bus)
        assert await scale.shared_hit("k", 1, 60) is True
        assert await scale.shared_hit("k", 1, 60) is False
        tok = await scale.take_slot("s", 1, 60)
        assert tok and await scale.take_slot("s", 1, 60) is False
        await scale.release_slot("s", tok)
        assert await scale.take_slot("s", 1, 60)

        async def down(*_a, **_k):
            raise ConnectionError("down")

        bus.window_hit = bus.slot_take = bus.lead = down
        assert await scale.shared_hit("k", 1, 60) is None, "backend down: count locally, don't fail the request"
        assert await scale.take_slot("s", 1, 60) is None
        assert await scale.lead("job", 30) is False, "backend down: nobody runs the periodic job twice"
        scale.activate(None)

    run(go())


# ---- the default stays one process -------------------------------------------------------------------------

def test_without_redis_url_there_is_no_bus_and_nothing_new_is_imported(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert scale.configured_bus() is None
    h = Hub()
    asyncio.run(h.start())
    assert h.bus is None and h._tasks == [] and scale.active() is None
    env = {k: v for k, v in os.environ.items() if k != "REDIS_URL"}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    out = subprocess.run(
        [sys.executable, "-c", "import sys, app.main; print('redis' in sys.modules, 'app.scale.redis_bus' in sys.modules)"],
        env=env, capture_output=True, text=True, timeout=120, cwd=Path(__file__).resolve().parents[1])
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip().splitlines()[-1] == "False False", out.stdout


def test_redis_url_without_the_redis_package_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setitem(sys.modules, "redis", None)
    monkeypatch.setitem(sys.modules, "redis.asyncio", None)
    with pytest.raises(RuntimeError, match="pip install"):
        scale.configured_bus()
