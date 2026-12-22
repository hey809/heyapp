"""Night 3, N3-I1 (found by SEC5, guard by SEC1): app/bodyguard.py answers from the headers, before reading a body.

These drive the guard in front of the real app directly, so they hold whether or not app/main.py has wired it in yet
(tests/test_infra_n3_body_limits.py drives app.main.app itself, and passes once the guard is wired)."""

from __future__ import annotations

import asyncio
import json

import pytest

from app.bodyguard import PUBLIC_CEILING, BodyGuard, ceiling_for
from app.config import settings
from app.main import app

CHUNK = 64 * 1024
guarded = BodyGuard(app)
_portal = None


@pytest.fixture(autouse=True)
def _on_the_apps_loop(client):
    """Drive the guard on the TestClient's own event loop. asyncio.run() made a second loop, and on PostgreSQL a
    connection pooled on it later crashed the run (the lead saw a segfault); one loop for everything avoids it."""
    global _portal
    _portal = client.portal
    yield
    _portal = None


def _run(coro_fn, *args):
    return _portal.call(coro_fn, *args) if _portal is not None else asyncio.run(coro_fn(*args))
def _signed(**claims) -> str:
    import datetime as dt

    import jwt

    payload = {"sub": "someone", "ver": 0, "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1), **claims}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


TOKEN_SHAPE = _signed()  # a validly signed token: what reaches the size checks


def _drive(path, body: bytes, *, method="POST", content_type="application/json", token=None, length=True):
    """(status, detail, bytes the server pulled from the client)."""
    sent, status, chunks = 0, None, []

    async def receive():
        nonlocal sent
        part = body[sent:sent + CHUNK]
        sent += len(part)
        return {"type": "http.request", "body": part, "more_body": sent < len(body)}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    headers = [(b"host", b"hey.example.com"), (b"content-type", content_type.encode())]
    if length:
        headers.append((b"content-length", str(len(body)).encode()))
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "headers": headers,
             "client": ("203.0.113.9", 40000), "server": ("hey.example.com", 443)}
    _run(guarded, scope, receive, send)
    raw = b"".join(chunks)
    try:
        detail = json.loads(raw).get("detail")
    except ValueError:
        detail = raw[:80]
    return status, detail, sent


def _json(size: int) -> bytes:
    return b"[" + b"0," * (size // 2 - 1) + b"0]"


def test_no_token_no_body_on_a_route_that_needs_a_session():
    status, detail, read = _drive("/api/messages", _json(4 * 1024 * 1024))
    assert (status, detail) == (401, "Sign in to continue.") and read == 0


def test_a_token_of_the_wrong_shape_is_refused_before_reading():
    status, detail, read = _drive("/api/groups/abc/messages", _json(1024 * 1024), token="not-a-jwt")
    assert (status, detail) == (401, "Your session has ended. Sign in again.") and read == 0


def test_an_anonymous_upload_is_never_spooled():
    payload = b"A" * (4 * 1024 * 1024)
    body = (b"--xyz\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a\"\r\n\r\n" + payload + b"\r\n--xyz--\r\n")
    status, _, read = _drive("/api/attachments", body, content_type="multipart/form-data; boundary=xyz")
    assert status == 401 and read == 0


@pytest.mark.parametrize("token", [
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl",  # the right shape, nobody's signature
    "a.b.c",
])
def test_an_unsigned_token_is_refused_before_reading(token):
    status, detail, read = _drive("/api/messages", _json(4 * 1024 * 1024), token=token)
    assert (status, detail) == (401, "Your session has ended. Sign in again.") and read == 0


def test_an_expired_token_is_refused_before_reading():
    import datetime as dt

    old = _signed(exp=dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1))
    status, _, read = _drive("/api/messages", _json(1024 * 1024), token=old)
    assert status == 401 and read == 0


def test_a_declared_length_over_the_ceiling_is_413_before_reading():
    status, detail, read = _drive("/api/me", _json(2 * 1024 * 1024), method="PATCH", token=TOKEN_SHAPE)
    assert status == 413 and "too large" in detail and read == 0


def test_sign_in_routes_take_a_few_kilobytes_at_most():
    status, _, read = _drive("/api/auth/start", _json(4 * 1024 * 1024))
    assert status == 413 and read == 0
    status, _, read = _drive("/api/devices/link/status", _json(PUBLIC_CEILING * 2))
    assert status == 413 and read == 0


def test_a_chunked_body_is_cut_off_at_the_ceiling():
    """No Content-Length: counted as it arrives; the request is answered 413 one chunk past the ceiling."""
    body = _json(4 * 1024 * 1024)
    status, _, read = _drive("/api/auth/start", body, length=False)
    assert status == 413
    assert read <= PUBLIC_CEILING + CHUNK, read


def test_a_lying_content_length_does_not_help():
    """Declares 100 bytes, sends megabytes: still stops at the ceiling."""
    body = _json(4 * 1024 * 1024)
    sent, status = 0, None

    async def receive():
        nonlocal sent
        part = body[sent:sent + CHUNK]
        sent += len(part)
        return {"type": "http.request", "body": part, "more_body": sent < len(body)}

    async def send(m):
        nonlocal status
        if m["type"] == "http.response.start":
            status = m["status"]

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
             "path": "/api/auth/verify", "raw_path": b"/api/auth/verify", "query_string": b"", "root_path": "",
             "headers": [(b"host", b"x"), (b"content-type", b"application/json"), (b"content-length", b"100")],
             "client": ("203.0.113.9", 1), "server": ("x", 443)}
    _run(guarded, scope, receive, send)
    assert status in (400, 413) and sent <= PUBLIC_CEILING + CHUNK


def test_small_public_requests_pass_through_untouched():
    status, detail, _ = _drive("/api/auth/start", json.dumps({"phone": "12"}).encode())
    assert status == 422  # the app's own answer: the guard let it through


def test_reads_and_the_web_app_are_not_affected():
    """A GET without a token goes straight through to the app — a route without the database, to be doubly safe."""
    status, _, _ = _drive("/api/legal/version", b"", method="GET")
    assert status == 200


@pytest.mark.parametrize("path,at_least", [
    ("/api/attachments", 60 * 1024 * 1024), ("/api/groups/g1/attachments", 60 * 1024 * 1024),
    ("/api/messages", 16 * 1024 * 1024), ("/api/groups/g1/messages", 16 * 1024 * 1024),
    ("/api/me/avatar", 10 * 1024 * 1024 + 1), ("/api/groups/g1/avatar", 10 * 1024 * 1024 + 1),
    ("/api/verify/face", 16 * 600 * 1024), ("/api/verify/id", 6 * 1024 * 1024),
])
def test_every_ceiling_is_above_what_the_route_itself_accepts(path, at_least, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 60)
    assert ceiling_for(path) >= at_least


def test_the_upload_ceiling_follows_max_upload_mb(monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 200)
    assert ceiling_for("/api/attachments") > 200 * 1024 * 1024
