"""Night 2 QA: a call left "ringing" by a server restart must not block both people for good.

A ringing call is ended after RING_SECONDS by `_ring_timeout` — an asyncio task in the server process. Restart the
server while a phone rings (every deploy, every crash, the owner closing START-SERVER) and the task is gone: the call
stays "ringing" in the database forever. From then on the caller gets 409 "You're already in a call." on every call
to anyone, the callee "… is on another call", and GET /api/calls/active hands the callee's app a ringing call hours
later. The sweeper now ends any ringing call older than the ring time, as the lost task would have."""

from datetime import timedelta

from test_features_51 import _connect, _db, _me, _sweep
from test_two_phones import sign_in

from app.db import utcnow
from app.lifecycle import sweep_once  # noqa: F401  (used through _sweep)
from app.models import Call
from app.routers.calls import RING_SECONDS


def _ringing_call(client, caller_id, callee_id, age_seconds):
    async def make(s):
        c = Call(caller_id=caller_id, callee_id=callee_id, kind="audio", status="ringing",
                 created_at=utcnow() - timedelta(seconds=age_seconds))
        s.add(c)
        await s.commit()
        return c.id

    return _db(client, make)


def _status(client, call_id):
    async def get(s):
        return (await s.get(Call, call_id, populate_existing=True)).status

    return _db(client, get)


def test_a_ringing_call_orphaned_by_a_restart_is_ended_by_the_sweeper(client):
    a = sign_in(client, "+919360000001", "Ring Alpha", "ringalpha")
    b = sign_in(client, "+919360000002", "Ring Beta", "ringbeta")
    _connect(client, a, b)
    a_id, b_id = _me(client, a), _me(client, b)
    stale = _ringing_call(client, a_id, b_id, RING_SECONDS + 120)

    _sweep(client, utcnow())

    assert _status(client, stale) == "missed"
    assert client.get("/api/calls/active", headers=b).json() is None
    assert client.get("/api/calls/active", headers=a).json() is None


def test_a_call_still_inside_its_ring_time_is_left_alone(client):
    a = sign_in(client, "+919360000004", "Ring Delta", "ringdelta")
    b = sign_in(client, "+919360000005", "Ring Eps", "ringeps")
    _connect(client, a, b)
    live = _ringing_call(client, _me(client, a), _me(client, b), 5)
    _sweep(client, utcnow())
    assert _status(client, live) == "ringing"


# ---- wave 3: a "connected" call that both apps abandoned ------------------------------------------------------

def _connected_call(client, caller_id, callee_id):
    async def make(s):
        c = Call(caller_id=caller_id, callee_id=callee_id, kind="audio", status="connected",
                 created_at=utcnow(), answered_at=utcnow())
        s.add(c)
        await s.commit()
        return c.id

    return _db(client, make)


def test_a_connected_call_nobody_is_on_any_more_is_ended(client):
    """Both apps crashed mid-call: nothing ever calls /end, and both people got "You're already in a call" for good.
    The sweeper ends it once NEITHER has had a live socket or made a request for ABANDON_SECONDS."""
    from app.lifecycle import ABANDON_SECONDS

    a = sign_in(client, "+919360000011", "Hang Alpha", "hangalpha")
    b = sign_in(client, "+919360000012", "Hang Beta", "hangbeta")
    _connect(client, a, b)
    call = _connected_call(client, _me(client, a), _me(client, b))
    later = utcnow() + timedelta(seconds=ABANDON_SECONDS + 60)
    _sweep(client, later)  # first pass that sees nobody: starts the clock
    assert _status(client, call) == "connected"
    _sweep(client, later + timedelta(seconds=ABANDON_SECONDS + 1))
    assert _status(client, call) == "ended"
    assert client.get("/api/calls/active", headers=a).json() is None


def test_a_connected_call_with_one_app_still_online_is_never_ended(client):
    from e2ee_helpers import token_of

    from app.lifecycle import ABANDON_SECONDS

    a = sign_in(client, "+919360000013", "Hang Gamma", "hanggamma")
    b = sign_in(client, "+919360000014", "Hang Delta", "hangdelta")
    _connect(client, a, b)
    call = _connected_call(client, _me(client, a), _me(client, b))
    later = utcnow() + timedelta(seconds=ABANDON_SECONDS + 60)
    with client.websocket_connect(f"/api/ws?token={token_of(a)}"):
        _sweep(client, later)
        _sweep(client, later + timedelta(seconds=10 * ABANDON_SECONDS))
        assert _status(client, call) == "connected"


def test_a_connected_call_whose_apps_were_seen_recently_is_left_alone(client):
    """No socket (e.g. both apps in the background during a long call) but a request inside the window: a live
    call, not an abandoned one."""
    a = sign_in(client, "+919360000015", "Hang Eps", "hangeps")
    b = sign_in(client, "+919360000016", "Hang Zeta", "hangzeta")
    _connect(client, a, b)
    call = _connected_call(client, _me(client, a), _me(client, b))
    _sweep(client, utcnow())
    _sweep(client, utcnow() + timedelta(seconds=30))
    assert _status(client, call) == "connected"
