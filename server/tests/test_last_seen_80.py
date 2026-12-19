"""`device.last_seen` is written at most once a minute per device, not on every request.

Before 8.0 every authenticated request — every GET included — set `device.last_seen = now`. So no request was ever
read-only, and on PostgreSQL the UPDATE took a row lock on that device until the request committed: two requests
from one phone (the chat list and a message page, loading together) queued behind each other. The device list
shows "last active", where a minute is far finer than anyone reads it.
"""

from datetime import timedelta

from sqlalchemy import update

from app.db import SessionLocal, as_utc, utcnow
from app.models import Device
from app.security import LAST_SEEN_EVERY
from test_two_phones import sign_in


def _dev_id(client, h):
    return client.get("/api/devices/current", headers=h).json()["id"]


def _last_seen(client, dev_id):
    async def run():
        async with SessionLocal() as s:
            return as_utc((await s.get(Device, dev_id)).last_seen)

    return client.portal.call(run)


def _set_last_seen(client, dev_id, when):
    async def run():
        async with SessionLocal() as s:
            await s.execute(update(Device).where(Device.id == dev_id).values(last_seen=when))
            await s.commit()

    client.portal.call(run)


def test_the_interval_is_a_minute():
    assert LAST_SEEN_EVERY == timedelta(minutes=1)


def test_a_burst_of_requests_writes_last_seen_once(client):
    h = sign_in(client, "+919330000001", "Seen Once", "seenonce80x")
    dev = _dev_id(client, h)
    recent = utcnow() - timedelta(seconds=5)
    _set_last_seen(client, dev, recent)
    for _ in range(5):
        assert client.get("/api/me", headers=h).status_code == 200
    assert _last_seen(client, dev) == recent, "last_seen was rewritten by requests inside the same minute"


def test_it_is_still_kept_up_to_date(client):
    h = sign_in(client, "+919330000002", "Seen Later", "seenlater80x")
    dev = _dev_id(client, h)
    stale = utcnow() - timedelta(minutes=5)
    _set_last_seen(client, dev, stale)
    client.get("/api/me", headers=h)
    assert _last_seen(client, dev) > utcnow() - timedelta(seconds=30), "an old last_seen was not refreshed"


def test_a_device_that_was_never_seen_gets_a_value(client):
    h = sign_in(client, "+919330000003", "Seen Never", "seennever80x")
    dev = _dev_id(client, h)
    _set_last_seen(client, dev, None)
    client.get("/api/me", headers=h)
    assert _last_seen(client, dev) is not None


def test_a_read_only_request_does_not_dirty_the_session(client):
    """The property that matters for locking: within the minute, authenticating changes nothing in the session."""
    from app.security import auth_from_token

    h = sign_in(client, "+919330000004", "Seen Clean", "seenclean80x")
    dev = _dev_id(client, h)
    _set_last_seen(client, dev, utcnow())
    token = h["Authorization"].split()[1]

    async def run():
        async with SessionLocal() as s:
            auth = await auth_from_token(token, s)
            return auth is not None, bool(s.dirty)

    ok, dirty = client.portal.call(run)
    assert ok and not dirty, "authenticating a request marked the device row for an UPDATE"
