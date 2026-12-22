"""Orchestration of the two checks. Everything here is synchronous CPU work: the router runs it in a worker thread
(app/routers/verify.py), with at most two checks at a time.

Nothing is written to disk here and nothing is logged about a person: inputs are bytes in memory, outputs are the
small result objects below. The router decides what is stored."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from . import aadhaar as aadhaar_mod
from . import decide, face, liveness, mrz as mrz_mod, national_id, names, ocr, store
from .names import NameMatch

DOC_TYPES = ("auto", "aadhaar", "passport", "national_id", "driving_licence")
FRAME_MAX_SIDE = 720
ID_MAX_SIDE = 2000
MIN_ID_SHARPNESS = 30.0  # ocr.sharpness() of the ID photo; below -> "Photo is blurry" (VERIFICATION.md)


RELATIVE_REASON = decide.RELATIVE_REASON


class BadUpload(ValueError):
    """The upload isn't what the contract says (not an image, ...). The router answers 400."""


# ---- face -------------------------------------------------------------------------------------------------------

def _upright(images: list[np.ndarray]) -> list[np.ndarray]:
    """Phones sometimes send sensor-orientation frames without the EXIF flag. If the first frame shows no face, the
    turn (90 / 270 / 180 degrees) that makes one appear is applied to every frame."""
    import cv2  # noqa: PLC0415

    if face.detect(images[0], max_side=face.SELFIE_DETECT_SIDE):
        return images
    for code in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180):
        if face.detect(cv2.rotate(images[0], code), max_side=face.SELFIE_DETECT_SIDE):
            return [cv2.rotate(im, code) for im in images]
    return images


def run_face(frames: list[bytes], steps: list[str], challenges: list[str], mirrored: bool = False, guided: bool = False) -> liveness.Liveness:
    t0 = time.perf_counter()
    try:
        images = [face.decode_image(b, FRAME_MAX_SIDE) for b in frames]
    except face.BadImage as e:
        raise BadUpload("Every frame must be a JPEG image.") from e
    images = _upright(images)
    obs = [face.analyse(im, spoof=(step == "front"), data=raw) for im, step, raw in zip(images, steps, frames)]
    result = liveness.evaluate(challenges, steps, obs, mirrored=mirrored, guided=guided)
    result.detail["seconds"] = round(time.perf_counter() - t0, 3)
    return result


POSE_MAX_SIDE = 320
_ROTATIONS = {"cw": 0, "ccw": 2, "180": 1}  # cv2.ROTATE_90_CLOCKWISE = 0, ROTATE_180 = 1, ROTATE_90_COUNTERCLOCKWISE = 2


def run_pose(frame: bytes, state: dict, challenges: list[str], mirrored: bool = False) -> dict:
    """One live guidance frame (POST /api/verify/face/pose): detect + landmarks + quality, no embedding. If the
    phone sends frames lying on their side without an EXIF flag, the turn that shows a face is found once and
    remembered in the session state."""
    import cv2  # noqa: PLC0415

    try:
        img = face.decode_image(frame, POSE_MAX_SIDE)
    except face.BadImage as e:
        raise BadUpload("The frame must be a JPEG image.") from e
    if state.get("rot"):
        img = cv2.rotate(img, _ROTATIONS[state["rot"]])
    obs = face.analyse(img, light=True)
    if obs.n_faces == 0 and not state.get("rot") and state["i"] == 0:
        for name, code in _ROTATIONS.items():
            turned = face.analyse(cv2.rotate(img, code), light=True)
            if turned.n_faces:
                state["rot"], obs = name, turned
                break
    return liveness.pose_step(state, challenges, obs, mirrored)


def face_score(template: np.ndarray, probe: np.ndarray) -> float:
    return round(face.cosine(template, probe), 4)


# ---- ID ---------------------------------------------------------------------------------------------------------

@dataclass
class IdResult:
    status: str  # verified | review | failed | retry
    reason: str | None
    doc_type: str
    country: str | None = None
    name_on_id: str | None = None
    name_match: NameMatch = field(default_factory=lambda: NameMatch("mismatch", 0.0))
    face_result: str = "no_face"  # match | mismatch | no_face
    face_score: float = 0.0
    mrz_checksums: bool | None = None
    aadhaar_signature: bool | None = None
    expiry_state: str = "unknown"
    expiry: date | None = None
    number_masked: str | None = None
    # 7.1 — for the identity rules in the router (app/routers/verify.py). None of these is stored as such: the birth
    # date is only compared with the profile's, the fingerprint is a keyed hash of the document number.
    dob: date | None = None
    dob_year: int | None = None  # Aadhaar cards that print only the year of birth
    issue_date: date | None = None
    doc_fingerprint: str | None = None
    counted: bool = True  # False = a quality retry that doesn't use up one of the 5 daily attempts
    detail: dict = field(default_factory=dict)


def _texts(rows: list[ocr.Line]) -> list[str]:
    return [r.text for r in rows]


def _find_mrz(img: np.ndarray, rows: list[ocr.Line], today: date | None):
    """MRZ from the rows already read; if none, the lower half is read again enlarged (the MRZ is small print)."""
    found = mrz_mod.parse_mrz(_texts(rows), today)
    if found and found.checksums_ok:
        return found
    h = img.shape[0]
    # the text detector is sensitive to print size: the lower half enlarged, then the whole page smaller
    for crop, longest in ((img[int(h * 0.5):], 1800), (img, 1000)):
        second = mrz_mod.parse_mrz(_texts(ocr.rows(ocr.read_lines(ocr.scale_to(crop, longest)))), today)
        if second and second.checksums_ok:
            return second
        found = found or second
    return found


def run_id(front: bytes, back: bytes | None, doc_type: str, profile_name: str, template: np.ndarray, today: date | None = None) -> IdResult:
    t0 = time.perf_counter()
    try:
        img_front = face.decode_image(front, ID_MAX_SIDE)
        img_back = face.decode_image(back, ID_MAX_SIDE) if back else None
    except face.BadImage as e:
        raise BadUpload("The ID photo must be a JPEG image.") from e
    requested = doc_type if doc_type in DOC_TYPES else "auto"
    res = IdResult(status="retry", reason="Couldn't read this ID", doc_type=requested if requested != "auto" else "national_id")
    sharp = ocr.sharpness(img_front)
    res.detail["sharpness"] = round(sharp, 1)

    # 1. Aadhaar QR (front or back). Cheap, and when it reads it is the best source there is.
    aad = None
    if requested in ("auto", "aadhaar"):
        for im in (img_back, img_front):
            if im is not None and aad is None:
                aad = aadhaar_mod.from_qr_texts(aadhaar_mod.read_qr(im))

    card, found_card, cut_off = ocr.crop_card(img_front)
    rows: list[ocr.Line] = []
    number = None  # the document number: lives until the fingerprint is made a few lines down, nowhere else
    contradiction = False
    mrz = None
    candidates: list[str] = []
    portrait = None
    guided = None  # 6.0.2: national_id.Card of an OCR-read document, compared line by line with the profile name
    # 7.2: how much the document itself supports what it says (app/verify/decide.py §integrity)
    integrity = "unreadable"

    if aad is not None:
        res.doc_type, res.country = "aadhaar", "IND"
        res.aadhaar_signature, res.number_masked = aad.signature_ok, aad.masked
        candidates = [aad.name]
        portrait = aad.photo
        res.dob, res.dob_year, number = aad.dob, aad.yob, aad.reference
        res.detail["source"] = aad.source
        # a signed Secure QR is the best source there is; no certificate on the server -> nothing to check it against;
        # a signature that does NOT verify is a tampered QR and is never auto-verified
        integrity = {True: "signed", False: "tampered", None: "unsigned"}[aad.signature_ok]
    else:
        if sharp < MIN_ID_SHARPNESS:
            res.reason, res.counted = "Photo is blurry", False
            res.detail["why"] = decide.unreadable(rule=f"the photo is too blurry to read (sharpness {sharp:.1f} < {MIN_ID_SHARPNESS})")
            return _done(res, t0)
        boxes, read_img = ocr.read_boxes(card)
        rows = ocr.rows(boxes)
        if requested in ("auto", "passport", "national_id"):
            mrz = _find_mrz(read_img, rows, today)
            if mrz is None and img_back is not None:  # TD1 cards carry the MRZ on the back
                back_card, _, _ = ocr.crop_card(img_back)
                back_rows, back_img = ocr.read_card(back_card)
                mrz = _find_mrz(back_img, back_rows, today)
        # 7.1: OCR documents are read by POSITION (national_id.extract_lines) from the boxes, not row by row.
        # No full Aadhaar number beyond this line:
        boxes = [ocr.Line(aadhaar_mod.redact(b.text), b.score, b.x0, b.y0, b.x1, b.y1, b.parts) for b in boxes]
        if mrz is not None:
            res.doc_type = "passport" if mrz.doc_code.startswith("P") else ("national_id" if requested in ("auto", "passport") else requested)
            res.country = mrz.country or None
            res.mrz_checksums = mrz.checksums_ok
            res.expiry, res.expiry_state = mrz.expiry if mrz.checks.get("expiry") else None, mrz.expiry_state(today)
            res.number_masked = f"…{mrz.number_last4}" if mrz.number_last4 else None
            candidates = [mrz.name]
            res.dob, res.dob_year, number = mrz.birth, (mrz.birth.year if mrz.birth else None), mrz.number or None
            viz = national_id.extract_lines(boxes, today)
            if viz.labelled:  # the printed name too: an MRZ cuts long names short
                candidates += viz.names[:2]
            res.detail["source"] = "mrz:" + mrz.format
            integrity = "signed" if mrz.checksums_ok else "guess"  # check digits over name, number, dates
        elif requested == "aadhaar" or (requested == "auto" and aadhaar_mod.looks_like_aadhaar(_texts(rows))):
            res.doc_type, res.country = "aadhaar", "IND"
            a = aadhaar_mod.from_ocr(_texts(rows))
            if a:
                candidates, res.number_masked = [a.name], a.masked
            guided = national_id.extract_lines(boxes, today, profile_name)
            guided.expiry, guided.expiry_state = None, "unknown"  # an Aadhaar has no expiry; its dates are birth / issue
            candidates += guided.names
            res.dob, res.dob_year, res.issue_date = guided.dob, guided.dob_year, guided.issue_date
            number = aadhaar_mod.full_number(_texts(rows))
            res.detail["source"] = "aadhaar_ocr"
            integrity = "unsigned"  # printed Aadhaar text: nothing on it can be checked against a signature
        else:
            viz = guided = national_id.extract_lines(boxes, today, profile_name)
            res.doc_type = requested if requested in ("national_id", "driving_licence") else (viz.doc_hint or "national_id")
            res.country, res.expiry, res.expiry_state = viz.country, viz.expiry, viz.expiry_state
            res.dob, res.dob_year, res.issue_date = viz.dob, viz.dob_year, viz.issue_date
            contradiction, number = viz.contradiction, viz.number
            res.number_masked = f"…{number[-4:]}" if number else None
            res.detail["angle"] = viz.angle
            candidates = viz.names
            res.detail["source"] = "ocr_labels" if viz.labelled else "ocr_layout"
            integrity = "labelled" if viz.labelled else "guess"  # fields read from their own printed labels

    res.doc_fingerprint = store.fingerprint(res.doc_type, res.country, number)
    del number
    res.detail["contradiction"] = contradiction

    # 2. nothing readable
    if not candidates and not (guided and (guided.name or guided.relative_only)):
        if requested == "passport" or cut_off:
            res.reason, res.counted = "Whole card must be visible", False
        res.detail["why"] = decide.unreadable(
            decide.signals(integrity=integrity, expiry=res.expiry_state, number=bool(res.doc_fingerprint), sharpness=sharp,
                           contradiction=contradiction),
            rule="no name could be read on the card" + (" and the card is cut off" if cut_off else ""))
        return _done(res, t0)
    if mrz is not None and not mrz.checksums_ok:
        # almost always a misread character (blur, glare); a forged MRZ would more likely have correct digits anyway
        res.name_on_id = None
        res.reason = "Photo is blurry" if sharp < 3 * MIN_ID_SHARPNESS else "Couldn't read this ID"
        res.detail["why"] = decide.unreadable(
            decide.signals(integrity="guess", expiry=res.expiry_state, sharpness=sharp),
            rule="the MRZ check digits do not hold: the line was misread")
        return _done(res, t0)

    # 3. name
    relative_only = False
    if guided is not None and guided.name:  # a line of the card agrees with the profile name
        best, match = guided.name, guided.match
        res.name_on_id = names.clean(names.respace(best, profile_name))[:60]
    else:
        best, match = names.best_match(candidates, profile_name) if candidates else (None, NameMatch("mismatch", 0.0))
        relative_only = bool(guided and guided.relative_only and match.result == "mismatch")
        shown = (candidates[0] if match.result == "mismatch" else best) if candidates else None
        res.name_on_id = names.clean(shown)[:60] if shown else None
    res.name_match = match

    # 4. face: the portrait on the card (or in the QR) against the enrolled template
    emb = None
    for im in ([portrait] if portrait is not None else [card, img_front] if found_card else [img_front]):
        emb, _ = face.best_face_embedding(im)
        if emb is not None:
            break
    if emb is None:
        # 7.2 A.4: many Indian cards carry a tiny, washed-out portrait, and an Aadhaar Secure QR carries the
        # smallest of all. One more look, harder (face.portrait_retry).
        emb, _ = face.portrait_retry(portrait if portrait is not None else (card if found_card else img_front))
        res.detail["portrait_retry"] = emb is not None
    if emb is None:
        res.face_result, res.face_score = "no_face", 0.0
    else:
        res.face_score = face_score(template, emb)
        # day 4: "match" means the portrait passed the light check (decide.face_floor, VERIFY_ID_FACE_FLOOR)
        res.face_result = "match" if res.face_score >= decide.face_floor() else "mismatch"

    # 5. decision (7.2: a score over the signals, not a chain of gates — app/verify/decide.py)
    sig = decide.signals(
        name=match.result, face=res.face_score, face_found=emb is not None, integrity=integrity,
        expiry=res.expiry_state, number=bool(res.doc_fingerprint), sharpness=sharp, contradiction=contradiction,
        relative_only=relative_only,
    )
    d = decide.decide(sig)
    res.status, res.reason, res.detail["why"] = d.status, d.reason, d.why
    return _done(res, t0)


def _done(res: IdResult, t0: float) -> IdResult:
    res.detail["seconds"] = round(time.perf_counter() - t0, 3)
    return res
