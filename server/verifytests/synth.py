"""Synthetic test documents. EVERYTHING made here is fake on purpose:
  - MRZ data uses the ICAO Doc 9303 specimen state "UTO" (Utopia) and made-up names and numbers;
  - the "Aadhaar" Secure QR follows UIDAI's published layout but is signed with a throw-away RSA key generated on the
    spot (a TEST key — it proves our parser and signature check work, nothing about real Aadhaar cards);
  - the rendered cards are plain drawings, not copies of any real document design.
Used by tests/ and by the evaluation scripts in this folder."""

from __future__ import annotations

import datetime as dt
import gzip
import io
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.verify.mrz import check_digit

FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation", "C:/Windows/Fonts"]
MONO = ["DejaVuSansMono.ttf", "LiberationMono-Regular.ttf", "LiberationMono-Bold.ttf", "consola.ttf", "cour.ttf"]
SANS = ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf"]


def font(names: list[str], size: int, pick: int = 0) -> ImageFont.FreeTypeFont:
    found = [str(Path(d) / n) for n in names for d in FONT_DIRS if (Path(d) / n).is_file()]
    if not found:
        raise RuntimeError("No TrueType font found for the synthetic documents.")
    return ImageFont.truetype(found[pick % len(found)], size)


# ---- MRZ --------------------------------------------------------------------------------------------------------

SURNAMES = ["ERIKSSON", "MUELLER", "GARCIA LOPEZ", "NGUYEN", "OKAFOR", "SHARMA", "AL RASHID", "KOWALSKI", "TANAKA", "DUPONT", "VAN DER BERG", "OBRIEN", "SILVA", "IVANOV", "KIM"]
GIVEN = ["ANNA MARIA", "HANS", "JOSE ANGEL", "THI HOA", "CHIDI", "RAMESH KUMAR", "FATIMA", "LUKASZ", "HIROSHI", "JEAN PIERRE", "PETER", "SIOBHAN", "MARIA", "OLGA", "MIN JUN"]
_ALNUM = "ABCDEFGHJKLMNPRTUVWXYZ0123456789"


def _name_field(surname: str, given: str, width: int) -> str:
    return (surname.replace(" ", "<") + "<<" + given.replace(" ", "<")).ljust(width, "<")[:width]


def mrz_lines(fmt: str, surname: str, given: str, rng: random.Random, expiry: dt.date | None = None) -> tuple[list[str], dict]:
    """A valid MRZ of the given format for the fake state UTO, with correct check digits."""
    number = rng.choice("ABCDEFGHJKLMNPRTUVWXYZ") + "".join(rng.choice(_ALNUM) for _ in range(8))
    birth = dt.date(rng.randint(1950, 2004), rng.randint(1, 12), rng.randint(1, 28))
    expiry = expiry or dt.date(rng.randint(2028, 2035), rng.randint(1, 12), rng.randint(1, 28))
    b, e, sex = birth.strftime("%y%m%d"), expiry.strftime("%y%m%d"), rng.choice("MF")
    nd, bd, ed = str(check_digit(number)), str(check_digit(b)), str(check_digit(e))
    truth = {"surname": surname, "given": given, "name": f"{given} {surname}", "birth": birth, "expiry": expiry,
             "last4": number[-4:], "format": fmt}  # 7.1+: the birth date too, to put on the profile of a test person
    if fmt == "TD3":
        opt = "<" * 14
        od = str(check_digit(opt))
        comp = str(check_digit(number + nd + b + bd + e + ed + opt + od))
        return ["P<UTO" + _name_field(surname, given, 39), number + nd + "UTO" + b + bd + sex + e + ed + opt + od + comp], truth
    if fmt == "TD2":
        opt = "<" * 7
        comp = str(check_digit(number + nd + b + bd + e + ed + opt))
        return ["I<UTO" + _name_field(surname, given, 31), number + nd + "UTO" + b + bd + sex + e + ed + opt + comp], truth
    opt1, opt2 = "<" * 15, "<" * 11
    comp = str(check_digit(number + nd + opt1 + b + bd + e + ed + opt2))
    return ["I<UTO" + number + nd + opt1, b + bd + sex + e + ed + "UTO" + opt2 + comp, _name_field(surname, given, 30)], truth


def render_mrz_document(lines: list[str], truth: dict, rng: random.Random, portrait: Image.Image | None = None, width: int = 1250) -> Image.Image:
    """A plain drawing of a data page / card: a header, labelled name fields, an optional portrait, the MRZ."""
    td1 = len(lines) == 3
    height = int(width * (0.63 if td1 else 0.70))
    tint = rng.randint(222, 245)
    im = Image.new("RGB", (width, height), (tint, tint - rng.randint(0, 8), tint - rng.randint(4, 18)))
    d = ImageDraw.Draw(im)
    pick = rng.randint(0, 5)
    d.text((int(width * 0.05), int(height * 0.05)), "UTOPIA   SPECIMEN " + ("IDENTITY CARD" if lines[0][0] == "I" else "PASSPORT"),
           font=font(SANS, int(width * 0.03), pick), fill=(40, 40, 80))
    x = int(width * 0.36)
    small, big = font(SANS, int(width * 0.017), pick), font(SANS, int(width * 0.027), pick)
    if not td1:  # on TD1 cards the MRZ is on the back: no printed name next to it
        d.text((x, int(height * 0.22)), "Surname / Nom", font=small, fill=(90, 90, 90))
        d.text((x, int(height * 0.26)), truth["surname"], font=big, fill=(20, 20, 20))
        d.text((x, int(height * 0.35)), "Given names / Prénoms", font=small, fill=(90, 90, 90))
        d.text((x, int(height * 0.39)), truth["given"], font=big, fill=(20, 20, 20))
        d.text((x, int(height * 0.48)), "Date of expiry / Date d'expiration", font=small, fill=(90, 90, 90))
        d.text((x, int(height * 0.52)), truth["expiry"].strftime("%d %b %Y").upper(), font=big, fill=(20, 20, 20))
    if portrait is not None:
        pw = int(width * 0.26)
        ph = int(pw * portrait.height / portrait.width)
        im.paste(portrait.resize((pw, ph)), (int(width * 0.05), int(height * 0.18)))
    size = int(width / (len(lines[0]) * 0.6 + 4))  # monospace advance ~0.6 em
    f = font(MONO, size, pick)
    y = height - int(size * 1.55) * len(lines) - int(height * 0.05)
    for ln in lines:
        d.text((int(width * 0.03), y), ln, font=f, fill=(25, 25, 25))
        y += int(size * 1.55)
    return im


def render_label_card(name_rows: list[str], rng: random.Random, portrait: Image.Image | None = None, width: int = 1100) -> Image.Image:
    """A plain card with free text rows (for the label-driven and Aadhaar-front extraction)."""
    height = int(width * 0.63)
    im = Image.new("RGB", (width, height), (240, 240, 232))
    d = ImageDraw.Draw(im)
    f = font(SANS, int(width * 0.032), rng.randint(0, 3))
    if portrait is not None:
        pw = int(width * 0.24)
        im.paste(portrait.resize((pw, int(pw * portrait.height / portrait.width))), (int(width * 0.05), int(height * 0.22)))
    y = int(height * 0.07)
    for i, row in enumerate(name_rows):
        d.text((int(width * (0.05 if i == 0 else 0.34)), y), row, font=f, fill=(25, 25, 25))
        y += int(width * 0.058)
    return im


def distort(im: Image.Image, rng: random.Random, *, blur: float = 0.0, noise: float = 0.0, rotate: float = 0.0, perspective: float = 0.0,
            jpeg: int = 90, background: bool = True) -> Image.Image:
    """What a phone photo does to a document: on a darker table, slightly turned, in perspective, a bit soft, noisy,
    JPEG-compressed."""
    import cv2

    a = np.asarray(im)[:, :, ::-1].copy()
    h, w = a.shape[:2]
    if background:
        pad = int(0.08 * w)
        base = np.full((h + 2 * pad, w + 2 * pad, 3), (rng.randint(40, 90), rng.randint(40, 90), rng.randint(40, 90)), np.uint8)
        base[pad:pad + h, pad:pad + w] = a
        a = base
        h, w = a.shape[:2]
    if perspective:
        j = lambda: rng.uniform(0, perspective) * w  # noqa: E731
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        dst = np.float32([[j(), j()], [w - j(), j()], [w - j(), h - j()], [j(), h - j()]])
        a = cv2.warpPerspective(a, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=(60, 60, 60))
    if rotate:
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-rotate, rotate), 1.0)
        a = cv2.warpAffine(a, m, (w, h), borderValue=(60, 60, 60))
    if blur:
        a = cv2.GaussianBlur(a, (0, 0), blur)
    if noise:
        a = np.clip(a.astype(np.float32) + np.random.default_rng(rng.randint(0, 1 << 30)).normal(0, noise, a.shape), 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, jpeg])
    return Image.open(io.BytesIO(buf.tobytes())).convert("RGB")


def jpeg_bytes(im: Image.Image, quality: int = 90) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


# ---- Aadhaar-format Secure QR, signed with a TEST key ---------------------------------------------------------------

def make_test_certificate(folder: Path) -> tuple[object, Path]:
    """A throw-away RSA-2048 key and a self-signed certificate "TEST ONLY - NOT UIDAI". Returns (private key, .cer path)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TEST ONLY - NOT UIDAI")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=30)).sign(key, hashes.SHA256()))
    path = Path(folder) / "TEST-ONLY-not-uidai.cer"
    path.write_bytes(cert.public_bytes(serialization.Encoding.DER))
    return key, path


def secure_qr_digits(key, name: str, last4: str = "1234", photo: Image.Image | None = None, version: str | None = "V2",
                     indicator: str = "3", tamper: bool = False) -> str:
    """The decimal string a Secure QR holds, in UIDAI's layout, signed with `key` (a TEST key)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    ref = last4 + "20261128101530123"
    fields = [indicator, ref, name, "12-08-1974", "F", "C/O Test Parent", "Test District", "Near Test Landmark", "12", "Test Location",
              "000000", "Test PO", "Test State", "Test Street", "Test Subdistrict", "Test VTC"]
    if version:
        fields = [version, *fields, "9876"]  # V2 adds the version in front and the last 4 digits of the mobile number
    body = b"".join(f.encode("iso-8859-1") + b"\xff" for f in fields)
    buf = io.BytesIO()
    (photo or Image.new("RGB", (60, 72), (128, 128, 128))).convert("RGB").resize((60, 72)).save(buf, "JPEG2000", quality_mode="rates", quality_layers=[12])
    body += buf.getvalue()
    body += {"0": b"", "1": b"\x11" * 32, "2": b"\x22" * 32, "3": b"\x11" * 32 + b"\x22" * 32}[indicator]
    signature = key.sign(body, padding.PKCS1v15(), hashes.SHA256())
    if tamper:
        body = body.replace(name.encode("iso-8859-1"), name.encode("iso-8859-1")[::-1], 1)
    packed = gzip.compress(body + signature)
    return str(int.from_bytes(packed, "big"))


def qr_image(text: str, scale: int = 3) -> Image.Image:
    import zxingcpp

    code = zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode, ec_level="L")
    a = np.array(code.to_image(scale=scale))
    return Image.fromarray(a).convert("RGB")


def aadhaar_back(qr: Image.Image, width: int = 1400) -> Image.Image:
    """A plain card back with the QR on it (not UIDAI's design)."""
    im = Image.new("RGB", (width, int(width * 0.63)), (245, 245, 240))
    side = int(width * 0.5)
    im.paste(qr.resize((side, side), Image.NEAREST), (int(width * 0.45), int(width * 0.06)))
    ImageDraw.Draw(im).text((40, 60), "TEST CARD - NOT A REAL AADHAAR", font=font(SANS, 26), fill=(120, 0, 0))
    return im
