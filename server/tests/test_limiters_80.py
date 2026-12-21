"""The in-memory limiters forget idle keys, and a websocket cannot be used as a free amplifier.

1. Every limiter kept one entry per key it had ever seen (an IP address, an account, a phone number) for the life
   of the process. A server that stays up for months — or an attacker cycling addresses — grows that dict without
   bound. Keys whose window has passed are now dropped.
2. A websocket client could send `typing` or Fun Room events as fast as it liked. Each one cost database queries
   and fanned out to other people's sockets. Now each socket has a budget well above what the apps send (both
   throttle `typing` to one per 3 s; the web Fun Room sends a 10 s heartbeat plus one per tap); the excess is
   dropped silently, the socket stays open, and `world_leave` (clean-up) is never dropped.
"""

import asyncio
import pytest
from test_privacy_61 import _connect, _me_id
from test_two_phones import sign_in

import app.security as security
from app.realtime import hub
from app.routers import ws as ws_mod


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(security.time, "monotonic", c)
    return c


@pytest.mark.parametrize("make", [
    lambda: security.RateLimiter(limit=5, window_seconds=60),
    lambda: security.UserRateLimiter(limit=5, window_seconds=60),
])
def test_idle_keys_are_forgotten(clock, make):
    from types import SimpleNamespace

    lim = make()

    def hit(key):
        if isinstance(lim, security.RateLimiter):
            asyncio.run(lim(SimpleNamespace(url=SimpleNamespace(path="/api/x"), client=SimpleNamespace(host=key))))
        else:
            lim.check(key)

    for i in range(1000):
        hit(f"10.0.{i // 250}.{i % 250}")
    assert len(lim.hits) == 1000
    clock.t += 3600  # long past the window and the prune interval
    hit("192.0.2.1")
    assert len(lim.hits) == 1, f"{len(lim.hits)} idle keys are still held in memory"


def test_a_key_still_inside_its_window_is_kept(clock):
    lim = security.UserRateLimiter(limit=2, window_seconds=600)
    lim.check("busy")
    lim.check("busy")
    clock.t += 120  # past the prune interval, still inside the window
    lim.check("other")
    with pytest.raises(Exception):
        lim.check("busy")  # forgetting it would have reset the limit


def test_the_link_checker_uses_the_same_forgetting_limiter():
    from app.routers import links

    assert isinstance(links.link_limit, security.UserRateLimiter)


# ---- websocket budgets ---------------------------------------------------------------------------------

def _pair(client, tag):
    a = sign_in(client, f"+91936{tag}00001", f"Sock A{tag}", f"socka{tag}x80")
    b = sign_in(client, f"+91936{tag}00002", f"Sock B{tag}", f"sockb{tag}x80")
    _connect(client, a, b)
    return a, b


def _token(h):
    return h["Authorization"].split()[1]


def _drain_until_pong(ws):
    ws.send_json({"type": "ping"})
    while ws.receive_json().get("type") != "pong":
        pass


def test_a_typing_flood_is_cut_to_the_budget(client, monkeypatch):
    a, b = _pair(client, "01")
    b_id = _me_id(client, b)
    sent: list[dict] = []
    real = hub.send

    async def recording(uid, event):
        if event.get("type") == "typing":
            sent.append(event)
        return await real(uid, event)

    monkeypatch.setattr(hub, "send", recording)
    with client.websocket_connect(f"/api/ws?token={_token(a)}") as ws:
        for _ in range(40):
            ws.send_json({"type": "typing", "to": b_id})
        _drain_until_pong(ws)  # every frame before the ping has been handled
    assert len(sent) == ws_mod.TYPING_BUDGET[0], f"{len(sent)} typing events were relayed from one socket"


def test_world_events_are_budgeted_but_leaving_is_not(client, monkeypatch):
    a, b = _pair(client, "02")
    g = client.post("/api/groups", json={"name": "Room", "members": [_me_id(client, b)]}, headers=a).json()
    handled: list[str] = []
    real = ws_mod._world_event

    async def recording(uid, event):
        handled.append(event.get("type"))
        return await real(uid, event)

    monkeypatch.setattr(ws_mod, "_world_event", recording)
    with client.websocket_connect(f"/api/ws?token={_token(a)}") as ws:
        for _ in range(60):
            ws.send_json({"type": "world_move", "group_id": g["id"], "x": 0.5, "y": 0.5, "emote": "idle"})
        for _ in range(3):
            ws.send_json({"type": "world_leave", "group_id": g["id"]})
        _drain_until_pong(ws)
    assert handled.count("world_move") == ws_mod.WORLD_BUDGET[0], handled.count("world_move")
    assert handled.count("world_leave") == 3, "leaving a room must never be dropped"


def test_the_socket_stays_open_after_a_flood(client):
    a, b = _pair(client, "03")
    with client.websocket_connect(f"/api/ws?token={_token(a)}") as ws:
        for _ in range(100):
            ws.send_json({"type": "typing", "to": _me_id.__name__})  # junk target, still budgeted
        _drain_until_pong(ws)
        _drain_until_pong(ws)  # still answering
