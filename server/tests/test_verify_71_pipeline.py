"""7.1: the ID pipeline reads OCR documents by position and hands on what the identity rules need — the birth date,
the issue date, a keyed fingerprint of the document number (never the number). The OCR and face models are replaced
by the fixture boxes; everything after them is the real code."""
import json
import random
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "verifytests"))

from app.config import settings  # noqa: E402
from app.verify import aadhaar, decide, face, mrz, ocr, pipeline, store  # noqa: E402
from app.verify.ocr import Line  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 3)
TEMPLATE = np.ones(128, np.float32) / np.sqrt(128)


def boxes(name: str) -> list[Line]:
    return [Line(t, 0.9, x0, y0, x1, y1, (t,)) for t, x0, y0, x1, y1 in json.loads((FIX / f"{name}.json").read_text())["lines"]]


@pytest.fixture
def read(monkeypatch):
    """run_id with the camera, the OCR model and the face model stood in for: `read(lines)` is what OCR "saw"."""
    img = np.zeros((600, 960, 3), np.uint8)
    state = {"lines": [], "face": TEMPLATE}
    monkeypatch.setattr(face, "decode_image", lambda data, side: img)
    monkeypatch.setattr(ocr, "sharpness", lambda im: 500.0)
    monkeypatch.setattr(ocr, "crop_card", lambda im: (im, False, False))
    monkeypatch.setattr(ocr, "read_lines", lambda im: list(state["lines"]))
    monkeypatch.setattr(aadhaar, "read_qr", lambda im: [])
    monkeypatch.setattr(face, "best_face_embedding", lambda im: (state["face"], None))
    # 7.2: the second, harder look for a portrait (face.portrait_retry) must not run the real detector here either
    monkeypatch.setattr(face, "portrait_retry", lambda im: (state["face"], None))

    def run(lines, profile="Arun Prakash K", doc_type="auto"):
        state["lines"] = lines
        return pipeline.run_id(b"jpeg", None, doc_type, profile, TEMPLATE, TODAY)

    run.state = state
    run.monkeypatch = monkeypatch
    return run


def test_tilted_tn_licence_is_verified_not_expired(read):
    res = read(boxes("dl_in_tn_tilted"))
    assert (res.status, res.reason, res.expiry_state) == ("verified", None, "valid")
    assert res.expiry == date(2046, 3, 21) and res.issue_date == date(2024, 7, 8) and res.dob == date(2005, 6, 15)
    assert res.doc_type == "driving_licence" and res.country == "IND"
    assert res.name_on_id == "Arun Prakash K" and res.name_match.result == "match"


def test_fingerprint_of_the_licence_number_not_the_number(read):
    res = read(boxes("dl_in_tn_tilted"))
    assert res.doc_fingerprint == store.fingerprint("driving_licence", "IND", "TN99Z20240009999")
    assert len(res.doc_fingerprint) == 64 and res.number_masked == "…9999"
    assert "TN99Z20240009999" not in repr(res) and "TN99Z20240009999" not in json.dumps(res.detail)
    assert read(boxes("dl_in_tn_straight")).doc_fingerprint == res.doc_fingerprint  # same card, another photo


def test_fingerprint_is_keyed_and_normalised(monkeypatch):
    fp = store.fingerprint("driving_licence", "IND", "TN99Z20240009999")
    assert fp == store.fingerprint("driving_licence", "IND", "tn99 z2024-0009999")
    assert fp != store.fingerprint("driving_licence", "IND", "TN99Z20240009998")
    assert fp != store.fingerprint("national_id", "IND", "TN99Z20240009999")
    import hashlib
    assert fp != hashlib.sha256(b"driving_licence|IND|TN99Z20240009999").hexdigest()  # not a plain hash anyone could recompute
    monkeypatch.setattr(settings, "verify_key", "b3RoZXIta2V5LW90aGVyLWtleS1vdGhlci1rZXktISE=")
    assert store.fingerprint("driving_licence", "IND", "TN99Z20240009999") != fp
    assert store.fingerprint("driving_licence", "IND", "") is None and store.fingerprint("driving_licence", None, None) is None


def test_contradicting_dates_are_never_expired(read):
    """7.1 sent every date contradiction to a human. 7.2 (VERIFY-CONTRACT.md §7.2 A.1): a contradiction is evidence
    against the card, not a veto — with a name match AND a face match it is read as the misread digit it almost
    always is and decided; without one of those it still goes to a human. Never "expired" either way."""
    res = read(boxes("dl_in_tn_contradiction"))
    assert (res.status, res.reason) == ("verified", None)
    assert res.expiry_state == "unknown" and res.detail["contradiction"] is True
    read.state["face"] = None  # the same card with no portrait to compare: day 4, take the photo again ...
    res = read(boxes("dl_in_tn_contradiction"))
    assert (res.status, res.reason, res.expiry_state) == ("retry", decide.PORTRAIT_REASON, "unknown")
    read.monkeypatch.setattr(decide.settings, "verify_id_require_portrait", False)  # ... or, with that off, a person looks
    res = read(boxes("dl_in_tn_contradiction"))
    assert (res.status, res.reason, res.expiry_state) == ("review", None, "unknown")
    assert "contradict" in res.detail["why"]["rule"]


def test_a_really_expired_licence_fails(read):
    res = read(boxes("dl_in_tn_expired"))
    assert (res.status, res.reason, res.expiry_state) == ("failed", "This ID has expired", "expired")


def test_issue_date_alone_is_not_an_expiry(read):
    res = read(boxes("dl_in_tn_issue_only"))
    assert (res.status, res.expiry_state, res.expiry) == ("verified", "unknown", None)


def test_father_cannot_use_the_sons_licence(read):
    res = read(boxes("dl_in_tn_tilted"), profile="Suresh Mohan")
    assert (res.status, res.reason) == ("failed", pipeline.RELATIVE_REASON)


def test_pan_card_has_no_dates_but_a_birth_date_and_a_fingerprint(read):
    res = read(boxes("pan_in"), profile="Priya Nair")
    assert res.status == "verified" and res.dob == date(1992, 4, 9) and res.expiry_state == "unknown"
    assert res.doc_fingerprint == store.fingerprint("national_id", "IND", "ABCPK1234F")


def test_no_number_no_fingerprint(read):
    lines = [b for b in boxes("pan_in") if b.text != "ABCPK1234F"]
    res = read(lines, profile="Priya Nair")
    assert res.status == "verified" and res.doc_fingerprint is None and res.number_masked is None


def test_mrz_gives_birth_date_and_fingerprint(read):
    import synth

    lines, truth = synth.mrz_lines("TD3", "ERIKSSON", "ANNA MARIA", random.Random(5), expiry=date(2031, 4, 15))
    m = mrz.parse_mrz(lines, TODAY)
    number = lines[1][:9]
    assert m.checksums_ok and m.birth is not None and 1950 <= m.birth.year <= 2004
    assert m.birth.strftime("%y%m%d") == lines[1][13:19] and m.number == number and number not in repr(m)
    res = read([Line(t, 0.9, 40, 400 + 40 * i, 900, 430 + 40 * i, (t,)) for i, t in enumerate(lines)], profile="Anna Eriksson")
    assert res.status == "verified" and res.dob == m.birth and res.doc_type == "passport"
    assert res.doc_fingerprint == store.fingerprint("passport", "UTO", number)
    td1, _ = synth.mrz_lines("TD1", "ERIKSSON", "ANNA MARIA", random.Random(6))
    m1 = mrz.parse_mrz(td1, TODAY)
    assert m1.birth.strftime("%y%m%d") == td1[1][:6] and m1.number == td1[0][5:14]


def test_aadhaar_qr_gives_birth_date_and_reference(tmp_path):
    import synth

    key, _ = synth.make_test_certificate(tmp_path)
    a = aadhaar.parse_secure_qr(synth.secure_qr_digits(key, "Asha Test Kumari", "4321"))
    assert a.dob == date(1974, 8, 12) and a.yob == 1974
    assert a.reference == "432120261128101530123" and a.reference not in repr(a)
    x = aadhaar.parse_xml_qr('<PrintLetterBarcodeData uid="999912344321" name="Ravi Test" gender="M" yob="1990" />')
    assert x.dob is None and x.yob == 1990 and x.reference == "999912344321" and "999912344321" not in repr(x)
    x = aadhaar.parse_xml_qr('<PrintLetterBarcodeData uid="999912344321" name="Ravi Test" dob="07/02/1990" />')
    assert x.dob == date(1990, 2, 7) and x.yob == 1990


def test_aadhaar_card_by_ocr_year_of_birth_only(read):
    lines = [Line("Government of India", 0.9, 300, 30, 700, 60), Line("Ravi Test Kumar", 0.9, 300, 150, 560, 180),
             Line("Year of Birth : 1990", 0.9, 300, 200, 600, 230), Line("Male", 0.9, 300, 250, 370, 280),
             Line("9999 1234 4321", 0.9, 320, 420, 640, 460)]
    res = read(lines, profile="Ravi Test Kumar")
    assert res.doc_type == "aadhaar" and res.dob is None and res.dob_year == 1990
    assert res.doc_fingerprint == store.fingerprint("aadhaar", "IND", "999912344321")
    assert res.number_masked == "XXXX XXXX 4321" and "999912344321" not in repr(res) and "9999 1234" not in repr(res)
    # 7.2 (VERIFY-CONTRACT.md §7.2 A.3): an Aadhaar card with no UIDAI certificate to check is verified when the name
    # and the face agree (here the stand-in portrait IS the enrolled template, i.e. a face score of 1.0). 7.1 sent
    # every one of them to a human. The residual risk is written down in VERIFICATION.md §"what we accept".
    assert (res.status, res.reason) == ("verified", None)
    assert res.detail["why"]["signals"]["integrity"] == "unsigned"
    read.state["face"] = None  # with no portrait to compare: day 4, take the photo again ...
    res = read(lines, profile="Ravi Test Kumar")
    assert (res.status, res.reason) == ("retry", decide.PORTRAIT_REASON)
    read.monkeypatch.setattr(decide.settings, "verify_id_require_portrait", False)  # ... with that off: not enough alone
    res = read(lines, profile="Ravi Test Kumar")
    assert res.status == "review" and "supports the document" in res.detail["why"]["rule"]
