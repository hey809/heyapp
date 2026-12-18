"""v5.1 §5 — emergency wipe (SOS switch). Per user, on the server: after N days without sending a message the
sweeper wipes the person's chats everywhere (see app/lifecycle.py `wipe_user`). Any of the user's signed-in
devices may change it (a linked browser too); the apps confirm the consequence in a dialog before turning it on."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import as_utc, get_session, utcnow
from ..lifecycle import sos_wipe_at, wipe_user
from ..models import User
from ..schemas import SosIn, SosOut, WipeIn
from ..security import current_user
from ..services import touch_sent

router = APIRouter(prefix="/api/me/sos", tags=["sos"])


def sos_out(u: User) -> SosOut:
    return SosOut(
        after_seconds=u.sos_after_seconds or 0, last_sent_at=as_utc(u.last_sent_at),
        wipe_at=sos_wipe_at(u), warned=u.sos_warned_at is not None and bool(u.sos_after_seconds),
    )


@router.get("", response_model=SosOut)
async def get_sos(me: User = Depends(current_user)):
    return sos_out(me)


@router.put("", response_model=SosOut)
async def set_sos(body: SosIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """`after_seconds`: 0 (off), 86400, 259200, 604800, 1209600 or 2592000. Turning it on or changing the period
    also restarts the clock (like "I'm here"), so a long-quiet account is never wiped the moment it is enabled."""
    if body.after_seconds != (me.sos_after_seconds or 0):
        me.sos_after_seconds = body.after_seconds
        if body.after_seconds:
            touch_sent(me)
        else:
            me.sos_warned_at = None
        await session.commit()
    return sos_out(me)


@router.post("/checkin", response_model=SosOut)
async def checkin(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """"I'm here": resets the clock without sending a message (and clears the warning)."""
    touch_sent(me)
    await session.commit()
    return sos_out(me)


@router.post("/wipe-now")
async def wipe_now(body: WipeIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Runs the wipe at once (`{"confirm":"WIPE"}`). Irreversible; every token of the account stops working,
    including the one that made this call."""
    now = utcnow()
    counts = await wipe_user(session, me, now)
    return {"ok": True, "wiped_at": now.isoformat(), "deleted": counts}

