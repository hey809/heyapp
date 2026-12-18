"""v5.2 push registration (APNs); v8.0 Android as well (FCM). One push token + one VoIP token per device, stored on
the device row.

POST   /api/push/register {"platform":"ios","token":hex,"voip_token":hex|null,"sandbox":bool} → {"ok":true,"push":bool}
POST   /api/push/register {"platform":"android","token":"<FCM registration token>"}      → {"ok":true,"push":bool}
DELETE /api/push/register                                                                → {"ok":true}  (sign-out)
GET    /api/push/threads → {"threads": {thread-id: {"chat":"direct","with":uid} | {"chat":"group","group_id":gid}}}

`push` says whether a device of THAT platform would actually receive anything (APNs set up for iOS, FCM for
Android). The two token formats have nothing in common and are validated apart (app/schemas.py): an iOS token is
64–200 hex characters and is lower-cased; an FCM token is mixed-case base64url up to a few thousand characters and
is stored byte for byte. Android has no separate VoIP token — a call arrives as a high-priority data message.

A token is unique to one app install: registering it moves it away from any other device row (another account signed
in on the same phone earlier), so a phone never gets notifications for an account that is no longer signed in."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import push
from ..db import get_session, utcnow
from ..models import Device, User
from ..schemas import PushRegisterIn, PushRegisterOut, PushThreadsOut
from ..security import current_device, current_user

router = APIRouter(prefix="/api/push", tags=["push"])


def _need_device(device: Device | None) -> Device:
    if device is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Update Hey to get notifications.")
    return device


@router.post("/register", response_model=PushRegisterOut)
async def register(body: PushRegisterIn, me: User = Depends(current_user), device: Device | None = Depends(current_device),
                   session: AsyncSession = Depends(get_session)):
    d = _need_device(device)
    # 8.0: APNs tokens are hex, so case carries no information and Apple is happiest with lower case. An FCM
    # registration token is mixed-case base64url and MUST be stored exactly as the phone sent it — lower-casing it
    # yields a token Google does not know, and every Android notification is silently dropped.
    token = body.token.lower() if body.platform == "ios" else body.token
    voip = body.voip_token.lower() if body.voip_token else None  # iOS only (the schema refuses it on Android)
    others = [Device.push_token == token, Device.voip_token == token]
    if voip:
        others += [Device.push_token == voip, Device.voip_token == voip]
    await session.execute(
        update(Device).where(Device.id != d.id, or_(*others)).values(push_token=None, voip_token=None, push_platform=None)
    )
    d.push_platform, d.push_token, d.voip_token = body.platform, token, voip
    d.push_sandbox = body.sandbox
    d.push_updated_at = utcnow()
    await session.commit()
    return PushRegisterOut(ok=True, push=push.configured_for(body.platform))


@router.delete("/register")
async def unregister(me: User = Depends(current_user), device: Device | None = Depends(current_device),
                     session: AsyncSession = Depends(get_session)):
    d = _need_device(device)
    await push.clear_push_tokens(session, device_id=d.id)
    await session.commit()
    return {"ok": True}


@router.get("/threads", response_model=PushThreadsOut)
async def threads(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Maps a notification's opaque `thread-id` back to the chat, so tapping it can open that chat."""
    return PushThreadsOut(threads=await push.threads_for(session, me.id))
