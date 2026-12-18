"""Encryption at rest and retention for verification data.

  - Face templates: XChaCha20-Poly1305 (libsodium via PyNaCl), key = VERIFY_KEY (32 bytes, .env). The user id is the
    associated data, so a sealed template copied onto another account's row doesn't open.
  - ID images of a check that ended in "review": sealed the same way into <DATA_DIR>/verify/<random>.bin, kept at
    most REVIEW_DAYS (7) for the operator, deleted on approve / reject / account deletion / by the sweeper.
  - Everything else (frames, ID photos of any other outcome) never touches the disk.

Losing VERIFY_KEY = every template is unreadable (people enrol again). Leaking it + the database = templates are
readable. Keep it only in .env; it is not in backups of the database."""

from __future__ import annotations

import base64
import json
import logging
import secrets
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from ..config import settings

REVIEW_DAYS = 7
_PREFIX = "v1."


class VerifyNotConfigured(RuntimeError):
    pass


def key() -> bytes:
    raw = settings.verify_key
    if not raw:
        raise VerifyNotConfigured("VERIFY_KEY is missing in .env")
    try:
        k = bytes.fromhex(raw) if len(raw) == 64 and all(c in "0123456789abcdefABCDEF" for c in raw) else base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except Exception as e:  # noqa: BLE001
        raise VerifyNotConfigured("VERIFY_KEY is not valid base64url") from e
    if len(k) != 32:
        raise VerifyNotConfigured("VERIFY_KEY must be 32 bytes")
    return k


def configured() -> bool:
    try:
        key()
        return True
    except VerifyNotConfigured:
        return False


def seal(plaintext: bytes, aad: bytes) -> bytes:
    from nacl.bindings import crypto_aead_xchacha20poly1305_ietf_encrypt as enc  # noqa: PLC0415

    nonce = secrets.token_bytes(24)
    return nonce + enc(plaintext, aad, nonce, key())


def unseal(blob: bytes, aad: bytes) -> bytes:
    from nacl.bindings import crypto_aead_xchacha20poly1305_ietf_decrypt as dec  # noqa: PLC0415

    return dec(blob[24:], aad, blob[:24], key())  # raises nacl.exceptions.CryptoError when tampered / wrong key / wrong user


def seal_template(user_id: str, vector: np.ndarray) -> str:
    data = np.asarray(vector, dtype="<f4").tobytes()
    return _PREFIX + base64.urlsafe_b64encode(seal(data, b"hey-face-template-v1:" + user_id.encode())).decode()


def open_template(user_id: str, sealed: str) -> np.ndarray:
    if not sealed.startswith(_PREFIX):
        raise ValueError("unknown template format")
    data = unseal(base64.urlsafe_b64decode(sealed[len(_PREFIX):]), b"hey-face-template-v1:" + user_id.encode())
    return np.frombuffer(data, dtype="<f4").copy()


# ---- one ID = one account (7.1) -----------------------------------------------------------------------------------

def fingerprint(doc_type: str, country: str | None, number: str | None) -> str | None:
    """HMAC-SHA256(VERIFY_KEY, "doc_type|country|NUMBER") as hex — what is stored INSTEAD of a document number, so the
    same document can be recognised on a second account without the number ever being kept. Keyed: without
    VERIFY_KEY nobody can test a guessed number against the database. The number is normalised (letters and digits
    only, upper case) so spacing and hyphens don't matter. No number -> None."""
    import hashlib  # noqa: PLC0415
    import hmac  # noqa: PLC0415

    norm = "".join(ch for ch in (number or "").upper() if ch.isascii() and ch.isalnum())
    if not norm:
        return None
    return hmac.new(key(), f"{doc_type}|{country or ''}|{norm}".encode(), hashlib.sha256).hexdigest()


# ---- review images ---------------------------------------------------------------------------------------------

def _review_path(name: str) -> Path:
    safe = "".join(ch for ch in name if ch.isalnum())
    return settings.verify_dir / f"{safe}.bin"


def save_review(user_id: str, images: dict[str, bytes]) -> str:
    """Seals {"front": jpeg, "back": jpeg} into one file; returns its name (kept on the user's verification row)."""
    settings.verify_dir.mkdir(parents=True, exist_ok=True)
    name = secrets.token_hex(16)
    payload = json.dumps({k: base64.b64encode(v).decode() for k, v in images.items() if v}).encode()
    _review_path(name).write_bytes(seal(payload, b"hey-review-v1:" + user_id.encode()))
    return name


def load_review(user_id: str, name: str) -> dict[str, bytes]:
    payload = unseal(_review_path(name).read_bytes(), b"hey-review-v1:" + user_id.encode())
    return {k: base64.b64decode(v) for k, v in json.loads(payload).items()}


def delete_review(name: str | None) -> bool:
    """Remove one sealed review file. Returns True if it is gone (deleted, or never there).

    v8.0 (SECURITY-AUDIT.md H2): these are photographs of government ID, so a delete that silently failed was the
    worst version of this bug. The failure is reported to the caller and logged instead of raising into it."""
    if not name:
        return True
    try:
        _review_path(name).unlink(missing_ok=True)
        return True
    except OSError as exc:
        logging.getLogger("hey.verify").warning("could not delete review image %s: %s", name, exc.__class__.__name__)
        return False


def review_deadline(now: datetime) -> datetime:
    return now + timedelta(days=REVIEW_DAYS)
