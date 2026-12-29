"""End-to-end encryption support on the server (PROTOCOL.md §1, §4, §5).

The server never decrypts anything. What it does: verify the Ed25519 signatures that bind keys to devices
(`spk_sig`, `cert`), hand out key bundles to people who are allowed to message each other, and check that a
message carries exactly one envelope per active device. Base64url without padding everywhere."""

import base64
import binascii
import hashlib

from fastapi import HTTPException, status
import nacl.bindings as sodium
from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import as_utc
from .models import ConnRequest, Device, GroupMember, User
from .schemas import BundleOut, DeviceBundle, DeviceOut

SPK_DOMAIN = b"HeySPK/v1"
CERT_DOMAIN = b"HeyDevice/v1"
FP_DOMAIN = b"HeyFP/v1"

UPDATE_HEY = "Update Hey to keep messaging."
MISSING_DEVICE = "Missing a device: refresh keys and retry"
TAG_BYTES = 16  # the authentication tag every sealed envelope ends with
_PROBE_SCALAR = bytes(range(1, 33))  # any fixed secret: a small-order point gives zeros with every one of them


# ---- encoding / primitives ----------------------------------------------------------------

def b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64u_decode(text: str, length: int | None = None) -> bytes:
    """base64url without padding (RFC 4648 §5) → bytes. Raises ValueError on bad input or wrong length."""
    if not isinstance(text, str) or not text or any(ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for ch in text):
        raise ValueError("not base64url")
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError) as exc:
        raise ValueError("not base64url") from exc
    if length is not None and len(raw) != length:
        raise ValueError(f"expected {length} bytes")
    # Night 5 (N5-B1-2): ONE spelling per value. The last character of unpadded base64 carries 2 or 4 unused bits,
    # so the same 32 bytes had several spellings, and the server compared key STRINGS: a phone's own key sent again
    # with its last character respelled counted as a new identity. Every encoder writes those bits as zero.
    if b64u_encode(raw) != text:
        raise ValueError("not canonical base64url")
    return raw


_B64U_VALUE = {ch: i for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")}


def b64u_size(text: str) -> int:
    """How many bytes a canonical unpadded base64url text holds, without decoding it (a ciphertext can be 48 KB and
    a group message carries one per device). -1 when it is not canonical base64url."""
    rest = len(text) % 4
    if not text or rest == 1:
        return -1
    last = _B64U_VALUE.get(text[-1], -1)
    if last < 0 or (rest == 2 and last & 0x0F) or (rest == 3 and last & 0x03):
        return -1
    return len(text) * 3 // 4


def usable_x25519(pk: bytes) -> bool:
    """False for a small-order point: X25519 with it gives all zeros for every secret, and libsodium (so both apps)
    fails the call. The same call the apps make, with a fixed scalar: what they refuse is refused here."""
    try:
        sodium.crypto_scalarmult(_PROBE_SCALAR, pk)
        return True
    except Exception:  # noqa: BLE001  (PyNaCl raises its own RuntimeError / CryptoError)
        return False


def usable_signing_key(pk: bytes) -> bool:
    """False for an Ed25519 key with no X25519 form (not in the prime-order group). Signatures can still verify
    under such a key, but every app converts the key before it seals to the device, and drops the device if it
    cannot."""
    try:
        sodium.crypto_sign_ed25519_pk_to_curve25519(pk)
        return True
    except Exception:  # noqa: BLE001
        return False


def verify_signature(pk: bytes, message: bytes, signature: bytes) -> bool:
    try:
        VerifyKey(pk).verify(message, signature)
        return True
    except (BadSignatureError, ValueError):
        return False


def spk_message(spk_id: int, spk_pk: bytes) -> bytes:
    return SPK_DOMAIN + spk_id.to_bytes(4, "big") + spk_pk


def cert_message(device_id: str, sign_pk: bytes) -> bytes:
    return CERT_DOMAIN + device_id.encode("utf-8") + sign_pk


def fingerprint(sign_pk_b64: str | None) -> str | None:
    """fp = H20("HeyFP/v1" || sign_pk), base64url (PROTOCOL.md §1.3). BLAKE2b with a 20-byte digest, unkeyed, is
    exactly libsodium's crypto_generichash(20, …)."""
    if not sign_pk_b64:
        return None
    try:
        pk = b64u_decode(sign_pk_b64, 32)
    except ValueError:
        return None
    return b64u_encode(hashlib.blake2b(FP_DOMAIN + pk, digest_size=20).digest())


# ---- request checks (raise readable 400s) ------------------------------------------------------

def _bad(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail)


def check_prekey(sign_pk_b64: str, spk_id: int, spk_pk_b64: str, spk_sig_b64: str) -> None:
    """spk_sig must be sign(sign.sk, "HeySPK/v1" || spk_id_be32 || spk_pk) by the device's own key."""
    try:
        sign_pk = b64u_decode(sign_pk_b64, 32)
        spk_pk = b64u_decode(spk_pk_b64, 32)
        spk_sig = b64u_decode(spk_sig_b64, 64)
    except ValueError:
        raise _bad("The keys aren't valid: expected base64url of 32-byte keys and a 64-byte signature.") from None
    if not 1 <= spk_id <= 0xFFFFFFFF:
        raise _bad("spk_id must be a positive 32-bit integer.")
    if not verify_signature(sign_pk, spk_message(spk_id, spk_pk), spk_sig):
        raise _bad("The prekey signature doesn't verify.")
    # Night 5 (N5-B1-1): a key the server accepts and the apps refuse is not harmless. Nobody could build a complete
    # envelope set for that account any more, so every send to it failed ("Missing a device"), in each group it is
    # a member of: one member with a modified client could silence a whole group.
    if not usable_signing_key(sign_pk):
        raise _bad("The device key isn't a usable key.")
    if not usable_x25519(spk_pk):
        raise _bad("The prekey isn't a usable key.")


def check_cert(identity_pk_b64: str, device_id: str, sign_pk_b64: str, cert_b64: str) -> None:
    """cert must be sign(identity.sk, "HeyDevice/v1" || device_id || sign_pk)."""
    try:
        identity_pk = b64u_decode(identity_pk_b64, 32)
        sign_pk = b64u_decode(sign_pk_b64, 32)
        cert = b64u_decode(cert_b64, 64)
    except ValueError:
        raise _bad("The certificate isn't valid: expected base64url of a 64-byte signature.") from None
    if not verify_signature(identity_pk, cert_message(device_id, sign_pk), cert):
        raise _bad("The certificate doesn't verify against the account's identity key.")


# ---- devices and bundles -------------------------------------------------------------------------

def device_out(d: Device, current: bool = False) -> DeviceOut:
    return DeviceOut(
        id=d.id, name=d.name, kind=d.kind, created_at=as_utc(d.created_at), last_seen=as_utc(d.last_seen), current=current,
        active=bool(d.active and d.revoked_at is None and d.has_keys and d.cert), fingerprint=fingerprint(d.sign_pk), sign_pk=d.sign_pk,
    )


def is_active(d: Device) -> bool:
    """An active device: certified, not revoked, with a full set of keys. Only these get envelopes."""
    return bool(d.active and d.revoked_at is None and d.has_keys and d.cert)


async def active_devices(session: AsyncSession, user_ids: list[str] | set[str]) -> dict[str, list[Device]]:
    """user_id → that user's active devices (every user in `user_ids` gets an entry, possibly empty)."""
    out: dict[str, list[Device]] = {uid: [] for uid in user_ids}
    if not user_ids:
        return out
    rows = await session.execute(
        select(Device).where(Device.user_id.in_(list(user_ids)), Device.active.is_(True), Device.revoked_at.is_(None)).order_by(Device.created_at)
    )
    for d in rows.scalars():
        if is_active(d):
            out[d.user_id].append(d)
    return out


def bundle_out(user: User, devices: list[Device]) -> BundleOut:
    return BundleOut(
        user_id=user.id, identity_pk=user.identity_pk,
        devices=[
            DeviceBundle(device_id=d.id, kind=d.kind, sign_pk=d.sign_pk, cert=d.cert, spk_id=d.spk_id, spk_pk=d.spk_pk, spk_sig=d.spk_sig)
            for d in devices
        ],
    )


async def bundles_for(session: AsyncSession, users: list[User]) -> list[BundleOut]:
    devs = await active_devices(session, [u.id for u in users])
    return [bundle_out(u, devs[u.id]) for u in users]


async def can_see_keys(session: AsyncSession, me_id: str, other_id: str) -> bool:
    """PROTOCOL.md §5.1: myself, my connections, people with a pending request between us, fellow group members."""
    if me_id == other_id:
        return True
    from .services import is_connected  # noqa: PLC0415  (services imports this module)

    if await is_connected(session, me_id, other_id):
        return True
    pending = await session.execute(
        select(ConnRequest.id).where(
            ConnRequest.status == "pending",
            or_(and_(ConnRequest.from_id == me_id, ConnRequest.to_id == other_id), and_(ConnRequest.from_id == other_id, ConnRequest.to_id == me_id)),
        ).limit(1)
    )
    if pending.first():
        return True
    mine = select(GroupMember.group_id).where(GroupMember.user_id == me_id)
    shared = await session.execute(select(GroupMember.id).where(GroupMember.user_id == other_id, GroupMember.group_id.in_(mine)).limit(1))
    return shared.first() is not None


# ---- envelopes ---------------------------------------------------------------------------------------

def check_envelopes(envelopes, targets: dict[str, Device], from_device_id: str) -> None:
    """Exactly one envelope per active device in `targets` (recipient's and sender's devices), all from the
    sender's own device. Readable 400s otherwise (PROTOCOL.md §5.2)."""
    seen: set[str] = set()
    for e in envelopes:
        if e.from_dev != from_device_id:
            raise _bad("Envelopes must come from the device that sends the message.")
        if e.dev in seen:
            raise _bad("The same device appears twice in the envelopes.")
        seen.add(e.dev)
        if e.dev not in targets:
            raise _bad("One of the envelopes is for an unknown or inactive device: refresh keys and retry.")
        for field, size in (("eph", 32), ("n", 24)):
            try:
                b64u_decode(getattr(e, field), size)
            except ValueError:
                raise _bad(f"Envelope field '{field}' isn't valid.") from None
        if not 1 <= e.spk <= 0xFFFFFFFF:
            raise _bad("Envelope field 'spk' isn't valid.")
        if b64u_size(e.c) <= TAG_BYTES:  # N5-B1-2: one spelling, and more than the 16-byte tag alone
            raise _bad("Envelope field 'c' isn't valid.")
    if set(targets) - seen:
        raise _bad(MISSING_DEVICE)
