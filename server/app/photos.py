"""Night 5 (A4, uploads): everything a profile photo or a group photo goes through before it is stored.

Chat files are sealed blobs the server cannot read. Photos are the one kind of upload it stores readable and hands
to other people, so they get rules of their own (findings N5-A4-1 and N5-A4-2, tests/test_sec_n5_a4_photos.py):

  1. `clean_photo` removes what a camera or a phone adds around the picture: the EXIF block (GPS position, time,
     camera and its serial number, an embedded preview), XMP, IPTC, comments, and anything glued on after the end
     of the image (the video of a "motion photo", a second picture, any other file). Hey for web uploads the picked
     file as it is, so without this a profile photo carried the place it was taken to everyone allowed to see it.
     The container is walked, never decoded: the pixels are byte for byte what was sent, it costs microseconds, and
     no image decoder runs on a stranger's bytes. The one EXIF value that changes how a picture looks, its
     orientation, is written back on its own.
  2. A picture whose header claims more than MAX_PHOTO_PIXELS is refused: 30 000 x 30 000 one-bit pixels compress
     to about 110 KB and decode to 3.6 GB in any app that opens them whole.
  3. `photo_limit`: profile and group photo changes per account. They had no limit at all.
  4. `guard_group_photo`: a group photo counts against the account's file space like any file it sends. There is no
     limit on how many groups one account makes, so a 10 MB "photo" per group was storage without end.
  5. `replace_profile_photo` / `replace_group_photo`: the swap is one conditional UPDATE, and the photos it
     replaces lose their rows as well as their files. Two uploads at the same moment used to both read the same
     "old photo": the loser's file stayed on disk for ever, with a row, which is what the orphan sweep skips.

A file whose container cannot be walked (cut short, or not really an image) is stored as far as it could be read
and the rest as it was: nothing a real client sends is refused here, and such a file has no picture to show anyway.
"""

from __future__ import annotations

import struct
import zlib

from fastapi import HTTPException, status
from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from .config import settings
from .models import Attachment, Group, GroupMessage, User
from .security import UserRateLimiter

MAX_PHOTO_PIXELS = 40_000_000  # a 33 MP camera file passes; a 12 MP phone photo is the usual case
PHOTO_TOO_MANY_PIXELS = "That photo is too large. Photos can be up to 40 megapixels."
PHOTO_CHANGED_ELSEWHERE = "The photo was changed from somewhere else at the same moment. Try again."

# 30 changes in 10 minutes: an admin giving every group of a new community its photo is well inside it.
photo_limit = UserRateLimiter(limit=30, window_seconds=600,
                              message="You're changing photos a lot. Wait a few minutes and try again.", name="photo")


# ---- EXIF: only the orientation is read, and only the orientation is ever written back --------------------------

def _orientation(tiff: bytes) -> int:
    """The Orientation value (tag 0x0112) of a TIFF/EXIF block, or 1 (upright) when there is none to read."""
    order = {b"II": "little", b"MM": "big"}.get(bytes(tiff[:2]))
    if order is None or len(tiff) < 14 or int.from_bytes(tiff[2:4], order) != 42:
        return 1
    at = int.from_bytes(tiff[4:8], order)
    if at + 2 > len(tiff):
        return 1
    for k in range(min(int.from_bytes(tiff[at:at + 2], order), 512)):
        entry = at + 2 + 12 * k
        if entry + 12 > len(tiff):
            break
        if int.from_bytes(tiff[entry:entry + 2], order) == 0x0112:
            value = int.from_bytes(tiff[entry + 8:entry + 10], order)
            return value if 1 <= value <= 8 else 1
    return 1


def _orientation_tiff(value: int) -> bytes:
    """A complete EXIF block holding one tag: Orientation."""
    return (b"MM\x00\x2a\x00\x00\x00\x08" + b"\x00\x01" + b"\x01\x12\x00\x03\x00\x00\x00\x01"
            + value.to_bytes(2, "big") + b"\x00\x00" + b"\x00\x00\x00\x00")


# ---- JPEG ----------------------------------------------------------------------------------------------------

_SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}  # start-of-frame markers: they carry the picture's size
_NO_LENGTH = frozenset({0x01, *range(0xD0, 0xD8)})        # TEM and the restart markers: two bytes, no payload


def _keep_jpeg_segment(marker: int, payload: bytes) -> bool:
    if marker == 0xE0:
        return payload.startswith(b"JFIF\x00")            # not JFXX: that is an embedded preview
    if marker == 0xE2:
        return payload.startswith(b"ICC_PROFILE\x00")     # colours; not MPF (a second picture) or FlashPix
    if marker == 0xEE:
        return payload.startswith(b"Adobe")               # how the colour planes are stored: needed to draw it
    if 0xE1 <= marker <= 0xEF or marker == 0xFE:
        return False                                      # EXIF, XMP, IPTC, maker notes, comments
    return True                                           # tables, frame, scan headers


def _jpeg(data: bytes) -> tuple[bytes, tuple[int, int] | None]:
    out, size, i, n = [data[:2]], None, 2, len(data)
    exif_done = False
    while i < n:
        if data[i] != 0xFF or i + 1 >= n:
            break                                         # not a marker: cannot be walked any further
        marker = data[i + 1]
        if marker == 0xFF:                                # fill byte before a marker
            i += 1
            continue
        if marker == 0xD9:                                # end of image: whatever follows is not the picture
            out.append(b"\xff\xd9")
            return b"".join(out), size
        if marker in _NO_LENGTH:
            out.append(data[i:i + 2])
            i += 2
            continue
        if i + 4 > n:
            break
        length = int.from_bytes(data[i + 2:i + 4], "big")
        end = i + 2 + length
        if length < 2 or end > n:
            break
        payload = data[i + 4:end]
        if marker in _SOF and len(payload) >= 5 and size is None:
            size = (int.from_bytes(payload[3:5], "big"), int.from_bytes(payload[1:3], "big"))
        if marker == 0xE1 and payload.startswith(b"Exif\x00\x00") and not exif_done:
            exif_done = True
            turn = _orientation(payload[6:])
            if turn != 1:
                body = b"Exif\x00\x00" + _orientation_tiff(turn)
                out.append(b"\xff\xe1" + (len(body) + 2).to_bytes(2, "big") + body)
        elif _keep_jpeg_segment(marker, payload):
            out.append(data[i:end])
        i = end
        if marker == 0xDA:                                # picture data follows the scan header, up to the next marker
            j = i
            while True:
                k = data.find(b"\xff", j)
                if k < 0 or k + 1 >= n:
                    out.append(data[i:])                  # cut short: keep what there is
                    return b"".join(out), size
                if data[k + 1] == 0x00 or 0xD0 <= data[k + 1] <= 0xD7:
                    j = k + 2                             # a stuffed 0xFF or a restart marker: still picture data
                    continue
                if data[k + 1] == 0xFF:
                    j = k + 1
                    continue
                out.append(data[i:k])
                i = k
                break
    out.append(data[i:])                                  # the part that could not be walked, as it was
    return b"".join(out), size


# ---- PNG -----------------------------------------------------------------------------------------------------

# Ancillary chunks that change how the picture is drawn (colour, transparency, animation). Everything else that is
# ancillary is text, time stamps, EXIF or an application's private data.
_PNG_KEEP = frozenset({b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"cICP", b"sBIT", b"bKGD", b"pHYs",
                       b"acTL", b"fcTL", b"fdAT"})


def _png_chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def _png(data: bytes) -> tuple[bytes, tuple[int, int] | None]:
    out, size, i, n = [data[:8]], None, 8, len(data)
    while i + 12 <= n:
        length = int.from_bytes(data[i:i + 4], "big")
        kind = data[i + 4:i + 8]
        end = i + 12 + length
        if end > n or not kind.isalpha():
            break
        body = data[i + 8:i + 8 + length]
        if kind == b"IHDR" and length >= 8 and size is None:
            size = (int.from_bytes(body[0:4], "big"), int.from_bytes(body[4:8], "big"))
        if kind == b"eXIf":
            turn = _orientation(body)
            if turn != 1:
                out.append(_png_chunk(b"eXIf", _orientation_tiff(turn)))
        elif kind[:1].isupper() or kind in _PNG_KEEP:     # critical chunks (IHDR, PLTE, IDAT, IEND) always stay
            out.append(data[i:end])
        i = end
        if kind == b"IEND":
            return b"".join(out), size                    # whatever follows is not the picture
    out.append(data[i:])
    return b"".join(out), size


# ---- WebP ----------------------------------------------------------------------------------------------------

_WEBP_KEEP = frozenset({b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"})


def _webp(data: bytes) -> tuple[bytes, tuple[int, int] | None]:
    n = len(data)
    total = 8 + int.from_bytes(data[4:8], "little")       # what the RIFF header says the file holds
    if total > n or total < 12:
        total = n
    chunks: list[tuple[bytes, bytes]] = []
    size, vp8x, turn, i = None, None, 1, 12
    while i + 8 <= total:
        kind = data[i:i + 4]
        length = int.from_bytes(data[i + 4:i + 8], "little")
        end = i + 8 + length
        if end > total:
            return data, size                             # cannot be walked: stored as it was
        body = data[i + 8:end]
        if kind == b"VP8X" and length >= 10:
            vp8x = len(chunks)
            size = (1 + int.from_bytes(body[4:7], "little"), 1 + int.from_bytes(body[7:10], "little"))
        elif kind == b"VP8 " and size is None and length >= 10 and body[3:6] == b"\x9d\x01\x2a":
            size = (int.from_bytes(body[6:8], "little") & 0x3FFF, int.from_bytes(body[8:10], "little") & 0x3FFF)
        elif kind == b"VP8L" and size is None and length >= 5 and body[0] == 0x2F:
            bits = int.from_bytes(body[1:5], "little")
            size = (1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF))
        if kind == b"EXIF":
            turn = _orientation(body[6:] if body.startswith(b"Exif\x00\x00") else body)
        elif kind in _WEBP_KEEP:
            chunks.append((kind, body))
        i = end + (length & 1)                            # chunks are padded to an even length
    if i < total or not chunks:
        return data, size                                 # a tail that is not a chunk, or nothing readable at all
    if vp8x is not None:
        flags = chunks[vp8x][1][0] & ~0x0C                # no EXIF, no XMP any more
        if turn != 1:
            flags |= 0x08
            chunks.append((b"EXIF", _orientation_tiff(turn)))
        chunks[vp8x] = (b"VP8X", bytes([flags]) + chunks[vp8x][1][1:])
    body = b"WEBP" + b"".join(k + len(b).to_bytes(4, "little") + b + (b"\x00" if len(b) & 1 else b"") for k, b in chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body, size


_WALKERS = {"image/jpeg": _jpeg, "image/png": _png, "image/webp": _webp}


def photo_size(data: bytes, ctype: str) -> tuple[int, int] | None:
    """(width, height) as the file's own header states it, or None when it has no readable header."""
    walker = _WALKERS.get(ctype)
    return walker(data)[1] if walker else None


def clean_photo(data: bytes, ctype: str) -> bytes:
    """The bytes to store for a profile or group photo of type `ctype` (what `photo_type` in routers/attachments.py
    answered): the same picture without its metadata. 413 with a sentence when the header claims too many pixels."""
    walker = _WALKERS.get(ctype)
    if walker is None:
        return data
    try:
        cleaned, size = walker(data)
    except (IndexError, ValueError, struct.error):  # a walker must never be the reason a photo cannot be set
        return data
    if size is not None and size[0] * size[1] > MAX_PHOTO_PIXELS:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, PHOTO_TOO_MANY_PIXELS)
    return cleaned


# ---- storage -------------------------------------------------------------------------------------------------

async def guard_group_photo(session: AsyncSession, user_id: str, size: int) -> None:
    """413 when one more group photo of `size` bytes would put the account over MAX_ACCOUNT_STORAGE_MB. The sum is
    the one `guard_upload` (routers/attachments.py) uses: it has always included the rows of group photos, but
    nothing checked it when a photo was set."""
    cap = settings.max_account_storage_bytes
    if not cap:
        return
    used = (await session.execute(
        select(func.coalesce(func.sum(Attachment.size), 0)).where(
            Attachment.owner_id == user_id, Attachment.deleted.is_(False), Attachment.purpose.in_(("message", "group")))
    )).scalar_one()
    if int(used) + size > cap:
        from .routers.attachments import _mb  # noqa: PLC0415  (the router imports nothing from here at module level)

        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Your account has used its {_mb(cap)} of file space on this server. "
            "Deleting files you sent (Delete for everyone) frees space.",
        )


async def _swap(session: AsyncSession, row, new_id: str | None) -> str | None:
    """Point `row.avatar_id` (a User or a Group) at `new_id` and return the id it replaced.

    One conditional UPDATE: it succeeds only if the photo is still the one this request just read. A second upload
    that arrives at the same moment waits on the row (PostgreSQL) or on the write lock (SQLite), finds the photo
    changed, reads again and replaces the NEW one, so every replaced photo is known to exactly one request."""
    model = type(row)
    for _ in range(4):
        old = (await session.execute(select(model.avatar_id).where(model.id == row.id))).scalar_one_or_none()
        done = await session.execute(
            update(model).where(model.id == row.id, model.avatar_id.is_not_distinct_from(old)).values(avatar_id=new_id)
            .execution_options(synchronize_session=False))
        if done.rowcount == 1:
            set_committed_value(row, "avatar_id", new_id)  # the loaded object agrees, without a second UPDATE
            return old
    raise HTTPException(status.HTTP_409_CONFLICT, PHOTO_CHANGED_ELSEWHERE)


async def _forget(session: AsyncSession, ids: set[str]) -> list[str]:
    gone = sorted(i for i in ids if i)
    if gone:
        await session.execute(delete(Attachment).where(Attachment.id.in_(gone)))
    return gone


async def replace_profile_photo(session: AsyncSession, user: User, new_id: str | None) -> list[str]:
    """Make `new_id` (None: no photo) the person's profile photo. The rows of every earlier photo are deleted in
    the same transaction; returns their ids so the caller removes the files AFTER its commit."""
    old = await _swap(session, user, new_id)
    earlier = {a for (a,) in (await session.execute(
        select(Attachment.id).where(Attachment.owner_id == user.id, Attachment.purpose == "avatar", Attachment.id != (new_id or ""))
    )).all()}
    return await _forget(session, (earlier | {old}) - {new_id})


async def replace_group_photo(session: AsyncSession, group: Group, new_id: str | None) -> list[str]:
    """The same for a group. A group's photos share `purpose="group"` with the files sent in it, so "an earlier
    photo" is spelled out: stored readable (an image type, never the sealed octet-stream of a chat file), named by
    the server, marked used, and not attached to any message."""
    from .routers.attachments import ENCRYPTED  # noqa: PLC0415

    old = await _swap(session, group, new_id)
    earlier = {a for (a,) in (await session.execute(
        select(Attachment.id).where(
            Attachment.group_id == group.id, Attachment.purpose == "group", Attachment.used.is_(True),
            Attachment.filename == "group.jpg", Attachment.content_type != ENCRYPTED, Attachment.id != (new_id or ""),
            ~exists().where(GroupMessage.attachment_id == Attachment.id),
        )
    )).all()}
    return await _forget(session, (earlier | {old}) - {new_id})
