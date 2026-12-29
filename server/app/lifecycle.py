"""v5.1 message lifecycle (FEATURES-5.1.md §1, §5, §7): scheduled delivery, disappearing messages, the emergency
wipe (SOS) and the background sweeper that drives all three.

The sweeper runs every 30 s inside the server process (started in the app lifespan). `sweep_once(now)` does one
pass and is what tests call directly, with a `now` of their choosing, instead of sleeping."""

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import SessionLocal, as_utc, utcnow
from .models import Attachment, Connection, Device, Envelope, Group, GroupMember, GroupMessage, Message, User
from .realtime import hub
from .services import KIND_PERMISSION, contact_ids, pair_row, require_allowed, row_disappearing

log = logging.getLogger("hey.sweeper")

SWEEP_SECONDS = 30
DISAPPEARING_VALUES = (0, 300, 3600, 86400, 604800)
SOS_VALUES = (0, 86400, 3 * 86400, 7 * 86400, 14 * 86400, 30 * 86400)
SCHEDULE_MIN = timedelta(seconds=45)  # the apps offer >= 1 minute; 15 s of slack for clock skew / slow networks
SCHEDULE_MAX = timedelta(days=7, minutes=5)  # the apps offer <= 7 days; 5 min of slack


def _chunks(items: list, size: int = 500):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def to_utc(dt: datetime) -> datetime:
    """Client times: naive means UTC; anything else is converted (stored and compared as UTC everywhere)."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def check_deliver_at(deliver_at: datetime, now: datetime | None = None) -> datetime:
    from fastapi import status  # noqa: PLC0415

    now = now or utcnow()
    when = to_utc(deliver_at)
    if when < now + SCHEDULE_MIN:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick a time at least 1 minute from now.")
    if when > now + SCHEDULE_MAX:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Messages can be scheduled up to 7 days ahead.")
    return when


def expiry(seconds: int, at: datetime) -> datetime | None:
    return at + timedelta(seconds=seconds) if seconds else None


def delete_blobs(att_ids) -> list[str]:
    """Remove the encrypted blobs of a list of attachments. Returns the ids that could NOT be removed.

    v8.0 (SECURITY-AUDIT.md H2): every blob is attempted even when an earlier one fails. This loop runs AFTER the
    commit that removed the rows, so a blob skipped here can never be found by id again — one PermissionError used
    to abandon the whole remainder silently. What is left behind is logged and collected by `purge_orphan_blobs`."""
    from .routers.attachments import delete_blob  # noqa: PLC0415

    failed: list[str] = []
    for att_id in att_ids:
        try:
            if not delete_blob(att_id):
                failed.append(att_id)
        except OSError:  # a delete_blob that still raises must not stop the rest
            failed.append(att_id)
    if failed:
        log.warning("%d of %d attachment blobs could not be deleted; the next sweep will collect them",
                    len(failed), len(list(att_ids)) if not isinstance(att_ids, list) else len(att_ids))
    return failed


UNSENT_UPLOAD_AGE = timedelta(hours=24)


async def purge_unsent_uploads(session: AsyncSession, now: datetime, age: timedelta = UNSENT_UPLOAD_AGE) -> int:
    """v8.0 — remove chat uploads that were never sent in any message, a day after they were uploaded (row + bytes).

    An upload is step one of sending a file; step two (POST /api/messages, or the group version) marks it `used`.
    An app that crashed, lost signal or was closed in between leaves an upload nobody will ever send, and before
    8.0 nothing removed it — which, with "Message yourself" always allowed, was also a way to fill the disk on
    purpose. A scheduled message marks its file used when it is scheduled, so it is never collected here."""
    stale = [a for (a,) in (await session.execute(
        select(Attachment.id).where(
            Attachment.used.is_(False), Attachment.purpose.in_(("message", "group")), Attachment.created_at < now - age,
        )
    )).all()]
    if not stale:
        return 0
    for part in _chunks(stale):
        await session.execute(delete(Attachment).where(Attachment.id.in_(part)))
    await session.commit()
    delete_blobs(stale)
    log.info("cleared %d upload(s) that were never sent", len(stale))
    return len(stale)


def _old_files(folder, cutoff: float) -> list:
    """Files in `folder` last modified before `cutoff` (a timestamp). Blocking: called in a worker thread."""
    import os  # noqa: PLC0415

    from pathlib import Path  # noqa: PLC0415

    out = []
    with os.scandir(folder) as entries:
        for entry in entries:
            try:
                if entry.is_file(follow_symlinks=False) and entry.stat().st_mtime < cutoff:
                    out.append(Path(entry.path))
            except OSError:  # vanished between listing and stat, or unreadable: not ours to worry about
                continue
    return out


async def purge_orphan_blobs(session: AsyncSession, now: datetime, grace: timedelta = timedelta(minutes=55)) -> int:
    """v8.0 (SECURITY-AUDIT.md H2) — delete files in the attachments folder that no `Attachment` row points at.

    The reconciliation half of the deletion promise on /legal/delete-account. Blobs are deleted after the commit
    that removes their rows, so any failure there (a locked file on Windows, a crash, a restart) strands bytes that
    nothing can find by id again. Walking the folder is the only way back.

    `grace` is what keeps this safe: POST /api/attachments writes the file after flushing the row but before
    committing it, so a file seconds old with no visible row is an upload in flight, not an orphan. Only files
    whose last modification is older than the grace period are considered."""
    folder = settings.attachments_dir
    if not folder.is_dir():
        return 0
    # Night 3 (DO1): the folder walk is one stat() per file — 0.58 s for 100 000 blobs, measured — and it used to run
    # on the event loop, freezing every request and socket of the server for that long on every sweep. It runs in a
    # worker thread now, and sweep_once runs this pass every ORPHAN_SWEEP_EVERY instead of every 30 s.
    candidates = await asyncio.to_thread(_old_files, folder, (now - grace).timestamp())
    if not candidates:
        return 0
    removed = 0
    for part in _chunks(candidates, 500):
        names = [p.name for p in part]
        known = {a for (a,) in (await session.execute(select(Attachment.id).where(Attachment.id.in_(names)))).all()}
        for path in part:
            if path.name in known:
                continue
            try:
                path.unlink(missing_ok=True)
                removed += 1
            except OSError as exc:
                log.warning("orphan blob %s could not be deleted: %s", path.name, exc.__class__.__name__)
    if removed:
        log.info("collected %d orphaned attachment blob(s) with no database row", removed)
    return removed


# ---- hard deletes (disappearing, SOS, cancelled scheduled messages) ---------------------------------------

async def hard_delete_direct(session: AsyncSession, msgs: list[Message]) -> tuple[list[str], list[tuple[str, str]]]:
    """Deletes 1:1 messages for good: rows, envelopes, attachment rows; clears pins pointing at them.
    Returns (attachment ids whose blobs to delete after commit, chats whose pin was cleared as (a, b) pairs)."""
    ids = [m.id for m in msgs]
    att_ids = [m.attachment_id for m in msgs if m.attachment_id]
    cleared: list[tuple[str, str]] = []
    for part in _chunks(ids):
        await session.execute(delete(Envelope).where(Envelope.message_id.in_(part)))
        await session.execute(delete(Message).where(Message.id.in_(part)))
        for c in (await session.execute(select(Connection).where(Connection.pinned_message_id.in_(part)))).scalars():
            c.pinned_message_id = None
            cleared.append((c.user_low, c.user_high))
        for u in (await session.execute(select(User).where(User.self_pinned_message_id.in_(part)))).scalars():
            u.self_pinned_message_id = None
            cleared.append((u.id, u.id))
    for part in _chunks(att_ids):
        await session.execute(delete(Attachment).where(Attachment.id.in_(part)))
    return att_ids, cleared


async def hard_delete_group(session: AsyncSession, msgs: list[GroupMessage]) -> tuple[list[str], list[str]]:
    """Same for group messages. Returns (attachment ids, group ids whose pin was cleared)."""
    ids = [m.id for m in msgs]
    att_ids = [m.attachment_id for m in msgs if m.attachment_id]
    cleared: list[str] = []
    for part in _chunks(ids):
        await session.execute(delete(Envelope).where(Envelope.group_message_id.in_(part)))
        await session.execute(delete(GroupMessage).where(GroupMessage.id.in_(part)))
        for g in (await session.execute(select(Group).where(Group.pinned_message_id.in_(part)))).scalars():
            g.pinned_message_id = None
            cleared.append(g.id)
    if att_ids:
        avatars = {a for (a,) in (await session.execute(select(Group.avatar_id).where(Group.avatar_id.is_not(None)))).all()}
        att_ids = [a for a in att_ids if a not in avatars]
        for part in _chunks(att_ids):
            await session.execute(delete(Attachment).where(Attachment.id.in_(part)))
    return att_ids, cleared


async def member_ids(session: AsyncSession, group_id: str) -> list[str]:
    return [r for (r,) in (await session.execute(select(GroupMember.user_id).where(GroupMember.group_id == group_id))).all()]


async def announce_pin(session: AsyncSession, *, pair: tuple[str, str] | None = None, group_id: str | None = None,
                       message_id: int | None, by: str | None) -> None:
    """{"type":"pinned","with"|"group_id","message_id"|null,"by"} — `with` is the other person, per recipient."""
    if pair:
        a, b = pair
        await hub.send(a, {"type": "pinned", "with": b, "message_id": message_id, "by": by})
        if b != a:
            await hub.send(b, {"type": "pinned", "with": a, "message_id": message_id, "by": by})
    elif group_id:
        await hub.send_many(await member_ids(session, group_id), {"type": "pinned", "group_id": group_id, "message_id": message_id, "by": by})


# ---- scheduled delivery -------------------------------------------------------------------------------

async def deliver_direct(session: AsyncSession, msg_id: int, now: datetime | None = None) -> Message | None:
    """Delivers a scheduled 1:1 message exactly like a new one: created_at = now, the chat's disappearing timer
    applied, `message` events to every device of both people. Claimed with a conditional UPDATE, so the sweeper and
    "Send now" can never deliver it twice. If the sender may no longer message the recipient (connection ended,
    blocked, permission withdrawn) it is dropped instead and the sender gets `deleted`."""
    from .routers.messages import push_direct  # noqa: PLC0415

    now = now or utcnow()
    msg = await session.get(Message, msg_id, populate_existing=True)
    if not msg or msg.deliver_at is None:
        return None
    if msg.sender_id != msg.recipient_id:
        try:
            await require_allowed(session, msg.sender_id, msg.recipient_id, KIND_PERMISSION.get(msg.kind, "allow_messages"))
        except HTTPException:
            sender, recipient = msg.sender_id, msg.recipient_id
            blobs, _ = await hard_delete_direct(session, [msg])
            await session.commit()
            delete_blobs(blobs)
            await hub.send(sender, {"type": "deleted", "id": msg_id, "sender_id": sender, "recipient_id": recipient})
            return None
    seconds = row_disappearing(await pair_row(session, msg.sender_id, msg.recipient_id))
    claim = await session.execute(
        update(Message).where(Message.id == msg_id, Message.deliver_at.is_not(None))
        .values(deliver_at=None, created_at=now, expires_at=expiry(seconds, now))
    )
    if claim.rowcount != 1:
        await session.rollback()
        return None
    await session.commit()
    msg = await session.get(Message, msg_id, populate_existing=True)
    await push_direct(session, msg)
    return msg


async def deliver_group(session: AsyncSession, msg_id: int, now: datetime | None = None) -> GroupMessage | None:
    """Group version: the sender must still be a member (an admin, for a community's announcement chat)."""
    from .routers.groups import push_group  # noqa: PLC0415

    now = now or utcnow()
    msg = await session.get(GroupMessage, msg_id, populate_existing=True)
    if not msg or msg.deliver_at is None:
        return None
    g = await session.get(Group, msg.group_id)
    m = (await session.execute(select(GroupMember).where(GroupMember.group_id == msg.group_id, GroupMember.user_id == msg.sender_id))).scalar_one_or_none() if g else None
    if not g or not m or (g.kind == "community" and m.role != "admin"):
        sender, group_id = msg.sender_id, msg.group_id
        blobs, _ = await hard_delete_group(session, [msg])
        await session.commit()
        delete_blobs(blobs)
        if sender:
            await hub.send(sender, {"type": "group_deleted", "group_id": group_id, "id": msg_id})
        return None
    claim = await session.execute(
        update(GroupMessage).where(GroupMessage.id == msg_id, GroupMessage.deliver_at.is_not(None))
        .values(deliver_at=None, created_at=now, expires_at=expiry(g.disappearing_seconds or 0, now))
    )
    if claim.rowcount != 1:
        await session.rollback()
        return None
    await session.commit()
    msg = await session.get(GroupMessage, msg_id, populate_existing=True)
    await push_group(session, msg)
    return msg


# ---- disappearing messages ----------------------------------------------------------------------------

async def expire_due(session: AsyncSession, now: datetime) -> tuple[int, int]:
    """Deletes every message past its expires_at and tells both sides / the group:
    {"type":"expired","ids":[…],"with":user_id} and {"type":"group_expired","group_id","ids":[…]}."""
    direct = list((await session.execute(select(Message).where(Message.expires_at.is_not(None), Message.expires_at <= now))).scalars())
    group = list((await session.execute(select(GroupMessage).where(GroupMessage.expires_at.is_not(None), GroupMessage.expires_at <= now))).scalars())
    if not direct and not group:
        return 0, 0
    by_pair: dict[tuple[str, str], list[int]] = defaultdict(list)
    for m in direct:
        by_pair[(m.sender_id, m.recipient_id) if m.sender_id < m.recipient_id else (m.recipient_id, m.sender_id)].append(m.id)
    by_group: dict[str, list[int]] = defaultdict(list)
    for m in group:
        by_group[m.group_id].append(m.id)
    blobs1, pairs = await hard_delete_direct(session, direct) if direct else ([], [])
    blobs2, groups = await hard_delete_group(session, group) if group else ([], [])
    await session.commit()
    delete_blobs(blobs1 + blobs2)
    for (a, b), ids in by_pair.items():
        ids.sort()
        await hub.send(a, {"type": "expired", "ids": ids, "with": b})
        if b != a:
            await hub.send(b, {"type": "expired", "ids": ids, "with": a})
    for gid, ids in by_group.items():
        ids.sort()
        await hub.send_many(await member_ids(session, gid), {"type": "group_expired", "group_id": gid, "ids": ids})
    for pair in dict.fromkeys(pairs):
        await announce_pin(session, pair=pair, message_id=None, by=None)
    for gid in dict.fromkeys(groups):
        await announce_pin(session, group_id=gid, message_id=None, by=None)
    return len(direct), len(group)


# ---- emergency wipe (SOS) -----------------------------------------------------------------------------

def sos_warn_window(after_seconds: int) -> timedelta:
    """Warn when 24 h are left, or 25 % of the period for the 1-day setting."""
    return timedelta(seconds=after_seconds // 4) if after_seconds <= 86400 else timedelta(hours=24)


def sos_wipe_at(user: User) -> datetime | None:
    if not user.sos_after_seconds or not user.last_sent_at:
        return None
    return as_utc(user.last_sent_at) + timedelta(seconds=user.sos_after_seconds)


async def wipe_user(session: AsyncSession, user: User, now: datetime | None = None) -> dict:
    """§5: deletes every 1:1 message the user sent or received, every group message they sent (scheduled ones
    included), every envelope addressed to their devices, their chat uploads and blobs, pins pointing at any of
    it; revokes their linked browsers, deactivates the phone's keys and bumps the phone's token version. Account,
    profile (photo, ID photo) and connections stay. Then: `sos_wiped` to their sockets, `contacts_changed` /
    `groups_changed` to everyone affected. Irreversible."""
    now = now or utcnow()
    uid = user.id
    direct = list((await session.execute(select(Message).where((Message.sender_id == uid) | (Message.recipient_id == uid)))).scalars())
    group = list((await session.execute(select(GroupMessage).where(GroupMessage.sender_id == uid))).scalars())
    partners = {m.recipient_id if m.sender_id == uid else m.sender_id for m in direct} - {uid}
    touched_groups = {m.group_id for m in group}
    blobs1, pairs = await hard_delete_direct(session, direct) if direct else ([], [])
    blobs2, pinned_groups = await hard_delete_group(session, group) if group else ([], [])
    device_ids = [d for (d,) in (await session.execute(select(Device.id).where(Device.user_id == uid))).all()] + [uid]
    for part in _chunks(device_ids):
        await session.execute(delete(Envelope).where(Envelope.device_id.in_(part)))
    # leftover chat uploads (sent, never sent, or meant for them), but never a group photo
    avatars = {a for (a,) in (await session.execute(select(Group.avatar_id).where(Group.avatar_id.is_not(None)))).all()}
    leftovers = [
        a for (a,) in (await session.execute(
            select(Attachment.id).where(
                Attachment.purpose.in_(("message", "group")),
                (Attachment.owner_id == uid) | ((Attachment.recipient_id == uid) & (Attachment.purpose == "message")),
            )
        )).all() if a not in avatars
    ]
    for part in _chunks(leftovers):
        await session.execute(update(Message).where(Message.attachment_id.in_(part)).values(attachment_id=None))
        await session.execute(update(GroupMessage).where(GroupMessage.attachment_id.in_(part)).values(attachment_id=None))
        await session.execute(delete(Attachment).where(Attachment.id.in_(part)))
    # sign everything out: linked browsers revoked, the phone's keys dropped from bundles, phone tokens dead
    await session.execute(
        update(Device).where(Device.user_id == uid, Device.kind != "phone", Device.revoked_at.is_(None))
        .values(revoked_at=now, token_version=Device.token_version + 1, active=False)
    )
    await session.execute(update(Device).where(Device.user_id == uid, Device.kind == "phone").values(active=False, token_version=Device.token_version + 1))
    await session.execute(update(Device).where(Device.user_id == uid).values(push_token=None, voip_token=None, push_platform=None))  # v5.2
    user.token_version = (user.token_version or 0) + 1
    user.sos_wiped_at = now
    user.last_sent_at = now  # the clock starts again (the setting itself stays as it was)
    user.sos_warned_at = None
    await session.commit()
    delete_blobs(blobs1 + blobs2 + leftovers)

    await hub.send(uid, {"type": "sos_wiped"})
    await hub.close_user(uid)
    affected = partners | set(await contact_ids(session, uid))
    await hub.send_many(affected, {"type": "contacts_changed"})
    group_members: set[str] = set()
    for gid in touched_groups:
        group_members |= set(await member_ids(session, gid))
    await hub.send_many(group_members - {uid}, {"type": "groups_changed"})
    for pair in dict.fromkeys(pairs):
        await announce_pin(session, pair=pair, message_id=None, by=None)
    for gid in dict.fromkeys(pinned_groups):
        await announce_pin(session, group_id=gid, message_id=None, by=None)
    log.info("emergency wipe ran for %s: %d direct, %d group messages", uid, len(direct), len(group))
    return {"direct": len(direct), "group": len(group)}


async def sos_due(session: AsyncSession, now: datetime) -> tuple[int, int]:
    """Warn ({"type":"sos_warning","wipe_at"}) once per period, then wipe when the time is up."""
    warned = wiped = 0
    users = list((await session.execute(select(User).where(User.sos_after_seconds > 0))).scalars())
    for u in users:
        if not u.last_sent_at:  # turned on before any send: the clock starts now
            u.last_sent_at = now
            await session.commit()
            continue
        wipe_at = sos_wipe_at(u)
        if now >= wipe_at:
            await wipe_user(session, u, now)
            wiped += 1
        elif u.sos_warned_at is None and now >= wipe_at - sos_warn_window(u.sos_after_seconds):
            u.sos_warned_at = now
            await session.commit()
            await hub.send(u.id, {"type": "sos_warning", "wipe_at": wipe_at.isoformat()})
            warned += 1
    return warned, wiped


# ---- v5.2 suspended accounts --------------------------------------------------------------------------

async def close_suspended(session: AsyncSession) -> int:
    """The operator bans from a separate process (python -m app.tools.reports), which can't reach this server's
    sockets: each sweep closes the open sockets of suspended accounts (every HTTP request of theirs is refused at once)."""
    online = list(hub.online_user_ids())  # night 3 (DO2): people with a socket on ANY worker; close_user reaches all
    if not online:
        return 0
    banned = []
    for part in _chunks(online):
        banned += [u for (u,) in (await session.execute(select(User.id).where(User.id.in_(part), User.banned_at.is_not(None)))).all()]
    for uid in banned:
        await hub.send(uid, {"type": "suspended"})
        await hub.close_user(uid, code=4403)
    return len(banned)


# ---- night 2: calls left ringing by a restart ------------------------------------------------------------

async def end_stale_calls(session: AsyncSession, now: datetime) -> int:
    """A ringing call is ended after RING_SECONDS by a task in the server process (routers/calls.py
    `_ring_timeout`); a restart loses that task and the call would ring in the database for ever, blocking both
    people ("You're already in a call."). Ended here as the task would have: missed, both told."""
    from .models import Call  # noqa: PLC0415
    from .routers.calls import RING_SECONDS, _notify  # noqa: PLC0415

    cutoff = now - timedelta(seconds=RING_SECONDS + SWEEP_SECONDS)
    stale = list((await session.execute(select(Call).where(Call.status == "ringing", Call.created_at < cutoff))).scalars())
    for c in stale:
        c.status, c.ended_at = "missed", now
    if stale:
        await session.commit()
        for c in stale:
            await _notify(c, "ended")
    return len(stale)


# Wave 3: a "connected" call is ended once neither person has had a live socket, nor made a single request, for this
# long. There is no call heartbeat, so without it a call whose two apps both crashed stayed "connected" for ever and
# both people got "You're already in a call." A real call always has at least one app connected or talking to us.
ABANDON_SECONDS = 180
_nobody_since: dict[str, datetime] = {}  # call id -> first sweep that found neither person online


async def end_abandoned_calls(session: AsyncSession, now: datetime) -> int:
    from sqlalchemy import func  # noqa: PLC0415

    from .models import Call  # noqa: PLC0415
    from .routers.calls import _notify  # noqa: PLC0415

    window = timedelta(seconds=ABANDON_SECONDS)
    calls = list((await session.execute(select(Call).where(Call.status == "connected"))).scalars())
    live = {c.id for c in calls}
    for cid in [k for k in _nobody_since if k not in live]:
        del _nobody_since[cid]
    ended = []
    for c in calls:
        if hub.is_online(c.caller_id) or hub.is_online(c.callee_id):
            _nobody_since.pop(c.id, None)
            continue
        first = _nobody_since.setdefault(c.id, now)
        if now - first < window:
            continue
        seen = (await session.execute(
            select(func.max(Device.last_seen)).where(Device.user_id.in_([c.caller_id, c.callee_id]))
        )).scalar_one_or_none()
        if seen is not None and now - as_utc(seen) < window:
            continue
        c.status, c.ended_at = "ended", now
        ended.append(c)
    if ended:
        await session.commit()
        for c in ended:
            _nobody_since.pop(c.id, None)
            await _notify(c, "ended")
    return len(ended)


# ---- the sweeper ---------------------------------------------------------------------------------------

_sweep_lock = asyncio.Lock()


async def sweep_once(now: datetime | None = None) -> dict:
    """One pass: deliver due scheduled messages, delete expired ones, run SOS warnings / wipes."""
    now = to_utc(now) if now else utcnow()
    stats = {"delivered": 0, "group_delivered": 0, "expired": 0, "group_expired": 0, "sos_warned": 0, "sos_wiped": 0,
             "suspended": 0, "unsent_uploads": 0, "orphan_blobs": 0}
    async with _sweep_lock:
        async with SessionLocal() as session:
            due = [i for (i,) in (await session.execute(select(Message.id).where(Message.deliver_at.is_not(None), Message.deliver_at <= now).order_by(Message.deliver_at, Message.id))).all()]
            for msg_id in due:
                if await deliver_direct(session, msg_id, now):
                    stats["delivered"] += 1
            due = [i for (i,) in (await session.execute(select(GroupMessage.id).where(GroupMessage.deliver_at.is_not(None), GroupMessage.deliver_at <= now).order_by(GroupMessage.deliver_at, GroupMessage.id))).all()]
            for msg_id in due:
                if await deliver_group(session, msg_id, now):
                    stats["group_delivered"] += 1
            stats["expired"], stats["group_expired"] = await expire_due(session, now)
            stats["sos_warned"], stats["sos_wiped"] = await sos_due(session, now)
            stats["suspended"] = await close_suspended(session)
            stats["stale_calls"] = await end_stale_calls(session, now)
            stats["abandoned_calls"] = await end_abandoned_calls(session, now)
            # v8.0 (SECURITY-AUDIT.md H2): collect blobs whose rows are gone — a failed unlink after a deletion,
            # or a crash between the commit and the unlink. Nothing else can ever find them.
            stats["unsent_uploads"] = await purge_unsent_uploads(session, now)
            stats["orphan_blobs"] = await _orphan_pass(session, now)  # purge_orphan_blobs, every ORPHAN_SWEEP_EVERY
            from .routers.verify import purge as verify_purge  # noqa: PLC0415  (v6.0: review images <= 7 days)

            stats["verify"] = await verify_purge(session, now)
            from .routers.devices import purge_link_requests  # noqa: PLC0415  (night 5, N5-A1-7)

            stats["link_requests"] = await purge_link_requests(session, now)
    return stats


# Night 3 (DO1): the orphan-blob pass walks the whole attachments folder, so it runs every 5 minutes, not every 30 s.
# Orphans are still collected within the hour the delete-account page promises: the grace period is 55 minutes
# (it only has to cover the milliseconds between an upload writing its file and committing its row), so 55 min plus
# at most one 5-minute interval keeps "within the hour" true.
ORPHAN_SWEEP_EVERY = timedelta(minutes=5)
_last_orphan_pass: datetime | None = None


async def _orphan_pass(session: AsyncSession, now: datetime) -> int:
    """purge_orphan_blobs, at most once per ORPHAN_SWEEP_EVERY of sweep time (`now`, so tests that pass their own
    time stay deterministic). A clock that went backwards runs it again rather than never."""
    global _last_orphan_pass
    last = _last_orphan_pass
    if last is not None and timedelta(0) <= now - last < ORPHAN_SWEEP_EVERY:
        return 0
    _last_orphan_pass = now
    return await purge_orphan_blobs(session, now)


# v8.0: when the last sweep FINISHED without an error (time.monotonic()), for GET /api/health — the owner can see a
# sweeper that has died or keeps failing without reading the logs. None until the first pass completes.
last_sweep_ok: float | None = None


async def run_sweeper(interval: float = SWEEP_SECONDS) -> None:
    """Started in the app lifespan; a failing pass is logged and the next one runs as usual."""
    global last_sweep_ok
    import time  # noqa: PLC0415

    from . import metrics, scale  # noqa: PLC0415

    while True:
        t0 = time.monotonic()
        try:
            # Night 3 (DO2): with several replicas only the holder of the "sweeper" lease sweeps (always this process
            # when there is one). A follower still counts as healthy: the lease passes to it within 3 intervals if
            # the leader dies.
            if await scale.lead("sweeper", interval * 3):
                await sweep_once()
                metrics.sweep_finished(True, time.monotonic() - t0)  # night 3 (DO4)
            last_sweep_ok = time.monotonic()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("sweeper pass failed")
            metrics.sweep_finished(False, time.monotonic() - t0)
        await asyncio.sleep(interval)
