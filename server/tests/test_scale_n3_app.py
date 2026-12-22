"""Night 3 (docs/SCALING.md): the real server, as worker A, next to a second worker B on the same bus.

The running app's own hub joins an in-memory bus for these tests (as it would join Redis with REDIS_URL set); a
second Hub is worker B. A socket "on worker B" is a stand-in object held by B's hub. Proven through the real HTTP
and WebSocket routes:
  - an end-to-end encrypted message sent over HTTP to worker A reaches the recipient's socket on worker B, with the
    envelope for that socket's own device;
  - a connection request reaches a socket on B;
  - an event made on B reaches a real WebSocket connected to A, and B sees that user online;
  - the cap on sockets still waiting to authenticate counts the other workers' too.
Afterwards the app's hub leaves the bus and is a single process again (every other test runs that way)."""

import time

import pytest
from e2ee_helpers import my_device_id, send, token_of
from starlette.websockets import WebSocketDisconnect
from test_privacy_61 import _connect, _me_id
from test_two_phones import sign_in

from app import scale
from app.realtime import Hub, hub
from app.routers import ws as ws_mod
from app.scale.bus import MemoryBroker, MemoryBus


class FakeSocket:
    def __init__(self) -> None:
        self.got: list[dict] = []
        self.closed = None

    async def send_json(self, event):
        self.got.append(event)

    async def close(self, code=1000):
        self.closed = code


def wait(cond, what, timeout=15.0):  # generous: the shared test machine can be slow
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what() if callable(what) else what}")
        time.sleep(0.01)


@pytest.fixture
def worker_b(client):
    broker = MemoryBroker()
    b = Hub()
    client.portal.call(hub.start, MemoryBus(broker, "w-app"))
    client.portal.call(b.start, MemoryBus(broker, "w-b"))
    client.portal.call(hub.tick)
    client.portal.call(b.tick)
    wait(lambda: "w-b" in hub.remote and "w-app" in b.remote, "the two workers to know each other")
    try:
        yield b, broker
    finally:
        client.portal.call(b.stop)
        client.portal.call(hub.stop)
        assert hub.bus is None and scale.active() is None


def test_a_message_sent_to_worker_a_reaches_the_recipients_socket_on_worker_b(client, worker_b):
    b_hub, _ = worker_b
    alice = sign_in(client, "+919400000001", "Scale Alice", "scale_alice_n3")
    bob = sign_in(client, "+919400000002", "Scale Bob", "scale_bob_n3")
    _connect(client, alice, bob)
    bob_id, bob_dev = _me_id(client, bob), my_device_id(client, bob)
    on_b = FakeSocket()
    client.portal.call(b_hub.add, bob_id, on_b, bob_dev)
    wait(lambda: hub.is_online(bob_id), "worker A to see Bob online through B")
    assert hub.connected_devices(bob_id) == {bob_dev}, "push skips Bob's phone: it is connected (on B)"
    assert not hub.sockets.get(bob_id), "worker A holds no socket of Bob's"

    r = send(client, alice, bob_id)
    assert r.status_code in (200, 201), r.text
    wait(lambda: any(e.get("type") == "message" for e in on_b.got), "the message on Bob's socket on worker B")
    event = next(e for e in on_b.got if e.get("type") == "message")
    assert event["message"]["id"] == r.json()["id"]
    assert bob_dev in str(event["message"]), "the copy carries the envelope for Bob's own device"


def test_a_connection_request_reaches_a_socket_on_worker_b(client, worker_b):
    b_hub, _ = worker_b
    carol = sign_in(client, "+919400000003", "Scale Carol", "scale_carol_n3")
    dan = sign_in(client, "+919400000004", "Scale Dan", "scale_dan_n3")
    dan_id = _me_id(client, dan)
    on_b = FakeSocket()
    client.portal.call(b_hub.add, dan_id, on_b, "phone")
    wait(lambda: hub.is_online(dan_id), "A to see Dan online")
    assert client.post("/api/requests", json={"to": dan_id}, headers=carol).status_code == 201
    wait(lambda: any(e.get("type") == "requests_changed" for e in on_b.got), "requests_changed on worker B")


def test_an_event_from_worker_b_reaches_a_real_websocket_on_worker_a(client, worker_b):
    b_hub, _ = worker_b
    erin = sign_in(client, "+919400000005", "Scale Erin", "scale_erin_n3")
    erin_id = _me_id(client, erin)
    with client.websocket_connect(f"/api/ws?token={token_of(erin)}") as ws:
        wait(lambda: b_hub.is_online(erin_id), "worker B to see Erin online")
        client.portal.call(b_hub.send, erin_id, {"type": "contacts_changed"})
        assert ws.receive_json() == {"type": "contacts_changed"}
    wait(lambda: not b_hub.is_online(erin_id),
         lambda: f"worker B to see Erin go offline (A holds {dict(hub.sockets.get(erin_id, {}))}, outbox {len(hub._outbox)}, "
                 f"B thinks {b_hub.where.get(erin_id)}, A tasks done {[t.done() for t in hub._tasks]})")


def test_the_pending_socket_cap_counts_every_worker(client, worker_b):
    _, broker = worker_b
    now = broker.clock()
    broker.slots["wsp:testclient"] = {f"w-b:{i}": now for i in range(ws_mod.PENDING_PER_ADDRESS)}
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/api/ws") as ws:  # no token: would wait for an auth frame
            ws.receive_json()
    assert e.value.code == 4429
    assert ws_mod._pending == {}, "the local count was given back"
    broker.slots.clear()
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"type": "auth", "token": "nonsense"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401  # got in, then refused for its token: the cap no longer stops it
    assert broker.slots.get("wsp:testclient") in (None, {}), "the shared slot was released"


def test_a_socket_that_goes_away_while_coming_online_is_still_cleaned_up(client, monkeypatch):
    """Root cause of a flaky run (night 3): the "came online" presence work after hub.add ran OUTSIDE the try whose
    finally removes the socket. A client that left (or a task cancelled) during it left its socket in the hub for
    ever: shown online for good, its events still "delivered". Made deterministic: the presence query waits until
    the client has gone."""
    import asyncio
    import threading

    frank = sign_in(client, "+919400000006", "Scale Frank", "scale_frank_n3")
    frank_id = _me_id(client, frank)
    entered, gone = threading.Event(), threading.Event()
    real = ws_mod.contact_ids

    async def slow_contacts(session, uid):
        if uid == frank_id and not entered.is_set():  # only the "came online" query; the cleanup's own runs freely
            entered.set()
            while not gone.is_set():
                await asyncio.sleep(0.01)
        return await real(session, uid)

    monkeypatch.setattr(ws_mod, "contact_ids", slow_contacts)
    with client.websocket_connect(f"/api/ws?token={token_of(frank)}"):
        assert entered.wait(10), "the handler never reached the presence query"
    gone.set()  # the client has left (and the handler's task may have been cancelled) mid-query
    wait(lambda: not hub.sockets.get(frank_id), lambda: f"the hub still holds {dict(hub.sockets.get(frank_id, {}))}")
    assert not hub.is_online(frank_id)
