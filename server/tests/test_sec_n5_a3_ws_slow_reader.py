"""Night 5, A3 (N5-A3-1, High): one socket that never reads must not hold anybody else.

The attack, run against a private server (uvicorn with the product's flags, SQLite and PostgreSQL): Mallory opens
her socket with a 1 KB receive buffer and never reads from it, then sends herself 26 messages with the largest
allowed ciphertext. The kernel buffers and uvicorn's write buffer are now full, so `ws.send_json` to that socket
never returns, and `Hub._push` awaited it with no time limit. From then on:
  - Bob (a contact) sends Mallory one ordinary message: his POST never answers (seen: no answer in 8 s, still none
    45 s later; 20 more requests hung until the socket was closed by hand);
  - Bob opens his own socket: the "I am online" fan-out includes Mallory, so his handler never reaches its receive
    loop. His socket is deaf: no pong, and his typing and call signalling frames go nowhere;
  - the background sweeper delivers Mallory's scheduled message to herself and hangs there, holding the sweep lock:
    nobody's scheduled messages are sent, nothing disappears, no emergency wipe runs, /api/health says
    "sweeper": "stalled". One account, no special position.
uvicorn's keepalive ping does not free it: the ping is queued behind the same full buffer.

The fix (app/realtime.py `_push`): one event waits at most `Hub.send_timeout` seconds on one socket. A socket that
does not take it in that time is cut off: later events skip it at once, and it is closed in the background."""

import asyncio
import time
from datetime import datetime, timedelta, timezone

from e2ee_helpers import my_device_id, send, token_of
from test_two_phones import sign_in

from app.lifecycle import sweep_once
from app.realtime import Hub, hub

STALL = 6.0  # how long the fake socket's send takes. Bounded, so unfixed code fails an assertion instead of hanging the suite.
QUICK = 3.0  # with a 0.2 s send timeout, everything below must be done well inside this


class StalledSocket:
    """A socket whose client stopped reading: every send waits on full buffers."""

    def __init__(self, stall: float = STALL) -> None:
        self.stall, self.sends, self.closed = stall, 0, None

    async def send_json(self, event: dict) -> None:
        self.sends += 1
        await asyncio.sleep(self.stall)

    async def close(self, code: int = 1000) -> None:
        self.closed = code


class GoodSocket:
    def __init__(self) -> None:
        self.got: list[dict] = []
        self.closed = None

    async def send_json(self, event: dict) -> None:
        self.got.append(event)

    async def close(self, code: int = 1000) -> None:
        self.closed = code


_n = iter(range(1000))


def _person(client, name):
    h = sign_in(client, f"+9190531{next(_n):05d}", f"N5a3 {name}", f"n5a3s_{name.lower()}_{next(_n)}")
    return h, client.get("/api/me", headers=h).json()["id"]


def _connect(client, a, b, b_id):
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code == 201
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


# ---- the hub itself ---------------------------------------------------------------------------------------

def test_an_event_does_not_wait_for_a_socket_that_never_reads():
    async def run():
        h = Hub()
        h.send_timeout = 0.2
        dead, live = StalledSocket(stall=3600), GoodSocket()
        await h.add("mallory", dead, "dev-1")
        await h.add("mallory", live, "dev-2")

        t = time.monotonic()
        await asyncio.wait_for(h.send("mallory", {"type": "one"}), QUICK)  # unfixed: never returns
        assert time.monotonic() - t < QUICK
        assert live.got == [{"type": "one"}], "the healthy socket behind the stalled one must still get the event"

        # The stalled socket is cut off: the next events do not wait for it at all, and it is being closed.
        t = time.monotonic()
        for i in range(50):
            await h.send("mallory", {"type": "more", "i": i})
        assert time.monotonic() - t < 0.15, "a socket that was cut off must not cost the next events anything"
        assert dead.sends == 1 and len(live.got) == 51
        await asyncio.sleep(0.05)
        assert dead.closed is not None, "the socket that does not read is closed"
        assert dead.closed not in (4401, 4403), "not a sign-out: the app may simply reconnect"

        # Once its handler has gone through the normal clean-up nothing about it is remembered.
        await h.remove("mallory", dead)
        assert dead not in h._cut

    asyncio.run(run())


def test_a_slow_but_reading_socket_is_not_cut_off():
    """A send that completes inside the time limit is an ordinary send, however often it happens."""
    async def run():
        h = Hub()
        h.send_timeout = 1.0
        slow = StalledSocket(stall=0.05)
        await h.add("carol", slow, "dev-1")
        for _ in range(5):
            await h.send("carol", {"type": "x"})
        assert slow.sends == 5 and slow.closed is None

    asyncio.run(run())


def test_every_way_of_sending_is_bounded():
    """send_device, send_envelopes and send_many all go through the same bounded push."""
    async def run():
        h = Hub()
        h.send_timeout = 0.2
        for call in (
            lambda: h.send_device("m", "dev-1", {"type": "x"}),
            lambda: h.send_envelopes("m", lambda dev: {"type": "message", "dev": dev}),
            lambda: h.send_many(["m", "n"], {"type": "x"}),
        ):
            dead = StalledSocket(stall=3600)
            await h.add("m", dead, "dev-1")
            await asyncio.wait_for(call(), QUICK)
            await h.remove("m", dead)

    asyncio.run(run())


def test_closing_a_user_does_not_wait_for_a_socket_that_cannot_be_closed():
    """Signing out everywhere, a ban or a wipe closes the sockets: a socket whose close never completes (the close
    frame sits behind the same full buffer) must not hold the request, or the sweeper that enforces a ban."""
    class Unclosable(GoodSocket):
        async def close(self, code: int = 1000) -> None:
            await asyncio.sleep(3600)

    async def run():
        h = Hub()
        h.send_timeout = 0.2
        stuck, fine = Unclosable(), GoodSocket()
        await h.add("m", stuck, "dev-1")
        await h.add("m", fine, "dev-2")
        await asyncio.wait_for(h.close_user("m"), QUICK)
        assert fine.closed == 4401, "the socket after the stuck one is still closed"
        for t in list(h._closing):  # the close that is still trying, left behind on purpose
            t.cancel()

    asyncio.run(run())


# ---- through the real app ---------------------------------------------------------------------------------

def _stall(client, monkeypatch, user_id, device_id):
    monkeypatch.setattr(hub, "send_timeout", 0.2, raising=False)
    dead = StalledSocket()
    client.portal.call(hub.add, user_id, dead, device_id)
    return dead


def test_a_contacts_message_is_not_held_by_my_stalled_socket(client, monkeypatch):
    m, m_id = _person(client, "Mallory")
    b, b_id = _person(client, "Bob")
    _connect(client, m, b, b_id)
    dead = _stall(client, monkeypatch, m_id, my_device_id(client, m))
    try:
        t = time.monotonic()
        assert send(client, b, m_id).status_code == 201
        took = time.monotonic() - t
        assert took < QUICK, f"Bob's send waited {took:.1f} s for Mallory's socket"
        assert dead.closed is not None and dead.closed not in (4401, 4403)
        # and Bob's own socket works: the "I am online" fan-out no longer waits for her either
        t = time.monotonic()
        with client.websocket_connect("/api/ws", subprotocols=["hey.v1", f"hey.token.{token_of(b)}"]) as wb:
            wb.send_json({"type": "ping"})
            while wb.receive_json().get("type") != "pong":
                pass
        assert time.monotonic() - t < QUICK
    finally:
        client.portal.call(hub.remove, m_id, dead)


def test_the_sweeper_is_not_stopped_by_a_stalled_socket(client, monkeypatch):
    """Mallory schedules a message to herself and stalls her socket: the pass that delivers it must finish."""
    m, m_id = _person(client, "Mallorysweep")
    due = datetime.now(timezone.utc) + timedelta(minutes=2)
    r = send(client, m, m_id, extra={"deliver_at": due.isoformat()})
    assert r.status_code == 201, r.text
    dead = _stall(client, monkeypatch, m_id, my_device_id(client, m))
    try:
        t = time.monotonic()
        stats = client.portal.call(sweep_once, due + timedelta(seconds=5))
        took = time.monotonic() - t
        assert stats["delivered"] >= 1
        assert took < QUICK, f"the sweeper waited {took:.1f} s for one socket; every later job waits behind it"
    finally:
        client.portal.call(hub.remove, m_id, dead)
