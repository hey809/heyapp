from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import as_utc, get_session, utcnow
from ..models import Block, ConnRequest, User
from ..realtime import hub
from ..schemas import PersonOut, ProfileOut, RequestIn, RequestOut, RequestsOut
from ..security import auth_limit, current_user
from ..services import (
    blocked_ids,
    connect,
    end_connection,
    get_connection,
    i_blocked,
    is_blocked,
    normalise_alias,
    person_out,
    profile_out,
    relation_map,
)

router = APIRouter(prefix="/api", tags=["people"])


@router.get("/people", response_model=list[PersonOut])
async def search_people(
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=30, ge=1, le=100),
    me: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    """Find registered people by name, username, role or company. Empty search shows newest members.
    Only completed profiles appear. Phone numbers are never searchable or shown."""
    query = select(User).where(User.id != me.id, User.username.is_not(None), User.name != "", User.discoverable.is_(True), User.banned_at.is_(None))  # v5.2: suspended accounts are hidden
    term = q.strip().lstrip("@")
    if term:
        like = f"%{term.lower()}%"
        query = query.where(
            or_(
                func.lower(User.name).like(like),
                func.lower(User.username).like(like),
                func.lower(User.headline).like(like),
                func.lower(User.company).like(like),
                func.lower(User.title).like(like),
            )
        ).order_by(User.name)
    else:
        query = query.order_by(User.created_at.desc())
    hidden = await blocked_ids(session, me.id)
    users = [u for u in (await session.execute(query.limit(limit + len(hidden)))).scalars() if u.id not in hidden][:limit]
    rel = await relation_map(session, me.id, [u.id for u in users])
    return [person_out(u, *rel[u.id], viewer_id=me.id) for u in users]


@router.get("/people/{user_id}", response_model=ProfileOut)
async def get_profile(user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Someone's full profile (LinkedIn-style). Hidden if either of you blocked the other."""
    u = await session.get(User, user_id)
    if not u or u.id == me.id or not u.profile_complete or u.banned_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    if await is_blocked(session, me.id, u.id) and not await i_blocked(session, me.id, u.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    rel = await relation_map(session, me.id, [u.id])
    conn = await get_connection(session, me.id, u.id)
    return profile_out(u, *rel[u.id], conn, viewer_id=me.id)


async def _request_out(session: AsyncSession, me_id: str, r: ConnRequest) -> RequestOut | None:
    other_id = r.to_id if r.from_id == me_id else r.from_id
    other = await session.get(User, other_id)
    if not other:
        return None
    relation = "outgoing" if r.from_id == me_id else "incoming"
    return RequestOut(id=r.id, person=person_out(other, relation, r.id, viewer_id=me_id), via=r.via, created_at=as_utc(r.created_at))


@router.get("/requests", response_model=RequestsOut)
async def list_requests(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = list(
        (
            await session.execute(
                select(ConnRequest)
                .where(ConnRequest.status == "pending", or_(ConnRequest.from_id == me.id, ConnRequest.to_id == me.id))
                .order_by(ConnRequest.created_at.desc())
            )
        ).scalars()
    )
    hidden = await blocked_ids(session, me.id)
    incoming, outgoing = [], []
    for r in rows:
        other_id = r.to_id if r.from_id == me.id else r.from_id
        if other_id in hidden:
            continue
        out = await _request_out(session, me.id, r)
        if out:
            (outgoing if r.from_id == me.id else incoming).append(out)
    return RequestsOut(incoming=incoming, outgoing=outgoing)


@router.post("/requests", response_model=PersonOut, status_code=201, dependencies=[Depends(auth_limit)])
async def send_request(body: RequestIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Ask to connect: by person id (from search) or by their invite alias (typed or scanned from a QR)."""
    if not me.profile_complete:
        # 7.3 E: a complete profile is name + username + date of birth
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Finish your profile (name, username and date of birth) first.")
    if body.alias:
        code = normalise_alias(body.alias)
        other = (await session.execute(select(User).where(User.alias_code == code))).scalar_one_or_none()
        if not other or not other.alias_enabled or other.id == me.id or not other.profile_complete:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That invite code isn't valid any more. Ask them for their current one.")
        via = "alias"
    elif body.to:
        other = await session.get(User, body.to)
        via = "search"
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Say who you want to connect with.")
    if not other or other.id == me.id or not other.profile_complete:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    if await is_blocked(session, me.id, other.id):
        if await i_blocked(session, me.id, other.id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You blocked this person. Unblock them first.")
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    conn = await get_connection(session, me.id, other.id)
    if conn and conn.status == "active":
        return person_out(other, "connected", None, viewer_id=me.id)

    existing = list(
        (
            await session.execute(
                select(ConnRequest).where(
                    ConnRequest.status == "pending",
                    or_(
                        (ConnRequest.from_id == me.id) & (ConnRequest.to_id == other.id),
                        (ConnRequest.from_id == other.id) & (ConnRequest.to_id == me.id),
                    ),
                )
            )
        ).scalars()
    )
    for r in existing:
        if r.from_id == other.id:
            # They already asked me: asking back means yes.
            await connect(session, me.id, other.id, via=via)
            await session.commit()
            await hub.send_many([me.id, other.id], {"type": "contacts_changed"})
            await hub.send_many([me.id, other.id], {"type": "requests_changed"})
            return person_out(other, "connected", None, viewer_id=me.id)
        return person_out(other, "outgoing", r.id, viewer_id=me.id)

    r = ConnRequest(from_id=me.id, to_id=other.id, via=via)
    session.add(r)
    await session.commit()
    await hub.send(other.id, {"type": "requests_changed", "from": me.id, "name": me.name})
    return person_out(other, "outgoing", r.id, viewer_id=me.id)


async def _pending_for(session: AsyncSession, request_id: str) -> ConnRequest:
    r = await session.get(ConnRequest, request_id)
    if not r or r.status != "pending":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This request is no longer waiting.")
    return r


@router.post("/requests/{request_id}/accept", response_model=PersonOut)
async def accept_request(request_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    r = await _pending_for(session, request_id)
    if r.to_id != me.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This request is no longer waiting.")
    other = await session.get(User, r.from_id)
    await connect(session, me.id, r.from_id, via=r.via)
    await session.commit()
    await hub.send_many([me.id, r.from_id], {"type": "contacts_changed"})
    await hub.send_many([me.id, r.from_id], {"type": "requests_changed"})
    return person_out(other, "connected", None, viewer_id=me.id)


@router.post("/requests/{request_id}/decline")
async def decline_request(request_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    r = await _pending_for(session, request_id)
    if r.to_id != me.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This request is no longer waiting.")
    r.status, r.responded_at = "declined", utcnow()
    await session.commit()
    # The sender is not told it was declined; their request simply stays unanswered.
    await hub.send(me.id, {"type": "requests_changed"})
    return {"ok": True}


@router.post("/requests/{request_id}/cancel")
async def cancel_request(request_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    r = await _pending_for(session, request_id)
    if r.from_id != me.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This request is no longer waiting.")
    r.status, r.responded_at = "cancelled", utcnow()
    await session.commit()
    await hub.send_many([me.id, r.to_id], {"type": "requests_changed"})
    return {"ok": True}


# ---- blocking ---------------------------------------------------------------------------

@router.get("/blocks", response_model=list[PersonOut])
async def list_blocks(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Block).where(Block.owner_id == me.id).order_by(Block.created_at.desc()))
    ids = [b.blocked_id for b in rows.scalars()]
    if not ids:
        return []
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars()}
    return [person_out(users[i], "blocked", None, viewer_id=me.id) for i in ids if i in users]


@router.post("/users/{user_id}/block")
async def block_user(user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Ends the connection (if any), drops pending requests, and hides you from each other."""
    other = await session.get(User, user_id)
    if not other or other.id == me.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    if not await i_blocked(session, me.id, other.id):
        session.add(Block(owner_id=me.id, blocked_id=other.id))
    conn = await get_connection(session, me.id, other.id)
    if conn and conn.status == "active":
        await end_connection(session, conn, me.id)
    pending = await session.execute(
        select(ConnRequest).where(
            ConnRequest.status == "pending",
            or_((ConnRequest.from_id == me.id) & (ConnRequest.to_id == other.id), (ConnRequest.from_id == other.id) & (ConnRequest.to_id == me.id)),
        )
    )
    for r in pending.scalars():
        r.status, r.responded_at = "cancelled", utcnow()
    await session.commit()
    from .calls import end_calls_between  # noqa: PLC0415 (avoid import cycle)

    await end_calls_between(session, me.id, other.id)
    await hub.send_many([me.id, other.id], {"type": "contacts_changed"})
    await hub.send_many([me.id, other.id], {"type": "requests_changed"})
    return {"ok": True}


@router.post("/users/{user_id}/unblock")
async def unblock_user(user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Block).where(Block.owner_id == me.id, Block.blocked_id == user_id))
    for b in rows.scalars():
        await session.delete(b)
    await session.commit()
    await hub.send(me.id, {"type": "contacts_changed"})
    return {"ok": True}
