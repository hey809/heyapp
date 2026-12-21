"""v5.2 reports (App Store guideline 1.2: a way to report objectionable content and abusive users).

POST /api/reports {"user_id","group_id"?,"reason":"spam|harassment|illegal|other","note"?,
                   "messages":[{"id","kind","text","sent_at"}]}   → 201 {"ok":true,"id":"<report id>"}

Messages are end-to-end encrypted, so the server can't see what was said: `messages` are plaintexts the reporter's own
device decrypted and chose to disclose (at most 20, text ≤ 4000 characters each). For each one the server records a
`server_check` from what it CAN see — whether a message with that id really exists in that chat, who sent it and its
kind (match = sent by the reported person; context = sent by the reporter; mismatch = exists but another kind or chat;
not_found = no such message, e.g. it disappeared). It can't verify the text. The operator reviews reports with
`python -m app.tools.reports list|show <id>|resolve <id> [--ban]`. At most 10 reports per user per hour."""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import as_utc, get_session
from ..models import Group, GroupMember, GroupMessage, Message, Report, User
from ..schemas import INT32_MAX, ReportIn, ReportOut
from ..security import current_user, report_limit

router = APIRouter(prefix="/api/reports", tags=["reports"])
log = logging.getLogger("hey.reports")


async def _check(session: AsyncSession, item, reporter_id: str, user_id: str, group_id: str | None) -> str:
    try:
        mid = int(item.id)
    except (TypeError, ValueError):
        return "not_found"
    if not 1 <= mid <= INT32_MAX:  # no message has this id, and the database can't even be asked (night 2)
        return "not_found"
    if group_id:
        m = await session.get(GroupMessage, mid)
        if not m or m.group_id != group_id or m.deliver_at is not None:
            return "not_found"
        sender_ok = {user_id: "match", reporter_id: "context"}.get(m.sender_id or "")
    else:
        m = await session.get(Message, mid)
        if not m or m.deliver_at is not None or {m.sender_id, m.recipient_id} != {reporter_id, user_id}:
            return "not_found"
        sender_ok = "match" if m.sender_id == user_id else "context"
    if sender_ok is None or (item.kind and m.kind != item.kind):
        return "mismatch"
    return sender_ok


@router.post("", response_model=ReportOut, status_code=201)
async def report(body: ReportIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if body.user_id == me.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't report yourself.")
    await report_limit.acheck(me.id)
    other = await session.get(User, body.user_id)
    if not other:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    subject = {
        "name": other.name, "username": other.username, "headline": other.headline, "bio": other.bio,
        "company": other.company, "title": other.title, "location": other.location, "website": other.website,
        "has_avatar": bool(other.avatar_id),
    }
    if body.group_id:
        g = await session.get(Group, body.group_id)
        member = (await session.execute(
            select(GroupMember.id).where(GroupMember.group_id == body.group_id, GroupMember.user_id == me.id)
        )).first() if g else None
        if not g or not member:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
        subject["group"] = {"name": g.name, "description": g.description or "", "kind": g.kind}
    messages = []
    for item in body.messages:
        messages.append({
            "id": item.id, "kind": item.kind, "text": item.text,
            "sent_at": as_utc(item.sent_at).isoformat() if item.sent_at else None,
            "server_check": await _check(session, item, me.id, other.id, body.group_id),
        })
    r = Report(
        reporter_id=me.id, user_id=other.id, group_id=body.group_id, reason=body.reason, note=(body.note or "").strip(),
        messages=json.dumps(messages, ensure_ascii=False), subject=json.dumps(subject, ensure_ascii=False),
    )
    session.add(r)
    await session.commit()
    # Night 2: the terms promise review within 24 hours, so a new report shows up in the server log for the operator.
    # Ids and the reason only — never the note, a disclosed message or a phone number.
    log.warning("new report %s (%s, %d message(s)) — review with: python -m app.tools.reports show %s",
                r.id, body.reason, len(messages), r.id)
    return ReportOut(ok=True, id=r.id)
