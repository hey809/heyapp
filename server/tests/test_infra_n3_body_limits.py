"""Night 3 (SEC5), N3-I1: how much of a request body the server takes in before it knows who is asking.

FastAPI reads and parses the whole body (JSON, or a multipart form spooled to /tmp) BEFORE it runs dependencies such
as `current_user`. So a request with no token at all is answered 401 only after the server has held the entire
body — and Caddy lets 70 MiB through on every route (deploy/Caddyfile, request_body). Measured on 22 Dec 2026: an
anonymous 32 MiB JSON array posted to /api/messages raised the process's peak RSS by ~220 MB before the 401; the
container's mem_limit is 1500m. A handful of parallel requests and the kernel OOM-kills the server: every socket,
call and upload in flight is dropped, and the attacker needed no account.

These tests drive the ASGI app directly and count the bytes it pulls from the client before it answers. They were
xfail(strict) until app/bodyguard.py (SEC1) was wired into app/main.py; they now guard it.
"""

from __future__ import annotations

import asyncio


from app.main import app

CHUNK = 64 * 1024


def _consume(path: str, content_type: str, body: bytes) -> tuple[int | None, int]:
    """POST `body` to `path` with no Authorization header; return (status, bytes the app read)."""
    sent = 0
    status: int | None = None

    async def receive():
        nonlocal sent
        part = body[sent:sent + CHUNK]
        sent += len(part)
        return {"type": "http.request", "body": part, "more_body": sent < len(body)}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(b"host", b"hey.example.com"), (b"content-type", content_type.encode()),
                    (b"content-length", str(len(body)).encode())],
        "client": ("203.0.113.9", 40000), "server": ("hey.example.com", 443),
    }
    asyncio.run(app(scope, receive, send))
    return status, sent


def _json_body(size: int) -> bytes:
    return b"[" + b"0," * (size // 2 - 1) + b"0]"


def test_probe_sees_a_401_for_a_small_anonymous_request():
    """The harness itself: a tiny anonymous send is refused, whatever the guard."""
    status, _ = _consume("/api/messages", "application/json", b"{}")
    assert status == 401


def test_anonymous_json_body_is_refused_before_it_is_read():
    body = _json_body(4 * 1024 * 1024)
    status, read = _consume("/api/messages", "application/json", body)
    assert status in (401, 413)
    assert read <= 2 * CHUNK, f"read {read} of {len(body)} bytes before answering {status}"


def test_anonymous_upload_is_refused_before_it_is_spooled():
    payload = b"A" * (4 * 1024 * 1024)
    body = (b"--xyz\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a\"\r\n"
            b"Content-Type: application/octet-stream\r\n\r\n" + payload + b"\r\n--xyz--\r\n")
    status, read = _consume("/api/attachments", "multipart/form-data; boundary=xyz", body)
    assert status in (401, 413)
    assert read <= 2 * CHUNK, f"read {read} of {len(body)} bytes before answering {status}"


def test_sign_in_routes_refuse_a_body_far_larger_than_any_real_one():
    """POST /api/auth/start takes a phone number (24 characters). It is public, so it cannot ask for a token — only a
    Content-Length ceiling protects it."""
    body = _json_body(4 * 1024 * 1024)
    status, read = _consume("/api/auth/start", "application/json", body)
    assert status == 413
    assert read <= 2 * CHUNK


def _consume_with(path: str, body: bytes, authorization: bytes) -> tuple[int | None, int]:
    sent = 0
    status: int | None = None

    async def receive():
        nonlocal sent
        part = body[sent:sent + CHUNK]
        sent += len(part)
        return {"type": "http.request", "body": part, "more_body": sent < len(body)}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(b"host", b"hey.example.com"), (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()), (b"authorization", authorization)],
        "client": ("203.0.113.9", 40000), "server": ("hey.example.com", 443),
    }
    asyncio.run(app(scope, receive, send))
    return status, sent



def test_a_made_up_token_does_not_buy_a_full_body_read():
    """Three base64url parts pass BodyGuard's shape check; the signature is first checked by current_auth, AFTER
    FastAPI has parsed the body. A 16 MiB `[0,0,…]` is ~110 MB of Python objects, so ~12 parallel requests with no
    account still reach hey's 1500m. Verifying the HS256 signature and `exp` in BodyGuard needs no database."""
    status, read = _consume_with("/api/messages", _json_body(4 * 1024 * 1024), b"Bearer a.b.c")
    assert status == 401
    assert read <= 2 * CHUNK, f"read {read} bytes for a token nobody signed"
