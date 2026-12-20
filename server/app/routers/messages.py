from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import push
from ..db import as_utc, get_session, utcnow
from ..e2ee import active_devices, check_envelopes
from ..lifecycle import announce_pin, check_deliver_at, deliver_direct, delete_blobs, expiry, hard_delete_direct
from ..models import POLICY_KEYS, Attachment, Device, Envelope, GroupMessage, Message, User
from ..realtime import hub
from ..schemas import (
    DEDUPE_HOURS,
    INT32_MAX,
    ContactOut,
    ConversationOut,
    DisappearingIn,
    FlagIn,
    MessageIn,
    MessageOut,
    PermissionsOut,
    PinOut,
    PolicyPatch,
    ReadIn,
    ScheduledOut,
)
from ..security import current_device, current_user, sending_device
from ..services import (
    KIND_PERMISSION,
    active_connections,
    between,
    blocked_ids,
    contacts_for,
    end_connection,
    envelope_out,
    envelopes_for_device,
    get_connection,
    message_out,
    messages_out,
    pair_row,
    policy_for,
    policy_out,
    require_allowed,
    row_disappearing,
    row_pin,
    self_contact,
    set_row_disappearing,
    set_row_pin,
    touch_sent,
    visible_to,
)
from .attachments import delete_blob

router = APIRouter(prefix="/api", tags=["messages"])


@router.get("/contacts", response_model=list[ContactOut])
async def list_contacts(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await contacts_for(session, me)


@router.post("/contacts/{user_id}/remove")
async def remove_contact(user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Either person can end a connection. The pair alias dies; neither can message or call the other."""
    conn = await get_connection(session, me.id, user_id)
    if not conn or conn.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This person isn't one of your connections.")
    await end_connection(session, conn, me.id)
    await session.commit()
    from .calls import end_calls_between  # noqa: PLC0415

    await end_calls_between(session, me.id, user_id)
    await hub.send_many([me.id, user_id], {"type": "contacts_changed"})
    return {"ok": True}


# ---- per-contact permissions -------------------------------------------------------------

@router.get("/contacts/{user_id}/permissions", response_model=PermissionsOut)
async def get_permissions(user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    conn = await get_connection(session, me.id, user_id)
    if not conn or conn.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This person isn't one of your connections.")
    return PermissionsOut(mine=policy_out(await policy_for(session, conn, me.id)), theirs=policy_out(await policy_for(session, conn, user_id)))


@router.patch("/contacts/{user_id}/permissions", response_model=PermissionsOut)
async def set_permissions(user_id: str, body: PolicyPatch, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """What I allow this person to do towards me. Takes effect immediately on the server."""
    conn = await get_connection(session, me.id, user_id)
    if not conn or conn.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This person isn't one of your connections.")
    mine = await policy_for(session, conn, me.id)
    for key in POLICY_KEYS:
        value = getattr(body, key)
        if value is not None:
            setattr(mine, key, value)
    await session.commit()
    if not mine.allow_voice_calls or not mine.allow_video_calls:
        from .calls import end_calls_between  # noqa: PLC0415

        await end_calls_between(session, me.id, user_id, only_kind=None if not (mine.allow_voice_calls or mine.allow_video_calls) else ("audio" if not mine.allow_voice_calls else "video"))
    await hub.send_many([me.id, user_id], {"type": "contacts_changed"})
    return PermissionsOut(mine=policy_out(mine), theirs=policy_out(await policy_for(session, conn, user_id)))


# ---- conversations / messages --------------------------------------------------------------

@router.get("/conversations", response_model=list[ConversationOut])
async def conversations(me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """`last_message.envelope` is the copy for the requesting device; previews are decrypted client-side.

    v8.0: a fixed number of queries however many chats. It used to run a "last message" query per chat plus an
    attachment and an envelope lookup per chat, on top of two policy lookups per contact — about 450 queries at 100
    contacts (measured on PostgreSQL: 409 queries, median 181 ms). tests/test_chat_list_queries_80.py holds it."""
    active = await active_connections(session, me.id)
    contacts = await contacts_for(session, me, active)
    # "Message yourself" shows up once you've sent yourself something.
    if (await session.execute(select(Message.id).where(Message.sender_id == me.id, Message.recipient_id == me.id).limit(1))).first():
        contacts = [self_contact(me)] + contacts
    if not contacts:
        return []
    ids = [c.id for c in contacts]
    others = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars()}
    conns = {(c.user_high if c.user_low == me.id else c.user_low): c for c in active}
    unread = dict(
        (
            await session.execute(
                select(Message.sender_id, func.count())
                .where(
                    Message.recipient_id == me.id, Message.sender_id != me.id, Message.read_at.is_(None), Message.deleted_at.is_(None),
                    Message.deliver_at.is_(None),  # v5.1: scheduled messages don't exist for the recipient yet
                )
                .group_by(Message.sender_id)
            )
        ).all()
    )
    # The newest visible message of every chat at once: the highest id per conversation partner. ("Message
    # yourself" is sender = recipient = me, which the first branch covers with partner = me.)
    partner = case((Message.sender_id == me.id, Message.recipient_id), else_=Message.sender_id)
    newest = (
        select(func.max(Message.id))
        .where(
            or_(and_(Message.sender_id == me.id, Message.recipient_id.in_(ids)),
                and_(Message.recipient_id == me.id, Message.sender_id.in_(ids))),
            visible_to(me.id),
        )
        .group_by(partner)
    )
    lasts = list((await session.execute(select(Message).where(Message.id.in_(newest)))).scalars())
    last_by = {(m.recipient_id if m.sender_id == me.id else m.sender_id): m for m in lasts}
    att_ids = [m.attachment_id for m in lasts if m.attachment_id]
    atts = {a.id: a for a in (await session.execute(select(Attachment).where(Attachment.id.in_(att_ids)))).scalars()} if att_ids else {}
    envs = await envelopes_for_device(session, [m.id for m in lasts], device.id if device else None)
    out = []
    for c in contacts:
        last = last_by.get(c.id)
        receipts = others[c.id].read_receipts if c.id in others else True
        last_out = (message_out(last, me.id, receipts, atts.get(last.attachment_id) if last.attachment_id else None, envs.get(last.id))
                    if last else None)
        row = me if c.id == me.id else conns.get(c.id)
        out.append(ConversationOut(contact=c, last_message=last_out, unread=unread.get(c.id, 0),
                                   disappearing_seconds=row_disappearing(row), pinned_message_id=row_pin(row)))
    out.sort(key=lambda x: (x.last_message.id if x.last_message else 0), reverse=True)
    return out


@router.put("/conversations/{user_id}/disappearing")
async def set_disappearing(user_id: str, body: DisappearingIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """v5.1 §1 — either person may change a 1:1 chat's timer (0, 300, 3600, 86400, 604800 s). New messages get
    `expires_at = delivered_at + seconds`. Both people get
    {"type":"disappearing","with":<the other person>,"group_id":null,"seconds","by"}."""
    row = await pair_row(session, me.id, user_id)
    if row is None or (user_id != me.id and user_id in await blocked_ids(session, me.id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    set_row_disappearing(row, body.seconds)
    await session.commit()
    await hub.send(me.id, {"type": "disappearing", "with": user_id, "group_id": None, "seconds": body.seconds, "by": me.id})
    if user_id != me.id:
        await hub.send(user_id, {"type": "disappearing", "with": me.id, "group_id": None, "seconds": body.seconds, "by": me.id})
    return {"ok": True, "with": user_id, "seconds": body.seconds}


@router.get("/messages/scheduled", response_model=list[ScheduledOut])
async def scheduled_messages(me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """v5.1 §7 — my pending scheduled messages in every chat (1:1 and groups), soonest first."""
    dev_id = device.id if device else None
    direct = list((await session.execute(select(Message).where(Message.sender_id == me.id, Message.deliver_at.is_not(None)))).scalars())
    group = list((await session.execute(select(GroupMessage).where(GroupMessage.sender_id == me.id, GroupMessage.deliver_at.is_not(None)))).scalars())
    envs = await envelopes_for_device(session, [m.id for m in direct], dev_id)
    genvs = await envelopes_for_device(session, [m.id for m in group], dev_id, group=True)
    out = [
        ScheduledOut(id=m.id, chat="direct", to=m.recipient_id, kind=m.kind, envelope=envelope_out(envs.get(m.id)),
                     attachment_id=m.attachment_id, created_at=as_utc(m.created_at), deliver_at=as_utc(m.deliver_at))
        for m in direct
    ] + [
        ScheduledOut(id=m.id, chat="group", group_id=m.group_id, kind=m.kind, envelope=envelope_out(genvs.get(m.id)),
                     attachment_id=m.attachment_id, created_at=as_utc(m.created_at), deliver_at=as_utc(m.deliver_at))
        for m in group
    ]
    out.sort(key=lambda x: (x.deliver_at, x.chat, x.id))
    return out


@router.get("/messages/{user_id}", response_model=list[MessageOut])
async def list_messages(
    user_id: str,
    before: int | None = Query(default=None, le=INT32_MAX),
    limit: int = Query(default=100, ge=1, le=300),
    me: User = Depends(current_user),
    device: Device | None = Depends(current_device),
    session: AsyncSession = Depends(get_session),
):
    """Each message comes with only the envelope addressed to the requesting device (`envelope`, or null if there
    is none for it — e.g. a message sent before this device was linked)."""
    other = await session.get(User, user_id)
    if not other or (user_id != me.id and (not await get_connection(session, me.id, user_id) or user_id in await blocked_ids(session, me.id))):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    q = select(Message).where(between(me.id, user_id), visible_to(me.id))
    if before:
        q = q.where(Message.id < before)
    rows = list((await session.execute(q.order_by(Message.id.desc()).limit(limit))).scalars())
    rows.reverse()
    return await messages_out(session, rows, me.id, other.read_receipts, device.id if device else None)


@router.post("/messages", response_model=MessageOut, status_code=201)
async def send_message(body: MessageIn, me: User = Depends(current_user), my_device: Device = Depends(sending_device), session: AsyncSession = Depends(get_session)):
    """End-to-end encrypted (PROTOCOL.md §5.2): no text, one envelope per active device of the recipient and of the
    sender (the sender's other devices read the message too). The set must match exactly, or the server answers
    400 "Missing a device — refresh keys and retry" and the client refetches bundles and resends.
    v5.1: `deliver_at` schedules it (hidden from the recipient until the sweeper delivers it); `expires_at` is
    stamped from the chat's disappearing timer at delivery."""
    recipient = await session.get(User, body.to)
    if not recipient:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This person doesn't exist.")
    await require_allowed(session, me.id, recipient.id, KIND_PERMISSION[body.kind])
    # A repeat is answered only once the sender may still write here (N2-W2: a blocked sender must not read the
    # stored message's state back), and before the schedule check (a retry of a scheduled send is not re-timed).
    if body.client_id:
        repeat = await find_repeat(session, Message, me.id, body.client_id, lambda m: m.recipient_id == body.to and m.kind == body.kind)
        if repeat is not None:
            return await _repeat_out(session, repeat, me.id, my_device.id)
    deliver_at = check_deliver_at(body.deliver_at) if body.deliver_at is not None else None
    if recipient.id == me.id and body.kind == "viewonce":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "View-once photos are for other people.")
    att = None
    if body.kind == "text":
        if body.attachment_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Text messages can't have attachments.")
    else:
        if not body.attachment_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This message needs an attachment.")
        att = await session.get(Attachment, body.attachment_id)
        if not att or att.owner_id != me.id or att.recipient_id != recipient.id or att.used or att.deleted or att.purpose != "message":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The upload wasn't found. Try sending it again.")
    devices = await active_devices(session, {me.id, recipient.id})
    if recipient.id != me.id and not devices[recipient.id]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{recipient.name.split(' ')[0] or 'This person'} hasn't opened the new Hey yet.")
    targets = {d.id: d for uid in (me.id, recipient.id) for d in devices[uid]}
    check_envelopes(body.envelopes, targets, my_device.id)
    if att:
        att.used = True
    now = utcnow()
    seconds = 0 if deliver_at else row_disappearing(await pair_row(session, me.id, recipient.id))
    msg = Message(sender_id=me.id, recipient_id=recipient.id, kind=body.kind, text=None, attachment_id=body.attachment_id,
                  created_at=now, deliver_at=deliver_at, expires_at=expiry(seconds, now), client_id=body.client_id)
    me_id, dev_id = me.id, my_device.id  # a rollback below expires the ORM objects
    try:
        session.add(msg)
        await session.flush()
        envelopes = [
            Envelope(message_id=msg.id, device_id=e.dev, from_device_id=my_device.id, eph=e.eph, spk_id=e.spk, nonce=e.n, ciphertext=e.c)
            for e in body.envelopes
        ]
        session.add_all(envelopes)
        touch_sent(me)
        await session.commit()
    except IntegrityError:
        # wave 3: the same client_id from two retries in flight at once — the unique index let one through
        await session.rollback()
        repeat = await find_repeat(session, Message, me_id, body.client_id, lambda m: m.recipient_id == body.to and m.kind == body.kind) if body.client_id else None
        if repeat is None:
            raise
        return await _repeat_out(session, repeat, me_id, dev_id)
    by_device = {e.device_id: e for e in envelopes}
    await push_direct(session, msg, recipient, att, by_device)
    return message_out(msg, me.id, recipient.read_receipts, att, by_device.get(my_device.id))


async def find_repeat(session: AsyncSession, model, sender_id: str, client_id: str, same) -> object | None:
    """Wave 3 idempotent sends: the message this sender already stored under `client_id`, if it is a retry of this
    one (`same(row)`: same chat and kind) and less than DEDUPE_HOURS old. The same id for something else, or an old
    one, is a 409 — a different message must not be answered with an earlier one."""
    row = (await session.execute(select(model).where(model.sender_id == sender_id, model.client_id == client_id))).scalars().first()
    if row is None:
        return None
    created = as_utc(row.created_at)
    if not same(row) or (created is not None and utcnow() - created > timedelta(hours=DEDUPE_HOURS)):
        raise HTTPException(status.HTTP_409_CONFLICT, "That message id was already used for another message. Send it with a new one.")
    return row


async def _repeat_out(session: AsyncSession, msg: Message, me_id: str, device_id: str) -> MessageOut:
    other = await session.get(User, msg.recipient_id)
    return (await messages_out(session, [msg], me_id, other.read_receipts if other else True, device_id))[0]


async def push_direct(session: AsyncSession, msg: Message, recipient: User | None = None, att: Attachment | None = None,
                      by_device: dict[str, Envelope] | None = None) -> None:
    """`message` events, each socket with its own device's envelope. A scheduled (undelivered) message goes only to
    the sender's devices; a delivered one to both people (also used by the sweeper and "Send now")."""
    recipient = recipient or await session.get(User, msg.recipient_id)
    if att is None and msg.attachment_id:
        att = await session.get(Attachment, msg.attachment_id)
    if by_device is None:
        by_device = {e.device_id: e for e in (await session.execute(select(Envelope).where(Envelope.message_id == msg.id))).scalars()}
    receipts = recipient.read_receipts if recipient else True

    def event_for(viewer_id: str):
        return lambda device_id: {"type": "message", "message": message_out(msg, viewer_id, receipts, att, by_device.get(device_id)).model_dump(mode="json")}

    if msg.recipient_id != msg.sender_id and msg.deliver_at is None:
        await hub.send_envelopes(msg.recipient_id, event_for(msg.recipient_id))
    await hub.send_envelopes(msg.sender_id, event_for(msg.sender_id))
    if msg.deliver_at is None:
        push.notify_direct(msg.sender_id, msg.recipient_id)  # v5.2: APNs to the recipient's devices that are offline


@router.post("/messages/read")
async def mark_read(body: ReadIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        update(Message)
        .where(
            Message.sender_id == body.with_user,
            Message.recipient_id == me.id,
            Message.id <= body.up_to,
            Message.read_at.is_(None),
            Message.kind != "viewonce",  # view-once counts as read only when opened
            Message.deliver_at.is_(None),  # v5.1: a scheduled message isn't there yet
        )
        .values(read_at=utcnow())
    )
    await session.commit()
    if result.rowcount and me.read_receipts:
        await hub.send(body.with_user, {"type": "read", "by": me.id, "up_to": body.up_to})
    return {"ok": True, "updated": result.rowcount}


@router.post("/messages/{message_id}/opened", response_model=MessageOut)
async def mark_opened(message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """A view-once photo was seen. Its file is deleted from the server for good."""
    msg = await session.get(Message, message_id)
    if not msg or msg.recipient_id != me.id or msg.kind != "viewonce" or msg.deliver_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if msg.opened_at is None:
        msg.opened_at = utcnow()
        msg.read_at = msg.read_at or utcnow()
        if msg.attachment_id:
            att = await session.get(Attachment, msg.attachment_id)
            if att:
                att.deleted = True
            delete_blob(msg.attachment_id)
        await session.commit()
        await hub.send(msg.sender_id, {"type": "opened", "id": msg.id, "by": me.id})
    return message_out(msg, me.id, True)


@router.post("/messages/{message_id}/flag", response_model=MessageOut)
async def flag_message(body: FlagIn, message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """The recipient's phone closed a view-once photo because it saw a camera pointed at the screen
    (`reason="camera"`) or a screenshot being taken (`reason="screenshot"`, 7.3 B): the photo is destroyed and the
    SENDER is told — a `flagged` event carrying the reason, which the chat shows as a red system row. Nothing is
    written to the viewer's account record: no block, no strike (owner's decision, VERIFY-CONTRACT.md §7.3 A/B).
    The app calls this in the background, after its viewer has already closed."""
    msg = await session.get(Message, message_id)
    if not msg or msg.recipient_id != me.id or msg.kind != "viewonce" or msg.deliver_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    msg.flag = body.reason
    if msg.opened_at is None:
        msg.opened_at = utcnow()
        msg.read_at = msg.read_at or utcnow()
    if msg.attachment_id:
        att = await session.get(Attachment, msg.attachment_id)
        if att:
            att.deleted = True
        delete_blob(msg.attachment_id)
    await session.commit()
    await hub.send(msg.sender_id, {"type": "flagged", "id": msg.id, "by": me.id, "reason": body.reason})
    return message_out(msg, me.id, True)


@router.delete("/messages/{message_id}", response_model=MessageOut)
async def delete_message(message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Delete for everyone (sender only). The envelopes and the file are removed from the server.
    v5.1: on a scheduled message this cancels it — it is removed for good and only the sender's devices are told."""
    msg = await session.get(Message, message_id)
    if not msg or msg.sender_id != me.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if msg.deliver_at is not None:
        out = message_out(msg, me.id, True).model_copy(update={"deleted": True, "envelope": None, "attachment_id": None, "filename": None, "size": 0, "duration_ms": 0})
        blobs, _ = await hard_delete_direct(session, [msg])
        await session.commit()
        delete_blobs(blobs)
        await hub.send(me.id, {"type": "deleted", "id": message_id, "sender_id": me.id, "recipient_id": out.recipient_id})
        return out
    if msg.deleted_at is None:
        msg.deleted_at = utcnow()
        msg.text = None
        await session.execute(delete(Envelope).where(Envelope.message_id == msg.id))
        if msg.attachment_id:
            att = await session.get(Attachment, msg.attachment_id)
            if att:
                att.deleted = True
            delete_blob(msg.attachment_id)
        row = await pair_row(session, msg.sender_id, msg.recipient_id)
        unpinned = row is not None and row_pin(row) == msg.id
        if unpinned:
            set_row_pin(row, None)
        await session.commit()
        await hub.send_many([msg.sender_id, msg.recipient_id], {"type": "deleted", "id": msg.id, "sender_id": msg.sender_id, "recipient_id": msg.recipient_id})
        if unpinned:
            await announce_pin(session, pair=(msg.sender_id, msg.recipient_id), message_id=None, by=me.id)
    return message_out(msg, me.id, True)


@router.post("/messages/{message_id}/send-now", response_model=MessageOut)
async def send_now(message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """v5.1 §7 — deliver one of my scheduled messages right away (exactly as the sweeper would)."""
    msg = await session.get(Message, message_id)
    if not msg or msg.sender_id != me.id or msg.deliver_at is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scheduled message not found.")
    delivered = await deliver_direct(session, message_id)
    if delivered is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This message can't be delivered any more.")
    return (await messages_out(session, [delivered], me.id, True, device.id if device else None))[0]


async def _pinnable(session: AsyncSession, message_id: int, me: User) -> tuple[Message, object]:
    msg = await session.get(Message, message_id)
    if not msg or me.id not in (msg.sender_id, msg.recipient_id) or msg.deleted_at is not None or msg.deliver_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    other = msg.recipient_id if msg.sender_id == me.id else msg.sender_id
    row = await pair_row(session, me.id, other)
    if row is None or (other != me.id and other in await blocked_ids(session, me.id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    return msg, row


@router.post("/messages/{message_id}/pin", response_model=PinOut)
async def pin_message(message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """v5.1 §4 — pin a message at the top of the chat for both people (either person; one pin per chat, so this
    replaces any earlier pin). Both get {"type":"pinned","with":<the other person>,"message_id","by"}."""
    msg, row = await _pinnable(session, message_id, me)
    set_row_pin(row, msg.id)
    await session.commit()
    await announce_pin(session, pair=(me.id, msg.recipient_id if msg.sender_id == me.id else msg.sender_id), message_id=msg.id, by=me.id)
    return PinOut(pinned_message_id=msg.id)


@router.delete("/messages/{message_id}/pin", response_model=PinOut)
async def unpin_message(message_id: int = Path(le=INT32_MAX), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Remove the pin (if this message is the pinned one; otherwise nothing changes)."""
    msg = await session.get(Message, message_id)
    if not msg or me.id not in (msg.sender_id, msg.recipient_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    other = msg.recipient_id if msg.sender_id == me.id else msg.sender_id
    row = await pair_row(session, me.id, other)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if row_pin(row) == msg.id:
        set_row_pin(row, None)
        await session.commit()
        await announce_pin(session, pair=(me.id, other), message_id=None, by=me.id)
    return PinOut(pinned_message_id=row_pin(row))
