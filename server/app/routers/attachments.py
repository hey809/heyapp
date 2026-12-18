import logging
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_session
from ..models import Attachment, Message, User
from ..security import current_user
from ..services import KIND_PERMISSION, require_allowed

router = APIRouter(prefix="/api/attachments", tags=["attachments"])

log = logging.getLogger("hey.attachments")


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


ENCRYPTED = "application/octet-stream"  # every chat file is an encrypted blob (PROTOCOL.md §2.2); the real MIME type is inside the message


@router.post("", status_code=201)
async def upload(
    file: UploadFile,
    to: str = Form(...),
    kind: str = Form(default=""),
    duration_ms: int = Form(default=0),
    me: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    """Upload the encrypted blob of a photo, file, voice note or video for one connection, then POST /api/messages
    with its id. The server stores whatever bytes it gets as application/octet-stream and cannot tell what they are;
    `kind` (image | viewonce | file | audio | video) decides which of their permissions must allow it (default: file)."""
    k = kind if kind in KIND_PERMISSION and kind != "text" else "file"
    await require_allowed(session, me.id, to, KIND_PERMISSION[k])
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Files can be up to {settings.max_upload_mb} MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    att = Attachment(
        owner_id=me.id, recipient_id=to, size=len(data), content_type=ENCRYPTED,
        filename=(file.filename or "")[:200], duration_ms=max(0, duration_ms), purpose="message",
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
