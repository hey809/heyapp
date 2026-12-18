"""Aadhaar (India): offline verification only — the Secure QR printed on the card / e-Aadhaar, or OCR of the front.

Secure QR (UIDAI): the QR holds one very long decimal number. number -> bytes (big-endian) -> gzip-decompress ->
    text fields separated by byte 0xFF (ISO-8859-1), then the holder's photo (JPEG 2000), then optional SHA-256
    hashes of e-mail / mobile, then a 256-byte RSA signature (SHA256withRSA, PKCS#1 v1.5) over everything before it.
    Newer codes start with a version field ("V2", ...); older ones start directly with the e-mail/mobile indicator.
    We find the fields by their shape instead of by position, so both layouts (and later versions that only add
    fields) work: the reference id is the 4 last digits of the Aadhaar number + a 17-digit timestamp; the name is
    the field right after it.
The signature is checked against UIDAI's public certificate, which the operator downloads from UIDAI's official
website and points AADHAAR_CERT_PATH at. No certificate -> `signature_ok` is None -> never auto-verified.

The old QR (plain XML, `<PrintLetterBarcodeData uid=... name=...>`) is unsigned: anyone can print one. Treated as
unsigned (review at best).

PRIVACY: the Aadhaar number is never returned, logged or stored. From the QR we keep the name, the photo (in memory,
for the face match, then dropped) and the last 4 digits as "XXXX XXXX 1234". The old XML QR and the OCR text DO
contain the full number: it is cut down to the last 4 digits here, before anything leaves this module."""

from __future__ import annotations

import gzip
import io
import re
import zlib
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import settings

_JP2 = (b"\x00\x00\x00\x0cjP  \r\n\x87\n", b"\xff\x4f\xff\x51")
_REF = re.compile(r"^\d{4}\d{17}$")
_NUMBER = re.compile(r"(?<!\d)(\d{4})[\s-]?(\d{4})[\s-]?(\d{4})(?!\d)")
_STOP = {"government", "india", "govt", "unique", "identification", "authority", "aadhaar", "aadhar", "male", "female",
         "transgender", "dob", "year", "birth", "address", "enrolment", "enrollment", "vid", "download", "issue", "date",
         "mera", "meri", "pehchan", "help", "uidai", "www", "gov"}


@dataclass
class Aadhaar:
    source: str  # secure_qr | xml_qr | ocr
    name: str
    masked: str | None  # "XXXX XXXX 1234"
    signature_ok: bool | None = None  # None = could not be checked (no certificate, or not a signed source)
    photo: np.ndarray | None = field(default=None, repr=False)  # BGR, memory only
    version: str = ""
    # 7.1: for the date-of-birth rule and the one-ID-one-account fingerprint. Memory only, never stored or logged.
    dob: date | None = None
    yob: int | None = None  # older cards print only the year of birth
    reference: str | None = field(default=None, repr=False)  # Secure QR reference id / the number of an old XML QR


def _birth(text: str) -> tuple[date | None, int | None]:
    """"12-08-1974", "12/08/1974", "1974-08-12" or just "1974" -> (date or None, year or None)."""
    t = (text or "").strip()
    m = re.fullmatch(r"(\d{2})[-/.](\d{2})[-/.](\d{4})", t)
    iso = re.fullmatch(r"(\d{4})[-/.](\d{2})[-/.](\d{2})", t)
    try:
        if m:
            d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return d, d.year
        if iso:
            d = date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
            return d, d.year
    except ValueError:
        return None, None
    return (None, int(t)) if re.fullmatch(r"(?:19|20)\d\d", t) else (None, None)


def full_number(rows: list[str]) -> str | None:
    """The 12 digits printed on the card, for the fingerprint only (store.fingerprint): the caller must not keep it."""
    for r in rows:
        m = _NUMBER.search(r)
        if m:
            return "".join(m.groups())
    return None


def mask(last4: str) -> str | None:
    return f"XXXX XXXX {last4}" if last4 and len(last4) == 4 and last4.isdigit() else None


def redact(text: str) -> str:
    """Any 12-digit Aadhaar-shaped number in a text -> masked. Used before OCR text goes anywhere else."""
    return _NUMBER.sub(lambda m: f"XXXX XXXX {m.group(3)}", text)


# ---- QR -----------------------------------------------------------------------------------------------------------

def read_qr(img: np.ndarray) -> list[str]:
    """Texts of the QR codes in a photo. A Secure QR is dense (often version 30+): also tried enlarged / as greys."""
    import cv2  # noqa: PLC0415
    import zxingcpp  # noqa: PLC0415

    fmt = zxingcpp.BarcodeFormat.QRCode
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    tries = [img, grey]
    if max(img.shape[:2]) < 1600:
        tries.append(cv2.resize(grey, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
    tries.append(cv2.adaptiveThreshold(grey, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 8))
    for t in tries:
        try:
            found = zxingcpp.read_barcodes(t, formats=fmt)
        except Exception:  # noqa: BLE001
            found = []
        texts = [r.text for r in found if r.text]
        if texts:
            return texts
    return []


@lru_cache(maxsize=4)
def _public_key(path: str, mtime: float):
    from cryptography import x509  # noqa: PLC0415
    from cryptography.hazmat.primitives import serialization  # noqa: PLC0415

    raw = Path(path).read_bytes()
    for load in (x509.load_pem_x509_certificate, x509.load_der_x509_certificate):
        try:
            return load(raw).public_key()
        except Exception:  # noqa: BLE001
            pass
    for load in (serialization.load_pem_public_key, serialization.load_der_public_key):
        try:
            return load(raw)
        except Exception:  # noqa: BLE001
            pass
    raise ValueError("AADHAAR_CERT_PATH is not a certificate or public key (PEM or DER).")


def certificate_ready() -> bool:
    p = settings.aadhaar_cert_path
    if not p or not Path(p).is_file():
        return False
    try:
        _public_key(p, Path(p).stat().st_mtime)
        return True
    except Exception:  # noqa: BLE001
        return False


def verify_signature(signed: bytes, signature: bytes) -> bool | None:
    """True / False, or None when no usable certificate is configured."""
    from cryptography.exceptions import InvalidSignature  # noqa: PLC0415
    from cryptography.hazmat.primitives import hashes  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric import padding  # noqa: PLC0415

    if not certificate_ready():
        return None
    key = _public_key(settings.aadhaar_cert_path, Path(settings.aadhaar_cert_path).stat().st_mtime)
    try:
        key.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
        return True
    except InvalidSignature:
        return False
    except Exception:  # noqa: BLE001  (e.g. not an RSA key)
        return None


def _decode_photo(raw: bytes) -> np.ndarray | None:
    from PIL import Image  # noqa: PLC0415

    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        return np.ascontiguousarray(np.asarray(im.convert("RGB"))[:, :, ::-1])
    except Exception:  # noqa: BLE001
        return None


def parse_secure_qr(text: str) -> Aadhaar | None:
    digits = re.sub(r"\s", "", text or "")
    if not digits.isdigit() or len(digits) < 600:
        return None
    n = int(digits)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    try:
        data = gzip.decompress(raw)
    except Exception:  # noqa: BLE001
        try:
            data = zlib.decompress(raw, 16 + zlib.MAX_WBITS)
        except Exception:  # noqa: BLE001
            return None
    if len(data) < 300:
        return None
    signed, signature = data[:-256], data[-256:]
    starts = [i for i in (signed.find(m) for m in _JP2) if i > 0]
    text_part = signed[:min(starts)] if starts else signed
    fields = [f.decode("iso-8859-1").strip() for f in text_part.split(b"\xff")]
    ref_at = next((i for i, f in enumerate(fields[:4]) if _REF.match(f)), None)
    if ref_at is None or ref_at + 1 >= len(fields):
        return None
    version = fields[0] if re.fullmatch(r"V\d+", fields[0]) else ""
    indicator = fields[ref_at - 1] if ref_at >= 1 else "0"
    hashes_len = {"0": 0, "1": 32, "2": 32, "3": 64}.get(indicator, 0)
    photo = None
    if starts:
        end = len(signed) - hashes_len
        photo = _decode_photo(signed[min(starts):end])
        if photo is None:
            photo = _decode_photo(signed[min(starts):])
    name = fields[ref_at + 1]
    if not name:
        return None
    dob, yob = _birth(fields[ref_at + 2]) if ref_at + 2 < len(fields) else (None, None)
    return Aadhaar(source="secure_qr", name=name, masked=mask(fields[ref_at][:4]), signature_ok=verify_signature(signed, signature),
                   photo=photo, version=version or "V1", dob=dob, yob=yob, reference=fields[ref_at])


def parse_xml_qr(text: str) -> Aadhaar | None:
    if "PrintLetterBarcodeData" not in (text or ""):
        return None
    name = re.search(r'\bname\s*=\s*"([^"]{1,100})"', text)
    uid = re.search(r'\buid\s*=\s*"(\d{4})?\s?(\d{4})?\s?(\d{4})"', text)
    if not name:
        return None
    born = re.search(r'\bdob\s*=\s*"([^"]{4,10})"', text) or re.search(r'\byob\s*=\s*"(\d{4})"', text)
    dob, yob = _birth(born.group(1)) if born else (None, None)
    whole = "".join(g or "" for g in uid.groups()) if uid else ""
    return Aadhaar(source="xml_qr", name=name.group(1).strip(), masked=mask(uid.group(3)) if uid else None, signature_ok=None,
                   dob=dob, yob=yob, reference=whole if len(whole) == 12 else None)


def from_qr_texts(texts: list[str]) -> Aadhaar | None:
    for t in texts:
        a = parse_secure_qr(t) or parse_xml_qr(t)
        if a:
            return a
    return None


# ---- OCR fallback -------------------------------------------------------------------------------------------------

_DOB = re.compile(r"\b(dob|d\.o\.b|date of birth|year of birth|yob)\b|\b\d{2}[/-]\d{2}[/-]\d{4}\b", re.I)


def looks_like_aadhaar(rows: list[str]) -> bool:
    text = " ".join(rows).lower()
    keyword = any(k in text for k in ("aadhaar", "aadhar", "आधार", "unique identification", "uidai", "government of india", "मेरा आधार"))
    return keyword and bool(_NUMBER.search(text) or "xxxx" in text)


def _name_like(row: str) -> bool:
    words = row.replace(".", " ").split()
    if not 1 <= len(words) <= 5 or not 3 <= len(row) <= 50:
        return False
    if any(not re.fullmatch(r"[A-Za-z'’-]+", w) for w in words):
        return False
    return not any(w.lower() in _STOP for w in words)


def from_ocr(rows: list[str]) -> Aadhaar | None:
    """Front of the card: the holder's name (Latin script) is the line above the date-of-birth line."""
    number = None
    for r in rows:
        m = _NUMBER.search(r)
        if m:
            number = m.group(3)  # the last four only; the rest is dropped right here
            break
    dob_at = next((i for i, r in enumerate(rows) if _DOB.search(r)), None)
    name = None
    if dob_at is not None:
        for r in reversed(rows[max(0, dob_at - 3):dob_at]):
            if _name_like(r):
                name = r
                break
    if name is None:
        return None
    return Aadhaar(source="ocr", name=name.strip(), masked=mask(number or ""), signature_ok=None)
