"""ID cards are read by POSITION: a value belongs to the label above or beside it, never to a neighbour's label.
Fixtures are OCR boxes of real layouts with made-up personal details."""
import json
from datetime import date
from pathlib import Path

from app.verify import national_id
from app.verify.ocr import Line

FIX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 3)


def load(name: str) -> list[Line]:
    data = json.loads((FIX / name).read_text())
    return [Line(text=t, score=0.9, x0=x0, y0=y0, x1=x1, y1=y1, parts=(t,)) for t, x0, y0, x1, y1 in data["lines"]]


def test_tilted_tn_licence_is_valid_until_its_nt_validity_date():
    card = national_id.extract_lines(load("dl_in_tn_tilted.json"), today=TODAY, profile_name="Arun Prakash K")
    assert card.expiry == date(2046, 3, 21)
    assert card.expiry_state == "valid"


def test_tilted_tn_licence_issue_date_is_not_the_expiry():
    card = national_id.extract_lines(load("dl_in_tn_tilted.json"), today=TODAY, profile_name="Arun Prakash K")
    assert card.issue_date == date(2024, 7, 8)


def test_tilted_tn_licence_date_of_birth_is_read():
    card = national_id.extract_lines(load("dl_in_tn_tilted.json"), today=TODAY, profile_name="Arun Prakash K")
    assert card.dob == date(2005, 6, 15)


def test_tilted_tn_licence_holder_is_not_the_father():
    card = national_id.extract_lines(load("dl_in_tn_tilted.json"), today=TODAY, profile_name="Arun Prakash K")
    assert card.match.result == "match"
    assert "suresh" not in (card.name or "").lower()
