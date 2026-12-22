"""v8.0 — every error a client can provoke answers with one sentence a person can read.

The apps (android .../net/Api.kt `call()`, ios/Hey/Core/Net/Api.swift, the web app) show `detail` when it is a
string, the first `msg` when it is a list, and their own words otherwise. So `detail` is always a string here; the
shapes they already parse are unchanged, and only fields are ever ADDED:

  - HTTPException (the hundreds of deliberate errors): untouched — they already carry their sentence.
  - 422 request validation: `detail` becomes a sentence naming the field; the field list stays under `errors`
    (type, loc, msg only — pydantic's `input` echoed the whole request body back, phone numbers and disclosed
    message text included, and `ctx` can hold exception objects).
  - Database errors a request can run into: a sentence that says what kind of trouble it is, nothing more.
  - Night 2: U+0000 anywhere in a path, a query or a JSON body is refused up front (400 / 422 + sentence): PostgreSQL
    cannot store or even compare it and answered with a bare DBAPIError (500), while SQLite stored it. Any other
    PostgreSQL "data exception" (SQLSTATE class 22) that still gets through is the client's data, so 400 too.
  - Anything else: 500, a generic sentence and a short `request_id` (also sent as X-Request-ID). The traceback, the
    method, the path and that id go to the server log — never the query string, where the websocket token lives.
"""

import logging
import re
import uuid

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

log = logging.getLogger("hey.errors")

UNEXPECTED = "Something went wrong on our side. Try again in a moment."
CONFLICT = "That changed while you were doing it. Try again."
BAD_DATA = "Something you sent is too long or in the wrong format. Check it and try again."
DB_DOWN = "The server is having trouble reaching its database. Try again in a minute."
BAD_REQUEST = "Something in that request isn't right."
NUL_CHAR = "Something you sent contains a character that isn't allowed (U+0000). Remove it and try again."
_SOURCES = {"body", "query", "path", "header", "cookie"}


def _where(conn) -> tuple[str, str]:
    """(method, path) for a log line. Night 3 (DO5 F4): exception handlers also run for WebSocket connections, which
    have no `.method`; reading it raised AttributeError inside the handler, so a database outage during a socket
    handshake became a 500 with a traceback for every connection attempt — more load on an overloaded server."""
    return getattr(conn, "method", None) or "WebSocket", conn.url.path


def _is_socket(conn) -> bool:
    return conn.scope.get("type") == "websocket"


async def _close_socket(conn, code: int) -> None:
    """Refuse / end a WebSocket cleanly instead of answering it with an HTTP body it cannot take. Before accept()
    a close refuses the handshake; after it, the client gets `code` (1013 "try again later", 1011 "server error")."""
    try:
        await conn.close(code=code)
    except Exception:  # noqa: BLE001  (already closed, or the client is gone: nothing more to say)
        pass


def _label(loc) -> str | None:
    names = [p for p in (loc or ()) if isinstance(p, str) and p not in _SOURCES]
    return names[-1].replace("_", " ") if names else None


def _end(text: str) -> str:
    text = text.strip()
    return text if text[-1:] in ".!?" else text + "."


def validation_sentence(errors: list[dict]) -> str:
    """The first problem, as a sentence. Our own validators already wrote theirs for people, word for word."""
    if not errors:
        return BAD_REQUEST
    e = errors[0]
    msg, kind, field = str(e.get("msg") or ""), str(e.get("type") or ""), _label(e.get("loc"))
    for prefix in ("Value error, ", "Assertion failed, "):
        if msg.startswith(prefix):
            return _end(msg[len(prefix):])
    if kind == "json_invalid":
        return "That request wasn't valid JSON."
    if not field:
        return BAD_REQUEST
    if kind == "missing":
        return f"{field.capitalize()} is missing."
    return _end(f"Check {field}: {msg[:1].lower() + msg[1:]}" if msg else f"Check {field}")


async def _validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{k: e.get(k) for k in ("type", "loc", "msg")} for e in exc.errors()]
    return JSONResponse({"detail": validation_sentence(errors), "errors": jsonable_encoder(errors)}, status_code=422)


async def _integrity(_request: Request, _exc: IntegrityError) -> JSONResponse | None:
    # Almost always two requests racing for the same unique row; the second one simply needs to try again.
    log.warning("integrity error on %s %s", *_where(_request))
    if _is_socket(_request):
        return await _close_socket(_request, 1013)
    return JSONResponse({"detail": CONFLICT}, status_code=409)


async def _data(_request: Request, _exc: DataError) -> JSONResponse | None:
    # e.g. a value longer than its column — the class of the 8.0 push_token bug.
    log.warning("data error on %s %s: %s", *_where(_request), _exc.__class__.__name__)
    if _is_socket(_request):
        return await _close_socket(_request, 1011)
    return JSONResponse({"detail": BAD_DATA}, status_code=400)


async def _dbapi(request: Request, exc: DBAPIError) -> JSONResponse:
    """A driver error none of the handlers above claimed. asyncpg reports PostgreSQL's own errors as a plain
    DBAPIError; those of SQLSTATE class 22 (data exception: a character PostgreSQL can't store, a number out of
    range, a malformed value) are about what the client sent."""
    if str(getattr(exc.orig, "sqlstate", "") or "").startswith("22"):
        log.warning("data exception on %s %s: %s", *_where(request), getattr(exc.orig, "sqlstate", ""))
        if _is_socket(request):
            return await _close_socket(request, 1011)
        return JSONResponse({"detail": BAD_DATA}, status_code=400)
    return await _unexpected(request, exc)


class RejectNul:
    """ASGI middleware: a path or query string carrying U+0000 (raw or as %00) never reaches a route."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and ("\x00" in scope.get("path", "") or b"%00" in scope.get("query_string", b"").lower()
                                        or b"\x00" in scope.get("query_string", b"")):
            await JSONResponse({"detail": NUL_CHAR}, status_code=400)(scope, receive, send)
            return
        await self.app(scope, receive, send)


async def _db_down(_request: Request, exc: Exception) -> JSONResponse | None:
    log.error("database unavailable on %s %s: %s", *_where(_request), exc.__class__.__name__)
    if _is_socket(_request):
        return await _close_socket(_request, 1013)  # "try again later": both apps reconnect with back-off
    return JSONResponse({"detail": DB_DOWN}, status_code=503, headers={"Retry-After": "30"})


async def _unexpected(request: Request, exc: Exception) -> JSONResponse | None:
    rid = uuid.uuid4().hex[:12]
    log.error("unexpected error %s on %s %s", rid, *_where(request), exc_info=exc)
    if _is_socket(request):
        return await _close_socket(request, 1011)
    return JSONResponse({"detail": UNEXPECTED, "request_id": rid}, status_code=500, headers={"X-Request-ID": rid})


# ---- first audit M3: no secret from a URL in the server's own log ------------------------------------------------
# uvicorn logs every WebSocket handshake on "uvicorn.error" at INFO — '<ip> - "WebSocket /api/ws?token=<JWT>"
# [accepted]' — and --no-access-log does not turn that off; its access log prints request paths, which include the
# one-time link id the web app polls (GET /api/devices/link/<id>, which hands out a device token once approved).
_SECRETS = (
    (re.compile(r"(token=)[^&\s\"']+"), r"\1[redacted]"),
    (re.compile(r"(/api/devices/link/)(?!start\b|approve\b|status\b)[^/?\s\"']+"), r"\1[redacted]"),
    # N2-W4: the first-frame form {"type":"auth","token":"…"} (and a dict's repr), and the subprotocol form
    (re.compile(r"""(["']token["']\s*:\s*["'])[^"']+"""), r"\1[redacted]"),
    (re.compile(r"(hey\.token\.)[A-Za-z0-9._~+/=-]+"), r"\1[redacted]"),
)


def redact(text: str) -> str:
    for pattern, repl in _SECRETS:
        text = pattern.sub(repl, text)
    return text


_TRACEBACKS = logging.Formatter()


class RedactSecrets(logging.Filter):
    """The formatted message — and (N2-W4) the traceback and stack text — with tokens and link ids blanked out."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            clean = redact(message)
            if clean != message:
                # Night 3 (SEC1): redact the arguments one by one and keep their number. Replacing them with () broke
                # every formatter that unpacks them — uvicorn's access formatter takes exactly five — so each
                # redacted access line (the web app's link poll, every 2 s) became a 100-line "--- Logging error ---".
                args = record.args
                if isinstance(args, tuple) and args:
                    record.msg = redact(str(record.msg)) if isinstance(record.msg, str) else record.msg
                    record.args = tuple(redact(a) if isinstance(a, str) else a for a in args)
                    try:
                        still = redact(record.getMessage()) != record.getMessage()
                    except Exception:  # noqa: BLE001
                        still = True
                    if still:  # a secret only the joined text shows: fall back to the plain, redacted message
                        record.msg, record.args = clean, ()
                else:
                    record.msg, record.args = clean, ()
            if record.exc_info and not record.exc_text:
                record.exc_text = _TRACEBACKS.formatException(record.exc_info)
            if record.exc_text:
                record.exc_text = redact(record.exc_text)
            if record.stack_info:
                record.stack_info = redact(record.stack_info)
        except Exception:  # noqa: BLE001  (a broken record is uvicorn's problem, not a reason to drop it)
            return True
        return True


_FILTER = RedactSecrets()
_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "hey")


def install_log_redaction() -> None:
    """N2-W4: on every HANDLER of the root and uvicorn's loggers (a handler's filter sees every record that reaches
    it, children's included; a logger's filter only that logger's own), and on those loggers as well. Safe to call
    again — the lifespan does, for handlers configured after import."""
    for name in _LOGGERS:
        logger = logging.getLogger(name)
        for target in [logger, *logger.handlers]:
            if not any(isinstance(x, RedactSecrets) for x in target.filters):
                target.addFilter(_FILTER)


def install(app: FastAPI) -> None:
    install_log_redaction()
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(IntegrityError, _integrity)
    app.add_exception_handler(DataError, _data)
    for cls in (OperationalError, InterfaceError, PoolTimeout):
        app.add_exception_handler(cls, _db_down)
    app.add_exception_handler(DBAPIError, _dbapi)
    app.add_exception_handler(Exception, _unexpected)
    app.add_middleware(RejectNul)
