"""The ID decision: strict on the name and the birth date, light on the face (day 4, the owner's call).

Owner, day 4: "don't be too strict on the face in the ID, because most of us won't look similar to our ID photo;
just check it lightly and pass, but make sure the name and DOB are right." So:

  name        must be a `match` (app/verify/names.py). `partial` and `mismatch` both FAIL, each with its own reason.
              What passes: case, accents, spacing, word order, honorifics, extra middle names ON THE ID, initials next
              to two full names ("Anna M. Eriksson"), a lone initial on one side ("Jerome Felixraj R" / "JEROME
              FELIXRAJ"), run-together names and common transliterations. What fails: a name in the profile that is
              not on the ID ("Meera Lakshmi Rajan" vs "MEERA RAJAN": partial), only one word agreeing, another name.
  birth date  must equal the date the person entered (day, month and year; a card that prints only the year of
              birth, older Aadhaar, is compared by year). Differs: fail. Unreadable: retry, "take a sharper photo".
              The router supplies this (app/routers/verify.py dob_match); the document check alone says "unchecked".
  face        a LIGHT sanity check: a face must be found on the card (VERIFY_ID_REQUIRE_PORTRAIT, default on; none
              found is a retry that does not use up an attempt) and its similarity to the live face must be at least
              face.ID_FACE_FLOOR (VERIFY_ID_FACE_FLOOR, default 0.30). Below the floor is "clearly someone else": fail.
              Anything at or above it passes; it is no longer weighed against the name. Liveness (the live face
              check) is still required before any ID check.

Still absolute, as before: an expired card, a document already linked to another account, the relative's name
instead of the holder's. Still a person's decision ("review"): the same face enrolled on another account, an Aadhaar
QR whose signature does not verify.

Each signal still scores points and every answer still carries its breakdown in `res.detail["why"]` (signals,
points, total, the deciding rule), so the operator site and the logs explain every case. With the gates above a card
that passes them always scores well above VERIFY_AT; the score is the record, the gates are the decision.

    name            match 0.42   (partial / mismatch: hard fail)
    face            >= 0.50 0.42   >= floor 0.34   no portrait found 0.10 (a retry when a portrait is required)
    integrity       MRZ check digits / Aadhaar signature 0.16   labelled fields 0.12   layout guess, unsigned 0.05
    dates           expiry valid 0.08   no expiry printed 0.04
    birth date      agrees with the profile 0.10
    number          read 0.04
    sharpness       comfortably sharp 0.02
    contradiction   dates that break a sanity rule -0.15
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import face as _face
from ..config import settings
from .face import MATCH_ID, REVIEW_ID  # noqa: F401  (kept for older callers and the eval scripts)

# ---- what the apps show ------------------------------------------------------------------------------------------
# Day 4: clearer reasons. Each one still STARTS with the 7.x wording, because the apps pick their buttons by looking
# for it ("name doesn't match" -> Edit name, "date of birth doesn't match" -> Edit date of birth; Android Verify.kt
# idActions, iOS Models.swift IdResult.problem). No em dashes anywhere in what the apps show.
EXPIRED_REASON = "This ID has expired"
NAME_REASON = "Name doesn't match your profile. The name on your ID must be the same as your profile name."
NAME_PARTIAL_REASON = "Name doesn't match your profile. Use your full name exactly as it is printed on your ID."
FACE_REASON = "Face doesn't match your ID. The photo on the ID must be of you."
PORTRAIT_REASON = "We couldn't see the photo on your ID. Take the photo again with the whole card in view and no glare."
RELATIVE_REASON = "That looks like your father's or guardian's name on the ID"
DOB_MISMATCH = "Date of birth doesn't match your profile. The date on your ID must be the one you entered."
ID_TAKEN = "This ID is already linked to another account"
# 7.3 C: a birth date that could not be read is a RETRY. Identity recovery (VERIFY-CONTRACT.md §7.3 D) is decided on
# the birth date, so a card that never gave one cannot verify anybody.
DOB_UNREAD = "We couldn't read the date of birth on this ID. Take a sharper photo of the whole card."
NAME_UNREAD = "We couldn't read the name on this ID. Take a sharper photo of the whole card."
WEAK_REASON = "Couldn't match this ID to you"  # 7.2: too little evidence to decide for, and not enough to review

# ---- weights ----------------------------------------------------------------------------------------------------
FACE_STRONG = 0.50  # above the live-selfie threshold (MATCH_SELFIE 0.42): the portrait is not in doubt

P_NAME = {"match": 0.42, "partial": 0.22, "mismatch": 0.0, "unreadable": 0.0}
P_FACE = {"strong": 0.42, "match": 0.34, "weak": 0.20, "no_face": 0.10, "below_review": 0.0}  # "weak" is no longer produced
P_INTEGRITY = {"signed": 0.16, "labelled": 0.12, "unsigned": 0.05, "guess": 0.05, "tampered": 0.0, "unreadable": 0.0}
P_EXPIRY = {"valid": 0.08, "unknown": 0.04, "expired": 0.0}
P_DOB_MATCH = 0.10
P_NUMBER = 0.04
P_SHARP = 0.02
SHARP_AT = 90.0  # 3x MIN_ID_SHARPNESS: "comfortably sharp", not merely readable
P_CONTRADICTION = -0.15

VERIFY_AT = 0.62
REVIEW_FLOOR = 0.46

NAME_STATES = ("match", "partial", "mismatch", "unreadable")
DOB_STATES = ("match", "mismatch", "unknown", "unchecked")


@dataclass
class Decision:
    status: str  # verified | review | failed
    reason: str | None
    why: dict = field(default_factory=dict)


def face_floor() -> float:
    """The lowest ID-portrait score that passes (VERIFY_ID_FACE_FLOOR). Read at call time, so tests can change it."""
    return float(_face.ID_FACE_FLOOR)


def band(score: float | None) -> str:
    """Which face band a cosine score falls in. None / no portrait found -> "no_face".
    Day 4: strong (>= 0.50) | match (>= the floor, a pass) | below_review (under the floor: clearly someone else)."""
    if score is None:
        return "no_face"
    if score >= FACE_STRONG:
        return "strong"
    if score >= face_floor():
        return "match"
    return "below_review"


def signals(*, name: str = "unreadable", face: float | None = None, face_found: bool = False,
            integrity: str = "unreadable", expiry: str = "unknown", dob: str = "unchecked", number: bool = False,
            sharpness: float | None = None, contradiction: bool = False, relative_only: bool = False,
            id_taken: bool = False, dup_face: bool = False) -> dict:
    """The evidence, as plain JSON (it is stored and logged as `why.signals`, so: states and numbers, never a name,
    never a document number). `face_found=False` means the detector found no portrait at all — a different thing from
    a portrait that scores badly."""
    return {"name": name, "face": None if not face_found else round(float(face or 0.0), 4),
            "face_band": band(face if face_found else None), "integrity": integrity, "expiry": expiry, "dob": dob,
            "number": bool(number), "sharpness": None if sharpness is None else round(float(sharpness), 1),
            "contradiction": bool(contradiction), "relative_only": bool(relative_only),
            "id_taken": bool(id_taken), "dup_face": bool(dup_face)}


def _hard_fail(sig: dict) -> tuple[str, str] | None:
    """The disqualifications, in the order their reasons are shown. None of them is ever a review (A.2).
    Day 4: the name and the birth date come before the face, because they are what the person can put right."""
    if sig.get("id_taken"):
        return "duplicate_document", ID_TAKEN
    if sig.get("expiry") == "expired":
        return "expired", EXPIRED_REASON
    if sig.get("relative_only"):
        return "relatives_name", RELATIVE_REASON
    if sig.get("name") == "mismatch":
        return "name_mismatch", NAME_REASON
    if sig.get("name") == "partial":
        return "name_partial", NAME_PARTIAL_REASON
    if sig.get("dob") == "mismatch":
        return "dob_mismatch", DOB_MISMATCH
    if sig.get("face_band") == "below_review":
        return "face_mismatch", FACE_REASON
    return None


def points(sig: dict) -> dict:
    return {
        "name": P_NAME.get(sig.get("name"), 0.0),
        "face": P_FACE.get(sig.get("face_band"), 0.0),
        "integrity": P_INTEGRITY.get(sig.get("integrity"), 0.0),
        "dates": P_EXPIRY.get(sig.get("expiry"), 0.0),
        "dob": P_DOB_MATCH if sig.get("dob") == "match" else 0.0,
        "number": P_NUMBER if sig.get("number") else 0.0,
        "sharpness": P_SHARP if (sig.get("sharpness") or 0.0) >= SHARP_AT else 0.0,
        "contradiction": P_CONTRADICTION if sig.get("contradiction") else 0.0,
    }


def decide(sig: dict) -> Decision:
    """The whole decision. `sig` is what signals() builds; nothing else is looked at."""
    sig = dict(sig)
    sig["face_band"] = band(sig.get("face"))  # always derived from the score, never a stale copy of it
    pts = points(sig)
    total = round(sum(pts.values()), 4)
    why = {"total": total, "verify_at": VERIFY_AT, "review_floor": REVIEW_FLOOR, "rule": "", "hard_fail": None,
           "scored": True, "signals": sig, "points": pts}
    hard = _hard_fail(sig)
    if hard is not None:
        why["hard_fail"], why["rule"] = hard[0], f"hard fail: {hard[0].replace('_', ' ')} (no score can buy this off)"
        return Decision("failed", hard[1], why)
    clear_name = sig.get("name") == "match"
    clear_face = sig.get("face_band") in ("strong", "match")
    floor = face_floor()
    if not clear_name:
        # day 4: nothing verifies without the name. Partial / mismatch already failed above; this is a card on which
        # no name could be read at all, which is the photo's fault, not the person's.
        why["rule"] = f"score {total}, but the name on the card could not be read (the name must match)"
        return Decision("retry", NAME_UNREAD, why)
    if sig.get("face_band") == "no_face" and settings.verify_id_require_portrait:
        # day 4: the face check is light, but it is never skipped: a card whose photo cannot be found (glare, a thumb
        # over it, a cut-off picture) is taken again. Covering the photo must not be a way around the face check.
        why["rule"] = f"score {total}, but no face was found on the card (VERIFY_ID_REQUIRE_PORTRAIT)"
        return Decision("retry", PORTRAIT_REASON, why)
    blocked = None  # a reason no score may verify this card; it can still only ever make the answer "review"
    if sig.get("dup_face"):
        blocked = "the same face is enrolled on another account: a person looks (7.1 rule 6)"
    elif sig.get("integrity") == "tampered":
        # a Secure QR whose signature does not verify: the data on it was altered. Never automatic, either way.
        blocked = "the signature on the card's QR does not verify"
    elif not (sig.get("integrity") in ("signed", "labelled") or clear_face or sig.get("dob") == "match"):
        # only reachable with VERIFY_ID_REQUIRE_PORTRAIT off: no portrait and nothing else to hold the card to
        blocked = (f"nothing supports the document itself ({sig.get('integrity')}): a printed name alone is not "
                   f"evidence (needs a face >= {floor} or an agreeing birth date)")
    elif sig.get("contradiction") and not clear_face:
        blocked = ("the dates on the card contradict each other and there is no face to call it a misread "
                   f"(needs a face >= {floor})")
    if total < REVIEW_FLOOR:  # nothing much was read and nothing agrees: not a card a person could salvage either
        why["rule"] = f"score {total} below {REVIEW_FLOOR}: too little evidence to decide for or against a person"
        return Decision("failed", WEAK_REASON, why)
    if sig.get("dob") == "unknown":
        # 7.3 C: the card was read well enough to be worth deciding, but its date of birth was not. Nothing can be
        # verified without one, and there is nothing for an operator to settle either: ask for a better photo.
        # "unchecked" (the document check, before the router compares the date) is still no evidence either way.
        why["rule"] = f"score {total}, but the date of birth on the card could not be read (7.3 C)"
        return Decision("retry", DOB_UNREAD, why)
    if blocked is not None:
        why["rule"] = f"score {total}, but {blocked}"
        return Decision("review", None, why)
    if total >= VERIFY_AT:
        why["rule"] = (f"score {total} >= {VERIFY_AT}: the name matches, "
                       + (f"the face passes the light check (>= {floor})" if clear_face else "no portrait was required")
                       + ("" if sig.get("dob") == "unchecked" else f", the birth date is {sig.get('dob')}"))
        return Decision("verified", None, why)
    why["rule"] = f"score {total} in the review band [{REVIEW_FLOOR}, {VERIFY_AT})"
    return Decision("review", None, why)


# ---- the two places the decision is made ------------------------------------------------------------------------

def unreadable(sig: dict | None = None, rule: str = "nothing on the card could be read") -> dict:
    """`why` for an answer that never reached the score (a blurry photo, no readable name): A.5 asks for one on
    every result."""
    sig = sig or signals()
    return {"total": 0.0, "verify_at": VERIFY_AT, "review_floor": REVIEW_FLOOR, "rule": rule, "hard_fail": None,
            "scored": False, "signals": sig, "points": points(sig)}


def with_identity(res, dob: str = "unchecked", *, id_taken: bool = False, dup_face: bool = False) -> Decision:
    """The decision again, with the three facts only the database knows (app/routers/verify.py): is this document
    already another account's, does the birth date on it agree with the profile's, is this face enrolled somewhere
    else. Returns a Decision and CHANGES NOTHING on `res` — the caller stores what it wants of it.

    A result the document check already settled (failed / retry) comes back as it is. When the engine's own breakdown
    is there — always, for anything pipeline.run_id decided — the signals are completed and the whole decision is
    made again, so an agreeing birth date can carry a card that was just short of the line. For a hand-made IdResult
    without a breakdown (test stand-ins) only the three facts above are applied."""
    why = (res.detail or {}).get("why") or {}
    if res.status not in ("verified", "review"):
        return Decision(res.status, res.reason, why or unreadable(rule=f"the document check settled it: {res.status}"))
    sig = why.get("signals") if why.get("scored") else None  # only a breakdown the engine itself made is re-decided
    if not sig:
        status, reason = res.status, res.reason
        if id_taken:
            status, reason = "failed", ID_TAKEN
        elif dob == "mismatch":
            status, reason = "failed", DOB_MISMATCH
        elif dob == "unknown":  # 7.3 C
            status, reason = "retry", DOB_UNREAD
        elif dup_face:
            status, reason = "review", None
        return Decision(status, reason, unreadable(signals(dob=dob, id_taken=id_taken, dup_face=dup_face),
                                                   rule=f"identity rules only (no score was recorded): {status}"))
    sig = dict(sig)
    sig["dob"], sig["id_taken"], sig["dup_face"] = dob, id_taken, dup_face
    return decide(sig)
