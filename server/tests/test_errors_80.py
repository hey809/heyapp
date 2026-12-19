"""Every error a client can provoke carries one sentence a person can read.

The apps show `detail` when it is a string (android .../net/Api.kt `call()`, ios/Hey/Core/Net/Api.swift, and the
web app all read it that way), fall back to the first `msg` when it is a list, and to their own wording otherwise.
Before 8.0 two kinds of answer gave them nothing good:
  - an unexpected exception: a bare "Internal Server Error" text body (no JSON at all);
  - a 422 from request validation: a list of pydantic objects, whose first `msg` reads like
    "Value error, An iOS push token is ..." or "String should have at least 6 characters".
Now `detail` is always a sentence. A 422 also keeps the original list under `errors`, so nothing that wants the
field names loses them; a 500 carries a short `request_id` that is also in the server log, and nothing else.
"""

import logging

import pytest
from sqlalchemy.exc import DataError, IntegrityError, OperationalError
from test_two_phones import sign_in

from app.main import app


@pytest.fixture
def prod_client(client):
    """Like production: an exception becomes a response instead of being raised into the test.

    The shared `client` with its exception re-raising switched off for the test, rather than a second TestClient:
    a second client without `with` runs every request on a fresh event loop, and on PostgreSQL the pooled asyncpg
    connections belong to the first client's loop ("attached to a different loop"), so every request failed with
    a 500 that had nothing to do with what the test checks. SQLite hid it."""
    transport = client._transport
    before = transport.raise_server_exceptions
    transport.raise_server_exceptions = False
    try:
        yield client
    finally:
        transport.raise_server_exceptions = before


def _sentence(r):
    body = r.json()  # it must be JSON in the first place
    d = body.get("detail")
    assert isinstance(d, str) and d.strip(), f"no sentence to show: {r.text}"
    assert d.strip()[-1] in ".!?", f"not a sentence: {d!r}"
    return d


def _break(monkeypatch, exc):
    """Make GET /api/contacts fail inside the endpoint with `exc` — a real request through the real stack."""
    from app.routers import messages

    async def boom(*a, **k):
        raise exc

    monkeypatch.setattr(messages, "contacts_for", boom)


# ---- unexpected exceptions ----------------------------------------------------------------------------

def test_an_unexpected_error_is_a_sentence_and_an_id(client, prod_client, monkeypatch, caplog):
    h = sign_in(client, "+919320000001", "Err One", "errone80x")
    _break(monkeypatch, RuntimeError("secret internal detail: /srv/hey/app/services.py line 42"))
    with caplog.at_level(logging.ERROR):
        r = prod_client.get("/api/contacts", headers=h)
    assert r.status_code == 500
    _sentence(r)
    rid = r.json().get("request_id")
    assert rid and len(rid) >= 8, r.text
    assert r.headers.get("x-request-id") == rid
    for leak in ("secret internal detail", "services.py", "Traceback", "RuntimeError"):
        assert leak not in r.text, f"{leak!r} leaked to the client"
    # ... but the owner can find it: the same id, the path and the traceback are in the log
    logged = "\n".join(rec.getMessage() + (rec.exc_text or "") for rec in caplog.records)
    assert rid in logged and "/api/contacts" in logged


def test_the_log_line_does_not_carry_the_query_string(client, prod_client, monkeypatch, caplog):
    """The websocket token travels in a query string; a log line must never be where it ends up."""
    h = sign_in(client, "+919320000002", "Err Two", "errtwo80x")
    _break(monkeypatch, RuntimeError("x"))
    with caplog.at_level(logging.ERROR):
        prod_client.get("/api/contacts?token=SECRET-TOKEN-VALUE", headers=h)
    assert "SECRET-TOKEN-VALUE" not in caplog.text


@pytest.mark.parametrize("exc, status, word", [
    (IntegrityError("INSERT ...", {}, Exception("duplicate key value violates unique constraint")), 409, "again"),
    (DataError("INSERT ...", {}, Exception("value too long for type character varying(200)")), 400, "long"),
    (OperationalError("SELECT 1", {}, Exception("connection refused")), 503, "minute"),
])
def test_database_errors_get_their_own_honest_sentence(client, prod_client, monkeypatch, exc, status, word):
    h = sign_in(client, f"+91932000010{status % 10}", f"Db Err{status}", f"dberr{status}x80")
    _break(monkeypatch, exc)
    r = prod_client.get("/api/contacts", headers=h)
    assert r.status_code == status, r.text
    assert word in _sentence(r).lower()
    for leak in ("INSERT", "constraint", "character varying", "connection refused"):
        assert leak not in r.text, f"{leak!r} leaked to the client"


def test_an_http_error_is_left_exactly_as_it_was(client):
    """The hundreds of deliberate HTTPExceptions already carry their sentence; nothing about them changes."""
    r = client.get("/api/me")
    assert r.status_code == 401 and r.json() == {"detail": "Sign in to continue."}


# ---- 422 ------------------------------------------------------------------------------------------------

def test_a_validation_error_is_a_sentence_and_keeps_its_fields(client):
    r = client.post("/api/auth/start", json={})
    assert r.status_code == 422
    d = _sentence(r)
    assert "phone" in d.lower()
    errors = r.json()["errors"]
    assert isinstance(errors, list) and errors[0]["loc"][-1] == "phone", errors


def test_our_own_validator_messages_come_through_word_for_word(client):
    """The custom validators were written as sentences for people; pydantic prefixed them with "Value error, "."""
    h = sign_in(client, "+919320000003", "Err Three", "errthree80x")
    r = client.post("/api/push/register", json={"platform": "ios", "token": "not-hex"}, headers=h)
    assert r.status_code == 422
    assert _sentence(r) == "An iOS push token is 64–200 hexadecimal characters."


def test_a_body_that_is_not_json_says_so(client):
    r = client.post("/api/auth/start", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert "json" in _sentence(r).lower()


def test_a_too_long_field_names_the_field(client):
    h = sign_in(client, "+919320000004", "Err Four", "errfour80x")
    r = client.patch("/api/me", json={"headline": "x" * 500}, headers=h)
    assert r.status_code == 422
    d = _sentence(r)
    assert "headline" in d.lower() and "120" in d
