"""7.3 D — the identity-recovery token (VERIFY-CONTRACT.md §7.3 D).

A person whose document is already the verified ID of ANOTHER account, and whose enrolled face, name and date of
birth agree with that account's, is offered a token that lets them delete the old account and verify this one. The
token is the only thing standing between a biometric match and the irreversible deletion of somebody's account, so:

  - **signed** (HS256 over SECRET_KEY) with its own `typ`, so an authentication token can never be used as a
    recovery token and a recovery token can never be used as an authentication token (it carries no `sub`);
  - **bound to both user ids** — the account being deleted and the account being verified. Presented by anybody
    else, or for anybody else, it is refused;
  - **short-lived**: 15 minutes, in the token AND in the row the server keeps;
  - **single-use**: the row (`recovery_tokens`) is marked spent before the deletion starts, so a replay cannot run
    the deletion twice;
  - **bound to the state both accounts were in** when it was handed out (`binding`): the phone, name, date of
    birth, sealed face template and document fingerprint of each side. If either account changes anything the
    decision rested on, the token is dead. The three comparisons are made again at redemption regardless — this
    binding also covers what a comparison would no longer notice, such as the old account's number having changed
    after the person was shown it.

Nothing here touches the database or decides anything: app/routers/verify.py does both.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import timedelta

import jwt

from ..config import settings
from ..db import utcnow

TOKEN_MINUTES = 15
TYP = "hey-recover-v1"
_ALG = "HS256"


def binding(*, new_user, new_state, old_user, old_state, fingerprint: str | None) -> str:
    """A keyed digest of everything the offer was decided on. Keyed with SECRET_KEY so it cannot be recomputed
    (or compared offline) without it; it holds no readable field, only the digest."""
    def part(user, state) -> str:
        return "|".join([
            user.id, user.phone or "", (user.name or "").strip().lower(), user.dob.isoformat() if user.dob else "",
            state.face_template or "", state.doc_fingerprint or "", state.id_status or "",
        ])

    material = "\x1e".join([TYP, part(new_user, new_state), part(old_user, old_state), fingerprint or ""])
    return hmac.new(settings.secret_key.encode(), material.encode(), hashlib.sha256).hexdigest()


def mint(jti: str, new_user_id: str, old_user_id: str, bind: str, minutes: int = TOKEN_MINUTES) -> str:
    now = utcnow()
    return jwt.encode({"typ": TYP, "jti": jti, "new": new_user_id, "old": old_user_id, "bind": bind,
                       "iat": now, "exp": now + timedelta(minutes=minutes)}, settings.secret_key, algorithm=_ALG)


def open_token(raw: str) -> dict | None:
    """The payload of a token that is signed by us, of the right kind and not expired; None for anything else
    (the caller answers with one message for every failure, so nothing can be learnt by probing)."""
    try:
        payload = jwt.decode(raw, settings.secret_key, algorithms=[_ALG], options={"require": ["exp", "typ", "jti"]})
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != TYP or not isinstance(payload.get("jti"), str):
        return None
    if not all(isinstance(payload.get(k), str) for k in ("new", "old", "bind")):
        return None
    return payload
