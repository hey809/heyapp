"""Night 3 (DO1): the hot-path indexes exist on a fresh and an upgraded database, the queries use them, the
redundant single-column indexes are gone, the sweeper's folder walk is rate-limited and off the event loop, and the
connection pool is sized by settings. Numbers: team/n3/DO1-report.md (PostgreSQL 16, 1 M messages)."""

from datetime import timedelta

import pytest
from sqlalchemy import text
from test_privacy_61 import _db

from app.db import _NEW_INDEXES, _REDUNDANT_INDEXES, utcnow

NEW = ("ix_messages_pair", "ix_messages_unread", "ix_group_messages_group_id_id", "ix_envelopes_message_device",
       "ix_envelopes_group_message_device", "ix_attachments_used_created", "ix_calls_status", "ix_users_sos_after",
       "ix_users_created_at")


async def _index_names(s) -> set[str]:
    conn = await s.connection()
    if conn.dialect.name == "postgresql":
        return {r[0] for r in (await s.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"))).all()}
    return {r[0] for r in (await s.execute(text("SELECT name FROM sqlite_master WHERE type = 'index'"))).all()}


def test_the_new_indexes_exist_and_the_redundant_ones_are_gone(client):
    names = _db(client, _index_names)
    for want in NEW:
        assert want in names, f"{want} is missing from the live database"
    for gone in _REDUNDANT_INDEXES:
        assert gone not in names, f"{gone} is covered by a composite index and should have been dropped"


def test_every_new_index_is_safe_to_run_on_every_start():
    for name in NEW:
        stmt = next(s for s in _NEW_INDEXES if f" {name} " in s)
        assert "IF NOT EXISTS" in stmt.upper(), stmt


def test_the_models_no_longer_declare_the_redundant_indexes():
    """A fresh database (create_all) must not build what the upgrade drops."""
    from app.models import Envelope, GroupMessage, Message

    assert not Message.__table__.c.sender_id.index
    assert not Envelope.__table__.c.message_id.index and not Envelope.__table__.c.group_message_id.index
    assert not GroupMessage.__table__.c.group_id.index


def test_an_upgrade_drops_the_redundant_indexes_and_keeps_working(client):
    """A database from before tonight still has the four single-column indexes: init_db removes them, adds the new
    ones, and is a no-op when run again."""
    from app.db import engine, init_db

    async def recreate_old():
        async with engine.begin() as conn:
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_messages_sender_id ON messages (sender_id)"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_envelopes_message_id ON envelopes (message_id)"))

    client.portal.call(recreate_old)
    assert "ix_messages_sender_id" in _db(client, _index_names)
    client.portal.call(init_db)
    client.portal.call(init_db)
    names = _db(client, _index_names)
    assert "ix_messages_sender_id" not in names and "ix_envelopes_message_id" not in names
    assert set(NEW) <= names


async def _plan(s, sql: str, params: dict) -> str:
    conn = await s.connection()
    prefix = "EXPLAIN " if conn.dialect.name == "postgresql" else "EXPLAIN QUERY PLAN "
    if conn.dialect.name == "postgresql":
        await s.execute(text("SET LOCAL enable_seqscan = off"))  # tiny test tables: ask which index it CAN use
    rows = (await s.execute(text(prefix + sql), params)).all()
    return " ".join(str(c) for r in rows for c in r)


@pytest.mark.parametrize("sql, index", [
    ("SELECT id FROM messages WHERE sender_id = :a AND recipient_id = :a LIMIT 1", "ix_messages_pair"),
    ("SELECT max(id) FROM messages WHERE sender_id = :a AND recipient_id = :b", "ix_messages_pair"),
    ("SELECT sender_id, count(*) FROM messages WHERE recipient_id = :a AND read_at IS NULL GROUP BY sender_id", "ix_messages_unread"),
    ("SELECT max(id) FROM group_messages WHERE group_id = :a", "ix_group_messages_group_id_id"),
    ("SELECT id FROM calls WHERE status = 'ringing' AND created_at < :t", "ix_calls_status"),
])
def test_the_hot_queries_use_their_index(client, sql, index):
    plan = _db(client, lambda s: _plan(s, sql, {"a": "x" * 32, "b": "y" * 32, "t": utcnow()}))
    assert index in plan, f"expected {index} in the plan of {sql!r}: {plan}"


def test_people_search_has_trigram_indexes_on_postgresql(client):
    """`lower(name) LIKE '%term%'` (and four more columns) was a full scan of users on every keystroke."""
    from app.db import _SEARCH_COLUMNS

    if _db(client, _dialect) != "postgresql":
        pytest.skip("trigram indexes are PostgreSQL only")
    names = _db(client, _index_names)
    for col in _SEARCH_COLUMNS:
        assert f"ix_users_{col}_trgm" in names
    plan = _db(client, lambda s: _plan(s, "SELECT id FROM users WHERE lower(name) LIKE :a OR lower(username) LIKE :a",
                                      {"a": "%zzqq%"}))
    assert "_trgm" in plan, plan


async def _dialect(s) -> str:
    return (await s.connection()).dialect.name


async def _index_columns(s, name: str) -> list[str]:
    conn = await s.connection()
    if conn.dialect.name == "postgresql":
        row = (await s.execute(text("SELECT indexdef FROM pg_indexes WHERE indexname = :n"), {"n": name})).scalar_one()
        return [c.strip() for c in row[row.index("(") + 1:row.rindex(")")].split(",")]
    return [r[2] for r in (await s.execute(text(f"PRAGMA index_info({name})"))).all()]


@pytest.mark.parametrize("name, columns", [
    ("ix_envelopes_message_device", ["message_id", "device_id"]),
    ("ix_envelopes_group_message_device", ["group_message_id", "device_id"]),
    ("ix_messages_pair", ["sender_id", "recipient_id", "id"]),
])
def test_composite_indexes_have_the_right_column_order(client, name, columns):
    """On a tiny test table the planner may pick any index, so for the envelope lookups the shape is what is held
    here (the plan with real volumes is in the report; the generic-plan fix in test_perf_n3_queries.py)."""
    assert _db(client, lambda s: _index_columns(s, name)) == columns


# ---- the sweeper -------------------------------------------------------------------------------------------------

def test_the_orphan_walk_runs_at_most_every_five_minutes(client, monkeypatch):
    from app import lifecycle

    calls = []

    async def fake(session, now, **kw):
        calls.append(now)
        return 0

    monkeypatch.setattr(lifecycle, "purge_orphan_blobs", fake)
    monkeypatch.setattr(lifecycle, "_last_orphan_pass", None)
    t0 = utcnow()
    for dt in (0, 30, 60, 299):
        _db(client, lambda s, dt=dt: lifecycle._orphan_pass(s, t0 + timedelta(seconds=dt)))
    assert len(calls) == 1
    _db(client, lambda s: lifecycle._orphan_pass(s, t0 + lifecycle.ORPHAN_SWEEP_EVERY))
    _db(client, lambda s: lifecycle._orphan_pass(s, t0 - timedelta(hours=1)))  # a clock that went back: run again
    assert len(calls) == 3


def test_the_orphan_walk_happens_off_the_event_loop(client, monkeypatch):
    """0.58 s per 100 000 blobs, measured: on the loop that froze every request and socket on each pass."""
    import asyncio

    from app import lifecycle

    used = []
    real = asyncio.to_thread

    async def spy(fn, *a, **kw):
        used.append(fn.__name__)
        return await real(fn, *a, **kw)

    monkeypatch.setattr(lifecycle.asyncio, "to_thread", spy)
    _db(client, lambda s: lifecycle.purge_orphan_blobs(s, utcnow()))
    assert used == ["_old_files"]


def test_the_orphan_grace_still_keeps_the_hour_promise():
    """/legal/delete-account: stranded files are cleared "within the hour" — grace plus one walk interval."""
    import inspect

    from app import lifecycle

    grace = inspect.signature(lifecycle.purge_orphan_blobs).parameters["grace"].default
    assert grace + lifecycle.ORPHAN_SWEEP_EVERY <= timedelta(hours=1)
    assert grace >= timedelta(minutes=10), "the grace period protects uploads between writing the file and the commit"


# ---- the connection pool -----------------------------------------------------------------------------------------

def test_the_pool_is_sized_by_settings(client):
    from app.config import settings
    from app.db import engine

    if engine.dialect.name != "postgresql":
        pytest.skip("SQLite keeps SQLAlchemy's own pool")
    pool = engine.sync_engine.pool
    assert pool.size() == settings.db_pool_size
    assert pool._max_overflow == settings.db_max_overflow
    assert pool._timeout == settings.db_pool_timeout


# ---- the sweeper lease (DO2) -------------------------------------------------------------------------------------

@pytest.mark.parametrize("leader", [True, False])
def test_only_the_lease_holder_sweeps_and_a_follower_stays_healthy(monkeypatch, leader):
    import asyncio

    from app import lifecycle, scale

    swept = []

    async def fake_sweep(now=None):
        swept.append(1)
        return {}

    async def fake_lead(name, ttl):
        assert name == "sweeper" and ttl == 3 * 0.01
        return leader

    monkeypatch.setattr(lifecycle, "sweep_once", fake_sweep)
    monkeypatch.setattr(scale, "lead", fake_lead)
    monkeypatch.setattr(lifecycle, "last_sweep_ok", None)

    async def one_pass():
        task = asyncio.create_task(lifecycle.run_sweeper(0.01))
        await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(one_pass())
    assert len(swept) == (1 if leader else 0)
    assert lifecycle.last_sweep_ok is not None, "a follower must not be reported as a stalled sweeper"
