import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import as_utc, get_session, utcnow
from ..models import Attachment, Device, OtpCode, User
from ..realtime import hub
from ..schemas import AliasOut, AliasPatch, AuthOut, DeleteAccountIn, MeOut, MePatch, StartIn, StartOut, UsernameCheck, VerifyIn
from ..push import clear_push_tokens
from ..security import (
    SUSPENDED,
    auth_limit,
    create_token,
    current_user,
    new_otp,
    normalise_phone,
    phone_code_limit,
    phone_version,
    phone_verify_limit,
)
from ..photos import clean_photo, photo_limit, replace_profile_photo
from ..services import _visible, contact_ids, ensure_alias, group_comember_ids, i_blocked, is_blocked, is_connected, me_out, new_alias, qr_text, record_terms_acceptance
from ..countries import valid_phone
from .. import sms as sms_mod
from .. import smsguard
from .attachments import PHOTO_HEADERS, PHOTO_TYPES_TEXT, blob_path, delete_blob, photo_type, served_photo_type

router = APIRouter(prefix="/api", tags=["auth"])
log = logging.getLogger("hey.auth")

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.]{2,31}$")
RESERVED = {"hey", "admin", "support", "help", "me", "you", "root", "system"}
# 7.3 F: the two things /auth/start may say about a number, and only to a caller who stated that intent itself.
NO_ACCOUNT = "No Hey account on this number. Create one instead."
ACCOUNT_EXISTS = "This number already has a Hey account. Log in instead."


def _same_code(typed: str, code: str) -> bool:
    """Night 3 (N3-7): a sign-in code compared in constant time, as bytes. `compare_digest` on two `str`s raises
    TypeError when either holds a non-ASCII character, so "١٢٣٤٥٦" (Arabic-Indic digits, which some keyboards
    type) sent to a review number answered 500 instead of "That code is wrong"."""
    return secrets.compare_digest(typed.strip().encode("utf-8"), code.encode("utf-8"))


# Night 3 (N3-14): "hey.support", "hey_admin", "support_" or "a.d.m.i.n" read as Hey's own staff to anyone who gets a
# request from them. Dots and underscores are ignored when checking, and Hey's name with a staff word is reserved.
_STAFF_WORDS = ("support", "help", "team", "official", "admin", "security", "safety", "staff", "verify", "verified", "moderator")


def _reserved(username: str) -> bool:
    bare = username.replace(".", "").replace("_", "")
    if bare in RESERVED or bare in _STAFF_WORDS:
        return True
    return bare.startswith("hey") and any(w in bare for w in _STAFF_WORDS)


def _clean_username(raw: str) -> str:
    return raw.strip().lstrip("@").lower()


async def _username_problem(session: AsyncSession, username: str, me_id: str | None) -> str | None:
    if not USERNAME_RE.match(username):
        return "3–32 characters: letters, numbers, dots or underscores. It must start with a letter or number."
    if _reserved(username):
        return "That username is reserved."
    other = (await session.execute(select(User.id).where(User.username == username))).scalar_one_or_none()
    if other and other != me_id:
        return "That username is taken."
    return None


async def _refuse_banned(session: AsyncSession, phone: str) -> None:
    banned = (await session.execute(select(User.banned_at).where(User.phone == phone))).scalar_one_or_none()
    if banned is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, SUSPENDED)


@router.post("/auth/start", response_model=StartOut, dependencies=[Depends(auth_limit)])
async def start(body: StartIn, request: Request, session: AsyncSession = Depends(get_session)):
    """Step 1: send a 6-digit code to this phone.

    - **Review accounts** (REVIEW_PHONE / REVIEW_PHONE_2): no SMS, fixed code in .env.
    - **Twilio configured**: Twilio Verify sends and stores the code; we do NOT generate one.
    - **Demo mode** (DEMO_OTP=true, Twilio not configured): a code is generated locally and returned
      in the response (development only, when HEY_ENV=development).

    SEC-011: `is_new` always returns True (the real value comes from /auth/verify).

    7.3 F: `intent` says which of the two buttons the person pressed ("Log in" / "Create account"). It is the only
    thing that can make this endpoint answer whether a number is registered, and then only for the case the caller
    already named: `login` on a number with no account -> 404, `signup` on a number that has one -> 409. Every other
    combination gets the ordinary reply, so a caller still cannot ask "is this number on Hey?".
    """
    phone = normalise_phone(body.phone)
    # Phone validation: must start with +, 7-15 digits, known country code
    if valid_phone(phone) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a valid phone number with the country code.")
    # v8.0: no suspended-account check here any more. It answered 403 to anyone who typed the number — a free
    # "is this a banned account?" oracle. A banned number now gets exactly what any number gets; /auth/verify tells
    # the person once they have typed the right code, which only the holder of the phone can do.
    if body.intent is not None:
        exists = (await session.execute(select(User.id).where(User.phone == phone))).scalar_one_or_none() is not None
        if body.intent == "login" and not exists:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NO_ACCOUNT)
        if body.intent == "signup" and exists:
            raise HTTPException(status.HTTP_409_CONFLICT, ACCOUNT_EXISTS)

    # SEC-011: always report is_new=True (the real value is in /auth/verify)
    is_new = True

    # Review accounts: no SMS, no code stored, the fixed code is checked in /auth/verify
    if phone in settings.review_accounts():
        return StartOut(phone=phone, is_new=is_new)

    # Night 5 (N5-A8-1..6, app/smsguard.py): a real SMS costs money and this route needs no account. Before the
    # number is counted: is its country allowed, is there room in the budgets, has this address had its share?
    paid = sms_mod.sms_enabled()
    if paid:
        await smsguard.check(request, phone, session)

    # v8.0: at most `phone_code_limit` codes per NUMBER per hour, on top of the per-address limit — whatever
    # addresses the requests come from, one person's phone cannot be sent codes without end.
    await phone_code_limit.acheck(phone)

    if paid:
        # Twilio Verify: Twilio generates, sends, and stores the code
        ticket = await smsguard.book(phone, session)  # N5-A8: the number's day, its block, the country, the server
        ok, info = await sms_mod.send_verification(phone)
        if not ok:
            await smsguard.refund(session, ticket)  # nothing was sent, so nothing was paid
            if settings.demo_otp:
                # Fall back to demo mode if Twilio fails and demo is on
                code = new_otp()
                otp = await session.get(OtpCode, phone)
                if otp:
                    otp.code, otp.expires_at, otp.attempts = code, utcnow() + timedelta(minutes=10), 0
                else:
                    session.add(OtpCode(phone=phone, code=code, expires_at=utcnow() + timedelta(minutes=10)))
                await session.commit()
                demo_code = code if settings.hey_env == "development" else None
                return StartOut(phone=phone, is_new=is_new, demo_code=demo_code)
            # Night 5 (N5-A1-5): `info` is Twilio's own error text (the Verify service id, the account's state,
            # which countries are switched off). It stays in the log and on READY-CHECK; a caller gets a sentence.
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "We couldn't send the SMS. Try again in a minute.")
        # Twilio handles the code; nothing to store locally
        return StartOut(phone=phone, is_new=is_new)
    elif settings.demo_otp:
        # No Twilio, demo mode: generate and store a code locally
        code = new_otp()
        otp = await session.get(OtpCode, phone)
        if otp:
            otp.code, otp.expires_at, otp.attempts = code, utcnow() + timedelta(minutes=10), 0
        else:
            session.add(OtpCode(phone=phone, code=code, expires_at=utcnow() + timedelta(minutes=10)))
        await session.commit()
        demo_code = code if settings.hey_env == "development" else None
        return StartOut(phone=phone, is_new=is_new, demo_code=demo_code)
    else:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "SMS isn't set up on the server (Twilio keys missing in .env).")


@router.post("/auth/verify", response_model=AuthOut, dependencies=[Depends(auth_limit)])
async def verify(body: VerifyIn, session: AsyncSession = Depends(get_session)):
    """Step 2: check the code. Creates the account the first time; signs in after that.
    The profile (name, username, ID photo, face check) is filled in by the app afterwards.

    When Twilio is configured, the code is checked via Twilio Verify (not a local OTP row).
    When in demo mode without Twilio, the local OTP row is checked as before.
    Review accounts always use the fixed code from .env.

    8.0 A: `terms_version` (optional) is the version string the app showed beside its Terms/Privacy checkbox — see
    GET /api/legal/version. It is recorded on the account; `GET /api/me` then reports `terms_current`."""
    phone = normalise_phone(body.phone)
    # Night 5 (N5-A1-2): the rule /auth/start applies. Without it, a number start refuses (no known country code)
    # still went to the SMS provider from here, and an account was made for it when the provider said yes.
    if valid_phone(phone) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a valid phone number with the country code.")
    # v8.0: every try counts against the NUMBER, right or wrong, before anything else — see phone_verify_limit.
    await phone_verify_limit.acheck(phone)
    review_code = settings.review_accounts().get(phone)
    if review_code is not None:
        # Review account: check against the fixed code
        if not _same_code(body.code, review_code):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is wrong. Check it and try again.")
        # Night 2: a fixed code is a standing key to an account; the operator should see every time it is used.
        log.warning("review account signed in: %s", sms_mod.mask_phone(phone))
    elif sms_mod.sms_enabled():
        # Twilio Verify: check the code with Twilio
        # But first check if there's a local OTP (fallback from a failed Twilio send in demo mode)
        otp = await session.get(OtpCode, phone)
        if otp and as_utc(otp.expires_at) >= utcnow():
            # Local OTP exists (demo fallback); check it
            if otp.attempts >= 5:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong codes. Ask for a new one.")
            if not _same_code(body.code, otp.code):  # N3-7 (first audit L4)
                otp.attempts += 1
                await session.commit()
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is wrong. Check it and try again.")
            await session.delete(otp)
        else:
            # No local OTP; check with Twilio
            approved, info = await sms_mod.check_verification(phone, body.code.strip())
            if not approved:
                if info == sms_mod.BUSY:  # N5-A1-6: the code was never checked, so "wrong" would be a lie
                    raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sign-in is busy right now. Try again in a minute.")
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is wrong. Check it and try again.")
    else:
        # Demo mode without Twilio: check local OTP
        otp = await session.get(OtpCode, phone)
        if not otp or as_utc(otp.expires_at) < utcnow():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This code has expired. Ask for a new one.")
        if otp.attempts >= 5:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong codes. Ask for a new one.")
        if not _same_code(body.code, otp.code):  # N3-7 (first audit L4)
            otp.attempts += 1
            await session.commit()
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is wrong. Check it and try again.")
        await session.delete(otp)

    # v8.0: checked only now that the code was right. Before, it came first, so a wrong code (or any code) on a
    # banned number answered 403 instead of 400 and gave the ban away. Raising here rolls back the code's deletion.
    await _refuse_banned(session, phone)
    user = (await session.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
    if user is None:
        user = User(phone=phone)
        session.add(user)
    ensure_alias(user)
    # 8.0 A: the app ticked the Terms/Privacy checkbox and says which version it showed (a 7.x app sends nothing and
    # records nothing, so `terms_current` stays false and its next update asks).
    record_terms_acceptance(user, body.terms_version)
    try:
        await session.commit()
    except IntegrityError:
        # Two sign-ins for the same NEW number landing together — a retry after a timeout, a double tap, or the
        # phone and the web app at once. Both found no account and both inserted one; the unique index on `phone`
        # let exactly one through. The loser is not a mistake by the person (they typed the right code), so it
        # joins the account that won instead of answering 500 with nothing to show.
        #
        # Only reachable when Twilio holds the code. In demo mode the local `otp_codes` row is deleted in this same
        # transaction, and that row lock serialises the two calls — which is why this needs its own test on the
        # Twilio path (tests/test_concurrency_80.py).
        await session.rollback()
        user = (await session.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
        if user is None:
            raise
        changed = record_terms_acceptance(user, body.terms_version)
        if not user.alias_code:
            ensure_alias(user)
            changed = True
        if changed:
            await session.commit()
    return AuthOut(token=create_token(user, phone_version=await phone_version(session, user.id)), user=me_out(user))


@router.post("/auth/logout")
async def logout(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Signs out every device of the account (all tokens carry the user's token version). v5.2: their push tokens are
    cleared too, so a signed-out phone gets no more notifications."""
    me.token_version += 1
    await clear_push_tokens(session, user_id=me.id)
    # Night 5 (N5-A1-4): linked devices are REMOVED, as DELETE /api/devices/{id} removes one. Their tokens died with
    # the line above and nothing can give them a new one (a new link makes a new device), yet their rows stayed
    # active with a certificate: still in the key bundle, so every contact went on encrypting a copy of every message
    # to a device the owner had just signed out, and still listed under "Linked devices". The phone's own row stays:
    # people can keep writing to someone who is signed out, and the same phone signs in again with the same keys.
    await session.execute(
        update(Device).where(Device.user_id == me.id, Device.id != me.id, Device.revoked_at.is_(None))
        .values(revoked_at=utcnow(), active=False, cert=None)
    )
    await session.commit()
    await hub.close_user(me.id)  # N2-M1: every open socket was opened with a token that just died
    return {"ok": True}


# ---- my profile ---------------------------------------------------------------------

@router.get("/me", response_model=MeOut)
async def get_me(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if not me.alias_code:
        ensure_alias(me)
        await session.commit()
    return me_out(me)


@router.delete("/me")
async def delete_me(body: DeleteAccountIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """v5.2 — delete my account and everything about me (`{"confirm":"DELETE"}`; App Store guideline 5.1.1(v)).
    Irreversible. Every token of the account stops working, including the one that made this call. See app/account.py."""
    from ..account import delete_account  # noqa: PLC0415

    await delete_account(session, me)
    return {"ok": True}


@router.get("/username/check", response_model=UsernameCheck)
async def check_username(u: str = Query(min_length=1, max_length=40), me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    username = _clean_username(u)
    problem = await _username_problem(session, username, me.id)
    return UsernameCheck(username=username, available=problem is None, reason=problem)


@router.patch("/me", response_model=MeOut)
async def patch_me(body: MePatch, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if body.name is not None:
        new_name = body.name.strip()[:80]
        if new_name != me.name:
            me.name = new_name
            # v6.0: a verified ID is tied to the name it was verified for
            from .verify import recheck_name  # noqa: PLC0415

            await recheck_name(session, me)
    if body.dob is not None and body.dob != me.dob:
        # v7.1: date of birth — private, 13 or older, and it has to be the one on the ID
        today = datetime.now(timezone.utc).date()
        age = today.year - body.dob.year - ((today.month, today.day) < (body.dob.month, body.dob.day))
        if age > 120:
            raise HTTPException(422, "Enter a valid date of birth")
        if age < 13:
            raise HTTPException(422, "You must be at least 13 to use Hey")
        me.dob = body.dob
        from .verify import recheck_dob  # noqa: PLC0415

        await recheck_dob(session, me)
    if body.username is not None:
        username = _clean_username(body.username)
        problem = await _username_problem(session, username, me.id)
        if problem:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
        me.username = username
    for field in ("headline", "bio", "company", "title", "location", "website"):
        value = getattr(body, field)
        if value is not None:
            setattr(me, field, value.strip())
    # v6.0: `face_verified` from a client is ignored (old apps still send it). Only POST /api/verify/face and the
    # operator tool set the badges.
    if body.read_receipts is not None:
        me.read_receipts = body.read_receipts
    if body.discoverable is not None:
        me.discoverable = body.discoverable
    # v6.1 privacy visibility settings
    for vis_field in ("profile_photo_visibility", "last_seen_visibility", "about_visibility"):
        value = getattr(body, vis_field)
        if value is not None:
            setattr(me, vis_field, value)
    await session.commit()
    await hub.send_many(await contact_ids(session, me.id), {"type": "contacts_changed"})
    return me_out(me)


async def _store_photo(session: AsyncSession, me: User, file: UploadFile, purpose: str, max_mb: int = 10) -> Attachment:
    data = await file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Photos can be up to {max_mb} MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    ctype = photo_type(data)
    if ctype is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, PHOTO_TYPES_TEXT)
    # Night 5 (N5-A4-2, app/photos.py): stored without its EXIF (position, camera, time), XMP, comments and anything
    # glued on after the picture; a header that claims more than 40 megapixels is refused (413).
    data = clean_photo(data, ctype)
    att = Attachment(
        owner_id=me.id, recipient_id=me.id, size=len(data), content_type=ctype,
        filename=(file.filename or "photo.jpg").replace("\x00", "")[:200], purpose=purpose, used=True,
    )
    session.add(att)
    await session.flush()
    blob_path(att.id).write_bytes(data)
    return att


async def _avatar_audience(session: AsyncSession, me: User, cids: list[str], has_avatar: bool) -> list[str]:
    """Who hears `avatar_changed`: my connections, plus (day 4) everyone who shares a group with me, so a group
    member who isn't connected stops showing the old photo. Deduplicated, never anyone blocked either way
    (group_comember_ids). A co-member who isn't a connection is told about a NEW photo only when they may see it
    (visibility "everyone"); a removal is always sent, since it reveals nothing and clears any cached copy."""
    out = set(cids)
    if not has_avatar or _visible(me.profile_photo_visibility, False):
        out.update(await group_comember_ids(session, me.id))
    out.discard(me.id)
    return sorted(out)


@router.post("/me/avatar", response_model=MeOut)
async def set_avatar(file: UploadFile, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Profile photo. Anyone signed in can see it (like LinkedIn).

    Night 5 (N5-A4-1): photo changes are limited per account, and the swap is one conditional UPDATE that also
    removes the rows of every earlier photo (app/photos.py). Two uploads at the same moment used to both read the
    same "old photo", and the loser's file stayed on disk for ever with a row, which the orphan sweep skips."""
    await photo_limit.acheck(me.id)
    att = await _store_photo(session, me, file, "avatar")
    try:
        gone = await replace_profile_photo(session, me, att.id)
        await session.commit()
    except BaseException:
        delete_blob(att.id)  # its row goes with the rolled-back transaction: do not leave the file behind
        raise
    for old in gone:
        delete_blob(old)
    cids = await contact_ids(session, me.id)
    await hub.send_many(cids, {"type": "contacts_changed"})
    await hub.send_many(await _avatar_audience(session, me, cids, True),
                        {"type": "avatar_changed", "user_id": me.id, "has_avatar": True})
    return me_out(me)


@router.delete("/me/avatar", response_model=MeOut)
async def remove_avatar(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if me.avatar_id:
        gone = await replace_profile_photo(session, me, None)  # night 5: the row goes too, not only the file
        await session.commit()
        for old in gone:
            delete_blob(old)
        cids = await contact_ids(session, me.id)
        await hub.send_many(cids, {"type": "contacts_changed"})
        await hub.send_many(await _avatar_audience(session, me, cids, False),
                            {"type": "avatar_changed", "user_id": me.id, "has_avatar": False})
    return me_out(me)


@router.post("/me/id-photo", response_model=MeOut)
async def set_id_photo(file: UploadFile, me: User = Depends(current_user)):
    """Kept so apps older than 6.0 don't break — but since 6.0 it does nothing: the upload is read and dropped, no
    badge is set and nothing is stored. The real check is POST /api/verify/id."""
    await file.read(10 * 1024 * 1024 + 1)
    return me_out(me)


@router.get("/me/id-photo")
async def get_id_photo(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if not me.id_photo_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No ID photo on file.")
    att = await session.get(Attachment, me.id_photo_id)
    if not att or not blob_path(att.id).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No ID photo on file.")
    return FileResponse(blob_path(att.id), media_type=att.content_type, headers={"Cache-Control": "no-store"})


@router.get("/users/{user_id}/avatar")
async def get_avatar(user_id: str, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """v8.0 (SECURITY-AUDIT.md H1): `profile_photo_visibility` is checked HERE too, not only where the server
    decides whether to admit a photo exists. It used to be honoured by the profile, the contact list and the group
    member list — all of which set `has_avatar` to false — while this endpoint served the bytes to any signed-in
    caller who knew the user id. The setting hid the flag and gave away the photo.

    Same answer as a person with no photo at all (404, "No photo."): a different one would turn this endpoint into
    a way of asking whether someone has a hidden photo."""
    u = await session.get(User, user_id)
    if not u or not u.avatar_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    if u.id != me.id and not _visible(u.profile_photo_visibility, await is_connected(session, me.id, u.id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    # Night 5 (N5-A4-3): the profile's own rule (GET /api/people/{id}). Someone this person blocked could no longer
    # open the profile, and still got the photo from here. The one who blocked keeps seeing the other (to unblock).
    if u.id != me.id and await is_blocked(session, me.id, u.id) and not await i_blocked(session, me.id, u.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    att = await session.get(Attachment, u.avatar_id)
    if not att or not blob_path(att.id).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    return FileResponse(blob_path(att.id), media_type=served_photo_type(att.content_type), headers={
        **PHOTO_HEADERS, "ETag": f'"{att.id}"',
    })


# ---- my invite alias (code + QR) --------------------------------------------------------

def _alias_out(me: User) -> AliasOut:
    return AliasOut(alias=me.alias_code or "", enabled=me.alias_enabled, qr_text=qr_text(me.alias_code or ""), rotated_at=as_utc(me.alias_rotated_at))


@router.get("/alias", response_model=AliasOut)
async def get_alias(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if not me.alias_code:
        ensure_alias(me)
        await session.commit()
    return _alias_out(me)


@router.post("/alias/rotate", response_model=AliasOut)
async def rotate_alias(me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """New code and QR. The old code stops working immediately; existing connections are untouched."""
    me.alias_code = new_alias()
    me.alias_rotated_at = utcnow()
    await session.commit()
    return _alias_out(me)


@router.patch("/alias", response_model=AliasOut)
async def toggle_alias(body: AliasPatch, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    me.alias_enabled = body.enabled
    await session.commit()
    return _alias_out(me)
