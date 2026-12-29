"""Linked devices (the web app). Like WhatsApp Web: the device shows a QR, the phone scans and approves it.

Flow for the web team (PROTOCOL.md §4.2):
  0. Make the device keys (sign, spk) in the browser.
  1. POST /api/devices/link/start {"name": "Chrome on Windows", "kind": "web", "sign_pk", "spk_id", "spk_pk", "spk_sig"}
     (no auth) -> {link_id, qr_text, expires_in}. The public keys travel to the phone through the server.
  2. Show qr_text as a QR code. The Hey app scans it (Linked devices -> Link a device), then certifies the
     device's key with the account identity (POST /api/keys/certify). Only then is the device *active*: it appears
     in key bundles and receives envelopes.
  3. Poll GET /api/devices/link/{link_id} every 2 s                     (no auth)  -> {status, token, user, device_id}
     status "approved" carries the token exactly once; then it becomes "used".
  4. Use `Authorization: Bearer <token>` for every other endpoint and `/api/ws?token=...`,
     exactly like the phone. Revoking the device on the phone makes the token invalid at once.
A link started without keys (an old client) creates a device that can never become active: it can read nothing
new and cannot send.
"""

import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import as_utc, get_session, utcnow
from ..e2ee import check_prekey, device_out
from ..models import Device, LinkRequest, User
from ..realtime import hub
from ..schemas import DeviceOut, LinkApproveIn, LinkApproveOut, LinkKeysOut, LinkPollIn, LinkStartIn, LinkStartOut, LinkStatusOut
from ..security import Auth, auth_limit, create_token, current_auth, current_device, current_user
from ..services import me_out

router = APIRouter(prefix="/api/devices", tags=["devices"])

LINK_MINUTES = 5
QR_PREFIX = "hey://link/"
# Night 5 (N5-A1-3): linked devices one account may have at a time (revoked ones do not count; the phone is extra).
# Every certified device is one more envelope in every message anyone sends that person, and a send carries at most
# 500 envelopes (schemas.py), so without a ceiling one group member with a few hundred linked browsers made every send
# to the group fail for everyone. 5 keeps a full group far inside that: 50 members x (1 phone + 5) = 300 envelopes.
MAX_LINKED_DEVICES = 5
# Night 5 (N5-A1-7): how long a link request row is kept. It is useless after LINK_MINUTES unless approved; an
# approved one is collected by the browser within seconds. See purge_link_requests.
LINK_KEEP = timedelta(hours=1)


async def purge_link_requests(session: AsyncSession, now: datetime | None = None) -> int:
    """Night 5 (N5-A1-7; first audit L5): delete link requests older than LINK_KEEP. Run by the sweeper
    (app/lifecycle.py). POST /link/start needs no account and its rows were never deleted; worse, a link that was
    approved but never collected kept a working account token in its row, and so in every database backup, for the
    token's whole life. The browser collects within seconds of the scan, so an hour loses nobody anything."""
    cutoff = (now or utcnow()) - LINK_KEEP
    done = await session.execute(delete(LinkRequest).where(LinkRequest.created_at < cutoff))
    await session.commit()
    return done.rowcount or 0


@router.post("/link/start", response_model=LinkStartOut, dependencies=[Depends(auth_limit)])
async def link_start(body: LinkStartIn, session: AsyncSession = Depends(get_session)):
    keys = (body.sign_pk, body.spk_id, body.spk_pk, body.spk_sig)
    if any(k is not None for k in keys) and not all(k is not None for k in keys):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Send all of sign_pk, spk_id, spk_pk and spk_sig, or none.")
    if body.sign_pk is not None:
        check_prekey(body.sign_pk, body.spk_id, body.spk_pk, body.spk_sig)
    req = LinkRequest(
        secret=secrets.token_urlsafe(32), device_name=body.name[:80] or "Web",  # name cleaned by the schema (N3-5)
        kind=body.kind[:16] or "web",
        expires_at=utcnow() + timedelta(minutes=LINK_MINUTES),
        sign_pk=body.sign_pk, spk_id=body.spk_id, spk_pk=body.spk_pk, spk_sig=body.spk_sig,
    )
    session.add(req)
    await session.commit()
    return LinkStartOut(link_id=req.id, qr_text=QR_PREFIX + req.secret, expires_in=LINK_MINUTES * 60)


@router.post("/link/status", response_model=LinkStatusOut)
async def link_status_post(body: LinkPollIn, session: AsyncSession = Depends(get_session)):
    """First audit M3: the same poll with the link id in the body instead of the URL (URLs end up in proxy logs, and
    this id is a bearer secret until the token is collected). GET /link/{link_id} stays for current web apps."""
    return await link_status(body.link_id, session)


@router.get("/link/{link_id}", response_model=LinkStatusOut)
async def link_status(link_id: str, session: AsyncSession = Depends(get_session)):
    req = await session.get(LinkRequest, link_id)
    if not req:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown link.")
    if req.status == "pending" and as_utc(req.expires_at) < utcnow():
        req.status = "expired"
        await session.commit()
    if req.status == "approved" and req.token:
        token, device_id = req.token, req.device_id
        # Claimed with a conditional UPDATE, not by assigning the fields: the browser polls this every 2 s, so two
        # polls (two tabs, or a retry after a timeout) used to overlap, both read `approved` with the token still
        # set, and both be handed the same device token. The second UPDATE waits on this row's lock and then
        # matches nothing, so exactly one caller ever carries the token away.
        claim = await session.execute(
            update(LinkRequest)
            .where(LinkRequest.id == req.id, LinkRequest.status == "approved", LinkRequest.token.is_not(None))
            .values(status="used", token=None)
        )
        if claim.rowcount != 1:
            await session.rollback()
            return LinkStatusOut(status="used")
        device = await session.get(Device, device_id)
        user = await session.get(User, device.user_id) if device else None
        await session.commit()
        return LinkStatusOut(status="approved", token=token, user=me_out(user) if user else None, device_id=device_id)
    return LinkStatusOut(status=req.status)


@router.post("/link/approve", response_model=LinkApproveOut)
async def link_approve(body: LinkApproveIn, auth: Auth = Depends(current_auth), session: AsyncSession = Depends(get_session)):
    """The phone scanned the QR: create the device and hand its token to the waiting link request. The response
    carries `keys` (device_id, sign_pk) so the phone can make the cert and call POST /api/keys/certify.

    Night 3 (N3-1): the phone only — the same rule as POST /api/keys/certify. A linked browser's token could approve
    links too, so whoever stole one (XSS, a shared computer) linked a second device of their own, and that one stayed
    signed in after the owner revoked the browser they knew about. No web app calls this."""
    me = auth.user
    # Night 5 (N5-A1-1): and only the phone's OWN device token, not the device-less token /auth/verify hands out.
    # That one lives a day and dies when the phone registers its keys (N2-H1, N2-V2, N3-12), but it could approve a
    # link here, and a linked browser's token lasts TOKEN_DAYS, renews itself (POST /api/keys/device, kind "web") and
    # is kept on purpose when the phone re-registers. One sign-in code bought a session that outlived all of that.
    if auth.device is None or auth.device.kind != "phone":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Link new devices from your phone.")
    secret = body.code.strip()
    if secret.startswith(QR_PREFIX):
        secret = secret[len(QR_PREFIX):]
    req = (await session.execute(select(LinkRequest).where(LinkRequest.secret == secret))).scalar_one_or_none()
    if not req or req.status != "pending" or as_utc(req.expires_at) < utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This QR code has expired. Refresh the page and scan again.")
    # Night 5 (N5-A1-3): the ceiling, checked before the QR is claimed so a refused scan does not burn it. The
    # account's row is locked first (PostgreSQL; SQLite has one writer anyway) so two scans at once cannot both
    # count "one place left".
    await session.execute(select(User.id).where(User.id == me.id).with_for_update())
    linked = (await session.execute(
        select(func.count()).select_from(Device).where(Device.user_id == me.id, Device.id != me.id, Device.revoked_at.is_(None))
    )).scalar_one()
    if linked >= MAX_LINKED_DEVICES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"You can link up to {MAX_LINKED_DEVICES} devices. Remove one under Linked devices, then scan again.")
    # Claimed with a conditional UPDATE before anything is created, like link_status's token claim. Reading
    # `pending` above is not enough: two scans of one QR code (a double tap, a retry) both read it and both
    # created a device. This UPDATE is the first write of the transaction, so it takes the row lock on
    # PostgreSQL and SQLite's write lock, and the second caller matches nothing once the first commits.
    claim = await session.execute(
        update(LinkRequest)
        .where(LinkRequest.id == req.id, LinkRequest.status == "pending")
        .values(status="approved")
    )
    if claim.rowcount != 1:
        await session.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This QR code was already used. Refresh the page and scan again.")
    device = Device(
        user_id=me.id, name=req.device_name, kind=req.kind if req.kind != "phone" else "web",
        sign_pk=req.sign_pk, spk_id=req.spk_id, spk_pk=req.spk_pk, spk_sig=req.spk_sig, active=False,
    )
    session.add(device)
    await session.flush()
    req.device_id = device.id
    req.token = create_token(me, device)
    req.status = "approved"
    await session.commit()
    await hub.send(me.id, {"type": "devices_changed"})
    keys = LinkKeysOut(device_id=device.id, sign_pk=device.sign_pk) if device.sign_pk else None
    return LinkApproveOut(**device_out(device).model_dump(), keys=keys)


@router.get("", response_model=list[DeviceOut])
async def list_devices(me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """All my devices: the phone (once it registered its keys) and every linked device. `active` says whether a
    device is certified (gets envelopes); `fingerprint` is base64url(H20("HeyFP/v1" || sign_pk))."""
    rows = await session.execute(select(Device).where(Device.user_id == me.id, Device.revoked_at.is_(None)).order_by(Device.created_at.desc()))
    return [device_out(d, current=bool(device and d.id == device.id)) for d in rows.scalars()]


@router.delete("/{device_id}")
async def revoke_device(device_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Signs that device out immediately and drops it from key bundles."""
    d = await session.get(Device, device_id)
    if not d or d.user_id != me.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    if d.kind == "phone":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That's your phone. Sign out from Settings instead.")
    d.revoked_at = utcnow()
    d.token_version += 1
    d.active, d.cert = False, None  # SEC2 (night 3): a removed device keeps no certificate
    d.push_token = d.voip_token = d.push_platform = None
    await session.commit()
    await hub.send(me.id, {"type": "devices_changed", "revoked": d.id})
    await hub.close_device(me.id, d.id)  # N2-M1: its token is dead; its open socket must not keep streaming
    return {"ok": True}


@router.get("/current", response_model=DeviceOut | None)
async def current_device_info(me: User = Depends(current_user), device: Device | None = Depends(current_device)):
    """The device this token belongs to: a linked device, or the phone once it registered its keys
    (null for a phone token from before v5)."""
    if not device:
        return None
    return device_out(device, current=True)


@router.post("/logout")
async def logout_device(me: User = Depends(current_user), device: Device | None = Depends(current_device), session: AsyncSession = Depends(get_session)):
    """Log out of THIS linked device (the web app's "Log out"). The phone stays signed in."""
    if not device or device.kind == "phone":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This isn't a linked device.")
    device.revoked_at = utcnow()
    device.token_version += 1
    device.active, device.cert = False, None  # SEC2 (night 3)
    device.push_token = device.voip_token = device.push_platform = None
    await session.commit()
    await hub.send(me.id, {"type": "devices_changed"})
    await hub.close_device(me.id, device.id)  # N2-M1
    return {"ok": True}
