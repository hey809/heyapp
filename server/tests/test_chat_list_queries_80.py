"""The chat list costs the same number of database queries however many chats a person has.

GET /api/conversations is the first screen of the app and the one it reloads most. Before 8.0 it ran, per contact:
two policy lookups (contact_out), one "last message" query, and an attachment + envelope lookup for that message —
about 450 queries at 100 contacts, every one a round trip to PostgreSQL. Measured before/after in the 8.0 report.

The test counts the SQL statements one call to the endpoint sends, at two sizes, and requires them to be equal.
"""

from contextlib import contextmanager

from sqlalchemy import event
from test_privacy_61 import _connect, _me_id
from test_two_phones import sign_in

from app.db import engine
from e2ee_helpers import send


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


def _owner_with(client, tag: str, n: int):
    owner = sign_in(client, f"+91934{tag}00000", f"Chat Owner{tag}", f"chatowner{tag}x80")
    for i in range(n):
        c = sign_in(client, f"+91934{tag}{i + 1:05d}", f"Chat Friend{tag}{i}", f"chatfr{tag}{i}x80")
        _connect(client, owner, c)
        assert send(client, c, _me_id(client, owner)).status_code == 201
    send(client, owner, _me_id(client, owner))  # and a "Message yourself" chat
    return owner


def _queries(client, h) -> tuple[int, list]:
    client.get("/api/conversations", headers=h)  # warm: last_seen may be written once on the first call
    with counting() as seen:
        r = client.get("/api/conversations", headers=h)
    assert r.status_code == 200, r.text
    return len(seen), r.json()


def test_the_chat_list_does_not_query_once_per_chat(client):
    small, small_out = _queries(client, _owner_with(client, "11", 2))
    big, big_out = _queries(client, _owner_with(client, "12", 7))
    assert len(small_out) == 3 and len(big_out) == 8  # contacts + "Message yourself"
    assert big == small, f"{small} queries for 3 chats but {big} for 8: the chat list still queries per chat"


def test_the_chat_list_is_still_right(client):
    """Same answer as before: newest chat first, each with its own last message, envelope and unread count."""
    owner = sign_in(client, "+919341300000", "Right Owner", "rightowner80x")
    a = sign_in(client, "+919341300001", "Right Amy", "rightamy80x")
    b = sign_in(client, "+919341300002", "Right Ben", "rightben80x")
    _connect(client, owner, a)
    _connect(client, owner, b)
    o_id = _me_id(client, owner)
    m1 = send(client, a, o_id).json()
    m2 = send(client, b, o_id).json()
    m3 = send(client, a, o_id).json()
    convs = client.get("/api/conversations", headers=owner).json()
    assert [c["contact"]["id"] for c in convs] == [_me_id(client, a), _me_id(client, b)]
    assert [c["last_message"]["id"] for c in convs] == [m3["id"], m2["id"]]
    assert [c["unread"] for c in convs] == [2, 1]
    assert all(c["last_message"]["envelope"] for c in convs), "the requesting device lost its envelope"
    assert m1["id"] < m2["id"] < m3["id"]
