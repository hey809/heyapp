"""Night 3 (DO4): operations endpoints — Prometheus metrics, liveness and readiness — and an optional JSON log format.

Wired into the app by three lines in app/main.py (after `errors.install(app)` and the routers):

    from . import metrics
    metrics.install(app)

What it adds
  GET /metrics      Prometheus text format. Off (404) unless a token is configured, and then only with
                    `Authorization: Bearer <token>`. Caddy answers 404 for /metrics from the internet as well
                    (deploy/Caddyfile), so the token is a second lock: Prometheus scrapes hey:8000 on the private
                    Docker network.
  GET /api/live     Liveness: the process answers. Never touches the database. Always 200 while the event loop runs.
  GET /api/ready    Readiness: may this instance take traffic? The database answers within READY_DB_TIMEOUT and the
                    instance is not draining. 200 or 503. Used by the container health check, Caddy's health checks and
                    deploy/upgrade.sh. /api/health (main.py) stays exactly as the apps know it.

Privacy rules for every metric here (docs/RUNBOOK.md, "What /metrics may contain"):
  - no user id, phone number, device id, IP address, token, group id or message id — ever, not even as a label;
  - HTTP requests are labelled by ROUTE TEMPLATE ("/api/messages/{message_id}/opened"), never by the real path;
  - only counts, durations and sizes. A label's values come from a fixed, small set chosen in this file.

Configuration (environment; read once at install):
  METRICS_TOKEN or METRICS_TOKEN_FILE   the scrape token (32+ characters); unset = /metrics is off.
  LOG_FORMAT=json                       one JSON object per log line (after the existing secret redaction).
  READY_DB_TIMEOUT                      seconds, default 2.

Standard library only: no prometheus_client dependency (server/requirements.txt is pinned and Windows-checked).
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import math
import os
import shutil
import threading
import time
from collections.abc import Iterable

from fastapi import Request  # module level: FastAPI resolves the endpoints' (string) annotations here

log = logging.getLogger("hey.metrics")

TOKEN_MIN = 32
UNMATCHED = "<unmatched>"
# Seconds. Covers a 5 ms cached read up to a 30 s face check.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
SWEEP_BUCKETS = (0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 15.0, 30.0)

# Successful sends, read off the request metrics (201 from these routes). A client's idempotent retry of the same
# message also answers 201, so this is "send requests accepted", a hair above unique messages.
MESSAGE_ROUTES = {
    ("POST", "/api/messages"): "direct",
    ("POST", "/api/groups/{group_id}/messages"): "group",
}
AUTH_START_ROUTE = ("POST", "/api/auth/start")
AUTH_VERIFY_ROUTE = ("POST", "/api/auth/verify")


# ---- a tiny registry (Prometheus text exposition format 0.0.4) ----------------------------------------------------

def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(names: tuple[str, ...], values: tuple[str, ...], extra: str = "") -> str:
    parts = [f'{n}="{_escape(v)}"' for n, v in zip(names, values, strict=True)]
    if extra:
        parts.append(extra)
    return "{" + ",".join(parts) + "}" if parts else ""


def _num(v: float) -> str:
    if v == math.inf:
        return "+Inf"
    if float(v).is_integer():
        return str(int(v))
    return repr(float(v))


class _Metric:
    kind = "untyped"

    def __init__(self, name: str, help_: str, labelnames: tuple[str, ...] = ()) -> None:
        self.name, self.help, self.labelnames = name, help_, labelnames
        self._lock = threading.Lock()

    def header(self) -> list[str]:
        return [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} {self.kind}"]


class Counter(_Metric):
    kind = "counter"

    def __init__(self, *a, **kw) -> None:
        super().__init__(*a, **kw)
        self._values: dict[tuple[str, ...], float] = {}

    def inc(self, *labels: str, amount: float = 1.0) -> None:
        with self._lock:
            self._values[labels] = self._values.get(labels, 0.0) + amount

    def value(self, *labels: str) -> float:
        return self._values.get(labels, 0.0)

    def render(self) -> list[str]:
        with self._lock:
            items = sorted(self._values.items())
        return [*self.header(), *(f"{self.name}{_labels(self.labelnames, k)} {_num(v)}" for k, v in items)]


class Gauge(Counter):
    kind = "gauge"

    def set(self, *labels: str, value: float) -> None:
        with self._lock:
            self._values[labels] = float(value)


class Histogram(_Metric):
    kind = "histogram"

    def __init__(self, name: str, help_: str, labelnames: tuple[str, ...] = (), buckets: Iterable[float] = LATENCY_BUCKETS) -> None:
        super().__init__(name, help_, labelnames)
        self.buckets = tuple(sorted(buckets))
        self._series: dict[tuple[str, ...], list] = {}  # labels -> [bucket counts..., sum, count]

    def observe(self, *labels: str, value: float) -> None:
        with self._lock:
            s = self._series.get(labels)
            if s is None:
                s = self._series[labels] = [0] * len(self.buckets) + [0.0, 0]
            for i, b in enumerate(self.buckets):
                if value <= b:
                    s[i] += 1
            s[-2] += value
            s[-1] += 1

    def count(self, *labels: str) -> int:
        s = self._series.get(labels)
        return s[-1] if s else 0

    def render(self) -> list[str]:
        with self._lock:
            items = sorted((k, list(v)) for k, v in self._series.items())
        out = self.header()
        for k, s in items:
            for i, b in enumerate(self.buckets):
                le = 'le="' + _num(b) + '"'
                out.append(f"{self.name}_bucket{_labels(self.labelnames, k, le)} {s[i]}")
            inf = 'le="+Inf"'
            out.append(f"{self.name}_bucket{_labels(self.labelnames, k, inf)} {s[-1]}")
            out.append(f"{self.name}_sum{_labels(self.labelnames, k)} {_num(s[-2])}")
            out.append(f"{self.name}_count{_labels(self.labelnames, k)} {s[-1]}")
        return out


REQUESTS = Counter("hey_http_requests_total", "HTTP requests answered, by method, route template and status code.",
                   ("method", "route", "status"))
LATENCY = Histogram("hey_http_request_duration_seconds", "Time to answer an HTTP request (until the response started).",
                    ("method", "route"))
IN_FLIGHT = Gauge("hey_http_requests_in_progress", "HTTP requests being answered right now.")
WS_HANDSHAKES = Counter("hey_websocket_sessions_total", "WebSocket sessions that ended, by route template.", ("route",))
WS_OPEN = Gauge("hey_websocket_sessions_in_progress", "WebSocket connections open at the ASGI layer (accepted or not yet).")
MESSAGES = Counter("hey_messages_sent_total", "Message send requests accepted (201), direct or group.", ("kind",))
AUTH = Counter("hey_auth_requests_total", "Sign-in requests by step (start = SMS code asked for, verify = code typed) and outcome.",
               ("step", "outcome"))
SWEEPS = Counter("hey_sweeper_runs_total", "Background sweeper passes, by result.", ("result",))
SWEEP_TIME = Histogram("hey_sweeper_duration_seconds", "Time a sweeper pass took.", (), SWEEP_BUCKETS)
_REGISTRY: list[_Metric] = [REQUESTS, LATENCY, IN_FLIGHT, WS_HANDSHAKES, WS_OPEN, MESSAGES, AUTH, SWEEPS, SWEEP_TIME]

_STARTED_WALL = time.time()
_STARTED = time.monotonic()
draining = False  # set by begin_drain(): /api/ready answers 503 so a balancer stops sending new requests


def begin_drain() -> None:
    """Make /api/ready answer 503 from now on (the instance is about to stop). Live connections are not touched."""
    global draining
    draining = True


def _outcome(status: int) -> str:
    if status < 400:
        return "ok"
    if status == 429:
        return "rate_limited"
    if status < 500:
        return "rejected"
    return "error"


_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


def record_request(method: str, route: str, status: int, seconds: float) -> None:
    # A client picks the method and the status range is fixed; only known methods become a label value, so nobody
    # can grow the series count by sending made-up methods.
    method = method if method in _METHODS else "OTHER"
    code = str(status) if 100 <= status <= 599 else "other"

    REQUESTS.inc(method, route, code)
    LATENCY.observe(method, route, value=seconds)
    kind = MESSAGE_ROUTES.get((method, route))
    if kind and status == 201:
        MESSAGES.inc(kind)
    if (method, route) == AUTH_START_ROUTE:
        AUTH.inc("start", _outcome(status))
    elif (method, route) == AUTH_VERIFY_ROUTE:
        AUTH.inc("verify", _outcome(status))


def sweep_finished(ok: bool, seconds: float) -> None:
    """For app/lifecycle.py's run_sweeper: one call after every pass (requested of its owner; optional)."""
    SWEEPS.inc("ok" if ok else "error")
    SWEEP_TIME.observe(value=seconds)


def _route_template(scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    if not isinstance(path, str) or not path:
        return UNMATCHED
    # A Mount (the web app's /assets) is one label for everything under it.
    if route.__class__.__name__ == "Mount":
        return path.rstrip("/") + "/*"
    return path


class MetricsMiddleware:
    """Pure ASGI, so streaming responses and WebSockets pass straight through. Times each HTTP request to the start
    of its response and labels it with the route that answered (filled in by the router as the request goes in)."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind == "websocket":
            WS_OPEN.inc(amount=1)
            try:
                await self.app(scope, receive, send)
            finally:
                WS_OPEN.inc(amount=-1)
                WS_HANDSHAKES.inc(_route_template(scope))
            return
        if kind != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status = {"code": 0, "t": 0.0}

        async def send_wrapper(message):
            if message["type"] == "http.response.start" and not status["code"]:
                status["code"] = message["status"]
                status["t"] = time.perf_counter() - start
            await send(message)

        IN_FLIGHT.inc(amount=1)
        try:
            await self.app(scope, receive, send_wrapper)
        except BaseException:
            # Unhandled: Starlette's outermost ServerErrorMiddleware turns this into a 500.
            if not status["code"]:
                status["code"], status["t"] = 500, time.perf_counter() - start
            raise
        finally:
            IN_FLIGHT.inc(amount=-1)
            if status["code"]:
                record_request(scope.get("method", "GET"), _route_template(scope), status["code"], status["t"])


# ---- values read at scrape time ------------------------------------------------------------------------------------

def _gauge_lines(name: str, help_: str, value: float | None, labels: str = "", kind: str = "gauge") -> list[str]:
    if value is None:
        return []
    return [f"# HELP {name} {help_}", f"# TYPE {name} {kind}", f"{name}{labels} {_num(value)}"]


def _pool_lines() -> list[str]:
    try:
        from .db import engine  # noqa: PLC0415
        pool = engine.sync_engine.pool
    except Exception:  # noqa: BLE001
        return []
    out: list[str] = []
    for attr, name, help_ in (("size", "hey_db_pool_size", "Connections the pool keeps (pool_size)."),
                              ("checkedout", "hey_db_pool_checked_out", "Connections in use by a request right now."),
                              ("checkedin", "hey_db_pool_idle", "Idle connections in the pool."),
                              ("overflow", "hey_db_pool_overflow", "Connections opened past pool_size (negative: not all opened yet).")):
        fn = getattr(pool, attr, None)
        if callable(fn):
            try:
                out += _gauge_lines(name, help_, float(fn()))
            except Exception:  # noqa: BLE001  (a pool type without that figure)
                continue
    max_overflow = getattr(pool, "_max_overflow", None)
    if isinstance(max_overflow, int):
        out += _gauge_lines("hey_db_pool_max_overflow", "Connections allowed past pool_size.", float(max_overflow))
    return out


def _socket_lines() -> list[str]:
    try:
        from .realtime import hub  # noqa: PLC0415
        users = list(hub.sockets.values())
    except Exception:  # noqa: BLE001
        return []
    return (_gauge_lines("hey_websocket_connections", "Live-event sockets registered with the hub (this instance).",
                         float(sum(len(s) for s in users)))
            + _gauge_lines("hey_websocket_users_online", "People with at least one open socket on this instance.",
                           float(sum(1 for s in users if s))))


def _sweeper_lines() -> list[str]:
    try:
        from . import lifecycle  # noqa: PLC0415
        last = lifecycle.last_sweep_ok
    except Exception:  # noqa: BLE001
        return []
    age = (time.monotonic() - last) if last is not None else (time.monotonic() - _STARTED)
    return _gauge_lines("hey_sweeper_last_success_age_seconds",
                        "Seconds since the background sweeper last finished a clean pass (since start if none yet).", age)


def _disk_lines() -> list[str]:
    data_dir = os.environ.get("DATA_DIR") or ""
    if not data_dir:
        try:
            from .config import settings  # noqa: PLC0415
            data_dir = str(getattr(settings, "data_dir", "") or "")
        except Exception:  # noqa: BLE001
            data_dir = ""
    if not data_dir or not os.path.isdir(data_dir):
        return []
    try:
        du = shutil.disk_usage(data_dir)
    except OSError:
        return []
    return (_gauge_lines("hey_data_disk_free_bytes", "Free bytes on the file system holding DATA_DIR.", float(du.free))
            + _gauge_lines("hey_data_disk_total_bytes", "Size of the file system holding DATA_DIR.", float(du.total)))


def _process_lines() -> list[str]:
    out = _gauge_lines("hey_process_start_time_seconds", "Unix time the server process started.", _STARTED_WALL)
    try:
        with open("/proc/self/statm", encoding="ascii") as f:
            rss_pages = int(f.read().split()[1])
        out += _gauge_lines("hey_process_resident_memory_bytes", "Resident memory of the server process.",
                            float(rss_pages * os.sysconf("SC_PAGE_SIZE")))
    except (OSError, ValueError, IndexError, AttributeError):
        pass
    try:
        out += _gauge_lines("hey_process_open_fds", "Open file descriptors (sockets included).", float(len(os.listdir("/proc/self/fd"))))
    except OSError:
        pass
    return out


ReadySession = None  # the readiness probe's handle on the database; None = app.db.SessionLocal (tests swap it)


async def _db_ok(timeout: float) -> tuple[bool, float]:
    from sqlalchemy import text  # noqa: PLC0415

    from .db import SessionLocal  # noqa: PLC0415

    maker = ReadySession or SessionLocal
    t0 = time.perf_counter()

    async def ping() -> None:
        async with maker() as s:
            await s.execute(text("SELECT 1"))

    try:
        await asyncio.wait_for(ping(), timeout=timeout)
        return True, time.perf_counter() - t0
    except Exception as exc:  # noqa: BLE001  (any failure to answer is "not ready"; the reason goes to the log)
        log.warning("readiness: database not answering (%s)", exc.__class__.__name__)
        return False, time.perf_counter() - t0


def _info_lines(version: str) -> list[str]:
    return _gauge_lines("hey_build_info", "Always 1; the server version is the label.", 1.0, f'{{version="{_escape(version)}"}}')


async def render(version: str = "") -> str:
    db_ok, db_seconds = await _db_ok(_ready_timeout())
    lines: list[str] = []
    for m in _REGISTRY:
        lines += m.render()
    lines += _info_lines(version)
    lines += _gauge_lines("hey_db_up", "1 if the database answered SELECT 1 during this scrape.", 1.0 if db_ok else 0.0)
    lines += _gauge_lines("hey_db_ping_seconds", "Time SELECT 1 took during this scrape.", db_seconds)
    lines += _gauge_lines("hey_draining", "1 once the instance has been told to stop taking new requests.", 1.0 if draining else 0.0)
    lines += _pool_lines() + _socket_lines() + _sweeper_lines() + _disk_lines() + _process_lines()
    return "\n".join(lines) + "\n"


# ---- configuration -------------------------------------------------------------------------------------------------

def _ready_timeout() -> float:
    try:
        return max(0.1, min(10.0, float(os.environ.get("READY_DB_TIMEOUT", "2"))))
    except ValueError:
        return 2.0


def load_token(env=None) -> str:
    """The scrape token, or "" (metrics off). A token shorter than TOKEN_MIN is refused, with one log line."""
    env = os.environ if env is None else env
    token = (env.get("METRICS_TOKEN") or "").strip()
    path = (env.get("METRICS_TOKEN_FILE") or "").strip()
    if not token and path:
        try:
            with open(path, encoding="utf-8") as f:
                token = f.read().strip()
        except OSError as exc:
            log.warning("metrics: METRICS_TOKEN_FILE can't be read (%s); /metrics is off", exc.__class__.__name__)
            return ""
    if token and len(token) < TOKEN_MIN:
        log.warning("metrics: the token is shorter than %d characters; /metrics is off", TOKEN_MIN)
        return ""
    return token


def authorized(header: str | None, token: str) -> bool:
    if not token or not header:
        return False
    scheme, _, given = header.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(given.strip().encode(), token.encode())


# ---- JSON logs -----------------------------------------------------------------------------------------------------

class JsonFormatter(logging.Formatter):
    """One JSON object per line: time (UTC, ISO 8601), level, logger, message, and the traceback when there is one.
    Runs AFTER errors.RedactSecrets (a handler filter), so the message it sees is already redacted. Nothing from the
    request is added here: no IP, no path, no user."""

    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info and not record.exc_text:
            record.exc_text = self.formatException(record.exc_info)
        if record.exc_text:
            out["exc"] = record.exc_text
        if record.stack_info:
            out["stack"] = record.stack_info
        return json.dumps(out, ensure_ascii=False)


_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access")


def configure_logging(env=None) -> bool:
    """LOG_FORMAT=json: every handler of the root and uvicorn loggers writes JSON lines. Their filters (the secret
    redaction) are kept. Returns whether JSON was switched on."""
    env = os.environ if env is None else env
    if (env.get("LOG_FORMAT") or "").strip().lower() != "json":
        return False
    fmt = JsonFormatter()
    for name in _LOGGERS:
        for h in logging.getLogger(name).handlers:
            h.setFormatter(fmt)
    return True


# ---- wiring --------------------------------------------------------------------------------------------------------

def install(app) -> None:
    """Add the middleware and the three endpoints to `app`. Call once, at import, before the app starts serving.
    The routes are put FIRST in the route list, so the web app's catch-all (`/{path:path}`) can't shadow them."""
    from fastapi.responses import JSONResponse, PlainTextResponse, Response  # noqa: PLC0415
    from fastapi.routing import APIRoute  # noqa: PLC0415

    configure_logging()
    token = load_token()
    version = str(getattr(app, "version", "") or "")

    async def metrics_endpoint(request: Request):
        # 404, not 401: without the token there is nothing here, and a scanner learns nothing.
        if not authorized(request.headers.get("authorization"), token):
            return JSONResponse({"detail": "Not found."}, status_code=404)
        return PlainTextResponse(await render(version), media_type="text/plain; version=0.0.4; charset=utf-8",
                                 headers={"Cache-Control": "no-store"})

    async def live_endpoint(_request: Request):
        return JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})

    async def ready_endpoint(_request: Request):
        if draining:
            return JSONResponse({"status": "draining"}, status_code=503, headers={"Cache-Control": "no-store"})
        ok, _ = await _db_ok(_ready_timeout())
        if not ok:
            return JSONResponse({"status": "not ready", "db": "down"}, status_code=503, headers={"Cache-Control": "no-store"})
        return JSONResponse({"status": "ready", "db": "ok"}, headers={"Cache-Control": "no-store"})

    # APIRoute, not Starlette's Route: FastAPI (0.16x) records only an APIRoute in scope["route"], which is where the
    # middleware reads the template from.
    routes = [APIRoute("/metrics", metrics_endpoint, methods=["GET"], include_in_schema=False),
              APIRoute("/api/live", live_endpoint, methods=["GET", "HEAD"], include_in_schema=False),
              APIRoute("/api/ready", ready_endpoint, methods=["GET", "HEAD"], include_in_schema=False)]
    app.router.routes[0:0] = routes
    app.add_middleware(MetricsMiddleware)
    if token:
        log.info("metrics: /metrics is on (token required)")


__all__ = ["MetricsMiddleware", "begin_drain", "install", "load_token", "authorized", "configure_logging", "render",
           "record_request", "sweep_finished", "JsonFormatter"]
