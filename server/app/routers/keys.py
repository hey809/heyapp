"""End-to-end keys (PROTOCOL.md §4, §5.1).

The phone is the primary device: its Ed25519 sign key is the account identity. Its device id is the user's id, so
it can certify itself (`cert = sign(sk, "HeyDevice/v1" || user_id || sign_pk)`) before the server has a row for it.
A linked web device becomes active only after the phone certifies its key (POST /api/keys/certify).
Bundles (GET /api/keys/{user_id}) list only active devices: that is what senders encrypt to."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session, utcnow
from ..e2ee import bundles_for, can_see_keys, check_cert, check_prekey, device_out
from ..models import Device, PrekeyMark, User
from ..realtime import hub
from ..schemas import BundleOut, CertifyIn, DeviceKeysIn, DeviceOut, DeviceRegisterOut, PrekeyIn
from ..security import Auth, create_token, current_auth, current_user

router = APIRouter(prefix="/api/keys", tags=["keys"])


def _is_phone(auth: Auth) -> bool:
    """A phone token: one without a device (from before v5) or one whose device is the phone itself."""
    return auth.device is None or auth.device.kind == "phone"


MARKS_KEPT = 16  # replaced identity keys remembered per phone (each change of key signs every session out)


async def _remember_mark(session: AsyncSession, device_id: str, sign_pk: str | None, spk_id: int | None) -> None:
    """The highest prekey id `sign_pk` has shown on this phone, kept for when that key comes back."""
    if not sign_pk or not spk_id:
        return
    mark = await session.get(PrekeyMark, (device_id, sign_pk))
    if mark is None:
        session.add(PrekeyMark(device_id=device_id, sign_pk=sign_pk, spk_id=spk_id, at=utcnow()))
    else:
        mark.spk_id, mark.at = max(mark.spk_id, spk_id), utcnow()
    await session.flush()
    old = (await session.execute(
        select(PrekeyMark.sign_pk).where(PrekeyMark.device_id == device_id).order_by(PrekeyMark.at.desc()).offset(MARKS_KEPT)
    )).scalars().all()
    if old:
        await session.execute(delete(PrekeyMark).where(PrekeyMark.device_id == device_id, PrekeyMark.sign_pk.in_(old)))


@router.post("/device", response_model=DeviceRegisterOut)
async def register_device(body: DeviceKeysIn, auth: Auth = Depends(current_auth), session: AsyncSession = Depends(get_session)):
    """§4.1 — the phone registers its keys right after sign-in. `cert` is made with its own key. The response carries
    a fresh token with `dev` = the phone's device id (= the user's id); the app replaces its token with it.
    Re-registering with a new key (re-install) replaces the account identity: every other device of the user becomes
    inactive until the phone certifies it again, and contacts see the "line re-issued" alert.
    A linked web device may call this with kind "web" only to refresh its prekey fields (same sign_pk)."""
    me = auth.user
    check_prekey(body.sign_pk, body.spk_id, body.spk_pk, body.spk_sig)

    if body.kind == "web":
        d = auth.device
        if d is None or d.kind != "web":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only a linked web device can refresh its keys here.")
        if d.sign_pk != body.sign_pk:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This device's identity key doesn't match the one it was linked with.")
        if d.spk_id and body.spk_id < d.spk_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The prekey id must not go backwards.")
        d.spk_id, d.spk_pk, d.spk_sig = body.spk_id, body.spk_pk, body.spk_sig
        await session.commit()
        return DeviceRegisterOut(device=device_out(d, current=True), token=create_token(me, d))

    if not _is_phone(auth):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the phone can register the account's identity key.")
    if not body.cert:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The phone's certificate (cert) is missing.")
    device_id = me.id
    check_cert(body.sign_pk, device_id, body.sign_pk, body.cert)

    phone = await session.get(Device, device_id)
    new_key = phone is None or phone.sign_pk != body.sign_pk
    if phone is not None and new_key:
        # Night 5 (N5-B1-1c): the id a key showed is remembered when the key is replaced, and a key that comes back
        # may not show a lower one. The row below only knows the current key's id, so K1 at id 9, then K2, then K1
        # again at id 1 was accepted here, and every contact's app (which remembers 9 for K1) dropped the device.
        await _remember_mark(session, device_id, phone.sign_pk, phone.spk_id)
        seen = await session.get(PrekeyMark, (device_id, body.sign_pk))
        if seen is not None and body.spk_id < seen.spk_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The prekey id must not go backwards.")
    if phone is None:
        phone = Device(id=device_id, user_id=me.id, name=(body.name or "").strip()[:80] or "Phone", kind="phone", token_version=-1, active=False)
        session.add(phone)  # token_version -1 + the bump below = 0 for a first registration
    elif not new_key and phone.spk_id and body.spk_id < phone.spk_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The prekey id must not go backwards.")
    if body.name:
        phone.name = body.name.strip()[:80] or phone.name
    phone.kind, phone.revoked_at, phone.active = "phone", None, True
    phone.sign_pk, phone.cert = body.sign_pk, body.cert
    phone.spk_id, phone.spk_pk, phone.spk_sig = body.spk_id, body.spk_pk, body.spk_sig
    if new_key:
        me.identity_pk = body.sign_pk
        # Certs made with the old identity are worthless: every other device waits for a new cert from this phone.
        await session.execute(update(Device).where(Device.user_id == me.id, Device.id != device_id).values(active=False, cert=None))
    # A new identity, or a fresh sign-in (a device-less token) even with the same key: the phone's earlier session is
    # signed out — and (N2-H1, N2-V2, docs/SECURITY-AUDIT.md Night 2) so is every device-less token /auth/verify handed
    # out before now. Those carry this number as `pv` (security.py), so one kept by whoever once had the SMS code can't
    # come back later and re-register the identity, whether or not the owner's next sign-in changed the key.
    # Linked browsers keep their tokens: on a new key they wait for the phone's "Confirm" (a new cert), as before.
    bumped = new_key or auth.device is None
    if bumped:
        phone.token_version += 1
    await session.commit()
    await hub.send(me.id, {"type": "devices_changed"})
    if bumped:
        # N2-V1: the replaced session's live socket goes too. Only sockets opened with an older phone version close;
        # this app opens its socket with the token in this answer.
        await hub.close_stale_phone(me.id, phone.token_version)
    return DeviceRegisterOut(device=device_out(phone, current=True), token=create_token(me, phone))


@router.post("/certify", response_model=DeviceOut)
async def certify_device(body: CertifyIn, auth: Auth = Depends(current_auth), session: AsyncSession = Depends(get_session)):
    """§4.2 step 3 — the phone certifies a linked device: `cert = sign(phone.sk, "HeyDevice/v1" || device_id || sign_pk)`.
    Phone only. The device becomes active: it appears in bundles and receives envelopes from now on."""
    me = auth.user
    if not _is_phone(auth):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only your phone can certify a device.")
    if not me.identity_pk:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Register this phone's keys first.")
    d = await session.get(Device, body.device_id)
    if not d or d.user_id != me.id or d.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    if d.kind == "phone":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The phone certifies itself when it registers its keys.")
    if not d.has_keys:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This device was linked without keys. Remove it and link it again.")
    check_cert(me.identity_pk, d.id, d.sign_pk, body.cert)
    d.cert, d.active = body.cert, True
    await session.commit()
    await hub.send(me.id, {"type": "devices_changed"})
    return device_out(d)


@router.post("/prekey", response_model=DeviceOut)
async def rotate_prekey(body: PrekeyIn, auth: Auth = Depends(current_auth), session: AsyncSession = Depends(get_session)):
    """§4.3 — rotate this device's signed prekey (at most once per 7 days on the client side). The signature is
    checked against this device's own sign key; the id must not go backwards."""
    d = auth.device
    if d is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Register this phone's keys first (POST /api/keys/device).")
    if not d.sign_pk:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This device was linked without keys. Remove it and link it again.")
    check_prekey(d.sign_pk, body.spk_id, body.spk_pk, body.spk_sig)
    if d.spk_id and body.spk_id < d.spk_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The prekey id must not go backwards.")
    d.spk_id, d.spk_pk, d.spk_sig = body.spk_id, body.spk_pk, body.spk_sig
    await session.commit()
    return device_out(d, current=True)


@router.get("/{user_id}", response_model=BundleOut)
async def user_keys(user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """§5.1 — someone's key bundle: the account identity key and every active, certified device with its prekey.
    Allowed for myself, my connections, fellow group members, and people with a pending request between us."""
    other = await session.get(User, user_id)
    if not other:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found.")
    if not await can_see_keys(session, me.id, other.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only fetch keys of your connections, group members and pending requests.")
    return (await bundles_for(session, [other]))[0]
