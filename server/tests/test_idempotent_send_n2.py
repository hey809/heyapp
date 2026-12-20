"""Wave 3: an optional `client_id` on POST /api/messages and POST /api/groups/{id}/messages.

A phone that sends, loses the answer (timeout, tunnel, app backgrounded) and retries used to store the message twice:
the recipient saw it twice and every device got two envelopes. With `client_id` (8–64 of A-Z a-z 0-9 _ -, e.g. a
UUID the app makes once per message and keeps across retries) a repeat from the same sender returns the ORIGINAL
message instead of storing a new one. Without `client_id` nothing changes (every installed app)."""

import uuid
from datetime import timedelta

from e2ee_helpers import group_send, my_device_id, envelopes_from_bundles, send
from test_concurrency_80 import _requests
from test_features_51 import _connect, _db, _me
from test_two_phones import sign_in

from app.models import GroupMessage, Message


def _pair(client, n):
    a = sign_in(client, f"+91938000{n:04d}", f"Idem A{n}", f"idema{n}")
    b = sign_in(client, f"+91938100{n:04d}", f"Idem B{n}", f"idemb{n}")
    _connect(client, a, b)
    return a, b


def _count(client, model, sender_id):
    from sqlalchemy import func, select

    async def run(s):
        return (await s.execute(select(func.count()).select_from(model).where(model.sender_id == sender_id))).scalar_one()

    return _db(client, run)


def test_a_retried_direct_send_is_stored_once(client):
    a, b = _pair(client, 1)
    cid = uuid.uuid4().hex
    first = send(client, a, _me(client, b), extra={"client_id": cid})
    assert first.status_code == 201, first.text
    again = send(client, a, _me(client, b), extra={"client_id": cid})
    assert again.status_code in (200, 201), again.text
    assert again.json()["id"] == first.json()["id"]
    assert _count(client, Message, _me(client, a)) == 1
    other = send(client, a, _me(client, b), extra={"client_id": uuid.uuid4().hex})
    assert other.json()["id"] != first.json()["id"]
    assert send(client, a, _me(client, b)).status_code == 201  # without client_id: as before
    assert _count(client, Message, _me(client, a)) == 3


def test_a_client_id_reused_for_another_chat_is_refused(client):
    a, b = _pair(client, 2)
    c = sign_in(client, "+919382000002", "Idem C2", "idemc2")
    _connect(client, a, c)
    cid = uuid.uuid4().hex
    assert send(client, a, _me(client, b), extra={"client_id": cid}).status_code == 201
    r = send(client, a, _me(client, c), extra={"client_id": cid})
    assert r.status_code == 409, r.text
    assert isinstance(r.json()["detail"], str)


def test_two_people_may_use_the_same_client_id(client):
    a, b = _pair(client, 3)
    cid = uuid.uuid4().hex
    x = send(client, a, _me(client, b), extra={"client_id": cid})
    y = send(client, b, _me(client, a), extra={"client_id": cid})
    assert x.status_code == y.status_code == 201 and x.json()["id"] != y.json()["id"]


def test_the_same_client_id_twice_at_once_is_stored_once(client):
    a, b = _pair(client, 4)
    b_id, me = _me(client, b), _me(client, a)
    bundles = [client.get(f"/api/keys/{u}", headers=a).json() for u in {b_id, me}]
    body = {"to": b_id, "kind": "text", "envelopes": envelopes_from_bundles(bundles, my_device_id(client, a)),
            "client_id": uuid.uuid4().hex}
    rs = client.portal.call(_requests([("POST", "/api/messages", {"json": body, "headers": a})] * 3))
    for r in rs:
        assert not isinstance(r, BaseException), r
        assert r.status_code in (200, 201), r.text
    assert len({r.json()["id"] for r in rs}) == 1
    assert _count(client, Message, me) == 1


def test_a_retried_group_send_is_stored_once(client):
    a, b = _pair(client, 5)
    g = client.post("/api/groups", json={"name": "Idem", "members": [_me(client, b)]}, headers=a).json()
    cid = uuid.uuid4().hex
    from_dev = my_device_id(client, a)

    def post():
        bundles = client.get(f"/api/groups/{g['id']}/keys", headers=a).json()
        return client.post(f"/api/groups/{g['id']}/messages", headers=a,
                           json={"kind": "text", "envelopes": envelopes_from_bundles(bundles, from_dev), "client_id": cid})

    one, two = post(), post()
    assert one.status_code == 201, one.text
    assert two.status_code in (200, 201) and two.json()["id"] == one.json()["id"]
    assert _count(client, GroupMessage, _me(client, a)) == 1
    assert group_send(client, a, g["id"]).status_code == 201  # without client_id: as before


def test_a_client_id_older_than_a_day_is_not_matched(client):
    """Dedupe covers retries, not history: after 24 hours the same id is refused rather than silently answered
    with a day-old message."""
    a, b = _pair(client, 6)
    cid = uuid.uuid4().hex
    first = send(client, a, _me(client, b), extra={"client_id": cid})

    async def age(s):
        m = await s.get(Message, first.json()["id"])
        m.created_at = m.created_at - timedelta(days=2)
        await s.commit()

    _db(client, age)
    assert send(client, a, _me(client, b), extra={"client_id": cid}).status_code == 409


def test_a_malformed_client_id_is_a_422(client):
    a, b = _pair(client, 7)
    assert send(client, a, _me(client, b), extra={"client_id": "short"}).status_code == 422
    assert send(client, a, _me(client, b), extra={"client_id": "x" * 65}).status_code == 422
    assert send(client, a, _me(client, b), extra={"client_id": "has space in it"}).status_code == 422


def test_an_existing_database_gains_client_id_and_its_unique_index(tmp_path):
    """create_all adds no column to a table that exists: a server upgraded in place must get `client_id` and the
    (sender_id, client_id) unique index from app/db.py, or every send would fail on the missing column."""
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import models  # noqa: F401
    from app.db import _NEW_INDEXES, Base, add_missing_columns

    async def run():
        eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/old.db")
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for table in ("messages", "group_messages"):  # make it look like a pre-wave-3 database
                await conn.execute(text(f"ALTER TABLE {table} DROP COLUMN client_id"))
        async with eng.begin() as conn:
            await add_missing_columns(conn)
            for stmt in _NEW_INDEXES:
                await conn.execute(text(stmt))
        async with eng.begin() as conn:
            out = {}
            for table in ("messages", "group_messages"):
                cols = [r[1] for r in (await conn.execute(text(f"PRAGMA table_info({table})"))).all()]
                idx = {r[1]: r[2] for r in (await conn.execute(text(f"PRAGMA index_list({table})"))).all()}
                out[table] = (cols, idx)
        await eng.dispose()
        return out

    out = asyncio.run(run())
    assert "client_id" in out["messages"][0] and "client_id" in out["group_messages"][0]
    assert out["messages"][1].get("ix_messages_sender_client") == 1  # unique
    assert out["group_messages"][1].get("ix_group_messages_sender_client") == 1


def test_a_removed_member_gets_no_answer_for_a_repeated_group_client_id(client):
    """N2-W2, group side: the repeat is answered only to a current member."""
    a, b = _pair(client, 8)
    g = client.post("/api/groups", json={"name": "Idem W2", "members": [_me(client, b)]}, headers=a).json()
    cid = uuid.uuid4().hex
    from_dev = my_device_id(client, b)
    bundles = client.get(f"/api/groups/{g['id']}/keys", headers=b).json()
    body = {"kind": "text", "envelopes": envelopes_from_bundles(bundles, from_dev), "client_id": cid}

    def post():
        return client.post(f"/api/groups/{g['id']}/messages", headers=b, json=body)

    assert post().status_code == 201
    assert client.post(f"/api/groups/{g['id']}/members/{_me(client, b)}/remove", headers=a).status_code == 200
    r = post()
    assert r.status_code == 404, r.text
