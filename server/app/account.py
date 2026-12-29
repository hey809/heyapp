"""v5.2 account deletion (App Store guideline 5.1.1(v)): DELETE /api/me {"confirm":"DELETE"}.

Deletes the user and everything about them, reusing the hard-delete helpers of the emergency wipe (app/lifecycle.py):
  - every 1:1 message they sent or received (scheduled ones too), with envelopes, attachment rows and blobs;
  - every group message they sent (scheduled too), and every envelope addressed to one of their devices;
  - every upload they own or that was meant for them (chat files, profile photo, ID photo);
  - group / community memberships: if they were the only admin, the longest-standing member becomes admin; groups they
    created are handed to that admin; a group or community left without members is deleted with all its messages
    and files (a deleted community's groups stay, as standalone groups);
  - connections (with pair aliases and per-contact permissions), connection requests, blocks in both directions;
  - calls (a call still ringing or connected is ended first), devices with their push tokens, link requests, codes;
  - Fun Room presence;
  - v6.0 verification data: the encrypted face template, the ID check result (name on the ID, document type, scores),
    the consent record, and any encrypted ID images still waiting for operator review.
Reports: reports ABOUT them are kept for the operator; reports they FILED are kept with the reporter removed
(`reporter_id` = NULL), so evidence about someone else isn't lost when the reporter leaves.
Then: `account_deleted` to their own sockets, which are closed; `contacts_changed`, `requests_changed`, `groups_changed`
and call `ended` events to the people affected. Irreversible: signing up again with the same number is a new account."""

import logging

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .db import utcnow
from .lifecycle import _chunks, announce_pin, delete_blobs, hard_delete_direct, hard_delete_group
from .models import (
    Attachment,
    Block,
    Call,
    Connection,
    ConnPolicy,
    ConnRequest,
    Device,
    Envelope,
    Group,
    GroupMember,
    GroupMessage,
    LinkRequest,
    Message,
    OtpCode,
    PrekeyMark,
    Report,
    User,
)
from .realtime import hub
from .world import world

log = logging.getLogger("hey.account")


async def _delete_group(session: AsyncSession, g: Group) -> list[str]:
    """A group with no members left: all its messages, files and its photo go; returns blob ids to delete."""
    msgs = list((await session.execute(select(GroupMessage).where(GroupMessage.group_id == g.id))).scalars())
    blobs, _ = await hard_delete_group(session, msgs) if msgs else ([], [])
    rest = [a for (a,) in (await session.execute(select(Attachment.id).where(Attachment.group_id == g.id))).all()]
    if g.avatar_id and g.avatar_id not in rest:
        rest.append(g.avatar_id)
    for part in _chunks(rest):
        await session.execute(delete(Attachment).where(Attachment.id.in_(part)))
    await session.execute(delete(GroupMember).where(GroupMember.group_id == g.id))
    await session.execute(update(Group).where(Group.parent_id == g.id).values(parent_id=None))
    await session.execute(delete(Group).where(Group.id == g.id))
    return blobs + rest


async def delete_account(session: AsyncSession, user: User) -> dict:
    from .routers.calls import ACTIVE, _notify  # noqa: PLC0415

    uid = user.id
    now = utcnow()

    # ---- who has to hear about it ----
    conns = list((await session.execute(select(Connection).where(or_(Connection.user_low == uid, Connection.user_high == uid)))).scalars())
    contacts = {c.user_high if c.user_low == uid else c.user_low for c in conns}
    reqs = list((await session.execute(select(ConnRequest).where(or_(ConnRequest.from_id == uid, ConnRequest.to_id == uid)))).scalars())
    requesters = {r.to_id if r.from_id == uid else r.from_id for r in reqs if r.status == "pending"}
    blockers = {b for (b,) in (await session.execute(select(Block.owner_id).where(Block.blocked_id == uid))).all()}

    # ---- calls: end what is still going, then forget them all ----
    live_calls = list((await session.execute(
        select(Call).where(Call.status.in_(ACTIVE), or_(Call.caller_id == uid, Call.callee_id == uid))
    )).scalars())
    for c in live_calls:
        c.status, c.ended_at = ("missed" if c.status == "ringing" else "ended"), now
    await session.flush()
    calls_deleted = (await session.execute(delete(Call).where(or_(Call.caller_id == uid, Call.callee_id == uid)))).rowcount

    # ---- messages (both directions), their group messages, envelopes for their devices ----
    direct = list((await session.execute(select(Message).where(or_(Message.sender_id == uid, Message.recipient_id == uid)))).scalars())
    partners = {m.recipient_id if m.sender_id == uid else m.sender_id for m in direct} - {uid}
    group_msgs = list((await session.execute(select(GroupMessage).where(GroupMessage.sender_id == uid))).scalars())
    blobs, pairs = await hard_delete_direct(session, direct) if direct else ([], [])
    gblobs, pinned_groups = await hard_delete_group(session, group_msgs) if group_msgs else ([], [])
    blobs += gblobs
    device_ids = [d for (d,) in (await session.execute(select(Device.id).where(Device.user_id == uid))).all()]
    for part in _chunks(list({*device_ids, uid})):
        await session.execute(delete(Envelope).where(Envelope.device_id.in_(part)))

    # ---- groups and communities ----
    member_of = [g for (g,) in (await session.execute(select(GroupMember.group_id).where(GroupMember.user_id == uid))).all()]
    created = [g for (g,) in (await session.execute(select(Group.id).where(Group.created_by == uid))).all()]
    await session.execute(delete(GroupMember).where(GroupMember.user_id == uid))
    await session.flush()
    groups_deleted = 0
    tell_groups: set[str] = set()
    for gid in dict.fromkeys(member_of + created):
        g = await session.get(Group, gid)
        if g is None:
            continue
        left = list((await session.execute(
            select(GroupMember).where(GroupMember.group_id == gid).order_by(GroupMember.joined_at, GroupMember.id)
        )).scalars())
        if not left:
            blobs += await _delete_group(session, g)
            groups_deleted += 1
            continue
        admins = [m for m in left if m.role == "admin"]
        if not admins:
            left[0].role = "admin"  # the longest-standing member
            admins = [left[0]]
        if g.created_by == uid:
            g.created_by = admins[0].user_id
        if g.avatar_id:  # a group photo they uploaded stays with the group
            await session.execute(
                update(Attachment).where(Attachment.id == g.avatar_id, Attachment.owner_id == uid)
                .values(owner_id=g.created_by, recipient_id=g.created_by)
            )
        if gid in member_of:
            session.add(GroupMessage(group_id=gid, sender_id=None, kind="system", text="A member left"))
        tell_groups.update(m.user_id for m in left)

    # ---- every other upload they own or that was meant for them (chat files, profile photo, ID photo) ----
    leftovers = [a for (a,) in (await session.execute(
        select(Attachment.id).where(or_(Attachment.owner_id == uid, Attachment.recipient_id == uid))
    )).all()]
    for part in _chunks(leftovers):
        await session.execute(update(Message).where(Message.attachment_id.in_(part)).values(attachment_id=None))
        await session.execute(update(GroupMessage).where(GroupMessage.attachment_id.in_(part)).values(attachment_id=None))
        await session.execute(delete(Attachment).where(Attachment.id.in_(part)))
    blobs += leftovers
    for att_id in (user.avatar_id, user.id_photo_id):
        if att_id:
            blobs.append(att_id)

    # ---- connections, permissions, requests, blocks ----
    conn_ids = [c.id for c in conns]
    for part in _chunks(conn_ids):
        await session.execute(delete(ConnPolicy).where(ConnPolicy.connection_id.in_(part)))
    await session.execute(delete(ConnPolicy).where(ConnPolicy.owner_id == uid))
    for part in _chunks(conn_ids):
        await session.execute(delete(Connection).where(Connection.id.in_(part)))
    await session.execute(delete(ConnRequest).where(or_(ConnRequest.from_id == uid, ConnRequest.to_id == uid)))
    await session.execute(delete(Block).where(or_(Block.owner_id == uid, Block.blocked_id == uid)))

    # ---- devices (and their push tokens), link requests, sign-in codes ----
    for part in _chunks(device_ids):
        await session.execute(delete(LinkRequest).where(LinkRequest.device_id.in_(part)))
    await session.execute(delete(PrekeyMark).where(PrekeyMark.device_id == uid))  # night 5: a phone's id is its user's id
    await session.execute(delete(Device).where(Device.user_id == uid))
    await session.execute(delete(OtpCode).where(OtpCode.phone == user.phone))

    # ---- reports: keep the ones about them, anonymise the ones they filed ----
    await session.execute(update(Report).where(Report.reporter_id == uid).values(reporter_id=None))

    # ---- v6.0 verification: encrypted face template, ID result, consent, review images ----
    from .routers.verify import forget_user  # noqa: PLC0415

    await forget_user(session, uid)

    await session.delete(user)
    await session.commit()
    # v8.0 (SECURITY-AUDIT.md H2): the rows are gone, so a blob missed here cannot be found by id ever again.
    # delete_blobs now attempts every one and hands back what it could not remove; the sweeper's
    # `purge_orphan_blobs` pass collects those from the folder on its next run.
    stranded = delete_blobs(dict.fromkeys(blobs))
    if stranded:
        log.warning("account %s deleted, but %d blob(s) could not be removed yet; the sweeper will collect them",
                    uid, len(stranded))

    # ---- tell everyone ----
    await hub.send(uid, {"type": "account_deleted"})
    await hub.close_user(uid)
    for gid in await world.remove_everywhere(uid):
        await hub.send_many(world.user_ids(gid), {"type": "world_leave", "group_id": gid, "user_id": uid})
    for c in live_calls:
        await _notify(c, "ended")
    await hub.send_many((contacts | partners | blockers) - {uid}, {"type": "contacts_changed"})
    await hub.send_many(requesters - {uid}, {"type": "requests_changed"})
    await hub.send_many(tell_groups - {uid}, {"type": "groups_changed"})
    for p in dict.fromkeys(pairs):
        if uid not in p:
            await announce_pin(session, pair=p, message_id=None, by=None)
    for gid in dict.fromkeys(pinned_groups):
        if await session.get(Group, gid):
            await announce_pin(session, group_id=gid, message_id=None, by=None)
    log.info("account deleted: %d direct, %d group messages, %d groups removed, %d blob(s) awaiting the sweeper",
             len(direct), len(group_msgs), groups_deleted, len(stranded))
    return {"direct": len(direct), "group": len(group_msgs), "groups_deleted": groups_deleted, "calls": calls_deleted,
            "blobs_pending": len(stranded)}
