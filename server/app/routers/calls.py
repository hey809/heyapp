"""Voice / video calls. The server only sets calls up and relays WebRTC signalling; media goes phone to phone."""

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import SessionLocal, as_utc, get_session, utcnow
from .. import push
from ..models import Call, Device, User
from ..realtime import hub
from ..schemas import CallIn, CallOut, IceServer
from ..security import current_device, current_user
from ..services import person_out, require_allowed

router = APIRouter(prefix="/api/calls", tags=["calls"])
log = logging.getLogger("hey.calls")

RING_SECONDS = 45
ACTIVE = ("ringing", "connected")


def call_out(c: Call, viewer_id: str, person: User | None = None) -> CallOut:
    return CallOut(
        id=c.id, caller_id=c.caller_id, callee_id=c.callee_id, kind=c.kind, status=c.status,
        created_at=as_utc(c.created_at), answered_at=as_utc(c.answered_at), ended_at=as_utc(c.ended_at),
        person=person_out(person, "connected", None) if person else None, incoming=c.callee_id == viewer_id,
    )


async def _notify(c: Call, event: str, except_device: str | None = None) -> None:
    for uid in (c.caller_id, c.callee_id):
        await hub.send(uid, {"type": "call", "event": event, "call": call_out(c, uid).model_dump(mode="json")})
    if event == "ended" and c.answered_at is None:
        # v5.2: stop CallKit ringing on the callee's iPhone (cancelled, timed out, or declined on another device)
        push.notify_call_ended(c.callee_id, c.id, except_device=except_device)


async def _active_call_for(session: AsyncSession, user_id: str) -> Call | None:
    return (
        await session.execute(
            select(Call).where(Call.status.in_(ACTIVE), or_(Call.caller_id == user_id, Call.callee_id == user_id)).order_by(Call.created_at.desc())
        )
    ).scalars().first()


async def end_calls_between(session: AsyncSession, a: str, b: str, only_kind: str | None = None) -> None:
    q = select(Call).where(
        Call.status.in_(ACTIVE),
        or_((Call.caller_id == a) & (Call.callee_id == b), (Call.caller_id == b) & (Call.callee_id == a)),
    )
    if only_kind:
        q = q.where(Call.kind == only_kind)
    calls = list((await session.execute(q)).scalars())
    for c in calls:
        c.status, c.ended_at = ("missed" if c.status == "ringing" else "ended"), utcnow()
    if calls:
        await session.commit()
        for c in calls:
            await _notify(c, "ended")


async def _ring_timeout(call_id: str) -> None:
    await asyncio.sleep(RING_SECONDS)
    async with SessionLocal() as session:
        c = await session.get(Call, call_id)
        if c and c.status == "ringing":
            c.status, c.ended_at = "missed", utcnow()
            await session.commit()
            await _notify(c, "ended")


@router.get("/ice", response_model=list[IceServer])
async def ice_servers(me: User = Depends(current_user)):
    """STUN/TURN servers for the phones. Set ICE_SERVERS in .env (JSON list) to add a TURN server."""
    raw = settings.ice_servers
    try:
        parsed = json.loads(raw) if raw else []
    except ValueError:
        parsed = []
    out = [IceServer(**s) for s in parsed if isinstance(s, dict) and s.get("urls")]
    return out or [IceServer(urls=["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"])]


@router.get("", response_model=list[CallOut])
async def history(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = list(
        (
            await session.execute(
                select(Call).where(or_(Call.caller_id == me.id, Call.callee_id == me.id)).order_by(Call.created_at.desc()).limit(60)
            )
        ).scalars()
    )
    ids = {c.callee_id if c.caller_id == me.id else c.caller_id for c in rows}
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars()} if ids else {}
    return [call_out(c, me.id, users.get(c.callee_id if c.caller_id == me.id else c.caller_id)) for c in rows]


@router.get("/active", response_model=CallOut | None)
async def active(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    c = await _active_call_for(session, me.id)
    if not c:
        return None
    other = await session.get(User, c.callee_id if c.caller_id == me.id else c.caller_id)
    return call_out(c, me.id, other)


@router.post("", response_model=CallOut, status_code=201)
async def start_call(body: CallIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    other = await session.get(User, body.to)
    if not other:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    await require_allowed(session, me.id, other.id, "allow_video_calls" if body.kind == "video" else "allow_voice_calls")
    if await _active_call_for(session, me.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "You're already in a call.")
    if await _active_call_for(session, other.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{other.name.split(' ')[0] or 'They'} is on another call.")
    # v5.2: someone who is offline can still be rung if their iPhone has a VoIP token (PushKit wakes the app)
    if not hub.is_online(other.id) and not await push.can_ring(session, other.id):
        c = Call(caller_id=me.id, callee_id=other.id, kind=body.kind, status="missed", ended_at=utcnow())
        session.add(c)
        await session.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, f"{other.name.split(' ')[0] or 'They'} isn't online right now.")
    c = Call(caller_id=me.id, callee_id=other.id, kind=body.kind)
    session.add(c)
    await session.commit()
    await _notify(c, "incoming")
    push.notify_call(other.id, c.id, me.id, me.name, c.kind)
    asyncio.get_running_loop().create_task(_ring_timeout(c.id))
    return call_out(c, me.id, other)


async def _call_for(session: AsyncSession, call_id: str, me_id: str) -> Call:
    c = await session.get(Call, call_id)
    if not c or me_id not in (c.caller_id, c.callee_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found.")
    return c


@router.post("/{call_id}/answer", response_model=CallOut)
async def answer(call_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    c = await _call_for(session, call_id, me.id)
    if c.callee_id != me.id or c.status != "ringing":
        raise HTTPException(status.HTTP_409_CONFLICT, "This call is no longer ringing.")
    c.status, c.answered_at = "connected", utcnow()
    await session.commit()
    await _notify(c, "answered")
    return call_out(c, me.id)


@router.post("/{call_id}/decline", response_model=CallOut)
async def decline(call_id: str, me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    c = await _call_for(session, call_id, me.id)
    if c.callee_id != me.id or c.status != "ringing":
        raise HTTPException(status.HTTP_409_CONFLICT, "This call is no longer ringing.")
    c.status, c.ended_at = "declined", utcnow()
    await session.commit()
    await _notify(c, "ended", except_device=device.id if device else None)
    return call_out(c, me.id)


@router.post("/{call_id}/end", response_model=CallOut)
async def end(call_id: str, me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    c = await _call_for(session, call_id, me.id)
    if c.status in ACTIVE:
        c.status = "ended" if c.status == "connected" else ("missed" if me.id == c.caller_id else "declined")
        c.ended_at = utcnow()
        await session.commit()
        await _notify(c, "ended", except_device=device.id if device and me.id == c.callee_id else None)
    return call_out(c, me.id)


async def relay_signal(session: AsyncSession, me_id: str, event: dict) -> None:
    """Forwards one WebRTC signalling message (offer / answer / ice) to the other party of an active call."""
    call_id = event.get("call_id")
    if not isinstance(call_id, str):
        return
    c = await session.get(Call, call_id)
    if not c or me_id not in (c.caller_id, c.callee_id) or c.status not in ACTIVE:
        return
    other = c.callee_id if c.caller_id == me_id else c.caller_id
    await hub.send(other, {"type": "signal", "call_id": c.id, "from": me_id, "signal": event.get("signal"), "data": event.get("data")})
