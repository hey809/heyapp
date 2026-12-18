"""7.1 positional ID reading on many layouts. Every fixture is a list of OCR boxes of a MADE-UP card (invented person,
invented numbers) with the answers it must give under "expect". The same answers must come out when the photo is
tilted either way (the boxes are turned 3 and 6 degrees, as RapidOCR would report them: upright bounding boxes of
the tilted text)."""
import json
import math
import re
from datetime import date
from pathlib import Path

import pytest

from app.verify import national_id
from app.verify.ocr import Line

FIX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 3)
MADE_UP = sorted(p.stem for p in FIX.glob("*.json") if "expect" in json.loads(p.read_text()))
ANGLES = (-6.0, -3.0, 3.0, 6.0)


def fixture(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text())


def lines(data: dict, angle: float = 0.0) -> list[Line]:
    w, h = data["size"]
    a = math.radians(angle)
    out = []
    for t, x0, y0, x1, y1 in data["lines"]:
        xs, ys = [], []
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):  # the text box turned about the middle of the photo
            dx, dy = x - w / 2, y - h / 2
            xs.append(w / 2 + dx * math.cos(a) - dy * math.sin(a))
            ys.append(h / 2 + dx * math.sin(a) + dy * math.cos(a))
        out.append(Line(text=t, score=0.9, x0=min(xs), y0=min(ys), x1=max(xs), y1=max(ys), parts=(t,)))
    return out


def read(name: str, angle: float = 0.0):
    data = fixture(name)
    return data, national_id.extract_lines(lines(data, angle), today=TODAY, profile_name=data["profile"])


def answers(card) -> dict:
    return {"name": re.sub(r"[^a-z]", "", (card.name or "").lower()), "match": card.match.result if card.match else None,
            "dob": card.dob.isoformat() if card.dob else None, "issue": card.issue_date.isoformat() if card.issue_date else None,
            "expiry": card.expiry.isoformat() if card.expiry else None, "state": card.expiry_state, "review": card.contradiction,
            "number": card.number}


def test_there_are_at_least_twelve_made_up_layouts():
    assert len(MADE_UP) >= 12 and "dl_in_tn_tilted" not in MADE_UP


@pytest.mark.parametrize("name", MADE_UP)
def test_layout_gives_name_dob_issue_expiry_and_state(name):
    data, card = read(name)
    want = data["expect"]
    got = answers(card)
    assert got["name"] == want["name"] and got["match"] == "match"
    assert got["dob"] == want["dob"]
    assert got["issue"] == want["issue"]
    assert got["expiry"] == want["expiry"]
    assert got["state"] == want["state"]
    assert got["review"] is want["review"]
    if want.get("not_name"):
        assert want["not_name"] not in got["name"]


@pytest.mark.parametrize("name", MADE_UP)
def test_layout_document_number_is_read(name):
    data, card = read(name)
    assert card.number == data["expect"]["number"]


@pytest.mark.parametrize("name", MADE_UP)
@pytest.mark.parametrize("angle", ANGLES)
def test_tilting_the_photo_changes_nothing(name, angle):
    _, straight = read(name)
    _, tilted = read(name, angle)
    assert answers(tilted) == answers(straight)


@pytest.mark.parametrize("angle", ANGLES)
def test_text_angle_is_estimated_from_the_boxes(angle):
    data = fixture("dl_in_tn_straight")
    assert abs(national_id.text_angle(lines(data))) < 0.6
    assert abs(national_id.text_angle(lines(data, angle)) - angle) < 1.0


def test_real_tilted_photo_angle_is_about_minus_five_degrees():
    data = json.loads((FIX / "dl_in_tn_tilted.json").read_text())
    assert -6.5 < national_id.text_angle(lines(data)) < -3.5


def test_real_tilted_licence_number_and_untouched_empty_cell():
    data = json.loads((FIX / "dl_in_tn_tilted.json").read_text())
    card = national_id.extract_lines(lines(data), today=TODAY, profile_name="Arun Prakash K")
    assert card.number == "TN99Z20240009999"
    assert card.contradiction is False and card.doc_hint == "driving_licence"


def test_the_fathers_name_alone_is_reported_as_a_relative():
    data = fixture("dl_in_tn_straight")
    card = national_id.extract_lines(lines(data), today=TODAY, profile_name="Suresh Mohan")
    assert card.name is None and card.relative_only is True


def test_expired_only_from_a_labelled_validity_date():
    # a card with nothing but an old issue date and a birth date is never "expired"
    box = [Line("Date of Issue", 0.9, 100, 100, 260, 126), Line("01-02-2003", 0.9, 100, 132, 260, 160),
           Line("Date of Birth", 0.9, 100, 200, 260, 226), Line("03-04-1980", 0.9, 100, 232, 260, 260)]
    card = national_id.extract_lines(box, today=TODAY, profile_name="Someone")
    assert (card.expiry, card.expiry_state, card.contradiction) == (None, "unknown", False)
    assert card.issue_date == date(2003, 2, 1) and card.dob == date(1980, 4, 3)


def test_a_child_or_impossible_birth_date_is_a_contradiction():
    for dob in ("03-04-2020", "03-04-1890"):
        box = [Line("Date of Birth", 0.9, 100, 200, 260, 226), Line(dob, 0.9, 100, 232, 260, 260),
               Line("Valid Till", 0.9, 400, 200, 520, 226), Line("03-04-2030", 0.9, 400, 232, 560, 260)]
        card = national_id.extract_lines(box, today=TODAY, profile_name="Someone")
        assert card.contradiction is True and card.expiry_state == "unknown"


def test_year_of_birth_only():
    box = [Line("Year of Birth : 1990", 0.9, 100, 200, 400, 226)]
    card = national_id.extract_lines(box, today=TODAY, profile_name="Someone")
    assert card.dob is None and card.dob_year == 1990


def test_card_repr_never_shows_the_number():
    data = fixture("pan_in")
    card = national_id.extract_lines(lines(data), today=TODAY, profile_name="Priya Nair")
    assert "ABCPK1234F" not in repr(card)


# (Not here: "Pin" and "Valid" — the 6.0.2 name cleaner removes those printed words from any name; VERIFICATION.md §5.)
@pytest.mark.parametrize("holder,profile", [("SON HEUNG MIN", "Son Heung Min"), ("REST ADAMS", "Rest Adams"),
                                            ("BORN ANDERSSON", "Born Andersson"), ("END NAKATA", "End Nakata")])
def test_a_name_that_starts_like_a_label_is_still_a_name(holder, profile):
    box = [Line("Name", 0.9, 100, 100, 170, 126), Line(holder, 0.9, 100, 132, 400, 162),
           Line("Father's Name", 0.9, 100, 200, 280, 226), Line("OLD PERSON", 0.9, 100, 232, 330, 262)]
    card = national_id.extract_lines(box, today=TODAY, profile_name=profile)
    assert card.name == holder and card.match.result == "match" and card.relative_only is False


def test_short_labels_still_work_with_a_colon_or_a_date():
    box = [Line("Son of: OLD PERSON", 0.9, 100, 100, 400, 126), Line("Wife: SOME ONE", 0.9, 100, 140, 400, 166),
           Line("Valid 01-01-2030", 0.9, 100, 180, 400, 206), Line("Born 02-03-1990", 0.9, 100, 220, 400, 246),
           Line("Name: REAL PERSONA", 0.9, 100, 260, 400, 286)]
    card = national_id.extract_lines(box, today=TODAY, profile_name="Real Persona")
    assert card.name == "REAL PERSONA" and card.expiry == date(2030, 1, 1) and card.dob == date(1990, 3, 2)
    assert national_id.extract_lines(box, today=TODAY, profile_name="Old Person").relative_only is True
    assert national_id.extract_lines(box, today=TODAY, profile_name="Some One").relative_only is True
