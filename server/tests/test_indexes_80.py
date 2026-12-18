"""Indexes that SQLite does not need and PostgreSQL does.

SQLite is forgiving about a missing index in a way that hides the cost completely: the suite stays fast, every test
passes, and the same query on the server the owner actually runs does a sequential scan of the whole table. The
`devices.push_token` bug was the same shape — right on SQLite, broken on PostgreSQL — so these are asserted on the
model AND on the live database, where a fresh install and an upgraded one both have to agree.

Measured on PostgreSQL 16 with 250 000 messages: fetching the message that owns an attachment was a
`Parallel Seq Scan` over the whole table (3 125 buffers, ~21 ms) on every single photo, file and voice-note
download. With the index it is a single index lookup.
"""

from sqlalchemy import text

from app.db import SessionLocal


def _live_indexed_columns(client, table: str) -> set[str]:
    """The set of columns that carry an index in the database this run is using, whichever dialect that is."""
    async def run():
        async with SessionLocal() as s:
            conn = await s.connection()
            if conn.dialect.name == "postgresql":
                rows = (await s.execute(text(
                    "SELECT a.attname FROM pg_index i "
                    "JOIN pg_class c ON c.oid = i.indrelid "
                    "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY(i.indkey) "
                    "WHERE c.relname = :t"
                ), {"t": table})).all()
                return {r[0] for r in rows}
            names = [r[1] for r in (await s.execute(text(f"PRAGMA index_list({table})"))).all()]
            cols: set[str] = set()
            for name in names:
                cols |= {r[2] for r in (await s.execute(text(f"PRAGMA index_info({name})"))).all()}
            return cols

    return client.portal.call(run)


def test_the_message_that_owns_an_attachment_is_found_by_index(client):
    """GET /api/attachments/{id} looks the owning message up by `attachment_id` to apply the view-once and
    scheduled-message rules — so it runs on every download, and it was a full scan of `messages`."""
    from app.models import Message

    assert Message.__table__.c.attachment_id.index, \
        "messages.attachment_id must be indexed: every attachment download filters on it"
    assert "attachment_id" in _live_indexed_columns(client, "messages"), \
        "messages.attachment_id has no index in the live database (a fresh install or the migration is missing it)"


def test_group_message_attachments_are_found_by_index(client):
    """The same column on the group side: the emergency wipe and account deletion both clear attachment references
    with `WHERE attachment_id IN (...)`, and account deletion is an App Store requirement that must not time out."""
    from app.models import GroupMessage

    assert GroupMessage.__table__.c.attachment_id.index, "group_messages.attachment_id must be indexed"
    assert "attachment_id" in _live_indexed_columns(client, "group_messages"), \
        "group_messages.attachment_id has no index in the live database"


def test_attachments_are_found_by_the_people_they_belong_to(client):
    """Deleting an account and the emergency wipe both select every attachment of a person by `owner_id` /
    `recipient_id`. The table had nothing but its primary key, so both were a full scan."""
    from app.models import Attachment

    for column in ("owner_id", "recipient_id"):
        assert Attachment.__table__.c[column].index, f"attachments.{column} must be indexed"
    live = _live_indexed_columns(client, "attachments")
    for column in ("owner_id", "recipient_id"):
        assert column in live, f"attachments.{column} has no index in the live database"


def test_an_existing_database_gains_the_new_indexes():
    """create_all only builds indexes for tables it creates, so an upgraded database needs them spelled out too —
    the same place the 8.0 push-token change had to go (app/db.py)."""
    from app.db import _NEW_INDEXES

    joined = " ".join(_NEW_INDEXES)
    for want in ("ix_messages_attachment_id", "ix_group_messages_attachment_id",
                 "ix_attachments_owner_id", "ix_attachments_recipient_id"):
        assert want in joined, f"{want} is not created for an existing database"
    assert joined.upper().count("IF NOT EXISTS") >= len(_NEW_INDEXES), \
        "every index statement must be safe to run on every start"
