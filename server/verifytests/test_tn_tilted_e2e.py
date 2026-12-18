"""7.1 end to end with the REAL models (slow; not part of `pytest tests`):

    python -m pytest -q verifytests/test_tn_tilted_e2e.py -p no:cacheprovider        (or: python verifytests/test_tn_tilted_e2e.py)

A Tamil-Nadu-style licence is DRAWN here (made-up person, made-up number; the dates printed as a table, the transport
validity cell empty), turned 4 degrees either way like a hand-held photo — once cut to the card frame as the apps
send it (the text is then tilted when read) and once lying on a table (the outline is found and straightened) — and goes through the actual RapidOCR model,
national_id.extract_lines and the whole ID check pipeline.run_id. The 7.0 server answered "This ID has expired" for
exactly this layout. If the LFW face set is on this machine (verifytests/README / VERIFICATION.md §8; never shipped)
the card carries a face photo and the enrolled template comes from ANOTHER photo of the same person; without it the
card has no portrait at all. Since 7.2 (VERIFY-CONTRACT.md §7.2 A.4) both must end "verified" — a portrait the
detector cannot find is not a reason to make a person look at a card whose every other signal is strong — and
neither may ever end "expired".
Nothing is written to disk except the numbers in results/tn_tilted_71.json."""

import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common  # noqa: E402, F401
import numpy as np  # noqa: E402
import pytest  # noqa: E402
import synth  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app.verify import face, national_id, ocr, pipeline, store  # noqa: E402

TODAY = date(2026, 12, 3)
PROFILE, FATHER, NUMBER = "Arun Prakash K", "SURESH MOHAN", "TN99Z20240009999"
LFW = Path(os.environ.get("LFW_DIR", "/home/claude/lfw/img"))
ANGLES = (-4.0, 0.0, 4.0)
_results: dict = {}


def _faces() -> tuple[Image.Image, np.ndarray] | None:
    """(portrait for the card, template enrolled from another photo of the same person) from LFW, if it is here."""
    if not LFW.is_dir():
        return None
    for person in sorted(p for p in LFW.iterdir() if p.is_dir()):
        photos = sorted(person.glob("*.jpg"))
        if len(photos) < 2:
            continue
        emb, _ = face.best_face_embedding(np.asarray(Image.open(photos[1]).convert("RGB"))[:, :, ::-1].copy())
        own, _ = face.best_face_embedding(np.asarray(Image.open(photos[0]).convert("RGB"))[:, :, ::-1].copy())
        if emb is not None and own is not None and face.cosine(emb, own) >= 0.5:
            return Image.open(photos[0]).convert("RGB"), emb
    return None


def draw_card(portrait: Image.Image | None) -> Image.Image:
    im = Image.new("RGB", (1280, 800), (232, 238, 244))
    d = ImageDraw.Draw(im)
    big, mid, small = synth.font(synth.SANS, 34), synth.font(synth.SANS, 27), synth.font(synth.SANS, 22)
    ink, grey = (20, 24, 40), (70, 76, 96)
    d.text((330, 28), "Indian Union Driving Licence", font=big, fill=(30, 40, 110))
    d.text((330, 78), "Issued by Government Of Tamil Nadu", font=mid, fill=(30, 40, 110))
    d.text((1190, 30), "TN", font=mid, fill=ink)
    d.text((440, 140), NUMBER, font=big, fill=ink)
    for x, label in ((440, "Issue Date"), (650, "Validity (NT)"), (870, "Validity (TR)")):  # the table of dates: labels ...
        d.text((x, 216), label, font=small, fill=grey)
    d.text((440, 252), "08-07-2024", font=mid, fill=ink)  # ... and their values underneath; the (TR) cell is EMPTY
    d.text((650, 252), "21-03-2046", font=mid, fill=ink)
    if portrait is not None:
        im.paste(portrait.resize((250, 250)), (60, 150))
    d.text((1040, 330), "Holder's Signature", font=small, fill=grey)
    d.text((60, 440), "Name:", font=small, fill=grey)
    d.text((60, 470), "ARUN PRAKASH K", font=mid, fill=ink)
    d.text((60, 518), "Date of Birth: 15-06-2005", font=mid, fill=ink)
    d.text((640, 518), "Blood Group: O+", font=mid, fill=ink)
    d.text((960, 518), "Organ Donor: N", font=mid, fill=ink)
    d.text((60, 572), "Son/Daughter/Wife of:", font=small, fill=grey)
    d.text((60, 602), FATHER, font=mid, fill=ink)
    d.text((60, 652), "Address:", font=small, fill=grey)
    d.text((60, 682), "9/999 NORTH STREET EXAMPLEPURAM", font=mid, fill=ink)
    d.text((60, 718), "Sampletown Exampletaluk Testdistrict 600000", font=mid, fill=ink)
    return im


def photo(card: Image.Image, angle: float, table: bool) -> Image.Image:
    """The card turned by `angle` degrees (PIL turns anticlockwise for positive angles, hence the minus).
    table=True: lying on a dark table — the server finds the card's outline and straightens it before reading.
    table=False: as the apps send it, cut to the on-screen card frame — no outline to find, so the TEXT is tilted when
    it is read and the boxes have to be turned upright by national_id (the case of the real bug)."""
    back = (58, 52, 47) if table else (226, 232, 238)
    canvas = Image.new("RGB", (card.width + (200 if table else 90), card.height + (260 if table else 150)), back)
    canvas.paste(card, ((canvas.width - card.width) // 2, (canvas.height - card.height) // 2))
    return canvas.rotate(-angle, resample=Image.BICUBIC, fillcolor=back)


@pytest.fixture(scope="module")
def people():
    return _faces()


@pytest.mark.parametrize("table", [False, True], ids=["cut-to-frame", "on-a-table"])
@pytest.mark.parametrize("angle", ANGLES)
def test_tilted_tn_licence_through_real_ocr_and_the_whole_id_check(angle, table, people):
    pytest.importorskip("rapidocr_onnxruntime")
    portrait, template = people if people else (None, np.ones(128, np.float32) / np.sqrt(128))
    shot = photo(draw_card(portrait), angle, table)
    arr = np.asarray(shot)[:, :, ::-1].copy()

    # 1. the reading itself: real OCR boxes -> positional extraction
    card_img, outline_found, _ = ocr.crop_card(arr)
    assert outline_found is table
    boxes, _ = ocr.read_boxes(card_img)
    card = national_id.extract_lines(boxes, TODAY, PROFILE)
    if not table:  # the text really is tilted here, and the estimate has to see it
        assert abs(card.angle - angle) < 1.5, (card.angle, angle)
    seen = {"straightened_by_outline": outline_found, "angle_estimated": card.angle, "boxes": len(boxes), "expiry": str(card.expiry), "issue": str(card.issue_date), "dob": str(card.dob),
            "expiry_state": card.expiry_state, "name": card.name, "name_match": card.match.result if card.match else None,
            "number_read": card.number == NUMBER}
    assert card.expiry == date(2046, 3, 21) and card.expiry_state == "valid", (seen, [b.text for b in boxes])
    assert card.issue_date == date(2024, 7, 8) and card.dob == date(2005, 6, 15), (seen, [b.text for b in boxes])
    assert card.match.result == "match" and "suresh" not in card.name.lower() and card.contradiction is False, seen

    # 2. the whole ID check
    res = pipeline.run_id(synth.jpeg_bytes(shot, 92), None, "auto", PROFILE, template, TODAY)
    seen |= {"status": res.status, "reason": res.reason, "doc_type": res.doc_type, "country": res.country, "face": res.face_result,
             "face_score": res.face_score, "seconds": res.detail.get("seconds"), "with_portrait": portrait is not None,
             "fingerprint_ok": res.doc_fingerprint == store.fingerprint("driving_licence", "IND", NUMBER)}
    _results[f"{'on a table' if table else 'cut to frame'}, {angle:+.0f} deg"] = seen
    assert res.reason != "This ID has expired" and res.expiry_state == "valid", seen
    assert res.dob == date(2005, 6, 15) and res.issue_date == date(2024, 7, 8) and res.expiry == date(2046, 3, 21), seen
    assert res.name_match.result == "match" and res.doc_type == "driving_licence", seen
    assert (res.status, res.reason) == ("verified", None), seen
    assert res.face_result == ("match" if portrait is not None else "no_face"), seen
    assert res.detail["why"]["total"] >= res.detail["why"]["verify_at"], res.detail["why"]
    # the father with the son's licence is still refused
    res = pipeline.run_id(synth.jpeg_bytes(shot, 92), None, "auto", "Suresh Mohan", template, TODAY)
    assert (res.status, res.reason) == ("failed", pipeline.RELATIVE_REASON), res


def test_write_results():
    if _results:
        (_common.RESULTS / "tn_tilted_71.json").write_text(json.dumps({"today": str(TODAY), "cases": _results}, indent=1))


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", __file__, "-p", "no:cacheprovider"]))
