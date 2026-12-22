from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import settings

_is_sqlite = settings.database_url.startswith("sqlite")
# Night 3 (DO1): pool size, overflow and wait are settings (app/config.py) instead of SQLAlchemy's 5 + 10 / 30 s.
# pool_recycle replaces connections older than 30 minutes, so a PgBouncer or firewall that drops idle connections
# never hands a request a dead one; pre_ping still checks each checkout.
engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    **({"connect_args": {"timeout": 30}} if _is_sqlite else {
        "pool_size": settings.db_pool_size, "max_overflow": settings.db_max_overflow,
        "pool_timeout": settings.db_pool_timeout, "pool_recycle": 1800,
    }),
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_session():
    async with SessionLocal() as session:
        yield session


async def ensure_database() -> None:
    """On PostgreSQL, create the database (e.g. 'hey') if it doesn't exist yet."""
    if not settings.database_url.startswith("postgresql"):
        return
    import asyncpg
    from sqlalchemy.engine import make_url

    url = make_url(settings.database_url)
    name = url.database or "hey"
    conn = await asyncpg.connect(
        user=url.username, password=url.password, host=url.host or "localhost", port=url.port or 5432, database="postgres"
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{name}"')
    finally:
        await conn.close()


# Columns added after the first release. create_all only creates missing tables, so an existing
# database (from the earlier Hey version) gets these added here. Additive only: nothing is dropped.
_NEW_COLUMNS = [
    ("users", "username", "VARCHAR(32)"),
    ("users", "bio", "TEXT NOT NULL DEFAULT ''"),
    ("users", "company", "VARCHAR(100) NOT NULL DEFAULT ''"),
    ("users", "title", "VARCHAR(100) NOT NULL DEFAULT ''"),
    ("users", "location", "VARCHAR(100) NOT NULL DEFAULT ''"),
    ("users", "website", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("users", "avatar_id", "VARCHAR(32)"),
    ("users", "id_verified", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("users", "id_photo_id", "VARCHAR(32)"),
    ("users", "alias_code", "VARCHAR(40)"),
    ("users", "alias_enabled", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("users", "alias_rotated_at", "TIMESTAMPTZ"),
    ("conn_requests", "via", "VARCHAR(16) NOT NULL DEFAULT 'search'"),
    ("connections", "alias", "VARCHAR(48)"),
    ("attachments", "filename", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("attachments", "duration_ms", "INTEGER NOT NULL DEFAULT 0"),
    ("attachments", "purpose", "VARCHAR(16) NOT NULL DEFAULT 'message'"),
    ("messages", "deleted_at", "TIMESTAMPTZ"),
    ("messages", "flag", "VARCHAR(16)"),
    ("users", "discoverable", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("attachments", "group_id", "VARCHAR(32)"),
    # v5: end-to-end encryption (PROTOCOL.md §4, §5). The envelopes and meta tables come from create_all.
    ("users", "identity_pk", "TEXT"),
    ("devices", "sign_pk", "TEXT"),
    ("devices", "cert", "TEXT"),
    ("devices", "spk_id", "INTEGER"),
    ("devices", "spk_pk", "TEXT"),
    ("devices", "spk_sig", "TEXT"),
    ("devices", "active", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("link_requests", "sign_pk", "TEXT"),
    ("link_requests", "spk_id", "INTEGER"),
    ("link_requests", "spk_pk", "TEXT"),
    ("link_requests", "spk_sig", "TEXT"),
    # v5.1: disappearing messages, pins, scheduled messages, emergency wipe (FEATURES-5.1.md)
    ("users", "last_sent_at", "TIMESTAMPTZ"),
    ("users", "sos_after_seconds", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "sos_warned_at", "TIMESTAMPTZ"),
    ("users", "sos_wiped_at", "TIMESTAMPTZ"),
    ("users", "self_disappearing_seconds", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "self_pinned_message_id", "INTEGER"),
    ("connections", "disappearing_seconds", "INTEGER NOT NULL DEFAULT 0"),
    ("connections", "pinned_message_id", "INTEGER"),
    ("groups", "disappearing_seconds", "INTEGER NOT NULL DEFAULT 0"),
    ("groups", "pinned_message_id", "INTEGER"),
    ("messages", "expires_at", "TIMESTAMPTZ"),
    ("messages", "deliver_at", "TIMESTAMPTZ"),
    ("group_messages", "expires_at", "TIMESTAMPTZ"),
    ("group_messages", "deliver_at", "TIMESTAMPTZ"),
    # v5.2: push tokens, account suspension (the reports table comes from create_all)
    ("devices", "push_platform", "VARCHAR(16)"),
    ("devices", "push_token", "VARCHAR(200)"),
    ("devices", "voip_token", "VARCHAR(200)"),
    ("devices", "push_sandbox", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("devices", "push_updated_at", "TIMESTAMPTZ"),
    ("users", "banned_at", "TIMESTAMPTZ"),
    ("users", "ban_reason", "TEXT"),
    # v6.0.1: live face guidance state (verify_sessions itself comes from create_all since 6.0)
    ("verify_sessions", "state", "TEXT"),
    # v7.1: date of birth (private), one-ID-one-account fingerprint, dob result, same-face note
    ("users", "dob", "DATE"),
    ("verify_state", "doc_fingerprint", "VARCHAR(64)"),
    ("verify_state", "dob_result", "VARCHAR(8)"),
    ("verify_state", "dup_face_of", "TEXT"),
    # v7.2: the decision breakdown of the last ID check
    ("verify_state", "id_why", "TEXT"),
    # v7.3 adds no column: `recovery_tokens` is a new table and comes from create_all
    # (tests/test_verify_73_recover.py::test_an_existing_database_gains_the_recovery_table).
    # v8.0 A: the accepted Terms/Privacy version (tests/test_store_80.py::test_an_existing_database_gains_the_consent_columns)
    ("users", "terms_accepted_version", "VARCHAR(32)"),
    ("users", "terms_accepted_at", "TIMESTAMPTZ"),
    # wave 3 (night 2): the sender app's own message id, for idempotent sends (routers/messages.py, groups.py)
    ("messages", "client_id", "VARCHAR(64)"),
    ("group_messages", "client_id", "VARCHAR(64)"),
]
# SQLite set-ups date from 6.0: only the columns added since then are checked
_SQLITE_COLUMNS = _NEW_COLUMNS[_NEW_COLUMNS.index(("verify_sessions", "state", "TEXT")):]
_NEW_INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_alias_code ON users (alias_code)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_connections_alias ON connections (alias)",
    "CREATE INDEX IF NOT EXISTS ix_messages_expires_at ON messages (expires_at)",
    "CREATE INDEX IF NOT EXISTS ix_messages_deliver_at ON messages (deliver_at)",
    "CREATE INDEX IF NOT EXISTS ix_group_messages_expires_at ON group_messages (expires_at)",
    "CREATE INDEX IF NOT EXISTS ix_group_messages_deliver_at ON group_messages (deliver_at)",
    # v8.0: ix_devices_push_token is gone — see _ALTERS below.
    "CREATE INDEX IF NOT EXISTS ix_devices_voip_token ON devices (voip_token)",
    # v8.0: columns that every request of a hot path filters by and that had no index at all. `attachment_id` is
    # the sharpest: GET /api/attachments/{id} looks up the owning message on every photo, file and voice-note
    # download, and on PostgreSQL that was a parallel sequential scan of the whole messages table.
    "CREATE INDEX IF NOT EXISTS ix_messages_attachment_id ON messages (attachment_id)",
    "CREATE INDEX IF NOT EXISTS ix_group_messages_attachment_id ON group_messages (attachment_id)",
    "CREATE INDEX IF NOT EXISTS ix_attachments_owner_id ON attachments (owner_id)",
    "CREATE INDEX IF NOT EXISTS ix_attachments_recipient_id ON attachments (recipient_id)",
    # wave 3: one stored message per (sender, client_id) — also what makes two simultaneous retries safe. NULLs
    # (every message sent without a client_id) never collide, on SQLite or PostgreSQL.
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_messages_sender_client ON messages (sender_id, client_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_group_messages_sender_client ON group_messages (sender_id, client_id)",
    # Night 3 (DO1): indexes for the hot paths, measured on PostgreSQL 16 with 10 000 people, 1 000 000 messages and
    # 3 650 000 envelopes (docs in team/n3/DO1-report.md; tests/test_perf_n3_indexes.py holds them).
    # A 1:1 chat is (sender, recipient) in either direction: the chat page, "Message yourself", the newest message
    # of each chat and mark-read all filter on the pair and order by id. With only single-column indexes PostgreSQL
    # read every message the person ever sent or received (e.g. 160 ms for "is there a Message yourself chat").
    "CREATE INDEX IF NOT EXISTS ix_messages_pair ON messages (sender_id, recipient_id, id)",
    # Unread counts on the chat list: only unread rows are indexed, so the index stays tiny (95-135 ms -> 0.2 ms).
    "CREATE INDEX IF NOT EXISTS ix_messages_unread ON messages (recipient_id, sender_id) WHERE read_at IS NULL",
    # A group's newest message, its unread count and its message pages: group + id range.
    "CREATE INDEX IF NOT EXISTS ix_group_messages_group_id_id ON group_messages (group_id, id)",
    # "The envelope for this device" of a page of messages: one index entry per hit instead of every envelope of
    # every message (a group message has one per member device) filtered afterwards.
    "CREATE INDEX IF NOT EXISTS ix_envelopes_message_device ON envelopes (message_id, device_id)",
    "CREATE INDEX IF NOT EXISTS ix_envelopes_group_message_device ON envelopes (group_message_id, device_id)",
    # The sweeper, every 30 s: never-sent uploads, ringing / connected calls, SOS timers. Each was a full table scan.
    "CREATE INDEX IF NOT EXISTS ix_attachments_used_created ON attachments (used, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_calls_status ON calls (status, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_users_sos_after ON users (sos_after_seconds)",
    # Find people with an empty search box: the newest members first.
    "CREATE INDEX IF NOT EXISTS ix_users_created_at ON users (created_at)",
]

# Night 3 (DO1), PostgreSQL only: people search is `lower(<column>) LIKE '%term%'` over five profile columns, which no
# btree can serve — a full scan of `users` on every keystroke (24 ms at 10 000 people, so ~2.4 s at a million).
# Trigram GIN indexes on exactly those expressions turn it into five small index lookups (0.2-2 ms, measured).
# pg_trgm ships with PostgreSQL (contrib, in the official image) and is a "trusted" extension since PostgreSQL 13, so
# the database owner may create it. If it can't be created, search still works exactly as before, only unindexed.
_SEARCH_COLUMNS = ("name", "username", "headline", "company", "title")
_TRGM_INDEXES = [
    f"CREATE INDEX IF NOT EXISTS ix_users_{col}_trgm ON users USING gin (lower({col}) gin_trgm_ops)" for col in _SEARCH_COLUMNS
]


async def add_search_indexes(conn) -> bool:
    """The trigram indexes for people search (PostgreSQL). Returns False, and logs why, if pg_trgm is unavailable."""
    import logging

    from sqlalchemy import text

    if conn.dialect.name != "postgresql":
        return False
    try:
        async with conn.begin_nested():  # a failure must not abort the start-up transaction
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            for stmt in _TRGM_INDEXES:
                await conn.execute(text(stmt))
        return True
    except Exception as exc:  # noqa: BLE001  (no privilege, extension not installed: search stays unindexed)
        logging.getLogger("hey.db").warning("people search runs without trigram indexes (%s)", exc.__class__.__name__)
        return False

# Night 3 (DO1): single-column indexes that the composite ones above now cover as their leading column. Every
# message and every envelope written paid for them (a group message writes one envelope per member device) and no
# query needs them any more. Dropped after the composites exist (init_db runs _NEW_INDEXES first); IF EXISTS makes
# it free on every later start. The models no longer declare them, so a fresh database never has them.
_REDUNDANT_INDEXES = [
    "ix_messages_sender_id",  # -> ix_messages_pair, ix_messages_sender_client
    "ix_envelopes_message_id",  # -> ix_envelopes_message_device
    "ix_envelopes_group_message_id",  # -> ix_envelopes_group_message_device
    "ix_group_messages_group_id",  # -> ix_group_messages_group_id_id
]

# Changes to columns that already exist. ADD COLUMN can't do these, so they are their own step, written to be safe
# to run on every start and on a database that has already had them.
#
# v8.0 Android push: `devices.push_token` now also holds an FCM registration token — mixed-case base64url, far
# longer than an APNs token. On PostgreSQL the old VARCHAR(200) would reject it (DataError, so the phone could
# never register) and the btree index on it would reject anything over about 2704 bytes. SQLite hides both faults,
# which is why this is asserted in tests/test_android_push_80.py as well as being migrated here.
_ALTERS = [
    "DROP INDEX IF EXISTS ix_devices_push_token",
    "ALTER TABLE devices ALTER COLUMN push_token TYPE TEXT",  # PostgreSQL only; guarded below
]

E2EE_SWITCHOVER_KEY = "e2ee_switchover"


async def run_switchover(conn) -> bool:
    """The one-time v5 switch-over (PROTOCOL.md §5.4): messages written before end-to-end encryption are removed
    (a clean start). Deletes every 1:1 message, every group message except `system` ones, every chat attachment
    (its row and its file). Profile photos, ID photos and group photos stay: they are not messages.
    Recorded in the `meta` table, so it runs exactly once per database. Returns True if it ran."""
    from sqlalchemy import text

    from .config import settings  # noqa: PLC0415

    done = (await conn.execute(text("SELECT value FROM meta WHERE key = :k"), {"k": E2EE_SWITCHOVER_KEY})).first()
    if done:
        return False
    att_ids = [
        r[0]
        for r in (
            await conn.execute(
                text(
                    "SELECT id FROM attachments WHERE purpose IN ('message', 'group') "
                    "AND id NOT IN (SELECT avatar_id FROM groups WHERE avatar_id IS NOT NULL)"
                )
            )
        ).all()
    ]
    await conn.execute(text("DELETE FROM envelopes"))
    await conn.execute(text("DELETE FROM messages"))
    await conn.execute(text("DELETE FROM group_messages WHERE kind <> 'system'"))
    if att_ids:
        await conn.execute(text("DELETE FROM attachments WHERE purpose IN ('message', 'group') AND id NOT IN (SELECT avatar_id FROM groups WHERE avatar_id IS NOT NULL)"))
    for att_id in att_ids:
        safe = "".join(ch for ch in att_id if ch.isalnum())
        (settings.attachments_dir / safe).unlink(missing_ok=True)
    await conn.execute(text("INSERT INTO meta (key, value) VALUES (:k, :v)"), {"k": E2EE_SWITCHOVER_KEY, "v": utcnow().isoformat()})
    return True


async def add_missing_columns(conn) -> None:
    """Additive upgrade of an existing database: every column added since it was created. Safe to run every start."""
    from sqlalchemy import text

    if conn.dialect.name == "postgresql":
        for table, column, ddl in _NEW_COLUMNS:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {ddl}"))
    else:  # SQLite (tests, small set-ups) has no ADD COLUMN IF NOT EXISTS
        for table, column, ddl in _SQLITE_COLUMNS:
            cols = [r[1] for r in (await conn.execute(text(f"PRAGMA table_info({table})"))).all()]
            if cols and column not in cols:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl.replace('TIMESTAMPTZ', 'DATETIME')}"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_verify_state_doc_fingerprint ON verify_state (doc_fingerprint)"))
    # v8.0: widen devices.push_token and drop its index (see _ALTERS). SQLite has neither a VARCHAR length limit
    # nor an index entry limit, so only the index drop applies there.
    await conn.execute(text("DROP INDEX IF EXISTS ix_devices_push_token"))
    if conn.dialect.name == "postgresql":
        already = (await conn.execute(text(
            "SELECT data_type FROM information_schema.columns WHERE table_name = 'devices' AND column_name = 'push_token'"
        ))).scalar_one_or_none()
        if already is not None and already.lower() != "text":
            await conn.execute(text("ALTER TABLE devices ALTER COLUMN push_token TYPE TEXT"))
        # Day 4: the ID reasons now say what to do ("Date of birth doesn't match your profile. The date on your ID
        # must be the one you entered.", ~105 characters). verify_state.id_reason was VARCHAR(80), so PostgreSQL
        # raised 22001 and the user got an error instead of the reason. Widen it once; SQLite ignores the length.
        width = (await conn.execute(text(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_name = 'verify_state' AND column_name = 'id_reason'"
        ))).scalar_one_or_none()
        if width is not None and width < 240:
            await conn.execute(text("ALTER TABLE verify_state ALTER COLUMN id_reason TYPE VARCHAR(240)"))


async def init_db() -> None:
    import logging

    from sqlalchemy import text

    from . import models  # noqa: F401  (registers tables)

    await ensure_database()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await add_missing_columns(conn)
        # v8.0: on EVERY dialect, not SQLite only as before. `create_all` builds indexes just for the tables it
        # creates and skips a table that already exists, so a PostgreSQL database carried over from an earlier Hey
        # never gained any of these — silently including ix_messages_expires_at and ix_messages_deliver_at, the two
        # columns the sweeper scans every 30 seconds. Runs after add_missing_columns, which has by then added any
        # column these index. Every statement is CREATE ... IF NOT EXISTS: free on a database that already has them.
        for stmt in _NEW_INDEXES:
            await conn.execute(text(stmt))
        for name in _REDUNDANT_INDEXES:
            await conn.execute(text(f"DROP INDEX IF EXISTS {name}"))
        await add_search_indexes(conn)
        if await run_switchover(conn):
            logging.getLogger("hey.db").info("v5 switch-over done: messages from before end-to-end encryption were removed.")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


__all__ = ["AsyncSession", "Base", "SessionLocal", "engine", "get_session", "init_db", "utcnow", "as_utc"]
