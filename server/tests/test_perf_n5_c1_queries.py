"""Night 5 (C1): message and group endpoints cost a fixed number of queries, and nothing is looked up twice.

Measured on PostgreSQL 16 before the changes (one account with 500 chats, a 50 000-message
chat, a group of 250 and a community with 20 groups):
- GET /api/groups/{id}/members asked "are we connected?" once per member: 254 statements for 250 members.
- GET /api/groups/{id} for a community built every one of its groups with six queries each: 131 statements for 20.
- POST /api/groups/{id}/members loaded each person, looked up each removal note and wrote each row on its own: 92
  statements to add 20 people.
- Sending to a group read the member list three times; sending 1:1 read the connection twice; the chat list loaded
  every contact's account twice.

Every test here counts SQL statements (never time). The N+1 tests compare two sizes and want the same count; the
"nothing twice" tests want no statement repeated with the same values inside one request. The remaining tests pin
the answers, so the batched code cannot change what the apps see.
"""

from collections import Counter
from contextlib import contextmanager

from sqlalchemy import event
from test_privacy_61 import _connect, _db, _me_id
from test_two_phones import sign_in

from app import lifecycle
from app.db import engine, utcnow
from app.models import User
from e2ee_helpers import envelopes_from_bundles, group_send, my_device_id, send


@contextmanager
def counting():
    """(statement, values) of everything sent to the database inside the block. The device's once-a-minute
    `last_seen` write (app/security.py) is left out: whether it falls inside the block depends on the clock."""
    seen: list[tuple[str, str]] = []

    def on(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE devices SET last_seen"):
            return
        seen.append((statement, repr(parameters)))

    event.listen(engine.sync_engine, "before_cursor_execute", on)
    try:
        yield seen
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", on)


def _twice(seen) -> list[str]:
    """Statements that ran more than once with the same values: the same question asked again."""
    return [f"{n} x {stmt[:160]}" for (stmt, _), n in Counter(seen).items() if n > 1]


def _person(client, tag: str, i: int, name: str | None = None):
    return sign_in(client, f"+919505{tag}{i:04d}", name or f"Perf N5 {tag} {i}", f"perfn5{tag}x{i}")


async def _hold_sweeper():
    await lifecycle._sweep_lock.acquire()


async def _let_sweeper_go():
    lifecycle._sweep_lock.release()


def _counted(client, method: str, path: str, h, **kw):
    """One request and the statements it ran. The background sweeper (every 30 s, on the same engine) is held off
    for its length: a pass that fell inside the request added its own statements to the count (seen on CI: 25
    statements for a page that takes 12)."""
    client.portal.call(_hold_sweeper)  # also waits for a pass that is under way
    try:
        with counting() as seen:
            r = client.request(method, path, headers=h, **kw)
    finally:
        client.portal.call(_let_sweeper_go)
    assert r.status_code in (200, 201), r.text
    return seen, r.json()


def _group(client, tag: str, n_others: int, **extra):
    """An admin and `n_others` members, each connected to the admin only. -> (admin, [members], group id)"""
    admin = _person(client, tag, 0)
    others = [_person(client, tag, i) for i in range(1, n_others + 1)]
    for o in others:
        _connect(client, admin, o)
    g = client.post("/api/groups", json={"name": f"Perf N5 {tag}", "members": [_me_id(client, o) for o in others], **extra}, headers=admin)
    assert g.status_code == 201, g.text
    return admin, others, g.json()["id"]


# ---- the member list ----------------------------------------------------------------------------------------------

def test_the_member_list_does_not_query_once_per_member(client):
    """Seen by a member who is connected to the admin alone, so every other row needs the "connected?" answer."""
    _, small_people, small = _group(client, "11", 2)
    _, big_people, big = _group(client, "12", 6)
    client.get(f"/api/groups/{small}/members", headers=small_people[0])  # warm
    client.get(f"/api/groups/{big}/members", headers=big_people[0])
    s_seen, s_out = _counted(client, "GET", f"/api/groups/{small}/members", small_people[0])
    b_seen, b_out = _counted(client, "GET", f"/api/groups/{big}/members", big_people[0])
    assert len(s_out) == 3 and len(b_out) == 7
    assert len(b_seen) == len(s_seen), f"{len(s_seen)} queries for 3 members but {len(b_seen)} for 7: one lookup per member"


def test_the_member_list_still_applies_each_members_privacy(client):
    """`connections` visibility: shown to an active connection, hidden from a fellow member who is not one, and
    hidden again once the connection has ended. Your own row is always complete."""
    admin, (m1, m2), gid = _group(client, "13", 2)
    m2_id = _me_id(client, m2)
    assert client.patch("/api/me", json={"headline": "Only for my connections", "about_visibility": "connections",
                                         "last_seen_visibility": "connections"}, headers=m2).status_code == 200

    async def seen_just_now(s):  # written when a socket closes (app/routers/ws.py); set here without opening one
        (await s.get(User, m2_id)).last_seen = utcnow()
        await s.commit()

    _db(client, seen_just_now)

    def row(viewer):
        return next(m for m in client.get(f"/api/groups/{gid}/members", headers=viewer).json() if m["id"] == m2_id)

    assert row(admin)["headline"] == "Only for my connections" and row(admin)["last_seen"] is not None
    assert row(m1)["headline"] == "" and row(m1)["last_seen"] is None and row(m1)["online"] is False
    assert row(m2)["headline"] == "Only for my connections" and row(m2)["last_seen"] is not None
    assert client.post(f"/api/contacts/{m2_id}/remove", headers=admin).status_code == 200
    assert row(admin)["headline"] == "" and row(admin)["last_seen"] is None, "an ended connection still counted as connected"
    listed = client.get(f"/api/groups/{gid}/members", headers=m1).json()
    assert [m["role"] for m in listed] == ["admin", "member", "member"], "order: admins first, then by name"


# ---- one group, one community --------------------------------------------------------------------------------------

def _community(client, tag: str, n_groups: int):
    """A community (admin + two members) with `n_groups` groups inside: the first member is in every other one."""
    admin, (m1, m2), cid = _group(client, tag, 2, kind="community")
    m1_id, m2_id = _me_id(client, m1), _me_id(client, m2)
    for k in range(n_groups):
        g = client.post("/api/groups", json={"name": f"Perf N5 {tag} g{k}", "parent_id": cid,
                                             "members": [m1_id, m2_id] if k % 2 == 0 else [m2_id]}, headers=admin)
        assert g.status_code == 201, g.text
        if k % 2 == 0:
            assert group_send(client, m2, g.json()["id"]).status_code == 201  # unread for m1 and for the admin
        if k % 3 == 0:
            assert group_send(client, admin, g.json()["id"]).status_code == 201
    return admin, m1, cid


def test_a_community_page_does_not_query_once_per_group(client):
    _, small_m, small = _community(client, "21", 1)
    _, big_m, big = _community(client, "22", 5)
    client.get(f"/api/groups/{small}", headers=small_m)  # warm
    client.get(f"/api/groups/{big}", headers=big_m)
    s_seen, s_out = _counted(client, "GET", f"/api/groups/{small}", small_m)
    b_seen, b_out = _counted(client, "GET", f"/api/groups/{big}", big_m)
    assert len(s_out["groups"]) == 1 and len(b_out["groups"]) == 5
    assert len(b_seen) == len(s_seen), f"{len(s_seen)} queries with 1 group inside but {len(b_seen)} with 5"


def test_a_community_page_is_the_same_as_its_row_in_the_group_list(client):
    """GET /api/groups/{id} and GET /api/groups describe the community and its groups identically, for the admin
    (in every group) and for a member who is in only some of them (my_role null, no last message, no unread)."""
    admin, m1, cid = _community(client, "23", 4)
    for who in (admin, m1):
        page = client.get(f"/api/groups/{cid}", headers=who).json()
        listed = next(g for g in client.get("/api/groups", headers=who).json() if g["id"] == cid)
        assert page == listed
    page = client.get(f"/api/groups/{cid}", headers=m1).json()
    assert [g["my_role"] for g in page["groups"]] == ["member", None, "member", None]
    assert [g["unread"] for g in page["groups"]] == [2, 0, 1, 0]
    assert [g["last_message"] is None for g in page["groups"]] == [False, True, False, True]
    assert [g["member_count"] for g in page["groups"]] == [3, 2, 3, 2]
    assert all(g["groups"] == [] for g in page["groups"])


def test_a_group_page_asks_nothing_twice(client):
    admin, (m1, _), gid = _group(client, "24", 2)
    assert group_send(client, admin, gid).status_code == 201
    client.get(f"/api/groups/{gid}", headers=m1)  # warm
    seen, out = _counted(client, "GET", f"/api/groups/{gid}", m1)
    assert out["my_role"] == "member" and out["unread"] == 1 and out["member_count"] == 3 and out["last_message"]["envelope"]
    assert _twice(seen) == []


# ---- adding people -------------------------------------------------------------------------------------------------

def _admin_with_contacts(client, tag: str, n: int):
    admin = _person(client, tag, 0, name=f"Adder {tag}")
    people = [_person(client, tag, i, name=f"Added {tag} {chr(64 + i)}") for i in range(1, n + 1)]
    for p in people:
        _connect(client, admin, p)
    gid = client.post("/api/groups", json={"name": f"Perf N5 {tag}", "members": []}, headers=admin).json()["id"]
    return admin, people, [_me_id(client, p) for p in people], gid


def test_adding_people_does_not_query_once_per_person(client):
    s_admin, _, s_ids, small = _admin_with_contacts(client, "31", 2)
    b_admin, _, b_ids, big = _admin_with_contacts(client, "32", 6)
    client.get(f"/api/groups/{small}", headers=s_admin)  # warm
    client.get(f"/api/groups/{big}", headers=b_admin)
    s_seen, s_out = _counted(client, "POST", f"/api/groups/{small}/members", s_admin, json={"members": s_ids})
    b_seen, b_out = _counted(client, "POST", f"/api/groups/{big}/members", b_admin, json={"members": b_ids})
    assert len(s_out) == 3 and len(b_out) == 7
    assert len(b_seen) == len(s_seen), f"{len(s_seen)} queries to add 2 people but {len(b_seen)} to add 6"


def test_adding_people_still_does_what_it_did(client):
    """Names in the order asked, people already in skipped, a stranger refuses the whole request, and an admin
    adding someone back clears the note that kept them out (N3-3)."""
    admin, people, ids, cid = _admin_with_contacts(client, "33", 3)
    # a community group, so that "tap to join" exists and the removal note can be seen working
    comm = client.post("/api/groups", json={"name": "Perf N5 33 c", "kind": "community", "members": ids}, headers=admin).json()["id"]
    gid = client.post("/api/groups", json={"name": "Perf N5 33 g", "parent_id": comm, "members": [ids[0]]}, headers=admin).json()["id"]
    stranger = _me_id(client, _person(client, "33", 9))
    r = client.post(f"/api/groups/{gid}/members", json={"members": [ids[2], stranger]}, headers=admin)
    assert r.status_code == 400 and "connections" in r.json()["detail"]
    assert len(client.get(f"/api/groups/{gid}/members", headers=admin).json()) == 2, "a refused request must add nobody"

    out = client.post(f"/api/groups/{gid}/members", json={"members": [ids[2], ids[0], ids[1], ids[2]]}, headers=admin)
    assert out.status_code == 200 and {m["id"] for m in out.json()} == {_me_id(client, admin), *ids}
    texts = [m["text"] for m in client.get(f"/api/groups/{gid}/messages", headers=admin).json() if m["kind"] == "system"]
    assert texts[-1] == "Adder 33 added Added 33 C, Added 33 B"

    assert client.post(f"/api/groups/{gid}/members/{ids[1]}/remove", headers=admin).status_code == 200
    assert client.post(f"/api/groups/{gid}/join", headers=people[1]).status_code == 403, "a removal sticks"
    assert client.post(f"/api/groups/{gid}/members", json={"members": [ids[1]]}, headers=admin).status_code == 200
    assert client.post(f"/api/groups/{gid}/leave", headers=people[1]).status_code == 200
    assert client.post(f"/api/groups/{gid}/join", headers=people[1]).status_code == 200, "added back by an admin: the note is gone"
    assert cid


# ---- sending -------------------------------------------------------------------------------------------------------

def _group_body(client, h, gid: str) -> dict:
    bundles = client.get(f"/api/groups/{gid}/keys", headers=h).json()
    return {"kind": "text", "attachment_id": None, "envelopes": envelopes_from_bundles(bundles, my_device_id(client, h))}


def test_a_group_send_reads_the_member_list_once_and_costs_the_same_for_more_members(client):
    s_admin, s_people, small = _group(client, "41", 2)
    b_admin, b_people, big = _group(client, "42", 6)
    s_body, b_body = _group_body(client, s_admin, small), _group_body(client, b_admin, big)
    s_seen, s_out = _counted(client, "POST", f"/api/groups/{small}/messages", s_admin, json=s_body)
    b_seen, b_out = _counted(client, "POST", f"/api/groups/{big}/messages", b_admin, json=b_body)
    assert len(s_body["envelopes"]) == 3 and len(b_body["envelopes"]) == 7 and s_out["envelope"] and b_out["envelope"]
    assert _twice(b_seen) == []
    assert len(b_seen) == len(s_seen)
    # and it still reaches everyone, each device with its own copy
    for h in b_people:
        last = client.get(f"/api/groups/{big}/messages?limit=1", headers=h).json()[0]
        assert last["id"] == b_out["id"] and last["envelope"]["dev"] == my_device_id(client, h)


def test_a_group_send_still_wants_exactly_the_members_devices(client):
    """The device list now comes from one joined query: one envelope short, or one for a non-member, is still 400."""
    admin, _, gid = _group(client, "43", 2)
    outsider = _person(client, "43", 9)
    _connect(client, admin, outsider)
    body = _group_body(client, admin, gid)
    short = {**body, "envelopes": body["envelopes"][:-1]}
    assert client.post(f"/api/groups/{gid}/messages", json=short, headers=admin).status_code == 400
    extra = client.get(f"/api/keys/{_me_id(client, outsider)}", headers=admin).json()
    more = {**body, "envelopes": body["envelopes"] + envelopes_from_bundles([extra], my_device_id(client, admin))}
    assert client.post(f"/api/groups/{gid}/messages", json=more, headers=admin).status_code == 400
    assert client.post(f"/api/groups/{gid}/messages", json=body, headers=admin).status_code == 201


def test_a_direct_send_asks_nothing_twice(client):
    a, b = _person(client, "51", 0), _person(client, "51", 1)
    a_id, b_id = _me_id(client, a), _me_id(client, b)
    _connect(client, a, b)
    assert client.put(f"/api/conversations/{b_id}/disappearing", json={"seconds": 3600}, headers=a).status_code == 200
    bundles = [client.get(f"/api/keys/{uid}", headers=a).json() for uid in (b_id, a_id)]
    body = {"to": b_id, "kind": "text", "attachment_id": None, "envelopes": envelopes_from_bundles(bundles, my_device_id(client, a))}
    seen, out = _counted(client, "POST", "/api/messages", a, json=body)
    assert _twice(seen) == []
    assert out["expires_at"] is not None, "the chat's disappearing timer must still be stamped on the message"
    # "Message yourself" has no connection row: its timer lives on the account
    assert client.put(f"/api/conversations/{a_id}/disappearing", json={"seconds": 300}, headers=a).status_code == 200
    own = send(client, a, a_id)
    assert own.status_code == 201 and own.json()["expires_at"] is not None


# ---- the chat list -------------------------------------------------------------------------------------------------

def test_the_chat_list_loads_each_contacts_account_once(client):
    owner = _person(client, "61", 0)
    o_id = _me_id(client, owner)
    friends = [_person(client, "61", i) for i in (1, 2, 3)]
    for f in friends:
        _connect(client, owner, f)
        assert send(client, f, o_id).status_code == 201
    assert send(client, owner, o_id).status_code == 201  # "Message yourself"
    assert client.patch("/api/me", json={"read_receipts": False}, headers=friends[0]).status_code == 200
    mine = send(client, owner, _me_id(client, friends[0])).json()
    assert client.post("/api/messages/read", json={"with_user": o_id, "up_to": mine["id"]}, headers=friends[0]).status_code == 200
    mine2 = send(client, owner, _me_id(client, friends[1])).json()
    assert client.post("/api/messages/read", json={"with_user": o_id, "up_to": mine2["id"]}, headers=friends[1]).status_code == 200
    client.get("/api/conversations", headers=owner)  # warm
    seen, out = _counted(client, "GET", "/api/conversations", owner)
    account_loads = [s for s, _ in seen if s.startswith("SELECT users.id, users.phone") and ("users.id IN" in s or "users.id = ANY" in s)]
    assert len(account_loads) == 1, f"every contact's account row was loaded {len(account_loads)} times"
    by = {c["contact"]["id"]: c for c in out}
    assert len(out) == 4 and by[o_id]["contact"]["via"] == "self"
    # read receipts still come from the other person's own setting
    assert by[_me_id(client, friends[0])]["last_message"]["read"] is False, "they turned read receipts off"
    assert by[_me_id(client, friends[1])]["last_message"]["read"] is True
