"""v6.0: the verification building blocks with the real code paths — liveness logic, Aadhaar Secure QR (a synthetic
code signed with a TEST key made on the spot, never a real card), generic ID text extraction, and one rendered MRZ
page through the real OCR. All documents here are fake (verifytests/synth.py)."""

import random
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "verifytests"))

from app.config import settings  # noqa: E402
from app.verify import aadhaar, liveness, national_id  # noqa: E402
from app.verify.face import FrameObs, pose  # noqa: E402

ORDER = ["front", "turn_left", "turn_right", "nod"]
STEPS = ["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 2


def _emb(seed=1, jitter=0.0, k=0):
    v = np.random.default_rng(seed).normal(size=128)
    v = v / np.linalg.norm(v)
    if jitter:
        n = np.random.default_rng(1000 + k).normal(size=128)
        v = v + jitter * n / np.linalg.norm(n)
    return (v / np.linalg.norm(v)).astype(np.float32)


def _obs(yaw=0.0, pitch=0.58, k=0, seed=1, real=0.97, issue=None, faces=1, jitter=0.35, aspect=1.0):
    return FrameObs(issue=issue, n_faces=faces, size_frac=0.45, brightness=130, sharpness=120, yaw=yaw, pitch=pitch,
                    embedding=_emb(seed, jitter, k) if faces else None, digest=f"d{k}-{yaw}-{pitch}", real=real, aspect=aspect)


def _live(left=0.3, right=-0.3, nod=0.75, **kw):
    return [_obs(0.01, k=0, **kw), _obs(-0.01, k=1, **kw), _obs(left, k=2, **kw), _obs(left * 0.8, k=3, **kw),
            _obs(right, k=4, **kw), _obs(right * 0.8, k=5, **kw), _obs(0.0, nod, k=6, **kw), _obs(0.0, 0.6, k=7, **kw)]


def test_challenge_order():
    seen = {tuple(liveness.new_challenges()) for _ in range(60)}
    assert seen == {("front", "turn_left", "turn_right", "nod"), ("front", "turn_right", "turn_left", "nod")}


def test_a_live_head_passes_and_enrols_the_front_frames():
    r = liveness.evaluate(ORDER, STEPS, _live())
    assert r.status == "passed" and r.reason is None and 0.5 <= r.liveness <= 1 and 0 < r.quality <= 1
    assert r.template.shape == (128,) and abs(np.linalg.norm(r.template) - 1) < 1e-5
    assert float(r.template @ _emb(1)) > 0.9


def test_a_still_photo_fails():
    same = _obs(0.0, k=0)
    r = liveness.evaluate(ORDER, STEPS, [same] * 8)  # the same file eight times
    assert r.status == "failed" and r.reason == liveness.SPOOF_REASON and r.liveness == 0.0 and r.template is None
    stills = [_obs(0.004 * (k % 3), 0.58 + 0.003 * k, k=k) for k in range(8)]  # eight photos of a photo: no pose change
    r = liveness.evaluate(ORDER, STEPS, stills)
    assert r.status == "retry" and r.reason == "Follow the prompts" and r.liveness < 0.5 and r.template is None


def test_turns_must_go_the_way_the_server_asked():
    assert liveness.evaluate(ORDER, STEPS, _live(left=-0.3, right=0.3)).status == "retry"  # a replay of the other order
    assert liveness.evaluate(ORDER, STEPS, _live(left=-0.3, right=0.3), mirrored=True).status == "passed"
    assert liveness.evaluate(ORDER, STEPS, _live(left=0.06)).status == "retry"  # not far enough
    assert liveness.evaluate(ORDER, STEPS, _live(nod=0.62)).status == "retry"  # no nod
    assert liveness.evaluate(ORDER, STEPS, _live(nod=0.40)).status == "passed"  # up counts as well as down
    swapped = ["front"] * 2 + ["turn_right"] * 2 + ["turn_left"] * 2 + ["nod"] * 2
    assert liveness.evaluate(ORDER, swapped, _live()).status == "retry"  # steps not in challenge order
    assert liveness.evaluate(ORDER, STEPS[:6], _live()[:6]).status == "retry"  # a step is missing
    assert liveness.evaluate(ORDER, ["front"] * 5 + STEPS[2:], [_obs(0, k=20 + i) for i in range(5)] + _live()[2:]).status == "retry"  # > 4 per step
    assert liveness.evaluate(ORDER, ["front", "wink"], _live()[:2]).status == "retry"


def test_quality_gates_give_the_contract_reasons():
    for reason in ("Move closer", "More light needed", "Only one face please", "Hold still"):
        o = _live()
        o[1] = _obs(0.0, k=1, issue=reason)
        r = liveness.evaluate(ORDER, STEPS, o)
        assert (r.status, r.reason) == ("retry", reason)
    o = _live()
    o[4] = _obs(-0.3, k=4, issue="Hold still")  # motion blur while turning is fine
    assert liveness.evaluate(ORDER, STEPS, o).status == "passed"
    o[4] = _obs(-0.3, k=4, faces=0)  # but the face must stay in view
    assert liveness.evaluate(ORDER, STEPS, o).reason == "Follow the prompts"
    o = _live()
    o[0], o[1] = _obs(0.3, k=0), _obs(0.31, k=1)
    assert liveness.evaluate(ORDER, STEPS, o).status == "retry"  # "front" frames that don't face the camera


def test_two_people_or_a_spoof_model_alarm_fail():
    o = _live()
    o[2], o[3] = _obs(0.3, k=2, seed=99), _obs(0.25, k=3, seed=99)  # somebody else does the turning
    r = liveness.evaluate(ORDER, STEPS, o)
    assert r.status == "failed" and r.reason == liveness.SPOOF_REASON
    r = liveness.evaluate(ORDER, STEPS, _live(real=0.05))  # passive model says: screen or print
    assert r.status == "failed" and r.liveness < 0.5
    assert liveness.evaluate(ORDER, STEPS, _live(real=None)).status == "passed"  # model file missing: active check only


def test_pose_is_unchanged_by_affine_maps_of_a_flat_face():
    """The property the photo defence rests on: tilt, turn, scale or shear a flat picture and (yaw, pitch) stay put."""
    lm = np.array([[100, 120], [160, 118], [133, 155], [108, 185], [156, 184]], dtype=np.float64)
    y0, p0 = pose(lm)
    rng = np.random.default_rng(3)
    for _ in range(200):
        a = np.eye(2) + rng.uniform(-0.5, 0.5, (2, 2))
        if abs(np.linalg.det(a)) < 0.2:
            continue
        y, p = pose(lm @ a.T + rng.uniform(-50, 50, 2))
        assert abs(y - y0) < 1e-9 and abs(p - p0) < 1e-9
    turned = lm.copy()
    turned[2, 0] += 18  # a real nose moves against the eyes when the head turns
    assert pose(turned)[0] - y0 > 0.25


# ---- 6.0.1 live guidance ------------------------------------------------------------------------------------------

def _guide(frames, order=ORDER, mirrored=False):
    st = liveness.new_pose_state()
    outs = []
    for o in frames:
        if st["done"]:
            break
        outs.append((order[st["i"]], liveness.pose_step(st, order, o, mirrored)))
    return st, outs


def test_guided_session_with_comfortable_movements():
    turn = 0.47 * np.tan(np.radians(17))  # a 17 degree turn is enough (6.0 wanted 25)
    squeeze = np.cos(np.radians(17))
    frames = [_obs(0.02), _obs(0.01), _obs(0.05), _obs(turn, aspect=squeeze), _obs(turn, aspect=squeeze), _obs(0.0),
              _obs(-turn, aspect=squeeze), _obs(-turn, aspect=squeeze), _obs(0.0, 0.58 + 0.03), _obs(0.0, 0.58 + 0.075), _obs(0.0, 0.58 + 0.06), _obs(0.0, 0.59)]
    st, outs = _guide(frames)
    assert st["done"] and st["i"] == 4
    assert [(s, o["ok"], o["progress"], o["hint"]) for s, o in outs] == [
        ("front", True, 0.5, None), ("front", True, 1.0, None),
        ("turn_left", False, 0.0, "Turn a little more"), ("turn_left", True, 0.5, None), ("turn_left", True, 1.0, None),
        ("turn_right", False, 0.0, "Turn a little more"), ("turn_right", True, 0.5, None), ("turn_right", True, 1.0, None),
        # day 4: the first usable nod frame is kept as the rest position, then "there" (0.5), then "back" (1.0)
        ("nod", True, 0.0, None), ("nod", True, 0.5, None), ("nod", False, 0.5, "Look straight"), ("nod", True, 1.0, None)]
    assert 15 < outs[3][1]["yaw"] < 19 and outs[6][1]["yaw"] < -15 and 9 < outs[9][1]["pitch"] < 12  # rough degrees
    # the frames the guidance accepted pass the final check (which is a little looser on purpose)
    kept = [o for o, (_, r) in zip(frames, outs) if r["ok"]]
    kept_steps = [s for s, r in outs if r["ok"]]
    assert kept_steps == ["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 3
    kept = [FrameObs(**{**o.__dict__, "digest": f"k{i}", "embedding": _emb(1, 0.35, i)}) for i, o in enumerate(kept)]
    final = liveness.evaluate(ORDER, kept_steps, kept)
    assert final.status == "passed", final
    # ... even when the 720 px version of a frame measures a bit less than its 320 px preview did
    weaker = [FrameObs(**{**o.__dict__, "yaw": o.yaw * 0.85, "pitch": 0.58 + (o.pitch - 0.58) * 0.85}) for o in kept]
    assert liveness.evaluate(ORDER, kept_steps, weaker).status == "passed"
    # a session the server guided to the end gets halved pose limits — but a still photo's frames still don't pass
    much_weaker = [FrameObs(**{**o.__dict__, "yaw": o.yaw * 0.55, "pitch": 0.58 + (o.pitch - 0.58) * 0.55}) for o in kept]
    steps8 = ["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 2
    assert liveness.evaluate(ORDER, kept_steps, much_weaker).status == "retry"
    assert liveness.evaluate(ORDER, kept_steps, much_weaker, guided=True).status == "passed"
    still = [_obs(0.01 * ((k % 3) - 1), 0.58 + 0.004 * (k % 2), k=k) for k in range(8)]
    assert liveness.evaluate(ORDER, steps8, still, guided=True).status == "retry"
    wrong_way = [kept[0], kept[1], kept[4], kept[5], kept[2], kept[3], kept[6], kept[7], kept[8]]
    assert liveness.evaluate(ORDER, kept_steps, wrong_way, guided=True).status == "retry"


def test_guidance_hints_and_a_static_photo_never_passes_the_first_turn():
    st, outs = _guide([_obs(faces=0), _obs(0.0, issue="Move closer"), _obs(0.0, issue="More light needed"), _obs(0.0, issue="Only one face please"),
                       _obs(0.0, issue="Hold still"), _obs(0.2)])
    assert [o["hint"] for _, o in outs] == ["Bring your face into the oval", "Move closer", "More light needed", "Only one face please", "Hold still", "Look straight"]
    assert outs[0][1]["face"] is False and all(not o["ok"] and o["progress"] == 0.0 for _, o in outs) and st["i"] == 0
    # a photo held still: the front step passes, then nothing ever does
    still = [_obs(0.01 * ((k % 3) - 1), 0.58 + 0.004 * (k % 2), k=k) for k in range(300)]
    st, outs = _guide(still)
    assert st["i"] == 1 and not st["done"] and sum(o["ok"] for _, o in outs) == 2
    assert {o["hint"] for s, o in outs if s == "turn_left"} == {"Turn a little more"}
    # turning the wrong way; a mirrored stream flips it
    st, outs = _guide([_obs(0.0), _obs(0.0), _obs(-0.2, aspect=0.93)])
    assert outs[-1][1]["hint"] == "Turn the other way" and st["i"] == 1
    st, outs = _guide([_obs(0.0), _obs(0.0), _obs(-0.2, aspect=0.93), _obs(-0.2, aspect=0.93)], mirrored=True)
    assert st["i"] == 2
    # the server's order decides
    st, outs = _guide([_obs(0.0), _obs(0.0), _obs(0.2, aspect=0.93)], order=["front", "turn_right", "turn_left", "nod"])
    assert outs[-1][1]["hint"] == "Turn the other way"
    # motion blur while turning doesn't block; day 4: nodding UP first counts as well (it used to be refused)
    st, outs = _guide([_obs(0.0), _obs(0.0), _obs(0.2, aspect=0.93, issue="Hold still"), _obs(0.2, aspect=0.93), _obs(-0.2, aspect=0.93), _obs(-0.2, aspect=0.93),
                       _obs(0.0, 0.58 - 0.09), _obs(0.0, 0.58)])
    assert st["done"] and st["nod_down"] and outs[-1][1]["ok"] is True


def test_a_tilted_flat_picture_is_squeezed_too_much_to_count():
    # a flat photo reaches a 0.14 nose shift only when tilted ~45-55 degrees: the face gets much narrower (measured
    # median 0.68 of the baseline); a real head turned that far (about 17 degrees) keeps ~0.96
    flat = [_obs(0.0), _obs(0.0)] + [_obs(0.14, aspect=0.68, k=k) for k in range(20)]
    st, outs = _guide(flat)
    assert st["i"] == 1 and outs[-1][1]["ok"] is False and outs[-1][1]["hint"] == "Hold still"
    real = [_obs(0.0), _obs(0.0), _obs(0.14, aspect=0.95), _obs(0.14, aspect=0.95)]
    assert _guide(real)[0]["i"] == 2
    far = [_obs(0.0), _obs(0.0), _obs(0.39, aspect=0.77), _obs(0.39, aspect=0.77)]  # a real 40 degree turn is squeezed too, legitimately
    assert _guide(far)[0]["i"] == 2
    # and in the final check: the squeezed frames don't count as turns, a "shortened" face doesn't count as a nod
    o = _live()
    o[2], o[3] = _obs(0.14, k=2, aspect=0.6), _obs(0.14, k=3, aspect=0.6)
    assert liveness.evaluate(ORDER, STEPS, o).status == "retry"
    o = _live()
    o[6], o[7] = _obs(0.0, 0.7, k=6, aspect=1.3), _obs(0.0, 0.7, k=7, aspect=1.3)
    assert liveness.evaluate(ORDER, STEPS, o).status == "retry"


# ---- Aadhaar Secure QR (synthetic, TEST key) ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def test_key(tmp_path_factory):
    import synth

    return synth.make_test_certificate(tmp_path_factory.mktemp("cert"))


@pytest.mark.parametrize("version", ["V2", None])
def test_secure_qr_round_trip_and_signature(test_key, monkeypatch, version):
    import synth

    key, cer = test_key
    digits = synth.secure_qr_digits(key, "Asha Test Kumari", "4321", version=version)
    monkeypatch.setattr(settings, "aadhaar_cert_path", "")
    a = aadhaar.parse_secure_qr(digits)
    assert a.name == "Asha Test Kumari" and a.masked == "XXXX XXXX 4321" and a.source == "secure_qr"
    assert a.signature_ok is None  # no certificate configured -> can't be checked -> never auto-verified
    assert a.photo is not None and a.photo.shape == (72, 60, 3)
    monkeypatch.setattr(settings, "aadhaar_cert_path", str(cer))
    assert aadhaar.parse_secure_qr(digits).signature_ok is True
    assert aadhaar.parse_secure_qr(synth.secure_qr_digits(key, "Asha Test Kumari", "4321", version=version, tamper=True)).signature_ok is False
    other_key, _ = synth.make_test_certificate(cer.parent / ".." )
    monkeypatch.setattr(settings, "aadhaar_cert_path", str(cer))
    assert aadhaar.parse_secure_qr(synth.secure_qr_digits(other_key, "Asha Test Kumari", "4321", version=version)).signature_ok is False
    for indicator in "012":
        b = aadhaar.parse_secure_qr(synth.secure_qr_digits(key, "Ravi Test", "0007", version=version, indicator=indicator))
        assert b.signature_ok is True and b.name == "Ravi Test" and b.photo is not None
    # the object we hand on holds no 12-digit number anywhere
    assert "4321" in a.masked and not any(ch.isdigit() for ch in a.name)


def test_secure_qr_through_a_real_qr_image(test_key, monkeypatch):
    import synth

    key, cer = test_key
    monkeypatch.setattr(settings, "aadhaar_cert_path", str(cer))
    digits = synth.secure_qr_digits(key, "Asha Test Kumari", "4321")
    card = synth.aadhaar_back(synth.qr_image(digits))
    photo = synth.distort(card, random.Random(2), blur=0.6, noise=3, rotate=3, perspective=0.02)
    a = aadhaar.from_qr_texts(aadhaar.read_qr(np.asarray(photo)[:, :, ::-1].copy()))
    assert a and a.name == "Asha Test Kumari" and a.signature_ok is True and a.masked == "XXXX XXXX 4321"


def test_garbage_and_old_xml_qr():
    assert aadhaar.parse_secure_qr("12345") is None and aadhaar.parse_secure_qr("9" * 2000) is None
    assert aadhaar.from_qr_texts(["https://example.com", ""]) is None
    xml = '<?xml version="1.0"?><PrintLetterBarcodeData uid="999912345678" name="Asha Test Kumari" gender="F" yob="1974"/>'
    a = aadhaar.parse_xml_qr(xml)
    assert a.name == "Asha Test Kumari" and a.signature_ok is None and a.source == "xml_qr"
    assert a.masked == "XXXX XXXX 5678" and "9999" not in repr(a)  # the full number never leaves the parser


def test_aadhaar_front_by_ocr_and_redaction():
    rows = ["Government of India", "Asha Test Kumari", "DOB: 12/08/1974", "Female / FEMALE", "9999 1234 5678", "Aadhaar - Aam Aadmi ka Adhikar"]
    assert aadhaar.looks_like_aadhaar(rows)
    a = aadhaar.from_ocr(rows)
    assert a.name == "Asha Test Kumari" and a.masked == "XXXX XXXX 5678" and a.signature_ok is None and a.source == "ocr"
    assert aadhaar.redact("no 9999 1234 5678 and 999912345678.") == "no XXXX XXXX 5678 and XXXX XXXX 5678."
    assert aadhaar.from_ocr(["Government of India", "9999 1234 5678"]) is None  # no name line -> unreadable
    assert not aadhaar.looks_like_aadhaar(["DRIVING LICENCE", "Name: Asha Test"])


# ---- other IDs by OCR text ----------------------------------------------------------------------------------------

TODAY = date(2026, 11, 28)
CARDS = [
    (["REPUBLIC OF UTOPIA", "NATIONAL IDENTITY CARD", "Surname / Nom", "ERIKSSON", "Given names / Prénoms", "ANNA MARIA", "Date of expiry: 15/04/2031"],
     "ANNA MARIA ERIKSSON", None, "UTO", "valid"),
    (["DRIVING LICENCE", "UNITED KINGDOM", "1. ERIKSSON", "2. ANNA MARIA", "3. 12.08.1974 UTOPIA", "4a. 16.04.2021", "4b. 15.04.2031"],
     "ANNA MARIA ERIKSSON", "driving_licence", "GBR", "valid"),
    (["Government of India", "Driving Licence", "Name: Ramesh Kumar", "S/O: Suresh Kumar", "DL No MH12 20110012345", "Valid Till: 01-02-2020"],
     "Ramesh Kumar", "driving_licence", "IND", "expired"),
    (["REINO DE ESPAÑA", "DOCUMENTO NACIONAL DE IDENTIDAD", "APELLIDOS", "GARCIA LOPEZ", "NOMBRE", "JOSE ANGEL", "VALIDO HASTA 01 01 2030"],
     "JOSE ANGEL GARCIA LOPEZ", None, "ESP", "valid"),
    (["BUNDESREPUBLIK DEUTSCHLAND", "PERSONALAUSWEIS", "Nachname: MUELLER", "Vornamen: HANS PETER", "Gültig bis 31.12.2029"],
     "HANS PETER MUELLER", None, "DEU", "valid"),
    (["RÉPUBLIQUE FRANÇAISE", "CARTE NATIONALE D'IDENTITÉ", "Nom: DUPONT", "Prénoms: JEAN PIERRE"], "JEAN PIERRE DUPONT", None, "FRA", "unknown"),
    (["INCOME TAX DEPARTMENT", "GOVT. OF INDIA", "Permanent Account Number Card", "नाम / Name", "RAMESH KUMAR SHARMA", "पिता का नाम / Father's Name", "SURESH SHARMA"],
     "RAMESH KUMAR SHARMA", None, "IND", "unknown"),
    (["REPUBLIK INDONESIA", "Nama : BUDI SANTOSO", "Berlaku Hingga : SEUMUR HIDUP"], "BUDI SANTOSO", None, "IDN", "unknown"),
]


@pytest.mark.parametrize("rows,name,hint,country,expiry", CARDS, ids=[c[0][0] + "/" + c[0][1] for c in CARDS])
def test_label_driven_name_extraction(rows, name, hint, country, expiry):
    card = national_id.extract(rows, TODAY)
    assert card.labelled and card.names[0] == name, card
    assert (card.doc_hint, card.country, card.expiry_state) == (hint, country, expiry)


def test_layout_fallback_and_things_that_are_not_names():
    card = national_id.extract(["STATE OF UTOPIA", "DRIVER LICENSE", "ANNA MARIA ERIKSSON", "123 MAIN STREET", "EXP 04/15/2031"], TODAY)
    assert not card.labelled and card.names == ["ANNA MARIA ERIKSSON"] and card.doc_hint == "driving_licence"
    assert card.expiry_state == "valid"
    for junk in ("GOVERNMENT OF INDIA", "DATE OF BIRTH", "12/08/1974", "A", "MALE", "X" * 70):
        assert not national_id.name_like(junk), junk
    assert national_id.extract([], TODAY).names == []
    # day/month order unclear but one reading is future -> prefer the future one for expiry (v7.0 disambiguation)
    assert national_id.extract(["Expiry 05/12/2026"], TODAY).expiry_state == "valid"
    assert national_id.extract(["Expiry 05/12/2020"], TODAY).expiry_state == "expired"


# ---- 6.0.2: Indian-licence-style cards (made-up data) --------------------------------------------------------------

PROFILE = "Jerome Felixraj R"
DL_ROWS = ["Indian Union Driving Licence", "Issued by Government of Utopia State", "UT01 20190001234", "Name: JEROME FELIXRAJ R  Holder's Signature",
           "S/D/W of: ARULDAS FELIXRAJ", "Date of Birth: 14-03-1994   Blood Group: O+", "Address: 12 Test Street, Sampleville 600001",
           "Date of Issue: 02-05-2019", "Validity (NT): 13-03-2034", "Validity (TR): 01-05-2022", "Issuing Authority: RTO Sampleville"]


def _card(rows, profile=PROFILE, parts=None):
    return national_id.extract(rows, TODAY, profile, parts or [tuple(r.split("  ")) for r in rows])


def test_indian_licence_holder_not_father_not_boilerplate_not_expired():
    card = _card(DL_ROWS)
    assert card.name == "JEROME FELIXRAJ R" and card.match.result == "match" and card.relative_only is False
    assert (card.expiry, card.expiry_state) == (date(2034, 3, 13), "valid")  # the later of NT / TR; never DOB or DOI
    assert card.doc_hint == "driving_licence"
    # the father's line never becomes the holder — not for the holder ...
    assert "ARULDAS" not in " ".join(card.names).upper()
    # ... and when the SON'S ID is used by the FATHER, it is said plainly
    card = _card(DL_ROWS, profile="Aruldas Felixraj")
    assert card.name is None and card.relative_only is True
    # a third person: plain mismatch, falling back to the labelled name
    card = _card(DL_ROWS, profile="Zebedee Quux")
    assert card.name is None and card.relative_only is False and card.names[0] == "JEROME FELIXRAJ R"


def test_the_real_licence_as_the_ocr_returned_it():
    rows = ["Indian Union Driving Licence", "Jeromefelixraur Holder's Signatu", "S/DW of ARULDAS", "DOB: 14-03-1994", "DOI 02-05-2019",
            "Validity(NT) 13-03-2034", "Validity(TR) 01-05-2022"]
    parts = [(r,) for r in rows]
    parts[1] = ("Jeromefelixraur", "Holder's Signatu")
    card = _card(rows, parts=parts)
    assert card.name == "Jeromefelixraur" and card.match.result == "match", card
    assert card.expiry_state == "valid"
    from app.verify.names import clean, respace

    assert clean(respace(card.name, PROFILE)) == "Jerome Felixrau R"  # what the app shows as "Name on ID"
    assert clean("JEROME FELIXRAJ R ") == "Jerome Felixraj R"


@pytest.mark.parametrize("rows", [
    ["Name", "JEROME FELIXRAJ R", "Son/Daughter/Wife of", "ARULDAS FELIXRAJ"],                   # values on the next rows
    ["JEROME FELIXRAJ R", "S/O ARULDAS FELIXRAJ"],
    ["JEROME FELIXRAJ R", "Father's Name: ARULDAS FELIXRAJ"],
    ["नाम / Name: JEROME FELIXRAJ R", "पिता का नाम / Father's Name", "ARULDAS FELIXRAJ"],
    ["JEROME FELIXRAJ R", "C/O: ARULDAS FELIXRAJ, 12 Test Street"],
    ["Name JEROME", "FELIXRAJ R", "Husband's name: SOMEONE ELSE"],                                # the name split over two rows
])
def test_relative_lines_in_every_shape(rows):
    card = _card(rows)
    assert card.match.result == "match" and "ARULDAS" not in card.name.upper() and len(card.name) <= 40, card
    father = _card(rows, profile="Aruldas Felixraj")
    assert father.name is None, father
    assert father.relative_only is ("ARULDAS" in " ".join(rows))


def test_holder_and_father_with_the_same_words_holder_wins():
    card = _card(["Name: FELIXRAJ ARULDAS", "S/O: ARULDAS FELIXRAJ"], profile="Aruldas Felixraj")
    assert card.name == "FELIXRAJ ARULDAS" and card.relative_only is False


def test_boilerplate_is_never_a_name():
    for junk in ("Holder's Signature", "Holder's Signatu", "Signature of Holder", "Issuing Authority", "Licensing Authority", "Government of India",
                 "Union of India", "Driving Licence", "Transport Department", "Address", "Blood Group", "Date of Issue", "Validity (NT)", "DOB",
                 "Organ Donor", "Date of Birth: 14-03-1994"):
        assert national_id.tidy_candidate(junk) == "", junk
        assert _card([junk]).name is None
    assert national_id.tidy_candidate("Name: JEROME FELIXRAJ R  Holder's Signature 12345") == "JEROME FELIXRAJ R"


EXPIRY = [
    (["Validity (NT): 13-03-2034", "Validity (TR): 01-05-2022"], "valid"),      # the latest labelled date decides
    (["Validity (TR): 01-05-2022", "Validity (NT): 13-03-2034"], "valid"),
    (["Valid Till 13/03/2020"], "expired"),
    (["Valid upto: 13.03.2034"], "valid"),
    (["Date of Expiry", "2034-03-13"], "valid"),                                 # label on one row, date on the next
    (["DOE 12 Jan 2030"], "valid"),
    (["Valid until 12 January 2020"], "expired"),
    (["DOB: 14-03-1994", "Date of Issue: 02-05-2019", "Issued on 02/05/2019"], "unknown"),   # no validity label: never "expired"
    (["14-03-1994", "02-05-2019"], "unknown"),                                   # unlabelled dates
    (["DOI: 02-05-2019 Validity: 01-05-2039"], "valid"),
    (["Validity: 01-05-2039 DOB: 14-03-1994"], "valid"),                         # a date after another label isn't taken
    (["Validity (NT)", "DOB: 14-03-1994"], "unknown"),                           # nor from a row that is about birth
    (["Valid till 05/12/2026"], "valid"),                                        # 5 Dec or 12 May 2026: v7.0 prefers the future reading
    (["Valid from 02-05-2019 to 01-05-2039"], "valid"),
    (["Validity 13-03-34"], "unknown"),                                          # two-digit years are not trusted
]


@pytest.mark.parametrize("rows,want", EXPIRY, ids=[" | ".join(e[0]) for e in EXPIRY])
def test_expiry_only_from_labelled_validity_dates(rows, want):
    assert national_id.find_expiry(rows, TODAY)[1] == want


def test_indian_licence_image_through_real_ocr_and_pipeline(monkeypatch):
    pytest.importorskip("rapidocr_onnxruntime")
    import synth
    from PIL import Image, ImageDraw

    from app.verify import ocr, pipeline

    rng = random.Random(4)
    im = Image.new("RGB", (1100, 690), (236, 240, 244))
    d = ImageDraw.Draw(im)
    big, small = synth.font(synth.SANS, 30), synth.font(synth.SANS, 24)
    d.text((40, 30), "UTOPIA STATE DRIVING LICENCE  -  SPECIMEN", font=big, fill=(30, 40, 90))
    y = 110
    for row in ("Name: JEROME FELIXRAJ R", "S/D/W of: ARULDAS FELIXRAJ", "Date of Birth: 14-03-1994", "Date of Issue: 02-05-2019",
                "Validity (NT): 13-03-2034", "Validity (TR): 01-05-2022", "Address: 12 Test Street, Sampleville"):
        d.text((330, y), row, font=small, fill=(20, 20, 20))
        y += 58
    d.text((760, 620), "Holder's Signature", font=synth.font(synth.SANS, 20), fill=(60, 60, 60))
    d.text((40, 620), "Issuing Authority", font=synth.font(synth.SANS, 20), fill=(60, 60, 60))
    # as the 6.0.2 apps send it: already cut to the card, a little margin, slightly soft
    photo = synth.distort(im, rng, blur=0.6, noise=3, rotate=1.5, perspective=0.01, jpeg=85)
    arr = np.asarray(photo)[:, :, ::-1].copy()
    card_img, _, _ = ocr.crop_card(arr)
    rows, _ = ocr.read_card(card_img)
    card = national_id.extract([r.text for r in rows], TODAY, PROFILE, [r.parts for r in rows])
    assert card.match and card.match.result == "match" and "ARULDAS" not in card.name.upper(), (card, [r.text for r in rows])
    assert card.expiry_state == "valid" and card.doc_hint == "driving_licence"
    # The whole ID check. There is no portrait on this drawing. Day 4: the face check on the ID is light but never
    # skipped, so by default a card without a findable photo is a retry (take it again), not a pass ...
    from app.verify import decide

    res = pipeline.run_id(synth.jpeg_bytes(photo), None, "driving_licence", PROFILE, np.ones(128, np.float32) / np.sqrt(128), TODAY)
    assert (res.status, res.reason, res.face_result) == ("retry", decide.PORTRAIT_REASON, "no_face"), res
    assert res.name_match.result == "match" and res.expiry_state == "valid"
    # ... and with VERIFY_ID_REQUIRE_PORTRAIT off, the 7.2 behaviour: the labelled read, the valid validity date and
    # the exact name decide it, with face_result "no_face" recorded. Never "expired" (the 7.0 bug this test was for).
    monkeypatch.setattr(settings, "verify_id_require_portrait", False)
    res = pipeline.run_id(synth.jpeg_bytes(photo), None, "driving_licence", PROFILE, np.ones(128, np.float32) / np.sqrt(128), TODAY)
    assert res.status == "verified" and res.reason is None and res.name_match.result == "match" and res.expiry_state == "valid", res
    assert (res.face_result, res.face_score) == ("no_face", 0.0) and res.detail["portrait_retry"] is False
    assert res.name_on_id.lower().replace(" ", "").startswith("jeromefelixra") and "signat" not in res.name_on_id.lower() and res.name_on_id.istitle()
    # the father tries the son's licence
    res = pipeline.run_id(synth.jpeg_bytes(photo), None, "driving_licence", "Aruldas Felixraj", np.ones(128, np.float32) / np.sqrt(128), TODAY)
    assert res.status == "failed" and res.reason == "That looks like your father's or guardian's name on the ID", res
    # a card that fills the whole picture (no table around it) is read just the same
    res = pipeline.run_id(synth.jpeg_bytes(im), None, "auto", PROFILE, np.ones(128, np.float32) / np.sqrt(128), TODAY)
    assert res.name_match.result == "match" and res.expiry_state == "valid" and res.doc_type == "driving_licence", res


# ---- one real OCR run ----------------------------------------------------------------------------------------------

def test_rendered_mrz_page_through_real_ocr():
    pytest.importorskip("rapidocr_onnxruntime")
    import synth

    from app.verify import mrz, ocr, pipeline

    rng = random.Random(11)
    lines, truth = synth.mrz_lines("TD3", "ERIKSSON", "ANNA MARIA", rng, expiry=date(2031, 4, 15))
    photo = synth.distort(synth.render_mrz_document(lines, truth, rng), rng, blur=0.6, noise=3, rotate=2, perspective=0.02)
    arr = np.asarray(photo)[:, :, ::-1].copy()
    card, found, cut_off = ocr.crop_card(arr)
    assert found and not cut_off and 1.2 < card.shape[1] / card.shape[0] < 1.7
    rows, img = ocr.read_card(card)
    m = pipeline._find_mrz(img, rows, TODAY)
    assert m and m.checksums_ok and m.name == "ANNA MARIA ERIKSSON" and m.expiry == date(2031, 4, 15) and m.country == "UTO"
    assert m.number_last4 == truth["last4"] and m.expiry_state(TODAY) == "valid"
    assert isinstance(m, mrz.Mrz)
