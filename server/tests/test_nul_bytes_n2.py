"""Night 2 QA: a NUL character (U+0000) in anything a client sends is refused with a sentence, on every database.

PostgreSQL cannot store U+0000 in a text column, nor even compare one: asyncpg raises
CharacterNotInRepertoireError, which SQLAlchemy surfaces as a plain DBAPIError — so the request answered
"Something went wrong on our side" (500). SQLite stores it happily, so the laptop never showed it. Measured on
PostgreSQL 16 before the fix: PATCH /api/me (name, bio, headline…), POST /api/groups (name, description),
POST /api/reports (note, disclosed text, user_id), POST /api/devices/link/start and /link/approve all 500'd.
A NUL has no place in a name, a bio, an id or a search; no app sends one. Same answer everywhere: 400/422 + sentence.
"""

import pytest
from test_errors_80 import _sentence, prod_client  # noqa: F401  (fixture)
from test_two_phones import sign_in

N = "a\x00b"


def _me(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def _connect(client, a, b):
    client.post("/api/requests", json={"to": _me(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


@pytest.fixture(scope="module")
def pair(client):
    a = sign_in(client, "+919340000001", "Nul Alpha", "nulalpha")
    b = sign_in(client, "+919340000002", "Nul Beta", "nulbeta")
    _connect(client, a, b)
    g = client.post("/api/groups", json={"name": "Nulls", "members": [_me(client, b)]}, headers=a).json()
    return a, b, g["id"]


def _refused(r):
    assert r.status_code in (400, 422), f"{r.status_code}: {r.text}"
    _sentence(r)


@pytest.mark.parametrize("method,path,body", [
    ("PATCH", "/api/me", {"name": N}),
    ("PATCH", "/api/me", {"bio": N}),
    ("PATCH", "/api/me", {"headline": N}),
    ("PATCH", "/api/me", {"location": N}),
    ("POST", "/api/groups", {"name": N}),
    ("POST", "/api/groups", {"name": "fine", "description": N}),
    ("POST", "/api/reports", {"user_id": "{b}", "reason": "other", "note": N}),
    ("POST", "/api/reports", {"user_id": "{b}", "reason": "other", "messages": [{"id": 1, "text": N}]}),
    ("POST", "/api/reports", {"user_id": N, "reason": "other"}),
    ("POST", "/api/devices/link/start", {"name": N}),
    ("POST", "/api/devices/link/approve", {"code": N}),
    ("POST", "/api/requests", {"to": N}),
    ("POST", "/api/messages", {"to": N, "kind": "text", "envelopes": []}),
    ("PATCH", "/api/groups/{g}", {"name": N}),
])
def test_a_nul_in_a_json_body_is_refused(client, prod_client, pair, method, path, body):  # noqa: F811
    a, b, gid = pair
    b_id = _me(client, b)
    import json
    body = json.loads(json.dumps(body).replace("{b}", b_id))
    _refused(prod_client.request(method, path.replace("{g}", gid), json=body, headers=a))


@pytest.mark.parametrize("path", [
    "/api/devices/link/a%00b",
    "/api/keys/a%00b",
    "/api/messages/a%00b",
    "/api/people/a%00b",
    "/api/groups/a%00b",
    "/api/people?q=a%00b",
    "/api/username/check?u=abc%00d",
])
def test_a_nul_in_the_path_or_query_is_refused(client, prod_client, pair, path):  # noqa: F811
    a, _, _ = pair
    _refused(prod_client.get(path, headers=a))


def test_a_nul_in_an_upload_form_field_is_a_client_error(client, prod_client, pair):  # noqa: F811
    a, b, _ = pair
    b_id = _me(client, b)
    blob = ("a.bin", b"sealed", "application/octet-stream")
    r = prod_client.post("/api/attachments", data={"to": b_id + "\x00", "kind": "file"}, files={"file": blob}, headers=a)
    assert 400 <= r.status_code < 500, r.text
    _sentence(r)


def _stored_filename(client, att_id):
    from app.db import SessionLocal
    from app.models import Attachment

    async def run():
        async with SessionLocal() as s:
            return (await s.get(Attachment, att_id)).filename

    return client.portal.call(run)


def test_a_nul_in_an_upload_file_name_is_dropped_not_stored(client, prod_client, pair):  # noqa: F811
    """The file name is whatever the phone's file picker had; a stray U+0000 in it shouldn't cost the person the
    upload. It is dropped from the stored name (PostgreSQL could not store it: 500)."""
    a, b, gid = pair
    sealed = ("a\x00b.bin", b"sealed", "application/octet-stream")
    r = prod_client.post("/api/attachments", data={"to": _me(client, b), "kind": "file"}, files={"file": sealed}, headers=a)
    assert r.status_code == 201, r.text
    assert "\x00" not in _stored_filename(client, r.json()["id"])
    r = prod_client.post(f"/api/groups/{gid}/attachments?kind=file", files={"file": sealed}, headers=a)
    assert r.status_code == 201, r.text
    assert "\x00" not in _stored_filename(client, r.json()["id"])


def test_ordinary_unicode_still_goes_through(client, pair):
    """The guard is for U+0000 only: emoji, accents, scripts and other control-free text are untouched."""
    a, _, _ = pair
    r = client.patch("/api/me", json={"bio": "நன்றி 👋 Ünïcödé — \t tab ok"}, headers=a)
    assert r.status_code == 200, r.text
    assert r.json()["bio"] == "நன்றி 👋 Ünïcödé — \t tab ok"


def test_a_postgres_data_exception_is_a_400_and_anything_else_a_500(client, prod_client, monkeypatch):  # noqa: F811
    """The backstop: asyncpg reports PostgreSQL's own errors as a plain DBAPIError carrying the SQLSTATE. Class 22
    (data exception — e.g. 22021 for U+0000 in a form field no guard above sees) is about the client's data: 400.
    Any other SQLSTATE stays an unexpected 500 with a request id."""
    from sqlalchemy.exc import DBAPIError
    from test_errors_80 import _break

    h = sign_in(client, "+919340000009", "Nul Gamma", "nulgamma")

    class Orig(Exception):
        def __init__(self, sqlstate):
            super().__init__("driver")
            self.sqlstate = sqlstate

    _break(monkeypatch, DBAPIError("SELECT 1", {}, Orig("22021")))
    r = prod_client.get("/api/contacts", headers=h)
    assert r.status_code == 400, r.text
    _sentence(r)
    _break(monkeypatch, DBAPIError("SELECT 1", {}, Orig("XX000")))
    r = prod_client.get("/api/contacts", headers=h)
    assert r.status_code == 500 and r.json().get("request_id"), r.text
