"""Groups and communities (WhatsApp-style). A community is a group of groups: members of the community
see its groups and can join them; the community itself also has an announcement chat."""

import hashlib
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Path, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import push
from ..db import as_utc, get_session, utcnow
from ..e2ee import active_devices, bundles_for, check_envelopes
from ..lifecycle import announce_pin, check_deliver_at, deliver_group, delete_blobs, expiry, hard_delete_group
from ..models import Attachment, Device, Envelope, Group, GroupMember, GroupMessage, Meta, User
from ..photos import clean_photo, guard_group_photo, photo_limit, replace_group_photo
from ..realtime import hub
from ..schemas import INT32_MAX, BundleOut, clean_text, GroupIn, GroupMemberOut, GroupMessageIn, GroupMessageOut, GroupOut, GroupPatch, MembersIn, PinOut, WorldUserOut
from ..security import current_device, current_user, sending_device
from ..services import _visible as privacy_visible, blocked_ids, contact_ids, envelope_out, envelopes_for_device, group_summaries, is_connected, touch_sent
from ..world import world
from .attachments import ENCRYPTED, PHOTO_HEADERS, PHOTO_TYPES_TEXT, blob_path, delete_blob, photo_type, served_photo_type

router = APIRouter(prefix="/api/groups", tags=["groups"])

# v8.0 — the cap docs/PROTOCOL.md §2 has always promised ("one AEAD per device is fine (group cap: 50 members)").
# Every message to a group carries one envelope per device of every member and a message is refused past 500
# envelopes, so an uncapped group did not fail when it was built: it failed later, as a group nobody could write to.
# Applies to communities as well, whose announcement chat fans out the same way. Read at call time (tests lower it).
GROUP_MAX_MEMBERS = 50


def _too_many(kind: str) -> HTTPException:
    noun = "A community" if kind == "community" else "A group"
    return HTTPException(status.HTTP_400_BAD_REQUEST, f"{noun} can have up to {GROUP_MAX_MEMBERS} members.")


async def _room_for(session: AsyncSession, g: Group, adding: int) -> None:
    """400 unless `adding` more people fit in `g` under GROUP_MAX_MEMBERS.

    The group row is locked first (SELECT … FOR UPDATE on PostgreSQL; SQLite has no row locks but serialises
    writers), so two admins adding people at the same moment cannot both pass the count and overshoot together.
    The lock is held until the caller commits."""
    if adding <= 0:
        return
    # A no-op UPDATE of the group row, not SELECT ... FOR UPDATE: it row-locks on PostgreSQL just the same, and on
    # SQLite (no row locks) it is the first write of the transaction, which takes the database write lock before
    # the count below. A plain SELECT took nothing on SQLite, so two concurrent adds both counted 49 and both went
    # in; that only appeared to work while every request happened to write device.last_seen first.
    await session.execute(
        update(Group).where(Group.id == g.id).values(id=Group.id).execution_options(synchronize_session=False)
    )
    count = (await session.execute(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == g.id))).scalar_one()
    if count + adding > GROUP_MAX_MEMBERS:
        left = max(0, GROUP_MAX_MEMBERS - count)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"{'A community' if g.kind == 'community' else 'A group'} can have up to {GROUP_MAX_MEMBERS} members"
            + (f", and there is room for {left} more." if left else ", and this one is full."),
        )


# ---- helpers ------------------------------------------------------------------------------------

async def _member(session: AsyncSession, group_id: str, user_id: str) -> GroupMember | None:
    return (await session.execute(select(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id))).scalar_one_or_none()


async def _member_ids(session: AsyncSession, group_id: str) -> list[str]:
    return [r for (r,) in (await session.execute(select(GroupMember.user_id).where(GroupMember.group_id == group_id))).all()]


async def _require_member(session: AsyncSession, group_id: str, me: User) -> tuple[Group, GroupMember]:
    g = await session.get(Group, group_id)
    m = await _member(session, group_id, me.id) if g else None
    if not g or not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
    return g, m


async def _require_admin(session: AsyncSession, group_id: str, me: User) -> tuple[Group, GroupMember]:
    g, m = await _require_member(session, group_id, me)
    if m.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can do that.")
    return g, m


def _msg_out(m: GroupMessage, sender: User | None, att: Attachment | None, envelope: Envelope | None = None) -> GroupMessageOut:
    """System messages keep their text (server-made, no user content); user messages carry only the envelope
    addressed to the requesting device."""
    hide = m.deleted_at is not None
    system = m.kind == "system"
    return GroupMessageOut(
        id=m.id, group_id=m.group_id, sender_id=m.sender_id, sender_name=(sender.name if sender else "") if not system else "Hey",
        kind=m.kind, text=m.text if system and not hide else None, envelope=None if hide or system else envelope_out(envelope),
        attachment_id=None if hide else m.attachment_id,
        filename=None if hide or not att else (att.filename or None), size=0 if hide or not att else att.size,
        duration_ms=0 if hide or not att else att.duration_ms, created_at=as_utc(m.created_at), deleted=hide,
        expires_at=as_utc(m.expires_at), scheduled=m.deliver_at is not None, deliver_at=as_utc(m.deliver_at),
    )


def _visible(me_id: str):
    """v5.1: a scheduled group message exists only for its sender until it is delivered."""
    return or_(GroupMessage.deliver_at.is_(None), GroupMessage.sender_id == me_id)


def _before_joining(created_at, deliver_at, m: GroupMember) -> bool:
    """N5-B9-4: a member's view of a group starts when they joined it. Someone added today could list every message
    the group ever had: nothing readable (no envelope is theirs), but who wrote, when, what kind and how big, and
    fetch the sealed files. True for a delivered message from before `m` joined. A scheduled message is its sender's
    own (`_visible`) and is never hidden from them. Checked on rows already loaded: no extra query, no wider scan."""
    return deliver_at is None and as_utc(created_at) < as_utc(m.joined_at)


async def _msgs_out(session: AsyncSession, rows: list[GroupMessage], device_id: str | None = None) -> list[GroupMessageOut]:
    uids = {m.sender_id for m in rows if m.sender_id}
    aids = [m.attachment_id for m in rows if m.attachment_id]
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(uids)))).scalars()} if uids else {}
    atts = {a.id: a for a in (await session.execute(select(Attachment).where(Attachment.id.in_(aids)))).scalars()} if aids else {}
    envs = await envelopes_for_device(session, [m.id for m in rows if m.kind != "system"], device_id, group=True)
    return [
        _msg_out(m, users.get(m.sender_id) if m.sender_id else None, atts.get(m.attachment_id) if m.attachment_id else None, envs.get(m.id))
        for m in rows
    ]


async def _group_out(session: AsyncSession, g: Group, me: User, with_children: bool = True, device_id: str | None = None) -> GroupOut:
    m = await _member(session, g.id, me.id)
    count = (await session.execute(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == g.id))).scalar_one()
    last = None
    unread = 0
    if m:
        last_row = (await session.execute(select(GroupMessage).where(GroupMessage.group_id == g.id, _visible(me.id)).order_by(GroupMessage.id.desc()).limit(1))).scalar_one_or_none()
        if last_row and not _before_joining(last_row.created_at, last_row.deliver_at, m):  # N5-B9-4
            last = (await _msgs_out(session, [last_row], device_id))[0]
        unread = (
            await session.execute(
                select(func.count()).select_from(GroupMessage).where(
                    GroupMessage.group_id == g.id, GroupMessage.id > m.last_read_id, GroupMessage.sender_id != me.id, GroupMessage.deleted_at.is_(None),
                    GroupMessage.deliver_at.is_(None), GroupMessage.created_at >= m.joined_at,  # N5-B9-4
                )
            )
        ).scalar_one()
    children = []
    if with_children and g.kind == "community":
        rows = await session.execute(select(Group).where(Group.parent_id == g.id).order_by(Group.created_at))
        children = [await _group_out(session, c, me, with_children=False, device_id=device_id) for c in rows.scalars()]
    return GroupOut(
        id=g.id, name=g.name, description=g.description or "", kind=g.kind, parent_id=g.parent_id, has_avatar=bool(g.avatar_id),
        created_by=g.created_by, created_at=as_utc(g.created_at), member_count=count, my_role=m.role if m else None,
        unread=unread, last_message=last, groups=children,
        disappearing_seconds=g.disappearing_seconds or 0, pinned_message_id=g.pinned_message_id if m else None,
    )


async def _system(session: AsyncSession, group_id: str, text: str) -> GroupMessage:
    await session.flush()  # N5-B9-4: members added in this request get their joined_at before this line's time
    m = GroupMessage(group_id=group_id, sender_id=None, kind="system", text=text)
    session.add(m)
    await session.flush()
    return m


async def _broadcast(session: AsyncSession, group_id: str, event: dict) -> None:
    await hub.send_many(await _member_ids(session, group_id), event)


async def _broadcast_envelopes(session: AsyncSession, group_id: str, build: Callable[[str | None], dict]) -> None:
    """A per-device event (group_message): every socket of every member gets the copy for its own device."""
    for uid in await _member_ids(session, group_id):
        await hub.send_envelopes(uid, build)


async def _evict_from_room(group_id: str, user_id: str) -> None:
    """Someone who left (or was removed from) the group also leaves its Fun Room."""
    if await world.remove(group_id, user_id):
        await hub.send_many(world.user_ids(group_id), {"type": "world_leave", "group_id": group_id, "user_id": user_id})


# ---- Night 3 (N3-3): a removal sticks ---------------------------------------------------------------------------
# Anyone in a community may join its groups (POST /{id}/join), so an admin's removal of a troll was undone by one
# tap. A removal is now remembered until an admin adds the person back; leaving on your own is not a removal.
# Kept in `meta` (key = a hash of group and person, no ids in clear) until the models get a table of their own;
# see the night-3 report. A stale row (group or account deleted since) only ever refuses a /join nobody can make.
REMOVED_TEXT = "An admin removed you from this group. Ask an admin to add you again."


def _removal_key(group_id: str, user_id: str) -> str:
    return "gremoved:" + hashlib.sha256(f"{group_id}:{user_id}".encode()).hexdigest()[:48]


async def _remember_removal(session: AsyncSession, group_id: str, user_id: str) -> None:
    key = _removal_key(group_id, user_id)
    if await session.get(Meta, key) is None:
        session.add(Meta(key=key, value=""))


async def _forget_removal(session: AsyncSession, group_id: str, user_id: str) -> None:
    row = await session.get(Meta, _removal_key(group_id, user_id))
    if row is not None:
        await session.delete(row)


async def _was_removed(session: AsyncSession, group_id: str, user_id: str) -> bool:
    return await session.get(Meta, _removal_key(group_id, user_id)) is not None


async def _drop_member(session: AsyncSession, g: Group, m: GroupMember) -> bool:
    """Takes `m` out of `g`, keeping the rules leave_group keeps: an empty group is deleted, and a group left
    without an admin gets its longest-standing member as admin. Returns False when the group is gone."""
    await session.delete(m)
    await session.flush()
    left = await _member_ids(session, g.id)
    if not left:
        await session.delete(g)
        return False
    admin = (await session.execute(select(GroupMember).where(GroupMember.group_id == g.id, GroupMember.role == "admin"))).scalars().first()
    if not admin:
        oldest = (await session.execute(select(GroupMember).where(GroupMember.group_id == g.id).order_by(GroupMember.joined_at))).scalars().first()
        if oldest:
            oldest.role = "admin"
    return True


# ---- list / create ------------------------------------------------------------------------------

@router.get("", response_model=list[GroupOut])
async def my_groups(me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """My groups and communities (top level). Groups inside a community are listed under it.
    `last_message.envelope` is the copy for the requesting device."""
    rows = await session.execute(
        select(Group).join(GroupMember, GroupMember.group_id == Group.id).where(GroupMember.user_id == me.id).order_by(Group.created_at.desc())
    )
    groups = list(rows.scalars())
    community_ids = {g.id for g in groups if g.kind == "community"}
    dev_id = device.id if device else None
    top = [g for g in groups if not (g.parent_id and g.parent_id in community_ids)]
    out = await _groups_out(session, top, me, dev_id)
    out.sort(key=lambda x: (x.last_message.id if x.last_message else 0), reverse=True)
    return out


async def _groups_out(session: AsyncSession, groups: list[Group], me: User, device_id: str | None) -> list[GroupOut]:
    """night 3 (DO1): the same GroupOut list as `[await _group_out(g) for g in groups]`, in a fixed number of queries
    (app/services.py group_summaries) instead of 4 + 3 per group and per community child."""
    cids = [g.id for g in groups if g.kind == "community"]
    children: dict[str, list[Group]] = {}
    if cids:
        for c in (await session.execute(select(Group).where(Group.parent_id.in_(cids)).order_by(Group.created_at))).scalars():
            children.setdefault(c.parent_id, []).append(c)
    every = groups + [c for kids in children.values() for c in kids]
    summary = await group_summaries(session, me.id, [g.id for g in every])
    last_out = {m.id: m for m in await _msgs_out(session, [s.last for s in summary.values() if s.last], device_id)}

    def one(g: Group, kids: list[Group]) -> GroupOut:
        s = summary[g.id]
        return GroupOut(
            id=g.id, name=g.name, description=g.description or "", kind=g.kind, parent_id=g.parent_id, has_avatar=bool(g.avatar_id),
            created_by=g.created_by, created_at=as_utc(g.created_at), member_count=s.member_count, my_role=s.member.role if s.member else None,
            unread=s.unread, last_message=last_out.get(s.last.id) if s.last else None, groups=[one(c, []) for c in kids],
            disappearing_seconds=g.disappearing_seconds or 0, pinned_message_id=g.pinned_message_id if s.member else None,
        )

    return [one(g, children.get(g.id, []) if g.kind == "community" else []) for g in groups]


@router.post("", response_model=GroupOut, status_code=201)
async def create_group(body: GroupIn, me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    if not me.profile_complete:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Finish your profile first.")
    parent = None
    if body.parent_id:
        parent = await session.get(Group, body.parent_id)
        pm = await _member(session, body.parent_id, me.id) if parent else None
        if not parent or parent.kind != "community" or not pm:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Community not found.")
        if body.kind == "community":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "A community can't be inside another community.")
    allowed = set(await contact_ids(session, me.id))
    if parent:
        allowed |= set(await _member_ids(session, parent.id))
        # N5-B9-1: a block covers being added to a group, in both directions. A block ends the connection, so only
        # this community path (any member of the community, connection or not) could still reach the person.
        allowed -= await blocked_ids(session, me.id)
    to_add = [uid for uid in dict.fromkeys(body.members) if uid != me.id and uid in allowed]
    if 1 + len(to_add) > GROUP_MAX_MEMBERS:  # v8.0: checked before anything is written — no half-made group
        raise _too_many(body.kind)
    g = Group(name=body.name.strip(), description=body.description.strip(), kind=body.kind, parent_id=body.parent_id, created_by=me.id)
    session.add(g)
    await session.flush()
    session.add(GroupMember(group_id=g.id, user_id=me.id, role="admin"))
    added = []
    for uid in to_add:
        session.add(GroupMember(group_id=g.id, user_id=uid))
        added.append(uid)
    await _system(session, g.id, f"{me.name} created the {'community' if body.kind == 'community' else 'group'} “{g.name}”")
    await session.commit()
    await _broadcast(session, g.id, {"type": "groups_changed"})
    if parent:
        await _broadcast(session, parent.id, {"type": "groups_changed"})
    return await _group_out(session, g, me, device_id=device.id if device else None)


@router.get("/{group_id}", response_model=GroupOut)
async def get_group(group_id: str, me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    g = await session.get(Group, group_id)
    if not g:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
    m = await _member(session, group_id, me.id)
    if not m and not (g.parent_id and await _member(session, g.parent_id, me.id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
    # Night 5 (C1): built like its row in GET /api/groups, in a fixed number of queries. A community used to build
    # every one of its groups with six queries each: 131 statements for a community of 20.
    return (await _groups_out(session, [g], me, device.id if device else None))[0]


@router.patch("/{group_id}", response_model=GroupOut)
async def edit_group(group_id: str, body: GroupPatch, me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    g, _ = await _require_admin(session, group_id, me)
    if body.name is not None:
        g.name = body.name.strip()
    if body.description is not None:
        g.description = body.description.strip()
    timer_changed = body.disappearing_seconds is not None and body.disappearing_seconds != (g.disappearing_seconds or 0)
    if body.disappearing_seconds is not None:
        g.disappearing_seconds = body.disappearing_seconds  # v5.1 §1: admins only (this endpoint is admin-only)
    await session.commit()
    await _broadcast(session, g.id, {"type": "groups_changed"})
    if timer_changed:
        await _broadcast(session, g.id, {"type": "disappearing", "with": None, "group_id": g.id, "seconds": g.disappearing_seconds, "by": me.id})
    return await _group_out(session, g, me, device_id=device.id if device else None)


@router.get("/{group_id}/keys", response_model=list[BundleOut])
async def group_keys(group_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Key bundles of every current member (PROTOCOL.md §3, §5.1), members only. A group message needs one
    envelope per active device listed here."""
    await _require_member(session, group_id, me)
    rows = await session.execute(select(User).join(GroupMember, GroupMember.user_id == User.id).where(GroupMember.group_id == group_id).order_by(GroupMember.joined_at))
    return await bundles_for(session, list(rows.scalars()))


# ---- members ------------------------------------------------------------------------------------

@router.get("/{group_id}/members", response_model=list[GroupMemberOut])
async def members(group_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    g = await session.get(Group, group_id)
    if not g:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
    if not await _member(session, group_id, me.id) and not (g.parent_id and await _member(session, g.parent_id, me.id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
    rows = await session.execute(
        select(GroupMember, User).join(User, User.id == GroupMember.user_id).where(GroupMember.group_id == group_id).order_by(GroupMember.role, User.name)
    )
    # Night 5 (C1): asked once. It was one "are we connected?" query per member: 254 statements for a group of 250.
    connected = set(await contact_ids(session, me.id))
    result = []
    for gm, u in rows.all():
        if u.id == me.id:
            # Always show own data
            result.append(GroupMemberOut(
                id=u.id, name=u.name, username=u.username, headline=u.headline or "",
                verified=u.verified, has_avatar=bool(u.avatar_id), role=gm.role,
                online=hub.is_online(u.id), last_seen=as_utc(u.last_seen),
            ))
        else:
            conn = u.id in connected
            show_photo = privacy_visible(u.profile_photo_visibility, conn)
            show_about = privacy_visible(u.about_visibility, conn)
            show_last_seen = privacy_visible(u.last_seen_visibility, conn)
            result.append(GroupMemberOut(
                id=u.id, name=u.name, username=u.username,
                headline=(u.headline or "") if show_about else "",
                verified=u.verified, has_avatar=bool(u.avatar_id) if show_photo else False,
                role=gm.role, online=hub.is_online(u.id) if show_last_seen else False,
                last_seen=as_utc(u.last_seen) if show_last_seen else None,
            ))
    return result


@router.post("/{group_id}/members", response_model=list[GroupMemberOut])
async def add_members(group_id: str, body: MembersIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Admins add people. You can only add your own connections (or community members, for a group inside a community)."""
    g, _ = await _require_admin(session, group_id, me)
    allowed = set(await contact_ids(session, me.id))
    if g.parent_id:
        allowed |= set(await _member_ids(session, g.parent_id))
    hidden = await blocked_ids(session, me.id) if g.parent_id else set()  # N5-B9-1, as in create_group
    existing = set(await _member_ids(session, group_id))
    wanted = []
    for uid in dict.fromkeys(body.members):
        if uid in existing or uid == me.id:
            continue
        if uid in hidden:  # the same words whoever blocked whom, so the answer does not say which way it is
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't add this person.")
        if uid not in allowed:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can only add your own connections.")
        wanted.append(uid)
    # Night 5 (C1): the people, their removal notes and their rows in three statements. Each was done one person at
    # a time: 92 statements to add 20 people.
    found = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(wanted)))).scalars()} if wanted else {}
    new_users = [found[uid] for uid in wanted if uid in found]  # in the order asked
    # v8.0: all or nothing. Filling the group to the brim and silently dropping the rest would leave the admin
    # guessing who made it in.
    await _room_for(session, g, len(new_users))
    if new_users:
        # N3-3: an admin adding them back undoes the removal
        await session.execute(delete(Meta).where(Meta.key.in_([_removal_key(group_id, u.id) for u in new_users])))
        session.add_all([GroupMember(group_id=group_id, user_id=u.id) for u in new_users])
    names = [u.name for u in new_users]
    if names:
        await _system(session, group_id, f"{me.name} added {', '.join(names)}")
    await session.commit()
    await _broadcast(session, group_id, {"type": "groups_changed"})
    return await members(group_id, me, session)


@router.post("/{group_id}/join", response_model=GroupOut)
async def join_group(group_id: str, me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """Join a group that belongs to a community you're in."""
    g = await session.get(Group, group_id)
    if not g or not g.parent_id or not await _member(session, g.parent_id, me.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
    if not await _member(session, group_id, me.id):
        if await _was_removed(session, group_id, me.id):  # N3-3
            raise HTTPException(status.HTTP_403_FORBIDDEN, REMOVED_TEXT)
        await _room_for(session, g, 1)  # v8.0: the PROTOCOL.md §2 cap
        session.add(GroupMember(group_id=group_id, user_id=me.id))
        await _system(session, group_id, f"{me.name} joined")
        await session.commit()
        await _broadcast(session, group_id, {"type": "groups_changed"})
    return await _group_out(session, g, me, device_id=device.id if device else None)


@router.post("/{group_id}/leave")
async def leave_group(group_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    g, m = await _require_member(session, group_id, me)
    await session.delete(m)
    await session.flush()
    left = await _member_ids(session, group_id)
    if not left:
        await session.delete(g)
    else:
        # keep at least one admin
        admins = (await session.execute(select(GroupMember).where(GroupMember.group_id == group_id, GroupMember.role == "admin"))).scalars().first()
        if not admins:
            oldest = (await session.execute(select(GroupMember).where(GroupMember.group_id == group_id).order_by(GroupMember.joined_at))).scalars().first()
            if oldest:
                oldest.role = "admin"
        await _system(session, group_id, f"{me.name} left")
    await session.commit()
    await _evict_from_room(group_id, me.id)
    if left:
        await _broadcast(session, group_id, {"type": "groups_changed"})
    await hub.send(me.id, {"type": "groups_changed"})
    return {"ok": True}


@router.post("/{group_id}/members/{user_id}/remove")
async def remove_member(group_id: str, user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    g, _ = await _require_admin(session, group_id, me)
    m = await _member(session, group_id, user_id)
    if not m or user_id == me.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    if user_id == g.created_by and m.role == "admin":
        # N3-10: the creator "stays an admin" (dismiss_admin) — and so stays in the group. Removing them was the
        # way round that rule: a promoted admin took the group over, and the creator of an ordinary group had no
        # way back in.
        # N5-B9-3: only while they ARE an admin. A creator who left and came back as an ordinary member (added
        # again, or Join in a community) was a member nobody could ever remove.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The person who created the group can't be removed.")
    u = await session.get(User, user_id)
    name = u.name if u else "a member"
    await session.delete(m)
    await _remember_removal(session, group_id, user_id)  # N3-3
    await _system(session, group_id, f"{me.name} removed {name}")
    # N3-4: out of a community means out of its groups too. Before, the person stayed in every one of them —
    # reading and posting — while the community's member list no longer showed them to its admins.
    touched: list[str] = []
    if g.kind == "community":
        rows = await session.execute(
            select(Group, GroupMember).join(GroupMember, GroupMember.group_id == Group.id)
            .where(Group.parent_id == group_id, GroupMember.user_id == user_id)
        )
        for child, cm in rows.all():
            if await _drop_member(session, child, cm):
                await _system(session, child.id, f"{name} was removed from the community")
                touched.append(child.id)
    await session.commit()
    await _evict_from_room(group_id, user_id)
    await _broadcast(session, group_id, {"type": "groups_changed"})
    for child_id in touched:
        await _evict_from_room(child_id, user_id)
        await _broadcast(session, child_id, {"type": "groups_changed"})
    await hub.send(user_id, {"type": "groups_changed"})
    return {"ok": True}


@router.post("/{group_id}/members/{user_id}/admin")
async def make_admin(group_id: str, user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    await _require_admin(session, group_id, me)
    m = await _member(session, group_id, user_id)
    if not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    m.role = "admin"
    await session.commit()
    await _broadcast(session, group_id, {"type": "groups_changed"})
    return {"ok": True}


@router.delete("/{group_id}/members/{user_id}/admin")
async def dismiss_admin(group_id: str, user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Dismiss as admin (the creator stays admin)."""
    g, _ = await _require_admin(session, group_id, me)
    m = await _member(session, group_id, user_id)
    if not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    if user_id == g.created_by:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The person who created the group stays an admin.")
    if m.role == "admin":
        # N5-B9-2: never the last one. With the creator gone, the remaining admin could step down (or dismiss
        # everyone, then themselves) and leave a group where nobody can add, remove or rename.
        admins = (await session.execute(
            select(func.count()).select_from(GroupMember).where(GroupMember.group_id == group_id, GroupMember.role == "admin")
        )).scalar_one()
        if admins <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "A group needs at least one admin. Make someone else an admin first.")
    m.role = "member"
    await session.commit()
    await _broadcast(session, group_id, {"type": "groups_changed"})
    return {"ok": True}


# ---- fun room ------------------------------------------------------------------------------------

@router.get("/{group_id}/world", response_model=list[WorldUserOut])
async def group_world(group_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Who is in this group's Fun Room right now (members only). Joining and moving happen over the WebSocket:
    world_join / world_move / world_leave → world_snapshot / world_update / world_leave."""
    await _require_member(session, group_id, me)
    return world.users(group_id)


# ---- photo ---------------------------------------------------------------------------------------

@router.post("/{group_id}/avatar", response_model=GroupOut)
async def set_group_avatar(group_id: str, file: UploadFile, me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """Night 5 (N5-A4-1, N5-A4-2; app/photos.py): limited per account, stored without its metadata, counted against
    the account's file space (one account may make any number of groups, so an uncounted 10 MB photo per group was
    storage without end), and swapped with one conditional UPDATE that also removes the earlier photo's row."""
    g, _ = await _require_admin(session, group_id, me)
    await photo_limit.acheck(me.id)
    data = await file.read(10 * 1024 * 1024 + 1)
    if not data or len(data) > 10 * 1024 * 1024:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Photos can be up to 10 MB.")
    ctype = photo_type(data)  # N2-L2
    if ctype is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, PHOTO_TYPES_TEXT)
    data = clean_photo(data, ctype)
    # The photo being replaced gives its space back in the same request, when it is this account's own.
    current = await session.get(Attachment, g.avatar_id) if g.avatar_id else None
    freed = current.size if current is not None and current.owner_id == me.id else 0
    await guard_group_photo(session, me.id, max(0, len(data) - freed))
    att = Attachment(owner_id=me.id, recipient_id=me.id, size=len(data), content_type=ctype, filename="group.jpg", purpose="group", group_id=group_id, used=True)
    session.add(att)
    await session.flush()
    blob_path(att.id).write_bytes(data)
    try:
        gone = await replace_group_photo(session, g, att.id)
        await session.commit()
    except BaseException:
        delete_blob(att.id)  # its row goes with the rolled-back transaction: do not leave the file behind
        raise
    for old in gone:
        delete_blob(old)
    await _broadcast(session, group_id, {"type": "groups_changed"})
    return await _group_out(session, g, me, device_id=device.id if device else None)


@router.get("/{group_id}/avatar")
async def group_avatar(group_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    g = await session.get(Group, group_id)
    # N2-L1: for the people who can see the group at all (members, and members of its community — as GET /{id}),
    # with the same answer as a group without a photo for everyone else.
    allowed = g is not None and (await _member(session, group_id, me.id) is not None
                                 or bool(g.parent_id and await _member(session, g.parent_id, me.id)))
    if not allowed or not g.avatar_id or not blob_path(g.avatar_id).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    att = await session.get(Attachment, g.avatar_id)
    return FileResponse(blob_path(g.avatar_id), media_type=served_photo_type(att.content_type if att else None), headers={
        **PHOTO_HEADERS, "ETag": f'"{g.avatar_id}"',
    })


# ---- messages ------------------------------------------------------------------------------------

@router.get("/{group_id}/messages", response_model=list[GroupMessageOut])
async def group_messages(
    group_id: str, before: int | None = Query(default=None, le=INT32_MAX), limit: int = Query(default=100, ge=1, le=300),
    me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session),
):
    """Each user message comes with only the envelope addressed to the requesting device; system messages keep text."""
    _, m = await _require_member(session, group_id, me)
    q = select(GroupMessage).where(GroupMessage.group_id == group_id, _visible(me.id))
    if before:
        q = q.where(GroupMessage.id < before)
    rows = list((await session.execute(q.order_by(GroupMessage.id.desc()).limit(limit))).scalars())
    rows = [r for r in rows if not _before_joining(r.created_at, r.deliver_at, m)]  # N5-B9-4
    rows.reverse()
    return await _msgs_out(session, rows, device.id if device else None)


@router.post("/{group_id}/messages", response_model=GroupMessageOut, status_code=201)
async def send_group_message(group_id: str, body: GroupMessageIn, me: User = Depends(current_user), my_device: Device = Depends(sending_device), session: AsyncSession = Depends(get_session)):
    """End-to-end encrypted (PROTOCOL.md §3): one envelope per active device of every current member, the sender's
    other devices included. The set must match exactly (400 "Missing a device — refresh keys and retry" otherwise).
    v5.1: `deliver_at` schedules it (only the sender sees it until delivery); `expires_at` from the group's timer."""
    from .messages import find_repeat  # noqa: PLC0415

    def same(row):
        return row.group_id == group_id and row.kind == body.kind

    g, m = await _require_member(session, group_id, me)
    if g.kind == "community" and m.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only community admins can post announcements. Use one of its groups to chat.")
    if body.client_id:  # after the membership check (N2-W2), before the schedule check
        repeat = await find_repeat(session, GroupMessage, me.id, body.client_id, same)
        if repeat is not None:
            return (await _msgs_out(session, [repeat], my_device.id))[0]
    deliver_at = check_deliver_at(body.deliver_at) if body.deliver_at is not None else None
    att = None
    if body.kind != "text":
        if not body.attachment_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This message needs an attachment.")
        att = await session.get(Attachment, body.attachment_id)
        if not att or att.owner_id != me.id or att.group_id != group_id or att.used or att.deleted:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The upload wasn't found. Try sending it again.")
    member_ids = await _member_ids(session, group_id)  # night 5 (C1): read once; it was read three times per send
    devices = await active_devices(session, set(member_ids))
    targets = {d.id: d for devs in devices.values() for d in devs}
    check_envelopes(body.envelopes, targets, my_device.id)
    if att:
        att.used = True
    now = utcnow()
    msg = GroupMessage(group_id=group_id, sender_id=me.id, kind=body.kind, text=None, attachment_id=body.attachment_id,
                       created_at=now, deliver_at=deliver_at, expires_at=None if deliver_at else expiry(g.disappearing_seconds or 0, now),
                       client_id=body.client_id)
    me_id, dev_id = me.id, my_device.id  # a rollback below expires the ORM objects
    try:
        session.add(msg)
        await session.flush()
        envelopes = [
            Envelope(group_message_id=msg.id, device_id=e.dev, from_device_id=my_device.id, eph=e.eph, spk_id=e.spk, nonce=e.n, ciphertext=e.c)
            for e in body.envelopes
        ]
        # Night 5 (C1): written in one statement. Added to the session one by one they were one INSERT per device
        # on SQLite (their ids are not needed; the objects above only build the answer and the socket events).
        await session.execute(insert(Envelope), [
            {"group_message_id": e.group_message_id, "device_id": e.device_id, "from_device_id": e.from_device_id,
             "eph": e.eph, "spk_id": e.spk_id, "nonce": e.nonce, "ciphertext": e.ciphertext}
            for e in envelopes
        ])
        if not deliver_at:
            m.last_read_id = msg.id
        touch_sent(me)
        await session.commit()
    except IntegrityError:
        await session.rollback()  # wave 3: two retries with one client_id at once; return the one that won
        repeat = await find_repeat(session, GroupMessage, me_id, body.client_id, same) if body.client_id else None
        if repeat is None:
            raise
        return (await _msgs_out(session, [repeat], dev_id))[0]
    by_device = {e.device_id: e for e in envelopes}
    await push_group(session, msg, me, att, by_device, member_ids)
    return _msg_out(msg, me, att, by_device.get(my_device.id))


async def push_group(session: AsyncSession, msg: GroupMessage, sender: User | None = None, att: Attachment | None = None,
                     by_device: dict[str, Envelope] | None = None, member_ids: list[str] | None = None) -> None:
    """`group_message` events with each socket's own envelope: to every member, or only to the sender's devices while
    the message is scheduled (also used by the sweeper and "Send now"). `member_ids`: the group's members, when the
    caller has just read them."""
    sender = sender or (await session.get(User, msg.sender_id) if msg.sender_id else None)
    if att is None and msg.attachment_id:
        att = await session.get(Attachment, msg.attachment_id)
    if by_device is None:
        by_device = {e.device_id: e for e in (await session.execute(select(Envelope).where(Envelope.group_message_id == msg.id))).scalars()}

    def build(device_id: str | None) -> dict:
        return {"type": "group_message", "message": _msg_out(msg, sender, att, by_device.get(device_id)).model_dump(mode="json")}

    if msg.deliver_at is not None:
        if msg.sender_id:
            await hub.send_envelopes(msg.sender_id, build)
        return
    if member_ids is None:
        member_ids = await _member_ids(session, msg.group_id)
    for uid in member_ids:
        await hub.send_envelopes(uid, build)
    if msg.kind != "system":
        push.notify_group(msg.group_id, member_ids, msg.sender_id)  # v5.2: APNs


@router.post("/{group_id}/attachments", status_code=201)
async def upload_group_file(group_id: str, file: UploadFile, kind: str = Query(default=""), duration_ms: int = Query(default=0, le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Upload the encrypted blob of a photo / file / voice note / video for a group, then POST .../messages with its id.
    Stored as application/octet-stream whatever it is (PROTOCOL.md §2.2)."""
    from ..config import settings  # noqa: PLC0415

    from .attachments import guard_upload, upload_limit  # noqa: PLC0415

    await upload_limit.acheck(me.id)  # v8.0: one rate for 1:1 and group uploads together
    await _require_member(session, group_id, me)
    content_type = ENCRYPTED
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Files can be up to {settings.max_upload_mb} MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    await guard_upload(session, me.id, len(data))  # v8.0
    att = Attachment(owner_id=me.id, recipient_id=me.id, size=len(data), content_type=content_type, filename=clean_text(file.filename or "")[:200], duration_ms=max(0, duration_ms), purpose="group", group_id=group_id)
    session.add(att)
    await session.flush()
    blob_path(att.id).write_bytes(data)
    await session.commit()
    return {"id": att.id, "size": att.size, "kind": kind}


@router.get("/{group_id}/attachments/{att_id}")
async def download_group_file(group_id: str, att_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    _, m = await _require_member(session, group_id, me)
    att = await session.get(Attachment, att_id)
    if not att or att.group_id != group_id or att.deleted or not blob_path(att_id).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    # The message this file went out with (an upload is used once), still one query: sender, schedule, time.
    sent = (await session.execute(select(GroupMessage.sender_id, GroupMessage.deliver_at, GroupMessage.created_at).where(GroupMessage.attachment_id == att_id))).first()
    if sent and sent[1] is not None and sent[0] != me.id:  # v5.1: scheduled, not delivered yet
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    if sent and _before_joining(sent[2], sent[1], m):  # N5-B9-4: sent before this member joined
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    headers = {"Cache-Control": "no-store"}
    if att.filename:
        safe = "".join(ch for ch in att.filename if ch.isalnum() or ch in "._- ")[:120] or "file"
        headers["Content-Disposition"] = f'inline; filename="{safe}"'
    return FileResponse(blob_path(att_id), media_type=att.content_type, headers=headers)


@router.post("/{group_id}/read")
async def mark_group_read(group_id: str, up_to: int = Query(..., le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    _, m = await _require_member(session, group_id, me)
    if up_to > m.last_read_id:
        m.last_read_id = up_to
        await session.commit()
    return {"ok": True}


@router.delete("/{group_id}/messages/{message_id}", response_model=GroupMessageOut)
async def delete_group_message(group_id: str, message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Delete for everyone: the sender, or any admin. v5.1: on a scheduled message (sender only) this cancels it —
    removed for good, only the sender's devices are told."""
    g, m = await _require_member(session, group_id, me)
    msg = await session.get(GroupMessage, message_id)
    if not msg or msg.group_id != group_id or (msg.sender_id != me.id and m.role != "admin"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if msg.deliver_at is not None:
        if msg.sender_id != me.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
        out = _msg_out(msg, me, None).model_copy(update={"deleted": True, "envelope": None, "attachment_id": None})
        blobs, _ = await hard_delete_group(session, [msg])
        await session.commit()
        delete_blobs(blobs)
        await hub.send(me.id, {"type": "group_deleted", "group_id": group_id, "id": message_id})
        return out
    if msg.deleted_at is None:
        msg.deleted_at = utcnow()
        msg.text = None
        await session.execute(delete(Envelope).where(Envelope.group_message_id == msg.id))
        if msg.attachment_id:
            att = await session.get(Attachment, msg.attachment_id)
            if att:
                att.deleted = True
            delete_blob(msg.attachment_id)
        unpinned = g.pinned_message_id == msg.id
        if unpinned:
            g.pinned_message_id = None
        await session.commit()
        await _broadcast(session, group_id, {"type": "group_deleted", "group_id": group_id, "id": msg.id})
        if unpinned:
            await announce_pin(session, group_id=group_id, message_id=None, by=me.id)
    return _msg_out(msg, None, None)


@router.post("/{group_id}/messages/{message_id}/send-now", response_model=GroupMessageOut)
async def group_send_now(group_id: str, message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """v5.1 §7 — deliver one of my scheduled group messages right away."""
    await _require_member(session, group_id, me)
    msg = await session.get(GroupMessage, message_id)
    if not msg or msg.group_id != group_id or msg.sender_id != me.id or msg.deliver_at is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scheduled message not found.")
    delivered = await deliver_group(session, message_id)
    if delivered is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This message can't be delivered any more.")
    return (await _msgs_out(session, [delivered], device.id if device else None))[0]


@router.post("/{group_id}/messages/{message_id}/pin", response_model=PinOut)
async def pin_group_message(group_id: str, message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """v5.1 §4 — any member pins a message for the whole group (one pin per group: replaces the earlier one).
    Members get {"type":"pinned","group_id","message_id","by"}."""
    g, _ = await _require_member(session, group_id, me)
    msg = await session.get(GroupMessage, message_id)
    if not msg or msg.group_id != group_id or msg.deleted_at is not None or msg.deliver_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    g.pinned_message_id = msg.id
    await session.commit()
    await announce_pin(session, group_id=group_id, message_id=msg.id, by=me.id)
    return PinOut(pinned_message_id=msg.id)


@router.delete("/{group_id}/messages/{message_id}/pin", response_model=PinOut)
async def unpin_group_message(group_id: str, message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Remove the group's pin (if this message is the pinned one; otherwise nothing changes)."""
    g, _ = await _require_member(session, group_id, me)
    if g.pinned_message_id == message_id:
        g.pinned_message_id = None
        await session.commit()
        await announce_pin(session, group_id=group_id, message_id=None, by=me.id)
    return PinOut(pinned_message_id=g.pinned_message_id)
