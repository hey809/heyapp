"""Night 5, A4 (uploads): profile and group photos.

What was wrong, each proved on a private server before any fix:

N5-A4-1  A group photo was a free, uncounted, unthrottled 10 MB file, and one account may make as many groups as it
         likes: 12 MB sat on disk for an account whose whole file space was 3 MB. Replacing a photo left the old
         row counting against the account for ever, and two uploads at once left the loser's file on disk WITH a
         row, which is exactly what the orphan sweep skips.
N5-A4-2  Hey for web uploads the picked file as it is, so a profile photo kept its EXIF block (GPS position, camera,
         time), its XMP packet and anything glued on after the picture, and the server handed all of it to everyone
         allowed to see the photo.
N5-A4-3  A person you blocked could no longer open your profile, but still got your photo from the image endpoint.

Every image here is made in the test (flat colours and stripes): no photograph of anyone.
"""

import asyncio
import io
import struct
import zlib

import httpx
import pytest
from PIL import Image
from test_privacy_61 import _connect, _me_id
from test_two_phones import JPG, sign_in

from app import photos
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Attachment, Group, User
from app.routers.attachments import blob_path

MB = 1024 * 1024
GPS_TEXT = b"A4-GPS-MARKER-12.9716N-77.5946E"   # stands in for the position: must never come back out
XMP = b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta><rdf:li>A4-XMP-OWNER-NAME</rdf:li></x:xmpmeta>"
TRAILER = b"A4-TRAILER-" + b"M" * 64            # a "motion photo" video or anything else glued on after the image


# ---- test images ---------------------------------------------------------------------------------------------

def _stripes(size=(48, 32), mode="RGB") -> Image.Image:
    im = Image.new(mode, size, (200, 60, 30) if mode == "RGB" else (200, 60, 30, 255))
    for x in range(0, size[0], 8):
        for y in range(size[1]):
            im.putpixel((x, y), (20, 90, 220) if mode == "RGB" else (20, 90, 220, 128))
    return im


def _exif(orientation: int = 6) -> bytes:
    """A real EXIF block made by Pillow: orientation, camera make, and a GPS directory."""
    ex = Image.Exif()
    ex[0x0112] = orientation
    ex[0x010F] = "A4-CAMERA-MAKE"
    ex[0x9003] = "2026:12:24 23:00:00"
    gps = ex.get_ifd(0x8825)
    gps[1], gps[2] = "N", (12.0, 58.0, 17.76)
    gps[3], gps[4] = "E", (77.0, 35.0, 40.56)
    gps[0x001B] = GPS_TEXT  # GPSProcessingMethod: free bytes, easy to look for
    return ex.tobytes()


def _segment(marker: int, payload: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


def jpeg_with_everything(orientation: int = 6, size=(48, 32)) -> bytes:
    buf = io.BytesIO()
    _stripes(size).save(buf, "JPEG", quality=90, exif=_exif(orientation))
    plain = buf.getvalue()
    assert plain[:2] == b"\xff\xd8"
    extra = (_segment(0xE1, XMP) + _segment(0xED, b"Photoshop 3.0\x008BIM A4-IPTC-CAPTION")
             + _segment(0xFE, b"A4-JPEG-COMMENT") + _segment(0xE2, b"MPF\x00A4-MPF-INDEX"))
    return plain[:2] + extra + plain[2:] + TRAILER


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def png_with_everything() -> bytes:
    buf = io.BytesIO()
    _stripes(mode="RGBA").save(buf, "PNG")
    plain = buf.getvalue()
    iend = plain.rindex(b"IEND") - 4
    extra = (_chunk(b"tEXt", b"Comment\x00A4-PNG-TEXT") + _chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00A4-XMP-OWNER-NAME")
             + _chunk(b"eXIf", _exif(1)[6:]) + _chunk(b"tIME", b"\x07\xea\x0c\x18\x17\x00\x00") + _chunk(b"gAMA", struct.pack(">I", 45455)))
    return plain[:33] + extra + plain[33:iend] + plain[iend:] + TRAILER  # 33 = signature + IHDR


def png_header(width: int, height: int) -> bytes:
    """A PNG that only CLAIMS a size: signature, IHDR, one tiny IDAT, IEND. What a pixel bomb looks like."""
    ihdr = struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(b"\x00" * 64)) + _chunk(b"IEND", b"")


def webp_with_everything() -> bytes:
    buf = io.BytesIO()
    _stripes().save(buf, "WEBP", lossless=True, exif=_exif(1), xmp=XMP[29:])
    data = buf.getvalue()
    assert b"EXIF" in data and b"XMP " in data and data[12:16] == b"VP8X", "Pillow did not write the extended form"
    return data + TRAILER


def _pixels(data: bytes) -> tuple:
    im = Image.open(io.BytesIO(data))
    im.load()
    return im.size, im.mode, im.tobytes()


LEAKS = (GPS_TEXT, b"A4-CAMERA-MAKE", b"A4-XMP-OWNER-NAME", b"A4-IPTC-CAPTION", b"A4-JPEG-COMMENT", b"A4-MPF-INDEX",
         b"A4-PNG-TEXT", b"A4-TRAILER", b"2026:12:24")


def _no_leaks(data: bytes) -> None:
    found = [m for m in LEAKS if m in data]
    assert not found, f"still in the stored photo: {found}"


# ---- the cleaner on its own -----------------------------------------------------------------------------------

def test_a_jpeg_loses_its_position_and_keeps_its_picture():
    dirty = jpeg_with_everything(orientation=6)
    assert all(m in dirty for m in (GPS_TEXT, b"A4-XMP-OWNER-NAME", b"A4-JPEG-COMMENT", b"A4-TRAILER"))
    clean = photos.clean_photo(dirty, "image/jpeg")
    _no_leaks(clean)
    assert _pixels(clean) == _pixels(dirty), "the picture itself changed"
    assert clean.endswith(b"\xff\xd9"), "bytes after the end of the image were kept"
    # A phone photo held sideways is upright only because of the orientation tag: that one tag stays.
    assert Image.open(io.BytesIO(clean)).getexif().get(0x0112) == 6
    assert dict(Image.open(io.BytesIO(clean)).getexif()) == {0x0112: 6}


def test_an_upright_jpeg_keeps_no_exif_at_all():
    clean = photos.clean_photo(jpeg_with_everything(orientation=1), "image/jpeg")
    assert b"Exif" not in clean
    _no_leaks(clean)


def test_a_png_loses_its_text_and_keeps_its_picture():
    dirty = png_with_everything()
    assert b"A4-PNG-TEXT" in dirty and GPS_TEXT in dirty
    clean = photos.clean_photo(dirty, "image/png")
    _no_leaks(clean)
    assert _pixels(clean) == _pixels(dirty)
    assert b"gAMA" in clean and b"tEXt" not in clean and b"eXIf" not in clean and b"tIME" not in clean
    assert clean.endswith(_chunk(b"IEND", b""))


def test_a_webp_loses_its_exif_and_xmp_and_keeps_its_picture():
    dirty = webp_with_everything()
    clean = photos.clean_photo(dirty, "image/webp")
    _no_leaks(clean)
    assert b"EXIF" not in clean and b"XMP " not in clean
    assert _pixels(clean) == _pixels(dirty)
    assert struct.unpack("<I", clean[4:8])[0] == len(clean) - 8, "the RIFF length must describe what is left"
    assert clean[20] & 0x0C == 0, "the header still announces EXIF or XMP"


@pytest.mark.parametrize("maker,ctype", [(jpeg_with_everything, "image/jpeg"), (png_with_everything, "image/png"),
                                         (webp_with_everything, "image/webp")])
def test_cleaning_twice_changes_nothing_more(maker, ctype):
    once = photos.clean_photo(maker(), ctype)
    assert photos.clean_photo(once, ctype) == once


@pytest.mark.parametrize("data,ctype", [
    (JPG, "image/jpeg"),                                  # the suite's 22-byte header-only JPEG
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png"),   # test_legal_pages: a signature and nothing readable
    (b"\xff\xd8\xff\xe0<html>not a jpeg</html>", "image/jpeg"),
    (b"RIFF\x00\x00\x00\x00WEBPjunk", "image/webp"),
])
def test_a_file_that_cannot_be_walked_is_stored_as_it_was(data, ctype):
    """Nothing a real client sends is refused by the cleaner: it removes what it can read and never guesses."""
    assert photos.clean_photo(data, ctype) == data


def test_a_truncated_jpeg_still_loses_what_came_before_the_break():
    dirty = jpeg_with_everything()
    cut = dirty[: dirty.index(b"\xff\xda") + 40]  # stops in the middle of the picture data
    clean = photos.clean_photo(cut, "image/jpeg")
    assert GPS_TEXT not in clean and b"A4-XMP-OWNER-NAME" not in clean


def test_a_picture_that_claims_an_absurd_size_is_refused_from_its_header():
    """30 000 x 30 000 one-bit pixels compress to about 110 KB and decode to 3.6 GB in an app that does not sample."""
    from fastapi import HTTPException

    for data, ctype in ((png_header(30000, 30000), "image/png"),
                        (b"RIFF\x1a\x00\x00\x00WEBPVP8L\x0d\x00\x00\x00\x2f\xff\xff\xff\x0f" + b"\x00" * 8, "image/webp")):
        with pytest.raises(HTTPException) as e:
            photos.clean_photo(data, ctype)
        assert e.value.status_code == 413 and "megapixel" in e.value.detail
    assert photos.clean_photo(png_header(4000, 3000), "image/png")  # 12 MP, an ordinary phone photo: fine


def test_photo_size_is_read_for_all_three_formats():
    assert photos.photo_size(jpeg_with_everything(size=(48, 32)), "image/jpeg") == (48, 32)
    assert photos.photo_size(png_with_everything(), "image/png") == (48, 32)
    assert photos.photo_size(webp_with_everything(), "image/webp") == (48, 32)
    assert photos.photo_size(JPG, "image/jpeg") is None


# ---- through the API ------------------------------------------------------------------------------------------

class _n:
    i = 0


@pytest.fixture(autouse=True)
def _fresh_photo_limit():
    photos.photo_limit.hits.clear()
    yield
    photos.photo_limit.hits.clear()


def _user(client, name="Photo Tester"):
    _n.i += 1
    h = sign_in(client, f"+9194000{_n.i:05d}", f"{name}{_n.i}", f"a4photo{_n.i}n5")
    return h, _me_id(client, h)


def _group(client, h, members=(), name="A4 photos"):
    r = client.post("/api/groups", json={"name": name, "members": list(members)}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _set_avatar(client, h, data=JPG, name="me.jpg"):
    return client.post("/api/me/avatar", files={"file": (name, data, "image/jpeg")}, headers=h)


def _set_group_photo(client, h, gid, data=JPG):
    return client.post(f"/api/groups/{gid}/avatar", files={"file": ("g.jpg", data, "image/jpeg")}, headers=h)


def _rows(client, *where):
    async def run():
        from sqlalchemy import select  # noqa: PLC0415

        async with SessionLocal() as s:
            return [(a.id, a.size) for a in (await s.execute(select(Attachment).where(*where))).scalars()]

    return client.portal.call(run)


def _on_disk(ids):
    return [i for i in ids if blob_path(i).exists()]


def test_a_profile_photo_is_served_without_its_position(client):
    h, uid = _user(client)
    viewer, _ = _user(client, "Photo Viewer")
    for data, ctype in ((jpeg_with_everything(), "image/jpeg"), (png_with_everything(), "image/png"),
                        (webp_with_everything(), "image/webp")):
        assert client.post("/api/me/avatar", files={"file": ("IMG_0001.jpg", data, "application/octet-stream")}, headers=h).status_code == 200
        r = client.get(f"/api/users/{uid}/avatar", headers=viewer)
        assert r.status_code == 200 and r.headers["content-type"] == ctype
        _no_leaks(r.content)
        assert _pixels(r.content) == _pixels(data)


def test_a_group_photo_is_served_without_its_position(client):
    h, _ = _user(client)
    gid = _group(client, h)
    assert _set_group_photo(client, h, gid, jpeg_with_everything()).status_code == 200
    r = client.get(f"/api/groups/{gid}/avatar", headers=h)
    assert r.status_code == 200
    _no_leaks(r.content)


def test_a_pixel_bomb_is_refused_as_a_profile_or_group_photo(client):
    h, uid = _user(client)
    gid = _group(client, h)
    bomb = png_header(30000, 30000)
    for r in (_set_avatar(client, h, bomb), _set_group_photo(client, h, gid, bomb)):
        assert r.status_code == 413, r.text
        assert "megapixel" in r.json()["detail"]
    assert client.get(f"/api/users/{uid}/avatar", headers=h).status_code == 404  # nothing was stored


def test_changing_photos_very_fast_is_refused_with_a_sentence(client, monkeypatch):
    monkeypatch.setattr(photos.photo_limit, "limit", 3)
    h, _ = _user(client)
    gid = _group(client, h)
    codes = [_set_avatar(client, h).status_code, _set_group_photo(client, h, gid).status_code,
             _set_avatar(client, h).status_code, _set_group_photo(client, h, gid).status_code, _set_avatar(client, h).status_code]
    assert codes == [200, 200, 200, 429, 429], codes
    d = _set_avatar(client, h).json()["detail"]
    assert isinstance(d, str) and "photo" in d.lower()


def test_group_photos_cannot_be_used_to_store_more_than_the_account_may(client, monkeypatch):
    """The proof from the private server, as a test: one account, groups of one, a 1 MB "photo" each."""
    monkeypatch.setattr(settings, "max_account_storage_bytes", 3 * MB)
    h, uid = _user(client)
    photo = JPG[:4] + b"\x00" * (MB - 4)
    codes = []
    for i in range(6):
        codes.append(_set_group_photo(client, h, _group(client, h, name=f"store {i}"), photo).status_code)
    assert codes[:3] == [200, 200, 200] and set(codes[3:]) == {413}, codes
    kept = _rows(client, Attachment.owner_id == uid, Attachment.purpose == "group")
    assert sum(size for _, size in kept) <= 3 * MB
    assert len(_on_disk([i for i, _ in kept])) == 3


def test_replacing_a_group_photo_does_not_use_up_the_account(client, monkeypatch):
    """Five changes of a 1 MB photo used to leave 5 MB counted against the account, with 1 MB on disk, and then
    refuse a 10-byte chat file: space nothing the person could do would ever give back."""
    monkeypatch.setattr(settings, "max_account_storage_bytes", 3 * MB)
    h, uid = _user(client)
    gid = _group(client, h)
    photo = JPG[:4] + b"\x00" * (MB - 4)
    for _ in range(5):
        assert _set_group_photo(client, h, gid, photo).status_code == 200
    rows = _rows(client, Attachment.owner_id == uid, Attachment.purpose == "group")
    assert len(rows) == 1, f"{len(rows)} rows for one group photo"
    up = client.post("/api/attachments", files={"file": ("blob", b"x" * 10, "application/octet-stream")},
                     data={"to": uid, "kind": "file"}, headers=h)
    assert up.status_code == 201, up.text


def test_replacing_a_group_photo_never_touches_a_file_sent_in_the_group(client):
    """The earlier-photo clean-up must not mistake a chat file for a photo, whatever a client calls it."""
    from e2ee_helpers import group_send

    h, uid = _user(client)
    gid = _group(client, h)
    assert _set_group_photo(client, h, gid).status_code == 200
    up = client.post(f"/api/groups/{gid}/attachments?kind=image", files={"file": ("group.jpg", b"sealed", "image/jpeg")}, headers=h)
    assert up.status_code == 201, up.text
    waiting = client.post(f"/api/groups/{gid}/attachments?kind=image", files={"file": ("group.jpg", b"sealed2", "image/jpeg")}, headers=h)
    assert group_send(client, h, gid, kind="image", attachment_id=up.json()["id"]).status_code == 201
    assert _set_group_photo(client, h, gid).status_code == 200
    assert client.get(f"/api/groups/{gid}/attachments/{up.json()['id']}", headers=h).status_code == 200
    assert client.get(f"/api/groups/{gid}/attachments/{waiting.json()['id']}", headers=h).status_code == 200


def test_a_changed_profile_photo_leaves_one_row_and_one_file(client):
    h, uid = _user(client)
    for i in range(6):
        assert _set_avatar(client, h, JPG + bytes([i])).status_code == 200
    rows = _rows(client, Attachment.owner_id == uid, Attachment.purpose == "avatar")
    assert len(rows) == 1 and len(_on_disk([i for i, _ in rows])) == 1
    assert client.delete("/api/me/avatar", headers=h).status_code == 200
    assert _rows(client, Attachment.owner_id == uid, Attachment.purpose == "avatar") == []
    assert not blob_path(rows[0][0]).exists()


def _together(calls):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
            return await asyncio.gather(*(ac.request(m, url, **kw) for m, url, kw in calls), return_exceptions=True)

    return run


def _current(client, model, row_id):
    async def run():
        async with SessionLocal() as s:
            return (await s.get(model, row_id)).avatar_id

    return client.portal.call(run)


def test_profile_photos_uploaded_at_once_leave_exactly_one_file(client):
    """Four uploads at the same moment all read the same "old photo", so three new files were never deleted, and
    because each still had a row the orphan sweep left them for ever: a disk leak of 10 MB per request."""
    h, uid = _user(client)
    assert _set_avatar(client, h).status_code == 200
    for rnd in range(3):
        calls = [("POST", "/api/me/avatar", {"files": {"file": ("p.jpg", JPG + bytes([rnd, i]) * 2000, "image/jpeg")}, "headers": h})
                 for i in range(4)]
        results = client.portal.call(_together(calls))
        assert all(not isinstance(r, BaseException) and r.status_code in (200, 409) for r in results), results
        assert any(r.status_code == 200 for r in results)
    rows = [i for i, _ in _rows(client, Attachment.owner_id == uid, Attachment.purpose == "avatar")]
    assert rows == [_current(client, User, uid)], f"{len(rows)} photo rows for one person"
    served = client.get(f"/api/users/{uid}/avatar", headers=h)
    assert served.status_code == 200 and served.content[:3] == b"\xff\xd8\xff"


def test_group_photos_uploaded_at_once_leave_exactly_one_file(client):
    h, uid = _user(client)
    gid = _group(client, h)
    before = {p.name for p in settings.attachments_dir.iterdir()}
    for rnd in range(3):
        calls = [("POST", f"/api/groups/{gid}/avatar", {"files": {"file": ("g.jpg", JPG + bytes([rnd, i]) * 2000, "image/jpeg")}, "headers": h})
                 for i in range(4)]
        results = client.portal.call(_together(calls))
        assert all(not isinstance(r, BaseException) and r.status_code in (200, 409) for r in results), results
        assert any(r.status_code == 200 for r in results)
    new_files = {p.name for p in settings.attachments_dir.iterdir()} - before
    assert new_files == {_current(client, Group, gid)}, f"{len(new_files)} files on disk for one group photo"
    assert len(_rows(client, Attachment.group_id == gid)) == 1


def test_a_person_i_blocked_no_longer_gets_my_photo(client):
    """Blocking "hides you from each other": the profile answered 404 and the image endpoint still served the bytes."""
    me, my_id = _user(client, "Photo Blocker")
    them, their_id = _user(client, "Photo Blocked")
    assert _set_avatar(client, me).status_code == 200
    assert _set_avatar(client, them).status_code == 200
    assert client.get(f"/api/users/{my_id}/avatar", headers=them).status_code == 200
    assert client.post(f"/api/users/{their_id}/block", headers=me).status_code == 200
    assert client.get(f"/api/people/{my_id}", headers=them).status_code == 404
    r = client.get(f"/api/users/{my_id}/avatar", headers=them)
    assert r.status_code == 404 and r.json()["detail"] == "No photo.", f"a blocked person got the photo: {r.status_code}"
    # Exactly the profile's rule, no more: the person who blocked still sees the other's profile (to unblock them).
    assert client.get(f"/api/people/{their_id}", headers=me).status_code == 200
    assert client.get(f"/api/users/{their_id}/avatar", headers=me).status_code == 200
    assert client.get(f"/api/users/{my_id}/avatar", headers=me).status_code == 200  # my own, always
