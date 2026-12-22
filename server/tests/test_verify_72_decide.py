"""7.2 "decide, don't defer" (VERIFY-CONTRACT.md §7.2 A): the ID check scores independent signals and decides.
Hard fails stay absolute; weak signals compensate each other; every answer carries its own `why`.

The OCR and face models are replaced by the fixture boxes and a face score chosen per test (the same stand-ins as
test_verify_71_pipeline.py); everything after them is the real code."""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from app.verify import aadhaar, decide, face, national_id, ocr, pipeline
from app.verify.ocr import Line

FIX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 3)
TEMPLATE = np.ones(128, np.float32) / np.sqrt(128)
PROFILE = "Arun Prakash K"
PARTIAL_CARD = "dl_in_labels_left"      # "MEERA RAJAN" on the card ...
PARTIAL_PROFILE = "Meera Lakshmi Rajan"  # ... and a middle name on the profile that is not on it -> "partial"


def boxes(name: str) -> list[Line]:
    return [Line(t, 0.9, x0, y0, x1, y1, (t,)) for t, x0, y0, x1, y1 in json.loads((FIX / f"{name}.json").read_text())["lines"]]


def probe(target: float) -> np.ndarray:
    """A unit vector whose cosine with TEMPLATE is `target`: the card portrait the face model would have given."""
    u = np.zeros(128, np.float32)
    u[0], u[1] = 1.0, -1.0
    u -= float(np.dot(u, TEMPLATE)) * TEMPLATE
    u /= np.linalg.norm(u)
    c = float(np.clip(target, -1.0, 1.0))
    v = c * TEMPLATE + np.sqrt(max(0.0, 1 - c * c)) * u
    return (v / np.linalg.norm(v)).astype(np.float32)


@pytest.fixture
def read(monkeypatch):
    """run_id with the camera, the OCR model and the face model stood in for:
    `read(lines, profile=..., face=0.61)` is what the models "saw" (face=None: no portrait anywhere on the card)."""
    img = np.zeros((800, 1280, 3), np.uint8)
    state: dict = {"lines": [], "face": 0.61, "sharpness": 500.0, "retried": 0}
    monkeypatch.setattr(face, "decode_image", lambda data, side=2000: img)
    monkeypatch.setattr(ocr, "sharpness", lambda im: state["sharpness"])
    monkeypatch.setattr(ocr, "crop_card", lambda im: (im, False, False))
    monkeypatch.setattr(ocr, "read_lines", lambda im: list(state["lines"]))
    monkeypatch.setattr(aadhaar, "read_qr", lambda im: [])
    monkeypatch.setattr(face, "best_face_embedding",
                        lambda im, min_px=36: ((None, 0.0) if state["face"] is None else (probe(state["face"]), 60.0)))

    def portrait_retry(im):
        state["retried"] += 1
        return (None, 0.0) if state["face"] is None else (probe(state["face"]), 60.0)

    monkeypatch.setattr(face, "portrait_retry", portrait_retry)

    def run(lines, profile=PROFILE, doc_type="auto", face_score=0.61, sharpness=500.0):
        state["lines"], state["face"], state["sharpness"] = lines, face_score, sharpness
        return pipeline.run_id(b"jpeg", None, doc_type, profile, TEMPLATE, TODAY)

    run.state = state
    return run


def apply(res, dob="unchecked", **kw):
    """What app/routers/verify.py does with the engine's second answer: the engine itself never touches `res`."""
    d = decide.with_identity(res, dob, **kw)
    res.status, res.reason, res.detail["why"] = d.status, d.reason, d.why
    return res


AADHAAR_LINES = [Line("Government of India", 0.9, 300, 30, 700, 60), Line("Asha Test Kumari", 0.9, 300, 150, 560, 180),
                 Line("DOB : 12-08-1974", 0.9, 300, 200, 600, 230), Line("Female", 0.9, 300, 250, 390, 280),
                 Line("9999 1234 4321", 0.9, 320, 420, 640, 460)]


# ---- A.5  every answer says why ---------------------------------------------------------------------------------

def test_why_is_recorded_on_a_verified_result(read):
    res = read(boxes("dl_in_tn_straight"))
    assert res.status == "verified"
    why = res.detail["why"]
    assert why["signals"]["name"] == "match" and why["signals"]["face"] == res.face_score
    assert why["signals"]["integrity"] == "labelled" and why["signals"]["expiry"] == "valid"
    assert why["signals"]["number"] is True and why["signals"]["contradiction"] is False
    assert set(why["points"]) >= {"name", "face", "integrity", "dates", "dob", "number", "sharpness"}
    assert round(sum(why["points"].values()), 4) == why["total"] >= why["verify_at"] > why["review_floor"]
    assert "0.62" in why["rule"] or str(why["verify_at"]) in why["rule"]
    json.dumps(res.detail)  # the whole breakdown is storable and loggable
    assert "arun" not in json.dumps(res.detail).lower() and "9999" not in json.dumps(res.detail)


def test_why_is_recorded_on_a_review_result(read):
    # day 4: a partial name is a failure now; the reviews left are the same face on another account and a bad QR
    res = apply(read(boxes("dl_in_tn_straight")), "match", dup_face=True)
    assert res.status == "review"
    why = res.detail["why"]
    assert why["signals"]["name"] == "match" and why["signals"]["dup_face"] is True
    assert why["review_floor"] <= why["total"] and "another account" in why["rule"]
    assert why["rule"] and why["hard_fail"] is None


def test_why_is_recorded_on_a_failed_result(read):
    res = read(boxes("dl_in_tn_expired"))
    assert (res.status, res.reason) == ("failed", "This ID has expired")
    assert res.detail["why"]["hard_fail"] == "expired"
    assert "expired" in res.detail["why"]["rule"]
    assert res.detail["why"]["signals"]["expiry"] == "expired"


def test_why_is_recorded_even_when_nothing_could_be_read(read):
    res = read([Line("....", 0.9, 10, 10, 60, 30)])
    assert res.status == "retry"
    assert res.detail["why"]["rule"] and res.detail["why"]["signals"]["name"] == "unreadable"


# ---- A.1 / A.3  the score, and weak signals that compensate -----------------------------------------------------

def test_a_weak_face_with_an_exact_name_valid_dates_and_a_number_is_verified(read):
    """Day 4 (owner): the face on the ID is checked lightly. Anything at or above the floor (0.30) passes."""
    for score in (0.30, 0.33, 0.38, 0.385, 0.39, 0.45):
        res = apply(read(boxes("dl_in_tn_straight"), face_score=score), "match")
        assert (res.status, res.reason) == ("verified", None), (score, res.detail["why"])
        assert res.face_result == "match" and res.detail["why"]["signals"]["face_band"] == "match"


def test_a_partial_name_fails_however_good_the_face_is(read):
    """Day 4 (owner: "make sure the name is right"): 7.2 verified a partial name with a strong face; now the name
    must match. A profile name with a word that is not on the ID fails, with a reason that says what to do."""
    for score in (0.95, 0.55, 0.39):
        res = read(boxes(PARTIAL_CARD), profile=PARTIAL_PROFILE, face_score=score)
        assert res.name_match.result == "partial"
        assert (res.status, res.reason) == ("failed", decide.NAME_PARTIAL_REASON), res.detail["why"]
        assert res.detail["why"]["hard_fail"] == "name_partial"


def test_aadhaar_without_the_certificate_is_verified_when_name_and_face_agree(read):
    res = read(AADHAAR_LINES, profile="Asha Test Kumari", doc_type="aadhaar", face_score=0.52)
    assert res.doc_type == "aadhaar" and res.aadhaar_signature is None and res.dob == date(1974, 8, 12)
    assert (res.status, res.reason) == ("verified", None), res.detail["why"]
    assert res.detail["why"]["signals"]["integrity"] == "unsigned"
    apply(res, "match")  # and the matching birth date keeps it there
    assert res.status == "verified" and res.detail["why"]["signals"]["dob"] == "match"


def test_aadhaar_without_the_certificate_and_a_light_face_is_decided_by_the_birth_date(read):
    """Day 4: a printed Aadhaar with a face just over the floor is decided by the strict checks: the name, and the
    birth date the router compares (it always does; "unchecked" is only the document check's own answer)."""
    res = read(AADHAAR_LINES, profile="Asha Test Kumari", doc_type="aadhaar", face_score=0.31)
    assert res.status == "verified" and res.face_result == "match", res.detail["why"]
    assert (apply(res, "match").status, res.reason) == ("verified", None), res.detail["why"]
    res = read(AADHAAR_LINES, profile="Asha Test Kumari", doc_type="aadhaar", face_score=0.31)
    assert (apply(res, "mismatch").status, res.reason) == ("failed", decide.DOB_MISMATCH)


# ---- A.4  no portrait found on the card -------------------------------------------------------------------------

def test_no_portrait_is_a_retry_unless_the_owner_switches_the_portrait_off(read, monkeypatch):
    """Day 4: the face check is light but never skipped (a thumb over the photo must not skip it). A card on which no
    face can be found is taken again and does not use up an attempt (routers/verify.py ID_QUALITY_RETRIES)."""
    res = read(boxes("dl_in_tn_straight"), face_score=None)
    assert res.face_result == "no_face" and res.face_score == 0.0
    assert (res.status, res.reason) == ("retry", decide.PORTRAIT_REASON), res.detail["why"]
    assert res.detail["why"]["signals"]["face_band"] == "no_face"
    monkeypatch.setattr(decide.settings, "verify_id_require_portrait", False)  # VERIFY_ID_REQUIRE_PORTRAIT=false: 7.2
    res = read(boxes("dl_in_tn_straight"), face_score=None)
    assert (res.status, res.reason) == ("verified", None), res.detail["why"]


def test_no_portrait_and_only_a_partial_name_fails_on_the_name(read):
    res = read(boxes(PARTIAL_CARD), profile=PARTIAL_PROFILE, face_score=None)
    assert (res.status, res.reason) == ("failed", decide.NAME_PARTIAL_REASON), res.detail["why"]


def test_the_portrait_retry_runs_only_when_the_first_search_found_nothing(read):
    read(boxes("dl_in_tn_straight"), face_score=0.61)
    assert read.state["retried"] == 0
    read(boxes("dl_in_tn_straight"), face_score=None)
    assert read.state["retried"] >= 1


# ---- A.2  hard fails stay absolute ------------------------------------------------------------------------------

def test_a_name_mismatch_with_a_clear_read_fails_and_is_never_a_review(read):
    for score in (0.9, 0.61, 0.41, 0.39):  # not even a perfect face buys a different name in
        res = read(boxes("dl_in_tn_straight"), profile="Zebedee Quux", face_score=score)
        assert (res.status, res.reason) == ("failed", decide.NAME_REASON), (score, res.detail["why"])
        assert res.detail["why"]["hard_fail"] == "name_mismatch"


def test_a_face_below_the_floor_fails(read):
    """Day 4: the light check still rejects a clearly different person (LFW: 99% of different-person pairs < 0.29)."""
    for score in (0.29, 0.2, 0.1, -0.2):
        res = read(boxes("dl_in_tn_straight"), face_score=score)
        assert (res.status, res.reason) == ("failed", decide.FACE_REASON), (score, res.detail["why"])
        assert res.detail["why"]["hard_fail"] == "face_mismatch"


def test_an_expired_card_fails_however_good_everything_else_is(read):
    res = read(boxes("dl_in_tn_expired"), face_score=0.95)
    assert (res.status, res.reason, res.expiry_state) == ("failed", "This ID has expired", "expired")


def test_the_fathers_name_alone_still_fails(read):
    res = read(boxes("dl_in_tn_straight"), profile="Suresh Mohan", face_score=0.95)
    assert (res.status, res.reason) == ("failed", pipeline.RELATIVE_REASON)
    assert res.detail["why"]["hard_fail"] == "relatives_name"


def test_a_duplicate_document_fails(read):
    res = read(boxes("dl_in_tn_straight"))
    assert res.status == "verified"
    apply(res, "match", id_taken=True)
    assert (res.status, res.reason) == ("failed", "This ID is already linked to another account")
    assert res.detail["why"]["hard_fail"] == "duplicate_document"


def test_a_different_birth_date_fails(read):
    res = read(boxes("dl_in_tn_straight"))
    apply(res, "mismatch")
    assert (res.status, res.reason) == ("failed", decide.DOB_MISMATCH)
    assert res.detail["why"]["hard_fail"] == "dob_mismatch"


def test_a_birth_date_that_could_not_be_read_is_a_retry(read):
    """7.1 sent every card whose birth date it couldn't read to a human; 7.2 scored it as no evidence and verified
    the card on everything else. 7.3 C REVERSES that 7.2 rule — identity recovery (§7.3 D) is decided on the birth
    date, so a card that never gave one asks for a sharper photo instead (tests/test_verify_73_dob.py).
    The score itself is unchanged: an unreadable date is still worth no points, for or against."""
    res = read(boxes("dl_in_tn_straight"))
    apply(res, "unknown")
    assert (res.status, res.reason) == ("retry", decide.DOB_UNREAD)
    assert res.detail["why"]["signals"]["dob"] == "unknown"
    assert res.detail["why"]["total"] >= decide.VERIFY_AT


def test_the_identity_rules_never_change_the_result_object_behind_the_routers_back(read):
    """The router keeps one answer per request; a function that edited the result in place would also edit a shared
    stand-in (and did: it broke three of the 7.1 API tests before this was fixed)."""
    res = read(boxes("dl_in_tn_straight"))
    before = (res.status, res.reason, dict(res.detail["why"]))
    d = decide.with_identity(res, "mismatch", id_taken=True)
    assert (d.status, d.reason) == ("failed", "This ID is already linked to another account")
    assert (res.status, res.reason, res.detail["why"]) == before


def test_the_same_face_on_another_account_is_still_a_review(read):
    res = read(boxes("dl_in_tn_straight"))
    apply(res, "match", dup_face=True)
    assert (res.status, res.reason) == ("review", None)
    assert "another account" in res.detail["why"]["rule"]


class _Res:
    """The little the identity rules need of an IdResult."""

    def __init__(self, status, sig):
        from app.verify.decide import decide as _d

        d = _d(sig)
        self.status, self.reason, self.detail = d.status, d.reason, {"why": d.why}


def test_a_matching_birth_date_can_lift_a_review_over_the_line(monkeypatch):
    """The signals are re-scored when the router knows the birth date: that is what "compensable" means.
    A card with a matching name, no portrait, an unlabelled read and no number sits just under the line.
    (Day 4: only reachable with VERIFY_ID_REQUIRE_PORTRAIT off; with it on, no portrait is a retry.)"""
    monkeypatch.setattr(decide.settings, "verify_id_require_portrait", False)
    sig = decide.signals(name="match", face=None, face_found=False, integrity="guess", expiry="unknown",
                         dob="unchecked", number=False, sharpness=40.0)
    res = _Res("review", sig)
    before = res.detail["why"]["total"]
    assert res.status == "review" and before < decide.VERIFY_AT
    apply(res, "match")
    assert res.detail["why"]["total"] == round(before + decide.P_DOB_MATCH, 4)
    assert (res.status, res.reason) == ("verified", None), res.detail["why"]


# ---- A.2 / A.3  the date contradiction -------------------------------------------------------------------------

def test_a_date_contradiction_with_a_matching_name_and_face_is_decided(read):
    res = read(boxes("dl_in_tn_contradiction"), face_score=0.61)
    assert res.detail["contradiction"] is True and res.expiry_state == "unknown"
    assert (res.status, res.reason) == ("verified", None), res.detail["why"]


def test_a_date_contradiction_with_a_light_face_is_decided_never_expired(read):
    """Day 4: a face over the floor passes the face check, so a contradiction no longer needs a person when the
    name matches (and the birth date, compared by the router, has to match as well)."""
    res = read(boxes("dl_in_tn_contradiction"), face_score=0.39)
    assert (res.status, res.reason) == ("verified", None), res.detail["why"]
    assert res.expiry_state == "unknown"


def test_a_date_contradiction_without_any_face_goes_to_a_person(read, monkeypatch):
    monkeypatch.setattr(decide.settings, "verify_id_require_portrait", False)
    res = read(boxes("dl_in_tn_contradiction"), face_score=None)
    assert (res.status, res.reason) == ("review", None)
    assert "contradict" in res.detail["why"]["rule"]


# ---- the engine on its own --------------------------------------------------------------------------------------

def full() -> dict:
    return decide.signals(name="match", face=0.61, face_found=True, integrity="labelled", expiry="valid",
                          dob="match", number=True, sharpness=500.0, contradiction=False)


def test_the_bands_are_the_measured_face_thresholds():
    """Day 4: strong (>= 0.50) | match (>= the floor, VERIFY_ID_FACE_FLOOR, default 0.30) | below_review."""
    assert (decide.FACE_STRONG, face.ID_FACE_FLOOR) == (0.50, 0.30)
    assert decide.band(0.50) == "strong" and decide.band(0.49) == "match" and decide.band(0.40) == "match"
    assert decide.band(0.39) == "match" and decide.band(0.30) == "match" and decide.band(0.299) == "below_review"
    assert decide.band(None) == "no_face"


def test_the_review_band_is_narrow():
    assert 0.0 < decide.VERIFY_AT - decide.REVIEW_FLOOR <= 0.2


def test_a_complete_card_scores_far_above_the_line():
    d = decide.decide(full())
    assert d.status == "verified" and d.why["total"] >= decide.VERIFY_AT + 0.2


def test_every_hard_fail_wins_against_a_perfect_score():
    for key, reason in (("expired", "This ID has expired"), ("name_mismatch", decide.NAME_REASON),
                        ("name_partial", decide.NAME_PARTIAL_REASON),
                        ("face_mismatch", decide.FACE_REASON), ("dob_mismatch", decide.DOB_MISMATCH),
                        ("duplicate_document", "This ID is already linked to another account"),
                        ("relatives_name", pipeline.RELATIVE_REASON)):
        sig = full()
        if key == "expired":
            sig["expiry"] = "expired"
        elif key == "name_mismatch":
            sig["name"] = "mismatch"
        elif key == "name_partial":
            sig["name"] = "partial"
        elif key == "face_mismatch":
            sig["face"] = 0.1
        elif key == "dob_mismatch":
            sig["dob"] = "mismatch"
        elif key == "duplicate_document":
            sig["id_taken"] = True
        else:
            sig["relative_only"] = True
        d = decide.decide(sig)
        assert (d.status, d.reason) == ("failed", reason), key
        assert d.why["hard_fail"] == key


def test_nothing_at_all_is_a_failure_not_a_review():
    d = decide.decide(decide.signals(name="partial", face=None, face_found=False, integrity="guess", expiry="unknown",
                                     dob="unknown", number=False, sharpness=40.0, contradiction=False))
    assert d.status == "failed" and d.why["total"] < decide.REVIEW_FLOOR


def test_an_expired_state_only_counts_when_the_expiry_was_labelled():
    sig = full()
    sig["expiry"] = "unknown"  # extract_lines never reports "expired" from an unlabelled date
    assert decide.decide(sig).status == "verified"


# ---- A.4  the portrait retry itself ----------------------------------------------------------------------------

def test_portrait_retry_upscales_contrast_stretches_and_searches_the_right_hand_third(monkeypatch):
    """A small, low-contrast portrait: the retry must enlarge, stretch the contrast and look in the card's thirds."""
    seen: list[dict] = []

    class FakeFace:
        box = (10.0, 10.0, 80.0, 80.0)
        lm = np.zeros((5, 2), np.float32)
        score = 0.9
        raw = np.zeros(15, np.float32)

    def fake_detect(img, min_score=0.7, max_side=640):
        h, w = img.shape[:2]
        seen.append({"w": w, "h": h, "ratio": w / h, "spread": float(img.max()) - float(img.min())})
        # a face shows up only in a crop of a side third (not the whole 3:1 card), stretched, and enlarged
        if seen[-1]["ratio"] < 1.5 and seen[-1]["spread"] > 200 and w * h > 900 * 300:
            return [FakeFace()]
        return []

    monkeypatch.setattr(face, "detect", fake_detect)
    monkeypatch.setattr(face, "embed", lambda img, f, crop=None: np.ones(128, np.float32) / np.sqrt(128))
    img = np.full((300, 900, 3), 120, np.uint8)
    img[40:120, 700:760] = 135  # a faint patch in the right-hand third
    emb, px = face.portrait_retry(img)
    assert emb is not None and px > 0
    assert any(s["ratio"] < 1.5 for s in seen), "the card was never looked at a third at a time"
    assert max(s["spread"] for s in seen) > 200, "the contrast was never stretched"
    assert max(s["w"] * s["h"] for s in seen) > 900 * 300, "nothing was ever enlarged"
    assert seen[0]["ratio"] == 3.0, "the whole card should be tried first (cheapest)"


FACES = Path("/home/claude/lfw/img")  # never shipped (VERIFICATION.md §8); the test skips itself without it


def test_portrait_retry_finds_a_faint_small_portrait_on_a_drawn_card():
    """The same with the REAL detector, on a card drawn with PIL whose portrait is small (96 px) and washed out
    (10% contrast against the card). The embedding it comes back with must still match another photo of that person,
    or finding the face would be worth nothing."""
    pytest.importorskip("cv2")
    from PIL import Image

    person = next((p for p in sorted(FACES.iterdir()) if p.is_dir() and len(list(p.glob("*.jpg"))) >= 2), None) if FACES.is_dir() else None
    if person is None:
        pytest.skip("no face photos on this machine")
    photos = sorted(person.glob("*.jpg"))
    enrolled, _ = face.best_face_embedding(np.asarray(Image.open(photos[1]).convert("RGB"))[:, :, ::-1].copy())
    portrait = Image.open(photos[0]).convert("RGB").resize((96, 96))
    card = Image.new("RGB", (1000, 620), (238, 240, 244))
    faint = Image.blend(Image.new("RGB", portrait.size, (150, 150, 152)), portrait, 0.10)
    card.paste(faint, (800, 90))  # small, pale, in the right-hand third
    arr = np.asarray(card)[:, :, ::-1].copy()
    assert face.best_face_embedding(arr)[0] is None, "the plain search already found it: the fixture is not faint enough"
    emb, px = face.portrait_retry(arr)
    assert emb is not None and px >= 36
    assert enrolled is not None and face.cosine(emb, enrolled) >= face.MATCH_ID


def test_the_retry_also_looks_again_at_the_tiny_photo_inside_an_aadhaar_qr(read, monkeypatch):
    """A Secure QR carries a ~60x80 px JPEG of the holder — the smallest portrait of all. When no face is found in
    it, that photo is the one to look at again, not the card around it."""
    looked_at: list[tuple] = []
    photo = np.full((80, 60, 3), 130, np.uint8)
    monkeypatch.setattr(aadhaar, "read_qr", lambda im: ["<qr>"])
    monkeypatch.setattr(aadhaar, "from_qr_texts", lambda texts: aadhaar.Aadhaar(
        source="secure_qr", name="Asha Test Kumari", masked="XXXX XXXX 4321", signature_ok=True, photo=photo,
        dob=date(1974, 8, 12), yob=1974, reference="4321"))
    monkeypatch.setattr(face, "best_face_embedding", lambda im, min_px=36: (None, 0.0))

    def retry(im, min_px=36):
        looked_at.append(im.shape)
        return probe(0.58), 40.0

    monkeypatch.setattr(face, "portrait_retry", retry)
    res = read([], profile="Asha Test Kumari", doc_type="aadhaar")
    assert looked_at == [photo.shape], "the QR's own photo should be the thing looked at again"
    assert (res.status, res.face_result, res.face_score) == ("verified", "match", 0.58), res.detail["why"]


def test_a_card_whose_portrait_only_the_retry_finds_is_verified(read, monkeypatch):
    """The retry's answer is used for the comparison, so the card is decided on its portrait after all."""
    monkeypatch.setattr(face, "best_face_embedding", lambda im, min_px=36: (None, 0.0))
    res = read(boxes("dl_in_tn_straight"), face_score=0.61)
    assert read.state["retried"] >= 1
    assert (res.status, res.face_result, res.face_score) == ("verified", "match", 0.61)


# ---- the 7.2 engine is what the pipeline uses -------------------------------------------------------------------

def test_the_pipeline_records_the_same_thresholds_the_engine_uses(read):
    res = read(boxes("dl_in_tn_straight"))
    assert res.detail["why"]["verify_at"] == decide.VERIFY_AT
    assert res.detail["why"]["review_floor"] == decide.REVIEW_FLOOR


def test_an_unlabelled_layout_guess_is_weaker_evidence_than_a_labelled_read(read):
    labelled = read(boxes("dl_in_tn_straight"))
    guess = national_id.extract_lines(boxes("dl_in_tn_straight"), TODAY, PROFILE)
    assert guess.labelled is True and labelled.detail["source"] == "ocr_labels"
    assert labelled.detail["why"]["points"]["integrity"] == decide.P_INTEGRITY["labelled"]
    assert decide.P_INTEGRITY["signed"] > decide.P_INTEGRITY["labelled"] > decide.P_INTEGRITY["guess"]
