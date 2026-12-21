"""Night 3 (DO1): the chat list and the group list cost a fixed number of queries, and the batched helpers give
exactly the answers the per-row code gives.

Measured on PostgreSQL 16 with 10 000 people, 1 000 000 messages and 3.65 M envelopes (team/n3/DO1-report.md):
- GET /api/groups for someone in 61 groups: 411-412 queries, ~0.8-1.1 s -> 10 queries, ~50 ms (group_summaries).
- the newest message of each of 300 chats: one GROUP BY over all ~100 000 of that person's messages (370 ms) ->
  two index probes per chat (latest_direct_ids, ~10 ms).
- "the envelope for this device" of a page of messages: from its sixth run PostgreSQL's generic plan walked every
  envelope the device ever received (640 ms) -> one array parameter, and the generic plan keeps the composite index.

The helpers live in app/services.py. Until the routers call them (requests to the router owner in the report), the
routers' own answers are the oracle these tests compare against — so the switch-over cannot change what apps see.
"""

from contextlib import contextmanager

from sqlalchemy import event
from test_privacy_61 import _connect, _db, _me_id
from test_two_phones import sign_in

from app import services
from app.db import engine
from e2ee_helpers import group_send, send


@contextmanager
def counting():
    seen: list[str] = []

    def on(conn, cursor, statement, *a):
        seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", on)
    try:
        yield seen
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", on)


def _person(client, tag: str, i: int):
    return sign_in(client, f"+919773{tag}{i:04d}", f"Perf N3 {tag} {i}", f"perfn3{tag}x{i}")


# ---- 1:1 chats: newest message per chat, unread counts, "Message yourself" ----------------------------------------

def test_latest_direct_messages_match_the_chat_list(client):
    owner = _person(client, "11", 0)
    o_id = _me_id(client, owner)
    friends = [_person(client, "11", i) for i in range(1, 4)]
    ids = [_me_id(client, f) for f in friends]
    for f in friends:
        _connect(client, owner, f)
    send(client, friends[0], o_id)
    send(client, owner, ids[0])            # newest of chat 0 is mine
    send(client, friends[1], o_id)
    send(client, friends[1], o_id)         # chat 1: two unread
    # chat 2: nothing at all
    send(client, owner, o_id)              # "Message yourself"

    convs = client.get("/api/conversations", headers=owner).json()
    want_last = {c["contact"]["id"]: c["last_message"]["id"] for c in convs if c["last_message"]}
    want_unread = {c["contact"]["id"]: c["unread"] for c in convs if c["unread"]}

    got = _db(client, lambda s: services.latest_direct_messages(s, o_id, ids + [o_id]))
    assert {k: m.id for k, m in got.items()} == want_last
    assert ids[2] not in got, "a chat without messages has no newest message"
    assert _db(client, lambda s: services.unread_direct_counts(s, o_id)) == want_unread
    assert _db(client, lambda s: services.has_self_chat(s, o_id)) is True
    assert _db(client, lambda s: services.has_self_chat(s, ids[2])) is False


def test_a_scheduled_message_is_the_newest_only_for_its_sender(client):
    """visible_to: until it is delivered, a scheduled message exists for its sender alone."""
    from datetime import timedelta

    from app.db import utcnow

    a, b = _person(client, "12", 0), _person(client, "12", 1)
    a_id, b_id = _me_id(client, a), _me_id(client, b)
    _connect(client, a, b)
    plain = send(client, a, b_id).json()
    later = send(client, a, b_id, extra={"deliver_at": (utcnow() + timedelta(hours=2)).isoformat()}).json()
    assert later["scheduled"] is True
    for_a = _db(client, lambda s: services.latest_direct_ids(s, a_id, [b_id]))
    for_b = _db(client, lambda s: services.latest_direct_ids(s, b_id, [a_id]))
    assert for_a == {b_id: later["id"]}
    assert for_b == {a_id: plain["id"]}, "the recipient must not see a message that is still scheduled"
    assert _db(client, lambda s: services.unread_direct_counts(s, b_id)) == {a_id: 1}


def test_latest_direct_ids_costs_the_same_for_more_chats(client):
    owner = _person(client, "13", 0)
    o_id = _me_id(client, owner)
    friends = []
    for i in range(1, 7):
        f = _person(client, "13", i)
        _connect(client, owner, f)
        send(client, f, o_id)
        friends.append(_me_id(client, f))

    def queries(ids):
        with counting() as seen:
            _db(client, lambda s: services.latest_direct_messages(s, o_id, ids))
        return len(seen)

    assert queries(friends[:2]) == queries(friends) == 2


# ---- groups ---------------------------------------------------------------------------------------------------

def _groups_world(client, tag: str, n_groups: int):
    me = _person(client, tag, 0)
    others = [_person(client, tag, i) for i in (1, 2)]
    for o in others:
        _connect(client, me, o)
    o_ids = [_me_id(client, o) for o in others]
    gids = []
    for k in range(n_groups):
        g = client.post("/api/groups", json={"name": f"Perf {tag} {k}", "members": o_ids}, headers=me).json()
        gids.append(g["id"])
        if k % 2 == 0:
            assert group_send(client, others[0], g["id"]).status_code == 201  # unread for me
        if k % 3 == 0:
            assert group_send(client, me, g["id"]).status_code == 201  # mine: not unread
    return me, gids


def test_group_summaries_match_the_group_list(client):
    me, gids = _groups_world(client, "21", 4)
    me_id = _me_id(client, me)
    listed = {g["id"]: g for g in client.get("/api/groups", headers=me).json()}
    got = _db(client, lambda s: services.group_summaries(s, me_id, gids))
    for gid in gids:
        want, s = listed[gid], got[gid]
        assert s.member is not None and s.member.role == want["my_role"]
        assert s.member_count == want["member_count"]
        assert s.unread == want["unread"], (gid, s.unread, want["unread"])
        assert (s.last.id if s.last else None) == (want["last_message"]["id"] if want["last_message"] else None)


def test_group_summaries_cost_the_same_for_more_groups(client):
    me, gids = _groups_world(client, "22", 6)
    me_id = _me_id(client, me)

    def queries(ids):
        with counting() as seen:
            _db(client, lambda s: services.group_summaries(s, me_id, ids))
        return len(seen)

    assert queries(gids[:2]) == queries(gids), "group_summaries queries once per group"


def test_a_group_i_am_not_in_has_no_last_message_or_unread(client):
    me, gids = _groups_world(client, "23", 1)
    stranger = _person(client, "23", 9)
    stranger_id = _me_id(client, stranger)
    got = _db(client, lambda s: services.group_summaries(s, stranger_id, gids))
    s = got[gids[0]]
    assert s.member is None and s.last is None and s.unread == 0 and s.member_count == 3


# ---- the envelope lookup survives PostgreSQL's generic plans -----------------------------------------------------

def test_envelope_lookup_is_one_array_parameter_on_postgresql():
    """`IN ($2 … $301)` is a different prepared statement for every length and gets a generic plan that ignores the
    values; `= ANY($2)` is one statement whose generic plan keeps ix_envelopes_message_device."""
    from sqlalchemy import select
    from sqlalchemy.dialects import postgresql

    from app.models import Envelope

    class _Pg:
        bind = type("B", (), {"dialect": postgresql.dialect()})()

    clause = services.ids_match(_Pg(), Envelope.message_id, list(range(1, 301)))
    sql = str(select(Envelope.id).where(clause).compile(dialect=postgresql.dialect()))
    assert "ANY" in sql.upper() and sql.count("%(") <= 2, sql


def test_envelopes_for_device_still_returns_only_that_device(client):
    a, b = _person(client, "31", 0), _person(client, "31", 1)
    b_id = _me_id(client, b)
    _connect(client, a, b)
    m1, m2 = send(client, a, b_id).json(), send(client, a, b_id).json()
    a_dev = client.get("/api/devices/current", headers=a).json()["id"]
    b_dev = client.get("/api/devices/current", headers=b).json()["id"]
    for dev in (a_dev, b_dev):
        got = _db(client, lambda s: services.envelopes_for_device(s, [m1["id"], m2["id"]], dev))
        assert set(got) == {m1["id"], m2["id"]} and {e.device_id for e in got.values()} == {dev}
    assert _db(client, lambda s: services.envelopes_for_device(s, [], a_dev)) == {}


# ---- one page of a 1:1 chat -------------------------------------------------------------------------------------

def test_page_between_matches_the_chat_page(client):
    """Same rows, same order as GET /api/messages/{id}, for every page size and cursor — including someone else's
    scheduled message (invisible to me) and my own (visible to me)."""
    from datetime import timedelta

    from app.db import utcnow

    a, b = _person(client, "41", 0), _person(client, "41", 1)
    a_id, b_id = _me_id(client, a), _me_id(client, b)
    _connect(client, a, b)
    for i in range(7):
        send(client, a if i % 3 else b, b_id if i % 3 else a_id)
    later = (utcnow() + timedelta(hours=3)).isoformat()
    send(client, b, a_id, extra={"deliver_at": later})  # b's scheduled: not on a's page
    send(client, a, b_id, extra={"deliver_at": later})  # a's scheduled: on a's page
    for who, me_id, other in ((a, a_id, b_id), (b, b_id, a_id)):
        full = [m["id"] for m in client.get(f"/api/messages/{other}?limit=300", headers=who).json()]
        for limit in (1, 3, 100):
            for before in (None, full[-1], full[len(full) // 2]):
                q = f"/api/messages/{other}?limit={limit}" + (f"&before={before}" if before else "")
                want = [m["id"] for m in client.get(q, headers=who).json()]
                got = _db(client, lambda s, limit=limit, before=before, me_id=me_id, other=other:
                          services.page_between(s, me_id, other, before, limit))
                assert [m.id for m in got] == want, (q, [m.id for m in got], want)


def test_page_between_for_message_yourself(client):
    me = _person(client, "42", 0)
    me_id = _me_id(client, me)
    for _ in range(4):
        send(client, me, me_id)
    want = [m["id"] for m in client.get(f"/api/messages/{me_id}?limit=3", headers=me).json()]
    got = _db(client, lambda s: services.page_between(s, me_id, me_id, None, 3))
    assert [m.id for m in got] == want and len(want) == 3
