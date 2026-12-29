"""v6.0 face + ID verification (VERIFY-CONTRACT.md, VERIFICATION.md). Phone token only.

The heavy work (app/verify/pipeline.py) runs in worker threads, two checks at a time; the event loop stays free.
Frames and ID photos live in memory for the length of the request. The one exception: an ID check that ends in
"review" keeps its photos, encrypted, for the operator, for at most 7 days (app/verify/store.py).

7.3 adds identity recovery (VERIFY-CONTRACT.md §7.3 D): when the document already belongs to another account and
the same person proves it, POST /api/verify/id answers "recover" with a signed, single-use, 15-minute token, and
POST /api/verify/recover deletes that old account (app/account.py, the same path as DELETE /api/me) and verifies
this one. The token itself is app/verify/recover.py."""

import asyncio
import json
import logging
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..countries import masked_phone
from ..db import as_utc, get_session, utcnow
from ..models import AdminAudit, RecoveryToken, User, VerifyAttempt, VerifySession, VerifyState
from ..realtime import hub
from ..schemas import FaceCheckOut, FaceOut, FaceStartOut, IdOut, PoseOut, RecoverIn, VerifyConsentIn, VerifyStatusOut
from ..security import Auth, UserRateLimiter, current_auth, recover_limit
from ..services import contact_ids
from ..verify import decide, recover as recover_mod, store
from ..verify.names import match_names

log = logging.getLogger("hey.verify")
router = APIRouter(prefix="/api/verify", tags=["verify"])

CONSENT_VERSION = "2026-11"
SESSION_SECONDS = 120
SESSION_MAX_SECONDS = 300  # 6.0.1: guided sessions stay alive while the person makes progress, up to this
MAX_POSE_BYTES = 60 * 1024
MAX_FRAMES, MAX_FRAME_BYTES, MAX_ID_BYTES = 16, 600 * 1024, 3 * 1024 * 1024
DAILY = {"face": 5, "id": 5, "check": 30}  # attempts that count, per person per 24 h
DAILY_UPLOADS = 20  # all uploads of a kind, quality retries included
QUALITY_RETRIES = {"Move closer", "More light needed", "Only one face please", "Hold still"}
NAME_CHANGED = "Your name no longer matches your ID"
# 7.1 identity rules (VERIFY-CONTRACT.md "7.1"); the apps show these verbatim. The two the decision engine also
# needs are defined there, so there is one copy of each string (app/verify/decide.py).
DOB_NEEDED = "Add your date of birth first"
DOB_MISMATCH = decide.DOB_MISMATCH
DOB_CHANGED = "Your date of birth no longer matches your ID"
ID_TAKEN = decide.ID_TAKEN
# 7.3 C: only documents that carry a date of birth are accepted (`pan` is gone from the pickers and from here).
NOT_ACCEPTED = "This ID isn't accepted"
DOB_UNREAD = decide.DOB_UNREAD
# retries that are about the photo, not about the person: they don't use up one of the five ID attempts a day
# (day 4: and a card on which no photo or no name could be found: take the picture again, no attempt used)
ID_QUALITY_RETRIES = ("Photo is blurry", "Whole card must be visible", DOB_UNREAD, decide.PORTRAIT_REASON, decide.NAME_UNREAD)
# 7.3 D identity recovery. The offer names the old account's masked number; the row kept on the new account's
# verification state does not (it is about this person, not about the other one).
RECOVER_REASON = "You already have a Hey account on {}."
RECOVER_PENDING = "Waiting for you to confirm moving your account to this number"
RECOVER_INVALID = "That recovery request is no longer valid. Take a photo of your ID again."
SAME_FACE = 0.60  # cosine between two accounts' templates from which they count as the same face (a match is 0.40)
RETENTION_DAYS = 3 * 365  # biometric retention schedule: verification data goes 3 years after the person was last seen
_cpu = asyncio.Semaphore(2)

# Night 5 (A5): the live guidance is "not an attempt", which is right for a person holding a phone (the app sends 3
# to 4 frames a second, one at a time) and was a free ride for a script: /face/start had no limit and each session
# brought 600 more frames; frames sent together all counted as one; and every frame waits for one of the two worker
# slots above, which everybody's real face and ID checks also need. Per account: 40 sessions and 1,800 frames in
# 10 minutes (someone restarting every 30 seconds makes 20 sessions; 1,800 is 3 frames a second for the whole
# time), and at most MAX_POSING frames waiting or being looked at at once.
start_limit = UserRateLimiter(limit=40, window_seconds=600, message="Let's take a short break. Try again in a few minutes.",
                              name="verify_start")
pose_limit = UserRateLimiter(limit=1800, window_seconds=600, message="Let's take a short break. Try again in a few minutes.",
                             name="verify_pose")
MAX_POSING = 2
_posing: dict[str, int] = {}


async def phone(auth: Auth = Depends(current_auth)) -> User:
    """Verification is done on the phone: a linked browser's token is refused."""
    if auth.device is not None and auth.device.kind != "phone":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only your phone can do this.")
    return auth.user


async def _state(session: AsyncSession, user: User, create: bool = True) -> VerifyState | None:
    st = await session.get(VerifyState, user.id)
    if st is None and create:
        st = VerifyState(user_id=user.id, face_status="none", id_status="none")
        session.add(st)
        await session.flush()
    return st


def _need_key() -> None:
    if not store.configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Verification isn't set up on this server (VERIFY_KEY is missing in .env).")


def _need_consent(st: VerifyState) -> None:
    if st.consent_version != CONSENT_VERSION:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Agree to the face and ID check first.")


async def _used(session: AsyncSession, user_id: str, kind: str) -> tuple[int, int, object]:
    """(attempts that count, all uploads, time of the oldest one) in the last 24 hours."""
    since = utcnow() - timedelta(hours=24)
    rows = (await session.execute(
        select(VerifyAttempt.counted, VerifyAttempt.created_at).where(VerifyAttempt.user_id == user_id, VerifyAttempt.kind == kind, VerifyAttempt.created_at >= since)
    )).all()
    counted = [as_utc(at) for c, at in rows if c]
    every = [as_utc(at) for _, at in rows]
    limit = DAILY[kind]
    oldest = min(counted) if len(counted) >= limit else (min(every) if every else None)
    return len(counted), len(every), oldest


async def _attempt(session: AsyncSession, user_id: str, kind: str) -> VerifyAttempt:
    """Refuses with 429 + Retry-After when today's attempts are used up; otherwise books one (before the work starts,
    so parallel requests can't slip past the limit).

    v8.0: the count and the booking are one step now. They used to be two statements, so requests arriving
    together all counted the same number and all booked (tests/test_verify_attempts_80.py: three at once with one
    left booked three). A no-op UPDATE of the person's own row comes first: on PostgreSQL it is a row lock, on
    SQLite it takes the database's write lock, so a second request waits here until the first has committed its
    booking — then counts it. Released by the commit below, before any of the slow model work."""
    await session.execute(
        update(User).where(User.id == user_id).values(token_version=User.token_version)
        .execution_options(synchronize_session=False)
    )
    counted, every, oldest = await _used(session, user_id, kind)
    if counted >= DAILY[kind] or every >= DAILY_UPLOADS + DAILY[kind]:
        wait = max(60, int((oldest + timedelta(hours=24) - utcnow()).total_seconds())) if oldest else 3600
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts today. Try again tomorrow.", headers={"Retry-After": str(wait)})
    att = VerifyAttempt(user_id=user_id, kind=kind, counted=True)
    session.add(att)
    await session.commit()
    return att


async def _work(fn, *args):
    async with _cpu:
        return await run_in_threadpool(fn, *args)


async def _badge_changed(session: AsyncSession, user: User) -> None:
    await hub.send_many([user.id, *await contact_ids(session, user.id)], {"type": "contacts_changed"})


# ---- consent, status ----------------------------------------------------------------------------------------

@router.post("/consent")
async def consent(body: VerifyConsentIn, me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    """Explicit consent to processing face (biometric) and ID data, as worded in the app and at /legal/privacy.
    Required before any upload. Deleting the account withdraws it and deletes everything."""
    if body.version != CONSENT_VERSION:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Update Hey to continue.")
    st = await _state(session, me)
    st.consent_version, st.consented_at, st.updated_at = body.version, utcnow(), utcnow()
    await session.commit()
    return {"ok": True}


@router.get("/status", response_model=VerifyStatusOut)
async def get_status(me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    st = await _state(session, me, create=False)
    face_state = st.face_status if st else "none"
    counted, _, _ = await _used(session, me.id, "id" if face_state == "passed" else "face")
    return VerifyStatusOut(
        consented=bool(st and st.consent_version == CONSENT_VERSION), face=face_state, id=st.id_status if st else "none",
        doc_type=st.doc_type if st else None, name_on_id=st.name_on_id if st else None,
        attempts_left=max(0, DAILY["id" if face_state == "passed" else "face"] - counted), updated_at=as_utc(st.updated_at) if st else None,
        dob_set=me.dob is not None,
    )


# ---- 7.1 identity rules -------------------------------------------------------------------------------------

def dob_match(res, profile_dob) -> str:
    """The birth date read from the ID against the profile's: match | mismatch | unknown (nothing readable). A card
    that prints only the year of birth (older Aadhaar) is compared by year."""
    if res.dob is not None:
        return "match" if res.dob == profile_dob else "mismatch"
    if res.dob_year is not None:
        return "match" if res.dob_year == profile_dob.year else "mismatch"
    return "unknown"


def _same_faces(template, others: list[tuple[str, str]]) -> list[str]:
    """ids of the accounts in `others` [(user_id, sealed template)] whose face is the same as `template`."""
    from ..verify import face as face_mod  # noqa: PLC0415

    hits = []
    for uid, sealed in others:
        try:
            if face_mod.cosine(store.open_template(uid, sealed), template) >= SAME_FACE:
                hits.append(uid)
        except Exception:  # noqa: BLE001  (a template sealed with an older key: can't be compared)
            continue
    return hits


async def same_face_accounts(session: AsyncSession, user_id: str, template) -> list[str]:
    """Other accounts enrolled with this face. Every stored template is opened and compared (fine for thousands of
    accounts; beyond that this needs an index — VERIFICATION.md)."""
    others = [(u, t) for u, t in (await session.execute(
        select(VerifyState.user_id, VerifyState.face_template).where(VerifyState.face_template.is_not(None), VerifyState.user_id != user_id))).all()]
    return await run_in_threadpool(_same_faces, template, others) if others else []


async def _id_owners(session: AsyncSession, user_id: str, fingerprint: str | None) -> list[str]:
    """The other accounts whose verified (or waiting) ID this document is. Empty = the document is free.
    A pending recovery (`id_status == "recover"`) is NOT an owner: it holds nothing until it is confirmed."""
    if not fingerprint:
        return []
    return list((await session.execute(select(VerifyState.user_id).where(
        VerifyState.doc_fingerprint == fingerprint, VerifyState.user_id != user_id,
        VerifyState.id_status.in_(("verified", "review"))))).scalars())


# ---- 7.3 identity recovery (VERIFY-CONTRACT.md §7.3 D) ------------------------------------------------------

def _open(user_id: str, sealed: str | None):
    """A sealed face template, or None when there is none or it was sealed with an older key."""
    if not sealed:
        return None
    try:
        return store.open_template(user_id, sealed)
    except Exception:  # noqa: BLE001
        return None


async def _same_person(me: User, st: VerifyState, old: User, old_st: VerifyState) -> bool:
    """The three comparisons §7.3 D asks for, between the account being verified and the account that already holds
    the document: the enrolled faces, the names and the dates of birth. All three agree, or nothing happens.

    A SUSPENDED account is never recoverable: a ban must not be shaken off by deleting the banned account and
    verifying a new one with the same ID."""
    if old.banned_at is not None:
        return False
    if me.dob is None or old.dob is None or me.dob != old.dob:
        return False
    if match_names(old.name or "", me.name or "").result != "match":
        return False
    mine, theirs = await run_in_threadpool(_open, me.id, st.face_template), await run_in_threadpool(_open, old.id, old_st.face_template)
    if mine is None or theirs is None:
        return False
    from ..verify import face as face_mod  # noqa: PLC0415

    return face_mod.cosine(theirs, mine) >= RECOVER_FACE


# Recovery DELETES the other account, so this one comparison is held to a stricter bar than an ordinary
# ID check (face_mod.MATCH_ID = 0.40). Owner's decision, 11 Dec 2026: a stolen card plus a vaguely similar
# face must not be able to delete someone's account. LFW same-person scores average 0.67, so the genuine
# owner still clears 0.55 comfortably; the cost is that a few real owners are refused and must contact support.
RECOVER_FACE = 0.55


async def _recover_candidate(session: AsyncSession, me: User, st: VerifyState, old_id: str) -> tuple[User, VerifyState] | None:
    old = await session.get(User, old_id)
    old_st = await session.get(VerifyState, old_id)
    if old is None or old_st is None or not await _same_person(me, st, old, old_st):
        return None
    return old, old_st


async def _mint_recovery(session: AsyncSession, me: User, st: VerifyState, old: User, old_st: VerifyState) -> dict:
    """The offer: a row (what makes the token single-use and lets it expire on the server) and the signed token."""
    row = RecoveryToken(user_id=me.id, old_user_id=old.id,
                        expires_at=utcnow() + timedelta(minutes=recover_mod.TOKEN_MINUTES))
    session.add(row)
    await session.flush()
    bind = recover_mod.binding(new_user=me, new_state=st, old_user=old, old_state=old_st, fingerprint=st.doc_fingerprint)
    log.info("identity recovery offered (%s -> %s)", old.id[:8], me.id[:8])
    return {"masked_phone": masked_phone(old.phone), "created_at": as_utc(old.created_at),
            "token": recover_mod.mint(row.id, me.id, old.id, bind)}


def _id_out(me: User, st: VerifyState) -> IdOut:
    """The ordinary verified answer, rebuilt from the row the ID check stored (POST /api/verify/recover): the
    document was read when the offer was made, and its photos were dropped then, as always."""
    return IdOut(
        status="verified", reason=None, doc_type=st.doc_type or "national_id", country=st.country,
        name_on_id=st.name_on_id,
        name_match={"result": st.name_result or "match", "score": st.name_score or 0.0, "profile_name": me.name},
        face_match={"result": st.face_result or "no_face", "score": st.face_score or 0.0},
        checks={"mrz_checksums": st.mrz_checksums, "aadhaar_signature": st.aadhaar_signature,
                "expiry": st.id_expiry_state or "unknown"},
        dob_match={"result": st.dob_result or "match"},
    )


# ---- face ---------------------------------------------------------------------------------------------------

@router.post("/face/start", response_model=FaceStartOut)
async def face_start(me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    """A new challenge: "front" first, the two turns in an order picked here, "nod" last. Valid 120 s, usable once."""
    from ..verify.liveness import new_challenges  # noqa: PLC0415

    _need_key()
    # Night 5 (A5): consent before anything of a face is sent (the apps promise "Nothing is captured or uploaded
    # before I agree", and both ask for it first), and a limit on how many sessions one account starts.
    _need_consent(await _state(session, me))
    await start_limit.acheck(me.id)
    now = utcnow()
    await session.execute(delete(VerifySession).where(VerifySession.user_id == me.id))  # one live challenge per person
    vs = VerifySession(user_id=me.id, challenges=",".join(new_challenges()), expires_at=now + timedelta(seconds=SESSION_SECONDS))
    session.add(vs)
    await session.commit()
    return FaceStartOut(session_id=vs.id, challenges=vs.challenges.split(","), expires_in=SESSION_SECONDS)


@router.post("/face/pose", response_model=PoseOut, responses={409: {"description": "step mismatch: {detail, next}"}})
async def face_pose(request: Request, me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    """6.0.1 live guidance: the app sends what the camera sees a few times a second and only moves to the next step
    when this says so. One small frame (<= 320 px, <= 60 KB, not mirrored); nothing is stored but the session's
    progress. `ok` = keep this frame (its 720 px version) for the final upload. Not an attempt."""
    from ..verify import liveness, pipeline  # noqa: PLC0415

    _need_key()
    form = await request.form(max_files=2, max_fields=6)
    # Night 5 (A5): a session started before consent was withdrawn (or by an older server) does not help either.
    _need_consent(await _state(session, me))
    vs = await session.get(VerifySession, str(form.get("session_id") or ""))
    now = utcnow()
    if not vs or vs.user_id != me.id or vs.used_at is not None or as_utc(vs.expires_at) < now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This check has expired. Start again.")
    challenges = vs.challenges.split(",")
    state = json.loads(vs.state) if vs.state else liveness.new_pose_state()
    current = None if state["done"] else challenges[state["i"]]
    step = str(form.get("step") or "")
    if state["done"]:
        return PoseOut(face=True, ok=False, progress=1.0, hint=None, yaw=0.0, pitch=0.0, next=None, done=True)
    if step != current:
        return JSONResponse({"detail": "The server is on another step.", "next": current}, status_code=409)
    if state["calls"] >= liveness.MAX_POSE_CALLS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Let's try that again.", headers={"Retry-After": "1"})
    f = form.get("frame")
    if not isinstance(f, UploadFile):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "frame is missing.")
    data = await f.read(MAX_POSE_BYTES + 1)
    if len(data) > MAX_POSE_BYTES:
        raise HTTPException(413, "A pose frame can be up to 60 KB (320 px).")
    mirrored = str(form.get("mirrored") or "").lower() in ("1", "true", "yes")
    # Night 5 (A5): per account, across sessions (the 600 above is per session, and a new session was free), and no
    # more than MAX_POSING frames of one account in the queue. Checked and taken with no await in between.
    await pose_limit.acheck(me.id)
    if _posing.get(me.id, 0) >= MAX_POSING:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "One moment.", headers={"Retry-After": "1"})
    _posing[me.id] = _posing.get(me.id, 0) + 1
    state["calls"] += 1
    state["mirrored"] = mirrored
    try:
        out = await _work(pipeline.run_pose, data, state, challenges, mirrored)
    except pipeline.BadUpload as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    finally:
        left = _posing.get(me.id, 1) - 1
        if left > 0:
            _posing[me.id] = left
        else:
            _posing.pop(me.id, None)
    vs.state = json.dumps(state)
    if out["ok"]:  # progress keeps the challenge alive (30 s per step in the app), within the overall cap
        vs.expires_at = min(max(as_utc(vs.expires_at), now + timedelta(seconds=60)), as_utc(vs.created_at) + timedelta(seconds=SESSION_MAX_SECONDS))
    await session.commit()
    done = bool(state["done"])
    return PoseOut(**out, next=None if done else challenges[state["i"]], done=done)


async def _face_upload(request: Request, me: User, session: AsyncSession) -> tuple[list[bytes], list[str], list[str], bool, bool]:
    """Reads and validates the multipart body shared by /face and /face/check; consumes the challenge session."""
    form = await request.form(max_files=MAX_FRAMES + 2, max_fields=8)
    try:
        meta = json.loads(str(form.get("meta") or ""))
        steps = [str(f["step"]) for f in meta["frames"]]
        mirrored = bool(meta.get("mirrored", False))
    except Exception:  # noqa: BLE001
        raise HTTPException(status.HTTP_400_BAD_REQUEST, 'meta must be JSON like {"frames":[{"step":"front"}, ...]}.') from None
    if not 1 <= len(steps) <= MAX_FRAMES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Send 1 to {MAX_FRAMES} frames.")
    frames = []
    for i in range(len(steps)):
        f = form.get(f"frame_{i}")
        if not isinstance(f, UploadFile):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"frame_{i} is missing.")
        data = await f.read(MAX_FRAME_BYTES + 1)
        if len(data) > MAX_FRAME_BYTES:
            raise HTTPException(413, "Each frame can be up to 600 KB.")
        if not data:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"frame_{i} is empty.")
        frames.append(data)
    vs = await session.get(VerifySession, str(form.get("session_id") or ""))
    if not vs or vs.user_id != me.id or vs.used_at is not None or as_utc(vs.expires_at) < utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This check has expired. Start again.")
    vs.used_at = utcnow()
    guided = False
    if vs.state:
        st = json.loads(vs.state)
        guided = bool(st.get("done"))  # the server watched every pose of this session live
        if "mirrored" not in meta:  # same mirroring as the guidance frames
            mirrored = bool(st.get("mirrored", False))
    await session.commit()
    return frames, steps, vs.challenges.split(","), mirrored, guided


@router.post("/face", response_model=FaceOut)
async def face_enrol(request: Request, me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    """The live face check. passed -> the template (mean embedding of the good front frames) is stored encrypted and
    `face_verified` becomes true. Frames are never stored."""
    from ..verify import face as face_mod, pipeline  # noqa: PLC0415

    _need_key()
    st = await _state(session, me)
    _need_consent(st)
    att = await _attempt(session, me.id, "face")
    try:
        frames, steps, challenges, mirrored, guided = await _face_upload(request, me, session)
        res = await _work(pipeline.run_face, frames, steps, challenges, mirrored, guided)
    except (HTTPException, pipeline.BadUpload) as e:
        att.counted, att.outcome = False, "bad_request"
        await session.commit()
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    del frames
    reason = res.reason
    outcome = res.status
    if res.status == "passed" and st.face_template and me.id_verified:
        # a verified person enrolling again must be the same person, or the badge would move to another face
        old = await run_in_threadpool(store.open_template, me.id, st.face_template)
        if face_mod.cosine(old, res.template) < face_mod.MATCH_SELFIE:
            outcome, reason = "failed", "This doesn't match your verified face"
    now = utcnow()
    if outcome == "passed":
        st.face_template = store.seal_template(me.id, res.template)
        st.face_status, st.face_liveness, st.face_quality, st.face_at, st.updated_at = "passed", res.liveness, res.quality, now, now
        me.face_verified = True
        # 7.1: the same face on another account is noted for the operator (the ID check then goes to review). Never a block.
        st.dup_face_of = ",".join(await same_face_accounts(session, me.id, res.template)) or None
    elif outcome == "failed" and st.face_status != "passed":
        st.face_status, st.face_liveness, st.face_quality, st.face_at, st.updated_at = "failed", res.liveness, res.quality, now, now
    att.outcome = outcome
    att.counted = not (outcome == "retry" and reason in QUALITY_RETRIES)
    await session.commit()
    if outcome == "passed":
        await _badge_changed(session, me)
    log.info("face check: %s (%.2fs)", outcome, res.detail.get("seconds", 0))  # no ids, no scores
    return FaceOut(status=outcome, reason=reason, liveness=res.liveness, quality=res.quality)


@router.post("/face/check", response_model=FaceCheckOut)
async def face_check(request: Request, me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    """Re-check against the stored template (new-phone sign-in, face gate): the same live challenge, then the
    comparison. Changes nothing on the account."""
    from ..verify import face as face_mod, pipeline  # noqa: PLC0415

    _need_key()
    st = await _state(session, me)
    _need_consent(st)
    if st.face_status != "passed" or not st.face_template:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Verify your face first.")
    att = await _attempt(session, me.id, "check")
    try:
        frames, steps, challenges, mirrored, guided = await _face_upload(request, me, session)
        res = await _work(pipeline.run_face, frames, steps, challenges, mirrored, guided)
    except (HTTPException, pipeline.BadUpload) as e:
        att.counted, att.outcome = False, "bad_request"
        await session.commit()
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    del frames
    if res.status != "passed":
        att.outcome, att.counted = res.status, not (res.status == "retry" and res.reason in QUALITY_RETRIES)
        await session.commit()
        return FaceCheckOut(match=False, score=0.0, reason=res.reason)
    template = await run_in_threadpool(store.open_template, me.id, st.face_template)
    score = pipeline.face_score(template, res.template)
    ok = score >= face_mod.MATCH_SELFIE
    att.outcome = "match" if ok else "mismatch"
    await session.commit()
    return FaceCheckOut(match=ok, score=score, reason=None if ok else "Face doesn't match")


# ---- ID -----------------------------------------------------------------------------------------------------

@router.post("/id", response_model=IdOut)
async def id_check(request: Request, me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    """The ID check: reads the document, compares its name with the profile name and its portrait with the enrolled
    face. The photos are dropped when the answer is sent — unless the answer is "review" (see the module note)."""
    from ..verify import pipeline  # noqa: PLC0415

    _need_key()
    st = await _state(session, me)
    _need_consent(st)
    if st.face_status != "passed" or not st.face_template:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Verify your face first.")
    if not (me.name or "").strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add your name to your profile first.")
    if me.dob is None:  # 7.1: the birth date on the ID is compared with the profile's
        raise HTTPException(status.HTTP_409_CONFLICT, DOB_NEEDED)
    form = await request.form(max_files=4, max_fields=8)
    doc_type = str(form.get("doc_type") or "auto")
    if doc_type not in pipeline.DOC_TYPES:
        # 7.3 C: the accepted documents are the ones that carry a date of birth. `pan` was removed from the pickers
        # and from here, so an older app that still offers it gets the same answer as any other unknown type.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, NOT_ACCEPTED)
    images: dict[str, bytes] = {}
    for part in ("front", "back"):
        f = form.get(part)
        if isinstance(f, UploadFile):
            data = await f.read(MAX_ID_BYTES + 1)
            if len(data) > MAX_ID_BYTES:
                raise HTTPException(413, "ID photos can be up to 3 MB.")
            if data:
                images[part] = data
    if "front" not in images:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "front is missing.")
    att = await _attempt(session, me.id, "id")
    template = await run_in_threadpool(store.open_template, me.id, st.face_template)
    try:
        res = await _work(pipeline.run_id, images["front"], images.get("back"), doc_type, me.name, template)
    except pipeline.BadUpload as e:
        att.counted, att.outcome = False, "bad_request"
        await session.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    # 7.1 identity rules, on top of what the document check itself decided (a failed / retry answer keeps its reason).
    # 7.2: they go through the same decision engine, so a birth date that agrees is evidence FOR the person and not
    # only a way to fail; a birth date that could not be read is no longer a review of its own (VERIFY-CONTRACT A.1).
    born = dob_match(res, me.dob)
    now = utcnow()
    was_verified = st.id_status == "verified"
    candidate = None  # 7.3 D: (the account identity recovery would delete, its verification row)
    if res.status in ("verified", "review"):
        twins = await same_face_accounts(session, me.id, template)
        st.dup_face_of = ",".join(twins) or None
        owners = await _id_owners(session, me.id, res.doc_fingerprint)
        decision = decide.with_identity(res, born, id_taken=bool(owners), dup_face=bool(twins))
        if len(owners) == 1 and not was_verified and (decision.status, decision.reason) == ("failed", ID_TAKEN):
            # 7.3 D: the same person, on a new number? The duplicate document is the ONLY thing recovery lifts, so
            # the card has to be one that would have verified on its own: an expired card, a mismatched name or the
            # same face on a THIRD account all keep today's answer. The old account's own face is of course the same
            # face — that is the evidence, not a reason to send it to a person.
            clean = decide.with_identity(res, born, id_taken=False, dup_face=bool(set(twins) - set(owners)))
            if clean.status == "verified":
                candidate = await _recover_candidate(session, me, st, owners[0])
            if candidate is not None:
                decision = decide.Decision("recover", RECOVER_REASON.format(masked_phone(candidate[0].phone)), dict(
                    clean.why, rule=f"{clean.why.get('rule')}; the document is already another account's and the "
                                    f"same face, name and birth date proved the same person (7.3 D)"))
    else:
        decision = decide.with_identity(res, born)
    outcome, reason = decision.status, decision.reason
    res.detail["why"] = decision.why  # A.5: the per-signal scores and the deciding rule, on every result
    att.outcome = outcome
    att.counted = res.counted and not (outcome == "retry" and reason in ID_QUALITY_RETRIES)
    if outcome == "verified" or (outcome in ("review", "failed", "recover") and not was_verified):
        # a verified person who tries another document and doesn't pass keeps the earlier result
        store.delete_review(st.review_blob)
        st.review_blob = st.review_until = None
        # a pending recovery says that a confirmation is waiting, never whose number it is waiting on
        st.id_status, st.id_reason = outcome, (RECOVER_PENDING if outcome == "recover" else reason)
        st.doc_type, st.country = res.doc_type, res.country
        st.name_on_id, st.id_number_masked = res.name_on_id, res.number_masked
        st.id_expiry, st.id_expiry_state = (res.expiry.isoformat() if res.expiry else None), res.expiry_state
        st.name_result, st.name_score = res.name_match.result, round(res.name_match.score, 3)
        st.face_result, st.face_score = res.face_result, res.face_score
        st.mrz_checksums, st.aadhaar_signature = res.mrz_checksums, res.aadhaar_signature
        # a document counts as "taken" only while it is this account's verified (or waiting) ID; a "recover" row
        # keeps the fingerprint so the confirmed account owns it, but does not take it from anyone (_id_owners)
        st.doc_fingerprint = res.doc_fingerprint if outcome in ("verified", "review", "recover") else None
        st.dob_result = born
        st.id_why = json.dumps(decision.why)[:4000]  # 7.2: what the operator's review site explains the case with
        st.id_at, st.updated_at, st.decided_by = now, now, "auto"
        me.id_verified = outcome == "verified"
        if outcome == "review":
            st.review_blob = await run_in_threadpool(store.save_review, me.id, images)
            st.review_until = store.review_deadline(now)
        elif outcome == "recover":  # no images are kept; the deadline is the offer's own 15 minutes (see purge)
            st.review_until = now + timedelta(minutes=recover_mod.TOKEN_MINUTES)
    images.clear()
    # the token is signed over the row as it now stands, so any later change to either account kills it
    offer = await _mint_recovery(session, me, st, *candidate) if (outcome == "recover" and candidate) else None
    await session.commit()
    if outcome == "verified":
        await _badge_changed(session, me)
    log.info("id check: %s (%s, %.2fs)", outcome, res.detail.get("source", "-"), res.detail.get("seconds", 0))
    return IdOut(
        status=outcome, reason=reason, doc_type=res.doc_type, country=res.country, name_on_id=res.name_on_id,
        name_match=res.name_match.as_dict(me.name), face_match={"result": res.face_result, "score": res.face_score},
        checks={"mrz_checksums": res.mrz_checksums, "aadhaar_signature": res.aadhaar_signature, "expiry": res.expiry_state},
        dob_match={"result": born}, recover=offer,
    )


@router.post("/recover", response_model=IdOut)
async def recover(body: RecoverIn, request: Request, me: User = Depends(phone), session: AsyncSession = Depends(get_session)):
    """7.3 D — "that is my account, delete it": the confirmation of the `recover` answer above. Deletes the OLD
    account completely (app/account.py: exactly what DELETE /api/me does — chats, messages, groups, connections,
    files, verification data) and then verifies this one, returning the ordinary verified result.

    Every refusal gives the same message, so nothing can be learnt by trying tokens. The token must be ours, of the
    right kind, unexpired, unspent, minted FOR this account and ABOUT the account it names, the state of both
    accounts must be the one it was minted over, and the face, name and birth date must still agree — checked here
    again, not just when the offer was made. Rate-limited per account, audited, irreversible."""
    _need_key()
    await recover_limit.acheck(me.id)
    refused = HTTPException(status.HTTP_400_BAD_REQUEST, RECOVER_INVALID)
    payload = recover_mod.open_token(body.token)
    st = await _state(session, me, create=False)
    if payload is None or payload["new"] != me.id or st is None or st.id_status != "recover":
        raise refused
    row = await session.get(RecoveryToken, payload["jti"])
    if (row is None or row.used_at is not None or row.user_id != me.id or row.old_user_id != payload["old"]
            or as_utc(row.expires_at) < utcnow()):
        raise refused
    old = await session.get(User, payload["old"])
    old_st = await session.get(VerifyState, payload["old"]) if old is not None else None
    if old is None or old_st is None or old.id == me.id:
        raise refused
    expected = recover_mod.binding(new_user=me, new_state=st, old_user=old, old_state=old_st, fingerprint=st.doc_fingerprint)
    if not secrets.compare_digest(payload["bind"], expected) or not await _same_person(me, st, old, old_st):
        raise refused
    # Spend the token and write the audit row BEFORE anything irreversible happens: a replay cannot delete twice,
    # and no account is ever deleted without a record of who deleted it. The spend is one conditional UPDATE, so two
    # requests racing with the same token cannot both get past it.
    spent = await session.execute(
        update(RecoveryToken).where(RecoveryToken.id == row.id, RecoveryToken.used_at.is_(None)).values(used_at=utcnow()))
    if spent.rowcount != 1:
        await session.rollback()
        raise refused
    session.add(AdminAudit(actor="recovery", actor_ip=(request.client.host if request.client else None), action="recover",
                           user_id=old.id, reason=f"identity recovery: deleted and verified {me.id} in its place"))
    await session.commit()
    from ..account import delete_account  # noqa: PLC0415

    await delete_account(session, old)
    now = utcnow()
    st.id_status, st.id_reason, st.decided_by, st.id_at, st.updated_at = "verified", None, "recover", now, now
    st.review_until = None
    template = await run_in_threadpool(_open, me.id, st.face_template)
    st.dup_face_of = (",".join(await same_face_accounts(session, me.id, template)) or None) if template is not None else None
    me.id_verified = True
    await session.commit()
    await _badge_changed(session, me)
    log.info("identity recovery done: one account deleted, %s verified", me.id[:8])
    return _id_out(me, st)


# ---- used by other parts of the server ----------------------------------------------------------------------

async def recheck_name(session: AsyncSession, user: User) -> bool:
    """After a name change (PATCH /api/me): does the new name still match the verified ID? Returns True when the
    badge was lost. partial -> "review" (the operator decides, without images), mismatch -> "failed"."""
    st = await session.get(VerifyState, user.id)
    if st is None or st.id_status not in ("verified", "review") or not st.name_on_id:
        return False
    m = match_names(st.name_on_id, user.name)
    st.name_result, st.name_score = m.result, round(m.score, 3)
    if st.id_status != "verified" or m.result == "match":
        return False
    st.id_status = "review" if m.result == "partial" else "failed"
    st.id_reason, st.updated_at, st.decided_by = NAME_CHANGED, utcnow(), "name_change"
    user.id_verified = False
    return True


async def recheck_dob(session: AsyncSession, user: User) -> bool:
    """After the date of birth was changed (PATCH /api/me): the ID was verified for the old date, and the date read
    from the ID is not kept, so the check can't be repeated — the badge goes and the person verifies again. A check
    still waiting for the operator is closed the same way. Returns True when something changed."""
    st = await session.get(VerifyState, user.id)
    if st is None or st.id_status not in ("verified", "review"):
        return False
    store.delete_review(st.review_blob)
    st.review_blob = st.review_until = None
    st.id_status, st.id_reason, st.updated_at, st.decided_by = "failed", DOB_CHANGED, utcnow(), "dob_change"
    st.doc_fingerprint, st.dob_result = None, "unknown"
    user.id_verified = False
    return True


async def forget_user(session: AsyncSession, user_id: str, user: User | None = None) -> None:
    """Account deletion: the template, the ID result, the consent record, challenges, attempt counters, any
    encrypted review images, and any recovery offer this account was given. With `user` (consent withdrawn /
    retention limit, the account stays): the badges go too."""
    if user is not None:
        user.face_verified = user.id_verified = False
    st = await session.get(VerifyState, user_id)
    if st is not None:
        store.delete_review(st.review_blob)
        await session.delete(st)
    await session.execute(delete(VerifySession).where(VerifySession.user_id == user_id))
    await session.execute(delete(VerifyAttempt).where(VerifyAttempt.user_id == user_id))
    # 7.3: recovery offers this account was given. A spent token that deleted ANOTHER account keeps its row: it
    # belongs to the account that still exists (and the deletion itself is in the audit table).
    await session.execute(delete(RecoveryToken).where(RecoveryToken.user_id == user_id))


async def purge(session: AsyncSession, now=None) -> dict:
    """Sweeper: review images older than 7 days (the check then reads "failed", reason "Review timed out. Try
    again."), 7.3 identity-recovery offers nobody confirmed within 15 minutes (the check then reads "failed", reason
    "This ID is already linked to another account"), expired challenges, attempt rows older than two days, and all
    verification data of people not seen for 3 years."""
    now = now or utcnow()
    out = {"review_images": 0, "sessions": 0, "attempts": 0, "retention": 0, "recoveries": 0}
    due = list((await session.execute(select(VerifyState).where(VerifyState.review_until.is_not(None), VerifyState.review_until <= now))).scalars())
    for st in due:
        recovering = st.id_status == "recover"  # 7.3 D: an offer nobody confirmed; it never had images
        store.delete_review(st.review_blob)
        st.review_blob = st.review_until = None
        if st.id_status == "review":
            st.id_status, st.id_reason, st.updated_at = "failed", "Review timed out. Try again.", now
        elif recovering:
            # the 15 minutes ran out: the check reads what it really is — this document is another account's
            st.id_status, st.id_reason, st.updated_at, st.doc_fingerprint = "failed", ID_TAKEN, now, None
        out["recoveries" if recovering else "review_images"] += 1
    # retention schedule (privacy policy): nobody's face template outlives 3 years of not using Hey
    limit = now - timedelta(days=RETENTION_DAYS)
    stale = list((await session.execute(
        select(User).join(VerifyState, VerifyState.user_id == User.id).where(func.coalesce(User.last_seen, User.created_at) < limit)
    )).scalars())
    for u in stale:
        await forget_user(session, u.id, u)
    out["retention"] = len(stale)
    out["sessions"] = (await session.execute(delete(VerifySession).where(VerifySession.expires_at < now - timedelta(minutes=10)))).rowcount or 0
    out["attempts"] = (await session.execute(delete(VerifyAttempt).where(VerifyAttempt.created_at < now - timedelta(days=2)))).rowcount or 0
    if due or stale or out["sessions"] or out["attempts"]:
        await session.commit()
    return out


async def pending_reviews(session: AsyncSession) -> int:
    return (await session.execute(select(func.count()).select_from(VerifyState).where(VerifyState.id_status == "review"))).scalar_one()
