"""Night 3 (N3-I1, SEC5 finding; built by SEC1): refuse a request body before reading it.

FastAPI reads and parses the whole body — JSON into Python objects, a multipart form spooled to /tmp — BEFORE it runs
dependencies such as `current_user`. So a request with no token at all was answered 401 only after the server had
held all of it, and Caddy lets ~70 MiB through on every route: an anonymous 32 MiB JSON array to /api/messages cost
~220 MB of memory before its 401. A few in parallel and the container is OOM-killed, with no account needed.

This pure-ASGI middleware answers first, from the headers alone:
  1. **No token, no body.** On every /api route that needs a session (all of them but the four sign-in / device-link
     ones), a POST / PUT / PATCH / DELETE without a syntactically valid `Authorization: Bearer <jwt>` is answered 401
     with the same sentences as `app.security.current_auth`. The token's HS256 signature and expiry are checked here
     (no database); the account, its token version and the device are still checked by `current_auth`, as before.
  2. **A ceiling per route.** A Content-Length over the route's ceiling is answered 413 before a byte is read. A
     body without Content-Length (chunked) is counted as it streams, and the request is answered 413 the moment it
     passes the ceiling — the rest is never read.

The ceilings sit above the largest body a real client sends on that route (each endpoint still applies its own,
friendlier limit to what it accepts), so nothing a Hey app does is refused here.

Wired in app/main.py, immediately BEFORE the CORS middleware is added, so CORS stays outside it and a browser can
read the 401/413 sentence: `app.add_middleware(BodyGuard)`.
"""

from __future__ import annotations

import json
import re

import jwt

from .config import settings

MiB = 1024 * 1024

# Sign-in and device linking: the only /api routes that work without a session. Their bodies are a phone number and
# a code, or a device name and four public keys — a few hundred bytes.
PUBLIC_WRITES = {"/api/auth/start", "/api/auth/verify", "/api/devices/link/start", "/api/devices/link/status"}
PUBLIC_CEILING = 16 * 1024
DEFAULT_CEILING = 1 * MiB  # every other JSON body (profile, groups, reports, push, links …) and the /admin forms
SEND_CEILING = 16 * MiB  # a message send: one envelope per device of every member (group cap 50)
PHOTO_CEILING = 11 * MiB  # profile / group photo (10 MB) and the retired ID-photo upload, plus multipart framing
VERIFY_CEILING = 16 * MiB  # face check: up to 16 frames of 600 KB; ID: two sides of up to 3 MB
FRAMING = 1 * MiB  # multipart headers and boundaries on top of a file


def _upload_ceiling() -> int:
    return settings.max_upload_mb * MiB + FRAMING  # read at call time: tests and .env change it


_ROUTES: list[tuple[re.Pattern[str], object]] = [
    (re.compile(r"^/api/attachments/?$"), _upload_ceiling),
    (re.compile(r"^/api/groups/[^/]+/attachments/?$"), _upload_ceiling),
    (re.compile(r"^/api/messages/?$"), SEND_CEILING),
    (re.compile(r"^/api/groups/[^/]+/messages/?$"), SEND_CEILING),
    (re.compile(r"^/api/me/(avatar|id-photo)/?$"), PHOTO_CEILING),
    (re.compile(r"^/api/groups/[^/]+/avatar/?$"), PHOTO_CEILING),
    (re.compile(r"^/api/verify/"), VERIFY_CEILING),
]

BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_JWT = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")

SIGN_IN = "Sign in to continue."  # app.security.current_auth, word for word
SESSION_ENDED = "Your session has ended. Sign in again."


def ceiling_for(path: str) -> int:
    if path in PUBLIC_WRITES:
        return PUBLIC_CEILING
    for pattern, ceiling in _ROUTES:
        if pattern.match(path):
            return ceiling() if callable(ceiling) else ceiling  # type: ignore[operator]
    return DEFAULT_CEILING


def _too_large_text(ceiling: int) -> str:
    size = f"{ceiling // MiB} MB" if ceiling >= MiB else f"{ceiling // 1024} KB"
    return f"That request is too large (the limit here is {size})."


def _needs_session(path: str) -> bool:
    return path.startswith("/api/") and path not in PUBLIC_WRITES


def _bearer_problem(headers: dict[bytes, bytes]) -> str | None:
    """None when the Authorization header has the shape of a Hey session token; else the sentence for the 401."""
    raw = headers.get(b"authorization")
    if not raw:
        return SIGN_IN
    try:
        scheme, _, token = raw.decode("latin-1").strip().partition(" ")
    except Exception:  # noqa: BLE001
        return SESSION_ENDED
    if scheme.lower() != "bearer" or not token.strip():
        return SIGN_IN  # HTTPBearer(auto_error=False) treats another scheme as no credentials
    token = token.strip()
    if not _JWT.match(token):
        return SESSION_ENDED
    # N3-I1b (SEC5): the signature and expiry too — an HMAC, no database. "Bearer a.b.c" passed the shape check and
    # bought a full body read and parse before current_auth refused it. The account, the token version and the
    # device are still checked by current_auth.
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return SESSION_ENDED
    return None if isinstance(payload.get("sub"), str) else SESSION_ENDED


class _TooLarge(Exception):
    pass


class BodyGuard:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope.get("method", "GET").upper() not in BODY_METHODS:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        headers: dict[bytes, bytes] = {}
        for k, v in scope.get("headers") or []:
            headers.setdefault(k.lower(), v)

        if _needs_session(path):
            problem = _bearer_problem(headers)
            if problem:
                await _answer(send, 401, problem, {b"www-authenticate": b"Bearer"})
                return

        ceiling = ceiling_for(path)
        length = headers.get(b"content-length")
        if length is not None:
            try:
                declared = int(length)
            except ValueError:
                await _answer(send, 400, "That request's Content-Length isn't a number.")
                return
            if declared > ceiling:
                await _answer(send, 413, _too_large_text(ceiling))
                return

        # Chunked, or a client that sends more than it declared: count what actually arrives.
        seen = 0
        over = False
        started = False

        async def counted_receive():
            nonlocal seen, over
            if over:
                raise _TooLarge()
            message = await receive()
            if message.get("type") == "http.request":
                seen += len(message.get("body", b""))
                if seen > ceiling:
                    over = True
                    raise _TooLarge()
            return message

        async def guarded_send(message):
            nonlocal started
            if over:
                return  # whatever the app makes of the interrupted read, the answer is our 413
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:  # noqa: BLE001  (the app may re-raise our interruption as something else)
            if not over:
                raise
        if over and not started:
            await _answer(send, 413, _too_large_text(ceiling))


async def _answer(send, status: int, detail: str, extra: dict[bytes, bytes] | None = None) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    hdrs = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
            (b"connection", b"close")]
    hdrs += list((extra or {}).items())
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": body})
