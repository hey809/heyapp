import logging
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_session
from ..models import Attachment, Message, User
from ..schemas import INT32_MAX, clean_text  # N3-13: file names lose bidi / invisible characters
from ..security import UserRateLimiter, current_user
from ..services import KIND_PERMISSION, require_allowed

router = APIRouter(prefix="/api/attachments", tags=["attachments"])

log = logging.getLogger("hey.attachments")

# v8.0: chat uploads per account (1:1 and group). 60 in 10 minutes is a person sending a whole album in one go,
# twice over; a script filling the disk hits it in seconds.
upload_limit = UserRateLimiter(limit=60, window_seconds=600,
                               message="You're sending a lot of files. Wait a few minutes and try again.", name="upload")


def blob_path(att_id: str) -> Path:
    safe = "".join(ch for ch in att_id if ch.isalnum())
    return settings.attachments_dir / safe


def delete_blob(att_id: str) -> bool:
    """Remove one encrypted blob. Returns True if it is gone (deleted, or never there).

    v8.0 (SECURITY-AUDIT.md H2): `missing_ok` forgives a missing file and nothing else. On Windows — which is what
    the owner deploys on — a `FileResponse` still streaming that very attachment makes `unlink` raise
    PermissionError, and the raise used to escape into the caller's loop and abandon every blob after it. The
    failure is reported rather than swallowed so the caller can log it, and `purge_orphan_blobs` in app/lifecycle.py
    collects whatever is left behind on a later sweep."""
    try:
        blob_path(att_id).unlink(missing_ok=True)
        return True
    except OSError as exc:
        log.warning("could not delete attachment blob %s: %s", att_id, exc.__class__.__name__)
        return False


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):.0f} MB" if n >= 1024 * 1024 else f"{n} bytes"


async def guard_upload(session: AsyncSession, user_id: str, size: int) -> None:
    """v8.0: the storage rules for one more chat upload of `size` bytes by `user_id` (1:1 and group alike).

    413 with a sentence when it would put the account over either ceiling in app/config.py:
      - uploaded-but-not-yet-sent files (the disk-filling abuse: upload, never send), or
      - everything the account has sent and not deleted.
    One query: both sums come from the `attachments` rows of this owner (indexed on owner_id since 8.0). Profile and
    group photos are not counted — they are replaced, not accumulated."""
    pending_cap, total_cap = settings.max_pending_upload_bytes, settings.max_account_storage_bytes
    if not pending_cap and not total_cap:
        return
    total, pending = (await session.execute(
        select(
            func.coalesce(func.sum(Attachment.size), 0),
            func.coalesce(func.sum(case((Attachment.used.is_(False), Attachment.size), else_=0)), 0),
        ).where(Attachment.owner_id == user_id, Attachment.deleted.is_(False), Attachment.purpose.in_(("message", "group")))
    )).one()
    if pending_cap and int(pending) + size > pending_cap:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"You have {_mb(pending_cap)} of files waiting to be sent. Send them, or wait for them to clear, then try again.",
        )
    if total_cap and int(total) + size > total_cap:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Your account has used its {_mb(total_cap)} of file space on this server. "
            "Deleting files you sent (Delete for everyone) frees space.",
        )


PHOTO_TYPES_TEXT = "Photos must be JPEG, PNG or WebP images."
PHOTO_HEADERS = {"Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff"}


def photo_type(data: bytes) -> str | None:
    """N2-L2 (docs/SECURITY-AUDIT.md, Night 2): what a profile or group photo really is, from its first bytes —
    never the Content-Type the uploader claimed, which could be text/html or image/svg+xml (script). None = refuse."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def served_photo_type(stored: str | None) -> str:
    """For photos stored before night 2 with the client's claimed type: only an image type we accept is echoed."""
    return stored if stored in ("image/jpeg", "image/png", "image/webp") else "application/octet-stream"


ENCRYPTED = "application/octet-stream"  # every chat file is an encrypted blob (PROTOCOL.md §2.2); the real MIME type is inside the message


@router.post("", status_code=201)
async def upload(
    file: UploadFile,
    to: str = Form(...),
    kind: str = Form(default=""),
    duration_ms: int = Form(default=0, le=INT32_MAX),
    me: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    """Upload the encrypted blob of a photo, file, voice note or video for one connection, then POST /api/messages
    with its id. The server stores whatever bytes it gets as application/octet-stream and cannot tell what they are;
    `kind` (image | viewonce | file | audio | video) decides which of their permissions must allow it (default: file)."""
    k = kind if kind in KIND_PERMISSION and kind != "text" else "file"
    await upload_limit.acheck(me.id)  # v8.0
    await require_allowed(session, me.id, to, KIND_PERMISSION[k])
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Files can be up to {settings.max_upload_mb} MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    await guard_upload(session, me.id, len(data))  # v8.0
    att = Attachment(
        owner_id=me.id, recipient_id=to, size=len(data), content_type=ENCRYPTED,
        filename=clean_text(file.filename or "")[:200], duration_ms=max(0, duration_ms), purpose="message",
    )
    session.add(att)
    await session.flush()
    blob_path(att.id).write_bytes(data)
    await session.commit()
    return {"id": att.id, "size": att.size, "kind": k}


@router.get("/{att_id}")
async def download(att_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    att = await session.get(Attachment, att_id)
    if not att or att.purpose != "message" or me.id not in (att.owner_id, att.recipient_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    msg = (await session.execute(select(Message).where(Message.attachment_id == att_id))).scalar_one_or_none()
    if msg and msg.deliver_at is not None and me.id != msg.sender_id:  # v5.1: scheduled, not delivered yet
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    if msg and msg.kind == "viewonce":
        if me.id != msg.recipient_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the recipient can open a view-once photo.")
        if msg.opened_at is not None:
            raise HTTPException(status.HTTP_410_GONE, "This view-once photo has already been opened.")
    if att.deleted or not blob_path(att_id).exists():
        raise HTTPException(status.HTTP_410_GONE, "This file is no longer available.")
    headers: dict[str, str] = {
        "Cache-Control": "private, max-age=31536000, immutable",
        "ETag": f'"{att.id}"',
    }
    if att.filename:
        safe_name = "".join(ch for ch in att.filename if ch.isalnum() or ch in "._- ")[:120] or "file"
        headers["Content-Disposition"] = f'inline; filename="{safe_name}"'
    return FileResponse(blob_path(att_id), media_type=att.content_type, headers=headers)
