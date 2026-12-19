import secrets

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import as_utc, utcnow
from .models import POLICY_KEYS, Attachment, Block, Connection, ConnPolicy, ConnRequest, Envelope, Message, User
from .realtime import hub
from .schemas import ContactOut, EnvelopeOut, MeOut, MessageOut, PersonOut, PolicyOut, ProfileOut, VisibilityLevel

ALIAS_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def new_alias() -> str:
    """Public invite alias, e.g. HEY-7K2Q-M4XD-P9TR. ~57 bits: not guessable."""
    part = lambda: "".join(secrets.choice(ALIAS_ALPHABET) for _ in range(4))  # noqa: E731
    return f"HEY-{part()}-{part()}-{part()}"


def new_pair_alias() -> str:
    return "PAIR-" + "".join(secrets.choice(ALIAS_ALPHABET) for _ in range(12))


def normalise_alias(raw: str) -> str:
    s = (raw or "").strip()
    for prefix in ("hey://invite/", "hey://", "HEY://INVITE/", "HEY://"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    s = s.upper()
    chars = "".join(ch for ch in s if ch.isalnum())
    if chars.startswith("HEY"):
        chars = chars[3:]
    if len(chars) == 12:
        return f"HEY-{chars[:4]}-{chars[4:8]}-{chars[8:]}"
    return s


def qr_text(alias: str) -> str:
    return f"hey://invite/{alias}"


def ensure_alias(user: User) -> None:
    if not user.alias_code:
        user.alias_code = new_alias()
        user.alias_rotated_at = utcnow()


def pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


# ---- connections -------------------------------------------------------------------

async def get_connection(session: AsyncSession, a: str, b: str) -> Connection | None:
    low, high = pair(a, b)
    return (
        await session.execute(select(Connection).where(Connection.user_low == low, Connection.user_high == high))
    ).scalar_one_or_none()


async def is_connected(session: AsyncSession, a: str, b: str) -> bool:
    conn = await get_connection(session, a, b)
    return bool(conn and conn.status == "active")


async def connect(session: AsyncSession, a: str, b: str, via: str) -> Connection:
    """Creates (or re-activates) the connection and its private pair alias; settles pending requests."""
    conn = await get_connection(session, a, b)
    if conn:
        conn.status, conn.via, conn.ended_at, conn.ended_by = "active", via, None, None
        conn.created_at = utcnow()
    else:
        low, high = pair(a, b)
        conn = Connection(user_low=low, user_high=high, via=via)
        session.add(conn)
    conn.alias = new_pair_alias()  # a fresh pair alias every time two people (re)connect
    await session.flush()
    for uid in (a, b):
        existing = (
            await session.execute(select(ConnPolicy).where(ConnPolicy.connection_id == conn.id, ConnPolicy.owner_id == uid))
        ).scalar_one_or_none()
        if not existing:
            session.add(ConnPolicy(connection_id=conn.id, owner_id=uid))
    pending = await session.execute(
        select(ConnRequest).where(
            ConnRequest.status == "pending",
            or_(and_(ConnRequest.from_id == a, ConnRequest.to_id == b), and_(ConnRequest.from_id == b, ConnRequest.to_id == a)),
        )
    )
    for r in pending.scalars():
        r.status, r.responded_at = "accepted", utcnow()
    return conn


async def end_connection(session: AsyncSession, conn: Connection, by_user: str) -> None:
    conn.status, conn.ended_at, conn.ended_by = "ended", utcnow(), by_user
    conn.alias = None  # the pair alias dies with the connection


async def active_connections(session: AsyncSession, user_id: str) -> list[Connection]:
    rows = await session.execute(
        select(Connection).where(
            Connection.status == "active",
            or_(Connection.user_low == user_id, Connection.user_high == user_id),
        )
    )
    return list(rows.scalars())


async def contact_ids(session: AsyncSession, user_id: str) -> list[str]:
    return [c.user_high if c.user_low == user_id else c.user_low for c in await active_connections(session, user_id)]


# ---- policies ------------------------------------------------------------------------

async def policy_for(session: AsyncSession, conn: Connection, owner_id: str) -> ConnPolicy:
    p = (
        await session.execute(select(ConnPolicy).where(ConnPolicy.connection_id == conn.id, ConnPolicy.owner_id == owner_id))
    ).scalar_one_or_none()
    if not p:
        p = ConnPolicy(connection_id=conn.id, owner_id=owner_id)
        session.add(p)
        await session.flush()
    return p


def policy_out(p: ConnPolicy | None) -> PolicyOut:
    if p is None:
        return PolicyOut()
    return PolicyOut(**{k: bool(getattr(p, k)) for k in POLICY_KEYS})


KIND_PERMISSION = {
    "text": "allow_messages", "image": "allow_images", "viewonce": "allow_images",
    "file": "allow_files", "audio": "allow_audio", "video": "allow_video",
}
PERMISSION_WORDS = {
    "allow_messages": "messages", "allow_images": "photos", "allow_files": "files", "allow_audio": "voice notes",
    "allow_video": "videos", "allow_voice_calls": "voice calls", "allow_video_calls": "video calls",
}


async def require_allowed(session: AsyncSession, me_id: str, other_id: str, permission: str) -> Connection | None:
    """403 unless `other` is an active connection who allows `permission` from me.
    Messaging yourself ("Message yourself", like WhatsApp) is always allowed, except view-once and calls."""
    if me_id == other_id:
        if permission in ("allow_voice_calls", "allow_video_calls"):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't call yourself.")
        return None
    conn = await get_connection(session, me_id, other_id)
    if not conn or conn.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You're not connected with this person.")
    if await is_blocked(session, me_id, other_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can't reach this person.")
    theirs = await policy_for(session, conn, other_id)
    if not getattr(theirs, permission):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"This person doesn't allow {PERMISSION_WORDS.get(permission, 'this')} from you.")
    return conn


# ---- blocks ----------------------------------------------------------------------------

async def is_blocked(session: AsyncSession, a: str, b: str) -> bool:
    row = await session.execute(
        select(Block.id).where(
            or_(and_(Block.owner_id == a, Block.blocked_id == b), and_(Block.owner_id == b, Block.blocked_id == a))
        )
    )
    return row.first() is not None


async def blocked_ids(session: AsyncSession, me_id: str) -> set[str]:
    """Everyone I blocked plus everyone who blocked me."""
    rows = await session.execute(select(Block).where(or_(Block.owner_id == me_id, Block.blocked_id == me_id)))
    out = set()
    for b in rows.scalars():
        out.add(b.blocked_id if b.owner_id == me_id else b.owner_id)
    return out


async def i_blocked(session: AsyncSession, me_id: str, other_id: str) -> bool:
    row = await session.execute(select(Block.id).where(Block.owner_id == me_id, Block.blocked_id == other_id))
    return row.first() is not None


# ---- output shapes ----------------------------------------------------------------------

def _visible(level: str, is_connected: bool) -> bool:
    """Whether a field is visible given its visibility setting and the viewer's connection status."""
    if level == "everyone":
        return True
    if level == "connections":
        return is_connected
    return False  # "nobody"


def person_out(u: User, relation: str, request_id: str | None, viewer_id: str | None = None) -> PersonOut:
    conn = relation == "connected"
    is_self = viewer_id is not None and viewer_id == u.id
    show_photo = is_self or _visible(u.profile_photo_visibility, conn)
    show_about = is_self or _visible(u.about_visibility, conn)
    show_last_seen = is_self or _visible(u.last_seen_visibility, conn)
    return PersonOut(
        id=u.id, name=u.name, username=u.username,
        headline=(u.headline or "") if show_about else "",
        company=(u.company or "") if show_about else "",
        title=(u.title or "") if show_about else "",
        verified=u.verified, has_avatar=bool(u.avatar_id) if show_photo else False,
        online=hub.is_online(u.id) if show_last_seen else False,
        relation=relation, request_id=request_id,  # type: ignore[arg-type]
        last_seen=as_utc(u.last_seen) if show_last_seen else None,
    )


def profile_out(u: User, relation: str, request_id: str | None, conn: Connection | None, viewer_id: str | None = None) -> ProfileOut:
    base = person_out(u, relation, request_id, viewer_id=viewer_id).model_dump()
    is_self = viewer_id is not None and viewer_id == u.id
    is_conn = relation == "connected"
    show_about = is_self or _visible(u.about_visibility, is_conn)
    return ProfileOut(
        **base,
        bio=(u.bio or "") if show_about else "",
        location=(u.location or "") if show_about else "",
        website=(u.website or "") if show_about else "",
        pair_alias=conn.alias if conn and conn.status == "active" else None,
        connected_at=as_utc(conn.created_at) if conn and conn.status == "active" else None,
        member_since=as_utc(u.created_at),
    )


def terms_current(user: User) -> bool:
    """8.0 A: has this account accepted the Terms/Privacy version the pages serve right now? The constant lives next
    to the page text (app/routers/legal.py), so the page, GET /api/legal/version and this answer cannot disagree.
    Imported inside the function: app.routers.legal only needs app.config, but keeping the import local keeps
    app/services.py free of any import of a router."""
    from .routers.legal import LEGAL_VERSIONS  # noqa: PLC0415

    return bool(user.terms_accepted_version) and user.terms_accepted_version == LEGAL_VERSIONS["terms"]


def record_terms_acceptance(user: User, version: str | None) -> bool:
    """8.0 A: write down that this account accepted a Terms/Privacy version. Returns True if anything changed.

    Only written when the version differs from what is stored, so `terms_accepted_at` stays the time THAT version
    was accepted instead of moving every time the person signs in. `None` or blank records nothing, which is how a
    7.x app that sends no `terms_version` keeps working. Called from POST /api/auth/verify (at sign-in) and from
    POST /api/legal/accept (re-consent while already signed in). The caller commits."""
    accepted = (version or "").strip()[:32]
    if not accepted or accepted == user.terms_accepted_version:
        return False
    user.terms_accepted_version = accepted
    user.terms_accepted_at = utcnow()
    return True


def me_out(user: User) -> MeOut:
    return MeOut(
        id=user.id, phone=user.phone, name=user.name or "", username=user.username, headline=user.headline or "",
        bio=user.bio or "", company=user.company or "", title=user.title or "", location=user.location or "",
        website=user.website or "", has_avatar=bool(user.avatar_id),
        face_verified=user.face_verified, id_verified=user.id_verified, verified=user.verified,
        profile_complete=user.profile_complete, read_receipts=user.read_receipts, discoverable=user.discoverable,
        alias=user.alias_code, alias_enabled=user.alias_enabled, sos_wiped_at=as_utc(user.sos_wiped_at),
        profile_photo_visibility=user.profile_photo_visibility,
        last_seen_visibility=user.last_seen_visibility,
        about_visibility=user.about_visibility,
        dob=user.dob,
        terms_current=terms_current(user),
    )


async def contact_out(session: AsyncSession, me_id: str, conn: Connection, other: User) -> ContactOut:
    return _contact(conn, other, await policy_for(session, conn, me_id), await policy_for(session, conn, other.id))


def _contact(conn: Connection, other: User, mine: ConnPolicy | None, theirs: ConnPolicy | None) -> ContactOut:
    """A contact from rows already loaded. A missing policy row reads as the defaults (policy_out(None)), exactly as
    the model's column defaults would — the read paths never persisted the rows policy_for creates anyway."""
    # Connections always see everything (connected = True for the _visible check)
    show_photo = _visible(other.profile_photo_visibility, True)
    show_about = _visible(other.about_visibility, True)
    show_last_seen = _visible(other.last_seen_visibility, True)
    return ContactOut(
        id=other.id, name=other.name, username=other.username,
        headline=(other.headline or "") if show_about else "",
        company=(other.company or "") if show_about else "",
        title=(other.title or "") if show_about else "",
        verified=other.verified, has_avatar=bool(other.avatar_id) if show_photo else False,
        online=hub.is_online(other.id) if show_last_seen else False,
        last_seen=as_utc(other.last_seen) if show_last_seen else None,
        connected_at=as_utc(conn.created_at),
        via=conn.via, pair_alias=conn.alias, mine=policy_out(mine), theirs=policy_out(theirs),
    )


def self_contact(me: User) -> ContactOut:
    """The "Message yourself" chat: notes, links and files you send to yourself."""
    return ContactOut(
        id=me.id, name=me.name or "You", username=me.username, headline="Message yourself", company=me.company or "", title=me.title or "",
        verified=me.verified, has_avatar=bool(me.avatar_id), online=True, last_seen=None, connected_at=as_utc(me.created_at),
        via="self", pair_alias=None, mine=PolicyOut(), theirs=PolicyOut(),
    )


async def contacts_for(session: AsyncSession, me: User, conns: list[Connection] | None = None) -> list[ContactOut]:
    """v8.0: a fixed number of queries however many contacts (connections, users, blocks, policies). It used to look
    both policies of every contact up one by one — two round trips per contact, on the app's busiest screen."""
    conns = conns if conns is not None else await active_connections(session, me.id)
    if not conns:
        return []
    other_ids = [c.user_high if c.user_low == me.id else c.user_low for c in conns]
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(other_ids)))).scalars()}
    blocked = await blocked_ids(session, me.id)
    policies: dict[tuple[str, str], ConnPolicy] = {}
    for part in _chunks([c.id for c in conns]):
        for p in (await session.execute(select(ConnPolicy).where(ConnPolicy.connection_id.in_(part)))).scalars():
            policies[(p.connection_id, p.owner_id)] = p
    out = []
    for c in conns:
        other = users.get(c.user_high if c.user_low == me.id else c.user_low)
        if not other or other.id in blocked:
            continue
        out.append(_contact(c, other, policies.get((c.id, me.id)), policies.get((c.id, other.id))))
    out.sort(key=lambda x: x.name.lower())
    return out


def _chunks(items: list, size: int = 500):
    for i in range(0, len(items), size):
        yield items[i:i + size]


async def relation_map(session: AsyncSession, me_id: str, other_ids: list[str]) -> dict[str, tuple[str, str | None]]:
    """For each other user: ('connected'|'outgoing'|'incoming'|'blocked'|'none', pending request id)."""
    result: dict[str, tuple[str, str | None]] = {oid: ("none", None) for oid in other_ids}
    if not other_ids:
        return result
    pending = await session.execute(
        select(ConnRequest).where(
            ConnRequest.status == "pending",
            or_(
                and_(ConnRequest.from_id == me_id, ConnRequest.to_id.in_(other_ids)),
                and_(ConnRequest.to_id == me_id, ConnRequest.from_id.in_(other_ids)),
            ),
        )
    )
    for r in pending.scalars():
        if r.from_id == me_id:
            result[r.to_id] = ("outgoing", r.id)
        else:
            result[r.from_id] = ("incoming", r.id)
    for cid in await contact_ids(session, me_id):
        if cid in result:
            result[cid] = ("connected", None)
    rows = await session.execute(select(Block.blocked_id).where(Block.owner_id == me_id, Block.blocked_id.in_(other_ids)))
    for (bid,) in rows.all():
        result[bid] = ("blocked", None)
    return result


def envelope_out(e: Envelope | None) -> EnvelopeOut | None:
    if e is None:
        return None
    return EnvelopeOut(dev=e.device_id, from_dev=e.from_device_id, eph=e.eph, spk=e.spk_id, n=e.nonce, c=e.ciphertext)


def message_out(m: Message, viewer_id: str, recipient_shares_receipts: bool, att: Attachment | None = None, envelope: Envelope | None = None) -> MessageOut:
    """`envelope` is the copy addressed to the requesting device (PROTOCOL.md §5.2); `text` is always null since v5."""
    opened = m.opened_at is not None
    deleted = m.deleted_at is not None
    read = m.read_at is not None and (viewer_id == m.recipient_id or recipient_shares_receipts)
    hide = deleted or (m.kind == "viewonce" and opened)
    return MessageOut(
        id=m.id, sender_id=m.sender_id, recipient_id=m.recipient_id, kind=m.kind,
        text=None,
        envelope=None if hide else envelope_out(envelope),
        attachment_id=None if hide else m.attachment_id,
        filename=None if hide or not att else (att.filename or None),
        size=0 if hide or not att else att.size,
        duration_ms=0 if hide or not att else att.duration_ms,
        created_at=as_utc(m.created_at), read=read, opened=opened, deleted=deleted, flag=m.flag,
        expires_at=as_utc(m.expires_at), scheduled=m.deliver_at is not None, deliver_at=as_utc(m.deliver_at),
    )


async def envelopes_for_device(session: AsyncSession, message_ids: list[int], device_id: str | None, group: bool = False) -> dict[int, Envelope]:
    """message id → the envelope addressed to `device_id` (none for a pre-v5 phone token)."""
    if not device_id or not message_ids:
        return {}
    col = Envelope.group_message_id if group else Envelope.message_id
    rows = await session.execute(select(Envelope).where(col.in_(message_ids), Envelope.device_id == device_id))
    return {(e.group_message_id if group else e.message_id): e for e in rows.scalars()}


async def messages_out(session: AsyncSession, rows: list[Message], viewer_id: str, receipts: bool, device_id: str | None = None) -> list[MessageOut]:
    ids = [m.attachment_id for m in rows if m.attachment_id]
    atts: dict[str, Attachment] = {}
    if ids:
        atts = {a.id: a for a in (await session.execute(select(Attachment).where(Attachment.id.in_(ids)))).scalars()}
    envs = await envelopes_for_device(session, [m.id for m in rows], device_id)
    return [message_out(m, viewer_id, receipts, atts.get(m.attachment_id) if m.attachment_id else None, envs.get(m.id)) for m in rows]


def between(a: str, b: str):
    return or_(
        and_(Message.sender_id == a, Message.recipient_id == b),
        and_(Message.sender_id == b, Message.recipient_id == a),
    )


def visible_to(viewer_id: str):
    """v5.1: a scheduled message (deliver_at set) exists only for its sender until it is delivered."""
    return or_(Message.deliver_at.is_(None), Message.sender_id == viewer_id)


# ---- v5.1: shared settings of a 1:1 chat ---------------------------------------------------------

async def pair_row(session: AsyncSession, a: str, b: str):
    """The row that holds a 1:1 chat's shared settings (disappearing timer, pin): the active connection, or the
    user's own row for "Message yourself". None if there is no such chat."""
    if a == b:
        return await session.get(User, a)
    conn = await get_connection(session, a, b)
    return conn if conn and conn.status == "active" else None


def row_disappearing(row) -> int:
    if row is None:
        return 0
    return int((row.self_disappearing_seconds if isinstance(row, User) else row.disappearing_seconds) or 0)


def row_pin(row) -> int | None:
    if row is None:
        return None
    return row.self_pinned_message_id if isinstance(row, User) else row.pinned_message_id


def set_row_pin(row, message_id: int | None) -> None:
    if isinstance(row, User):
        row.self_pinned_message_id = message_id
    else:
        row.pinned_message_id = message_id


def set_row_disappearing(row, seconds: int) -> None:
    if isinstance(row, User):
        row.self_disappearing_seconds = seconds
    else:
        row.disappearing_seconds = seconds


def touch_sent(user: User) -> None:
    """v5.1 SOS: every send (and "I'm here") restarts the emergency-wipe clock."""
    user.last_sent_at = utcnow()
    user.sos_warned_at = None
