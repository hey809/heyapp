"""/api/health has to answer "is it working?" — including the database.

Before 8.0 it returned {"ok": true} without touching the database, so with PostgreSQL stopped the owner's check
(and any uptime monitor) said everything was fine while every real request failed.

Shape rules, because both apps call this to validate a server address (android .../net/Api.kt `health()`,
ios/Hey/Core/Net/Api.swift `health()`):
  - healthy: 200, and every field that was there before is still there, `ok` still true;
  - database down: 503 with a `detail` sentence. NOT 200 with `ok: false` — both apps read `ok: false` as
    "That address answered, but it isn't a Hey server", which would send the person off to retype a correct
    address. On a non-2xx answer both apps show `detail` instead, which is the truth.
Nothing about configuration is added: the endpoint is public (SEC-001).
"""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod

BEFORE = {"ok", "app", "version", "e2ee", "sms", "push", "verify"}


def test_a_healthy_server_keeps_its_shape_and_reports_the_database(client):
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
    body = r.json()
    assert BEFORE <= set(body), f"fields the apps read went missing: {BEFORE - set(body)}"
    assert body["ok"] is True and body["app"] == "hey"
    assert body["db"] == "ok"
    assert body["status"] == "ok"


@pytest.fixture
def dead_db(monkeypatch):
    """A real connection failure, not a mock that raises: nothing listens on port 1."""
    engine = create_async_engine("postgresql+asyncpg://nobody:nothing@127.0.0.1:1/nowhere")
    monkeypatch.setattr(main_mod, "HealthSession", async_sessionmaker(engine))
    yield
    asyncio.run(engine.dispose())


def test_a_dead_database_is_reported_as_degraded(client, dead_db):
    r = client.get("/api/health")
    assert r.status_code == 503, r.text
    body = r.json()
    assert body["status"] == "degraded" and body["db"] == "down"
    assert isinstance(body["detail"], str) and "database" in body["detail"].lower()


def test_the_answer_leaks_no_connection_details(client, dead_db):
    text = client.get("/api/health").text
    for secret in ("nobody", "nothing", "127.0.0.1", "asyncpg", "Traceback", "port"):
        assert secret not in text, f"{secret!r} leaked into the public health answer"


def test_a_database_that_hangs_does_not_hang_the_health_check(client, monkeypatch):
    """A stuck database is the case a monitor most needs to see, and a health check that waits forever hides it."""
    async def slow_ping():
        await asyncio.sleep(10)

    monkeypatch.setattr(main_mod, "HEALTH_DB_TIMEOUT", 0.2)
    monkeypatch.setattr(main_mod, "_db_ping", slow_ping)
    import time

    t = time.monotonic()
    r = client.get("/api/health")
    assert time.monotonic() - t < 3, "the health check waited for a hung database"
    assert r.status_code == 503 and r.json()["db"] == "down"


def test_the_background_sweeper_is_visible(client):
    """Scheduled messages, disappearing messages, the emergency wipe and the new storage clean-up all ride on the
    sweeper. If it has stopped, the owner needs to see that without reading logs."""
    body = client.get("/api/health").json()
    assert body["sweeper"] in ("ok", "starting", "stalled")
