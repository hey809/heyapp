"""7.2 the decision: one score over independent signals, and hard fails that no score can buy off.

Why not a chain of gates (7.0 / 7.1): every gate had to be perfect and anything imperfect fell through to a catch-all
"review" — a weak-but-plausible card portrait, a card with no portrait the detector could find, a name read as
"partial", an Aadhaar card with no UIDAI certificate on the server, a misread digit in a date. Measured on the lab
sets, 54% of genuine cards ended up waiting for a human (verifytests/eval_decisions.py). The owner's point stands: if
a person has to look at every card, the models are not deciding anything.

So each signal now CONTRIBUTES EVIDENCE and the total decides:

    name            match 0.42   partial 0.22   (mismatch is a hard fail)
    face            >= 0.50 0.42   >= 0.40 0.34   >= 0.38 0.20   no portrait found 0.10   (< 0.38 is a hard fail)
    integrity       MRZ check digits / Aadhaar signature 0.16   labelled fields 0.12   layout guess, unsigned 0.05
    dates           expiry valid 0.08   no expiry printed 0.04   (expired, when labelled, is a hard fail)
    birth date      agrees with the profile 0.10   not yet compared 0     (differs: hard fail; not readable: retry)
    number          read 0.04
    sharpness       comfortably sharp 0.02
    contradiction   dates that break a sanity rule -0.15

    verified   total >= 0.62 and no hard fail and the two constraints below hold
    review     total in [0.46, 0.62), or above it with a constraint unmet, or the same face on another account
    failed     total < 0.46, or any hard fail
    retry      7.3 C: the card is worth deciding but its date of birth could not be read — "take a sharper photo"
               (above the review floor and no hard fail; it reverses the 7.2 rule that scored this as no evidence)

Constraints (a score alone is not enough):
    ANCHOR        one identity signal must be unambiguous: the name matches, or the face is at least 0.40.
                  Two grey signals (a weak face AND a partial name) do not add up to a verification.
    UNSUPPORTED   a document with nothing to check it against (an unlabelled layout guess, an Aadhaar card without
                  the UIDAI certificate) needs the face at 0.40 or the birth date to agree: otherwise the only thing
                  tying the card to the person is a printed name, which anyone can print.

The weights are judgement, not measurement: they were chosen so that the cases the contract names outright
(VERIFY-CONTRACT.md §7.2 A.3, A.4) come out as it says, and then measured on the lab sets in verifytests/. Every
answer carries its own breakdown in `res.detail["why"]`, so a review is explainable and these numbers can be tuned
from real cases instead of guessed at again.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .face import MATCH_ID, REVIEW_ID

# ---- what the apps show (unchanged strings; the router re-exports the last two) ---------------------------------
EXPIRED_REASON = "This ID has expired"
NAME_REASON = "Name doesn't match your profile"
FACE_REASON = "Face doesn't match your ID"
RELATIVE_REASON = "That looks like your father's or guardian's name on the ID"
DOB_MISMATCH = "Date of birth doesn't match your profile"
ID_TAKEN = "This ID is already linked to another account"
# 7.3 C: a birth date that could not be read is a RETRY — the one reversal of a 7.2 rule. Identity recovery
# (VERIFY-CONTRACT.md §7.3 D) is decided on the birth date, so a card that never gave one cannot verify anybody.
DOB_UNREAD = "We couldn't read the date of birth on this ID. Take a sharper photo of the whole card."
WEAK_REASON = "Couldn't match this ID to you"  # 7.2: too little evidence to decide for, and not enough to review

# ---- weights ----------------------------------------------------------------------------------------------------
FACE_STRONG = 0.50  # above the live-selfie threshold (MATCH_SELFIE 0.42): the portrait is not in doubt

P_NAME = {"match": 0.42, "partial": 0.22, "mismatch": 0.0, "unreadable": 0.0}
P_FACE = {"strong": 0.42, "match": 0.34, "weak": 0.20, "no_face": 0.10, "below_review": 0.0}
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


def band(score: float | None) -> str:
    """Which face band a cosine score falls in. None / no portrait found -> "no_face"."""
    if score is None:
        return "no_face"
    if score >= FACE_STRONG:
        return "strong"
    if score >= MATCH_ID:
        return "match"
    if score >= REVIEW_ID:
        return "weak"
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
    """The disqualifications, in the order their reasons are shown. None of them is ever a review (A.2)."""
    if sig.get("id_taken"):
        return "duplicate_document", ID_TAKEN
    if sig.get("expiry") == "expired":
        return "expired", EXPIRED_REASON
    if sig.get("relative_only"):
        return "relatives_name", RELATIVE_REASON
    if sig.get("name") == "mismatch":
        return "name_mismatch", NAME_REASON
    if sig.get("face_band") == "below_review":
        return "face_mismatch", FACE_REASON
    if sig.get("dob") == "mismatch":
        return "dob_mismatch", DOB_MISMATCH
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
    blocked = None  # a reason no score may verify this card; it can still only ever make the answer "review"
    if sig.get("dup_face"):
        blocked = "the same face is enrolled on another account: a person looks (7.1 rule 6)"
    elif sig.get("integrity") == "tampered":
        # a Secure QR whose signature does not verify: the data on it was altered. Never automatic, either way.
        blocked = "the signature on the card's QR does not verify"
    elif not (clear_name or clear_face):
        blocked = (f"no clear identity anchor: the name is {sig.get('name')} and the face {sig.get('face_band')} "
                   f"(needs a name match or a face >= {MATCH_ID})")
    elif not (sig.get("integrity") in ("signed", "labelled") or clear_face or sig.get("dob") == "match"):
        blocked = (f"nothing supports the document itself ({sig.get('integrity')}): a printed name alone is not "
                   f"evidence (needs a face >= {MATCH_ID} or an agreeing birth date)")
    elif sig.get("contradiction") and not (clear_name and clear_face):
        blocked = ("the dates on the card contradict each other and the identity is not clear enough to call it a "
                   f"misread (needs a name match and a face >= {MATCH_ID})")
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
        why["rule"] = f"score {total} >= {VERIFY_AT}, anchored by " + ("the name" if clear_name else "the face")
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
