"""Day 4: a new or removed profile photo reaches everyone who shares a group with the person, not only their
connections (D3/D4 found group members who aren't connected kept the old photo). Same `avatar_changed` shape,
deduplicated, never to anyone on either side of a block."""

import pytest
from test_privacy_61 import _connect, _db, _me_id
from test_two_phones import JPG, sign_in

from app.realtime import hub
from app.services import group_comember_ids


@pytest.fixture
def sent(monkeypatch):
    calls: list[tuple[list[str], dict]] = []

    async def fake_send_many(user_ids, event):
        calls.append((list(user_ids), event))

    monkeypatch.setattr(hub, "send_many", fake_send_many)
    return calls


def _avatar_events(sent):
    return [(ids, e) for ids, e in sent if e.get("type") == "avatar_changed"]


def _setup(client, n):
    """owner is connected to a, b and c; a, b and c are in two groups together but not connected to each other."""
    owner = sign_in(client, f"+9163000{n}0", "Grp Owner", f"grpownerd4{n}")
    a = sign_in(client, f"+9163000{n}1", "Ann Photo", f"annphotod4{n}")
    b = sign_in(client, f"+9163000{n}2", "Ben Member", f"benmemberd4{n}")
    c = sign_in(client, f"+9163000{n}3", "Cal Blocked", f"calblockedd4{n}")
    for x in (a, b, c):
        _connect(client, owner, x)
    ids = {k: _me_id(client, h) for k, h in (("owner", owner), ("a", a), ("b", b), ("c", c))}
    for name in ("One", "Two"):  # two shared groups: b must still be told once
        r = client.post("/api/groups", json={"name": name, "members": [ids["a"], ids["b"], ids["c"]]}, headers=owner)
        assert r.status_code == 201, r.text
    assert client.post(f"/api/users/{ids['c']}/block", headers=a).status_code == 200
    return owner, a, b, c, ids


def test_photo_change_and_removal_reach_unconnected_group_members_once_and_never_blocked(client, sent):
    owner, a, b, c, ids = _setup(client, 10)

    r = client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=a)
    assert r.status_code == 200, r.text
    [(to, event)] = _avatar_events(sent)
    assert event == {"type": "avatar_changed", "user_id": ids["a"], "has_avatar": True}
    assert sorted(to) == sorted([ids["owner"], ids["b"]])  # connection + co-member, each once; not c, not a
    assert len(to) == len(set(to))

    sent.clear()
    assert client.delete("/api/me/avatar", headers=a).status_code == 200
    [(to, event)] = _avatar_events(sent)
    assert event == {"type": "avatar_changed", "user_id": ids["a"], "has_avatar": False}
    assert sorted(to) == sorted([ids["owner"], ids["b"]])


def test_a_new_photo_is_not_announced_to_co_members_who_may_not_see_it(client, sent):
    owner, a, b, c, ids = _setup(client, 20)
    assert client.patch("/api/me", json={"profile_photo_visibility": "connections"}, headers=a).status_code == 200
    sent.clear()
    assert client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=a).status_code == 200
    [(to, _)] = _avatar_events(sent)
    assert to == [ids["owner"]]
    # a removal is always passed on: it reveals nothing and clears any copy cached before the setting changed
    sent.clear()
    assert client.delete("/api/me/avatar", headers=a).status_code == 200
    [(to, _)] = _avatar_events(sent)
    assert sorted(to) == sorted([ids["owner"], ids["b"]])


def test_co_members_are_one_query(client):
    owner, a, b, c, ids = _setup(client, 30)
    from sqlalchemy import event

    from app.db import engine

    statements = []

    def count(*_args, **_kw):
        statements.append(1)

    async def run(s):
        sync = engine.sync_engine
        event.listen(sync, "before_cursor_execute", count)
        try:
            return await group_comember_ids(s, ids["a"])
        finally:
            event.remove(sync, "before_cursor_execute", count)

    got = _db(client, run)
    assert sorted(got) == sorted([ids["owner"], ids["b"]])  # the owner is in the groups too; c is blocked
    assert len(statements) == 1
