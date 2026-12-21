"""Night 3 (DO4): /metrics, /api/live, /api/ready and JSON logs (app/metrics.py).

The tests run against a MIRROR of the real app — the same routes, exception handlers and middleware as app.main,
with app/metrics.py installed on it — because the hook into app/main.py is requested of its owner and the shared
`app` must not be changed under the rest of the suite. One test checks that the route templates the metrics read
messages and sign-ins from really exist in app.main.

What must hold, launch or not:
  - /metrics is off without a token, 404 (not 401) without the right one, and never shows a phone number, user id,
    device id, username, token or raw path — only route templates and counts;
  - the text is valid Prometheus exposition format (a scraper that chokes is no monitoring at all);
  - liveness never touches the database; readiness answers 503 when the database is down or the instance drains.
"""

import asyncio
import io
import json
import logging
import re

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod
from app import errors, metrics
from e2ee_helpers import group_send, send
from test_features_51 import _connect, _me
from test_two_phones import sign_in

TOKEN = "t" * 20 + "0123456789abcdefOPS3"  # 40 characters, test-only
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _mirror(monkeypatch, token: str | None = TOKEN) -> FastAPI:
    if token is None:
        monkeypatch.delenv("METRICS_TOKEN", raising=False)
    else:
        monkeypatch.setenv("METRICS_TOKEN", token)
    monkeypatch.delenv("METRICS_TOKEN_FILE", raising=False)
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    m = FastAPI(version=main_mod.app.version)
    m.router.routes.extend(main_mod.app.router.routes)
    errors.install(m)
    metrics.install(m)
    return m


@pytest.fixture(autouse=True)
def _own_pool(client):
    """Each TestClient here runs its own event loop, and asyncpg connections belong to the loop that opened them.
    The shared engine's pool is let go of (not closed: that would need the other loop) before and after each test, so
    no connection crosses loops in either direction — on SQLite this changes nothing, on PostgreSQL it keeps the rest
    of the suite's `client` working."""
    from app.db import engine

    asyncio.run(engine.dispose(close=False))
    yield
    asyncio.run(engine.dispose(close=False))


@pytest.fixture
def mirror(client, monkeypatch):  # `client` first: its lifespan has created the tables
    with TestClient(_mirror(monkeypatch), raise_server_exceptions=False) as c:  # `with`: helpers use c.portal
        yield c


def _scrape(c: TestClient) -> str:
    r = c.get("/metrics", headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/plain; version=0.0.4")
    return r.text


def _value(text: str, name: str, **labels) -> float:
    want = ",".join(f'{k}="{v}"' for k, v in labels.items())
    pat = re.compile(rf"^{re.escape(name)}(\{{{re.escape(want)}\}})? (\S+)$" if want else rf"^{re.escape(name)} (\S+)$", re.M)
    m = pat.search(text)
    return float(m.groups()[-1]) if m else 0.0


# ---- access ----------------------------------------------------------------------------------------------------------

def test_metrics_is_off_without_a_token(client, monkeypatch):
    c = TestClient(_mirror(monkeypatch, token=None))
    assert c.get("/metrics").status_code == 404
    assert c.get("/metrics", headers={"Authorization": "Bearer "}).status_code == 404


def test_metrics_needs_the_exact_token_and_answers_404_otherwise(mirror):
    assert mirror.get("/metrics").status_code == 404
    assert mirror.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}x"}).status_code == 404
    assert mirror.get("/metrics", headers={"Authorization": f"Basic {TOKEN}"}).status_code == 404
    assert mirror.get("/metrics", headers={"Authorization": f"bearer {TOKEN}"}).status_code == 200
    # Not the web app's index.html either: the catch-all route must not shadow /metrics.
    assert "<html" not in mirror.get("/metrics").text.lower()


def test_a_short_token_switches_metrics_off(client, monkeypatch):
    c = TestClient(_mirror(monkeypatch, token="short-token"))
    assert c.get("/metrics", headers={"Authorization": "Bearer short-token"}).status_code == 404


def test_the_token_can_come_from_a_file(tmp_path):
    f = tmp_path / "metrics-token"
    f.write_text(TOKEN + "\n")
    assert metrics.load_token({"METRICS_TOKEN_FILE": str(f)}) == TOKEN
    assert metrics.load_token({"METRICS_TOKEN_FILE": str(tmp_path / "missing")}) == ""
    assert metrics.load_token({"METRICS_TOKEN": TOKEN, "METRICS_TOKEN_FILE": str(f)}) == TOKEN


# ---- content -----------------------------------------------------------------------------------------------------------

def test_sends_and_sign_ins_are_counted_without_any_personal_data(mirror):
    before = _scrape(mirror)
    direct0 = _value(before, "hey_messages_sent_total", kind="direct")
    group0 = _value(before, "hey_messages_sent_total", kind="group")
    starts0 = _value(before, "hey_auth_requests_total", step="start", outcome="ok")

    pa, pb = "+919395000001", "+919395000002"
    a = sign_in(mirror, pa, "Opsmetric Alpha", "opsmetrica")
    b = sign_in(mirror, pb, "Opsmetric Beta", "opsmetricb")
    _connect(mirror, a, b)
    a_id, b_id = _me(mirror, a), _me(mirror, b)
    assert send(mirror, a, b_id).status_code == 201
    assert send(mirror, b, a_id).status_code == 201
    g = mirror.post("/api/groups", json={"name": "Ops metric group", "members": [b_id]}, headers=a)
    assert g.status_code == 201, g.text
    assert group_send(mirror, a, g.json()["id"]).status_code == 201
    mirror.post(f"/api/messages/{a_id}/opened", headers=a)  # a real id in a path: must not reach a label

    text = _scrape(mirror)
    assert _value(text, "hey_messages_sent_total", kind="direct") == direct0 + 2
    assert _value(text, "hey_messages_sent_total", kind="group") == group0 + 1
    assert _value(text, "hey_auth_requests_total", step="start", outcome="ok") == starts0 + 2
    assert 'route="/api/messages/{message_id}/opened"' in text
    assert 'route="/api/groups/{group_id}/messages"' in text

    devices = [d["id"] for h in (a, b) for d in mirror.get("/api/devices", headers=h).json()]
    tokens = [h["Authorization"].split()[1] for h in (a, b)]
    for private in [pa, pb, pa[1:], pb[3:], a_id, b_id, g.json()["id"], "opsmetrica", "Opsmetric", *devices, *tokens]:
        assert private and private not in text, f"personal data in /metrics: {private[:12]}…"


def test_every_line_is_valid_exposition_format_and_histograms_are_cumulative(mirror):
    mirror.get("/api/health")
    mirror.get("/api/live")
    text = _scrape(mirror)
    sample = re.compile(r'^[a-zA-Z_:][a-zA-Z0-9_:]*(\{([a-zA-Z_][a-zA-Z0-9_]*="([^"\\]|\\.)*",?)*\})? -?([0-9.e+-]+|\+Inf|NaN)$')
    typed = set()
    for line in text.splitlines():
        if line.startswith("# TYPE "):
            name = line.split()[2]
            assert name not in typed, f"TYPE twice for {name}"
            typed.add(name)
        elif line.startswith("# HELP "):
            continue
        else:
            assert sample.match(line), f"not exposition format: {line!r}"
    assert text.endswith("\n")
    # buckets of one series never go down, and +Inf equals _count
    series: dict[str, list[float]] = {}
    for m in re.finditer(r'^hey_http_request_duration_seconds_bucket\{method="GET",route="/api/health",le="([^"]+)"\} (\d+)$', text, re.M):
        series.setdefault("health", []).append(float(m.group(2)))
    counts = series["health"]
    assert counts == sorted(counts) and counts[-1] >= 1
    assert counts[-1] == _value(text, "hey_http_request_duration_seconds_count", method="GET", route="/api/health")
    # the operations endpoints are labelled too (FastAPI records only an APIRoute in scope["route"])
    assert _value(text, "hey_http_requests_total", method="GET", route="/api/live", status="200") >= 1
    assert _value(text, "hey_http_requests_total", method="GET", route="/metrics", status="200") >= 1


def test_operational_gauges_are_present(mirror):
    text = _scrape(mirror)
    for name in ("hey_db_up", "hey_db_ping_seconds", "hey_websocket_connections", "hey_websocket_users_online",
                 "hey_sweeper_last_success_age_seconds", "hey_process_start_time_seconds", "hey_build_info",
                 "hey_http_requests_in_progress", "hey_draining", "hey_data_disk_free_bytes"):
        assert f"\n{name}" in "\n" + text, f"{name} missing"
    assert _value(text, "hey_db_up") == 1
    assert f'hey_build_info{{version="{main_mod.app.version}"}} 1' in text


def test_the_route_templates_the_metrics_rely_on_exist_in_the_real_app():
    # FastAPI 0.162 keeps included routers as _IncludedRouter entries; the OpenAPI document lists the real templates.
    real = {(m.upper(), path) for path, ops in main_mod.app.openapi()["paths"].items() for m in ops}
    for key in [*metrics.MESSAGE_ROUTES, metrics.AUTH_START_ROUTE, metrics.AUTH_VERIFY_ROUTE]:
        assert key in real, f"{key} is not a route of app.main any more: update app/metrics.py"


def test_an_unhandled_error_is_counted_as_500(client, monkeypatch):
    m = _mirror(monkeypatch)

    @m.get("/api/ops-n3-boom")
    async def boom():
        raise RuntimeError("boom")

    m.router.routes.insert(3, m.router.routes.pop())  # ahead of the copied catch-all
    c = TestClient(m, raise_server_exceptions=False)
    assert c.get("/api/ops-n3-boom").status_code == 500
    text = _scrape(c)
    assert _value(text, "hey_http_requests_total", method="GET", route="/api/ops-n3-boom", status="500") >= 1


def test_websocket_sessions_are_counted():
    m = FastAPI()

    @m.websocket("/ws-ops")
    async def ws(sock: WebSocket):
        await sock.accept()
        await sock.send_text("hi")
        await sock.close()

    m.add_middleware(metrics.MetricsMiddleware)
    before = metrics.WS_HANDSHAKES.value("/ws-ops")
    with TestClient(m).websocket_connect("/ws-ops") as s:
        assert s.receive_text() == "hi"
    assert metrics.WS_HANDSHAKES.value("/ws-ops") == before + 1


# ---- liveness and readiness -------------------------------------------------------------------------------------------

@pytest.fixture
def dead_db(monkeypatch):
    engine = create_async_engine("postgresql+asyncpg://nobody:nothing@127.0.0.1:1/nowhere")
    monkeypatch.setattr(metrics, "ReadySession", async_sessionmaker(engine))
    monkeypatch.setenv("READY_DB_TIMEOUT", "1")
    yield
    asyncio.run(engine.dispose())


def test_live_and_ready_on_a_healthy_server(mirror):
    assert mirror.get("/api/live").json() == {"status": "ok"}
    r = mirror.get("/api/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready"
    assert mirror.head("/api/ready").status_code == 200


def test_ready_is_503_when_the_database_is_down_but_live_stays_200(mirror, dead_db):
    r = mirror.get("/api/ready")
    assert r.status_code == 503 and r.json()["db"] == "down"
    for leak in ("nobody", "nothing", "127.0.0.1", "asyncpg", "Traceback"):
        assert leak not in r.text
    assert mirror.get("/api/live").status_code == 200
    assert _value(_scrape(mirror), "hey_db_up") == 0


def test_ready_is_503_while_draining(mirror, monkeypatch):
    monkeypatch.setattr(metrics, "draining", False)
    metrics.begin_drain()
    try:
        assert mirror.get("/api/ready").status_code == 503
        assert mirror.get("/api/live").status_code == 200
    finally:
        metrics.draining = False


# ---- JSON logs ------------------------------------------------------------------------------------------------------------

def test_json_logs_keep_the_secret_redaction():
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.addFilter(errors.RedactSecrets())
    lg = logging.getLogger("hey.ops-n3-test")
    lg.addHandler(handler)
    lg.propagate = False
    try:
        # configure_logging() changes every root/uvicorn handler: put their formatters back, or the rest of the
        # suite would log JSON.
        saved = [(h, h.formatter) for name in metrics._LOGGERS for h in logging.getLogger(name).handlers]  # noqa: SLF001
        root = logging.getLogger()
        root.addHandler(handler)
        try:
            assert metrics.configure_logging({"LOG_FORMAT": "json"}) is True
        finally:
            root.removeHandler(handler)
            for h, f in saved:
                h.setFormatter(f)
        lg.warning("socket %s", "/api/ws?token=eyJsecretsecret")
        try:
            raise ValueError("bad")
        except ValueError:
            lg.exception("failed")
    finally:
        lg.removeHandler(handler)
    lines = [json.loads(x) for x in buf.getvalue().splitlines()]
    assert lines[0]["level"] == "warning" and lines[0]["logger"] == "hey.ops-n3-test"
    assert "eyJsecretsecret" not in buf.getvalue() and "[redacted]" in lines[0]["msg"]
    assert lines[1]["msg"] == "failed" and "ValueError" in lines[1]["exc"]
    assert lines[0]["ts"].endswith("Z")


def test_json_logs_are_off_by_default():
    assert metrics.configure_logging({}) is False
    assert metrics.configure_logging({"LOG_FORMAT": "text"}) is False


# ---- readiness (python -m app.tools.ready) -------------------------------------------------------------------------

def _metrics_check():
    from app import readiness

    return next(c for c in readiness.checks() if c.name.startswith("Monitoring token"))


def test_readiness_accepts_metrics_off_and_flags_a_broken_token(monkeypatch, tmp_path):
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    monkeypatch.delenv("METRICS_TOKEN_FILE", raising=False)
    c = _metrics_check()
    assert c.ok and c.level == "should" and "off" in c.detail

    monkeypatch.setenv("METRICS_TOKEN_FILE", str(tmp_path / "missing"))
    c = _metrics_check()
    assert not c.ok and "can't be read" in c.detail and not c.blocking

    monkeypatch.delenv("METRICS_TOKEN_FILE")
    monkeypatch.setenv("METRICS_TOKEN", "short")
    assert not _metrics_check().ok

    monkeypatch.setenv("METRICS_TOKEN", "change-me-" + "x" * 40)
    assert "documentation" in _metrics_check().detail

    monkeypatch.setenv("METRICS_TOKEN", TOKEN)
    c = _metrics_check()
    assert c.ok and TOKEN not in c.detail
