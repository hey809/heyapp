"""The face cutoff on an ID check.

8 Dec 2026 the owner chose zero impostors (REVIEW_ID 0.38: of 3000 LFW different-person pairs the highest scored
0.378). Day 4 the owner reversed that: "don't be too strict on the face in the ID, because most of us won't look
similar to our ID photo; just check it lightly". The ID check now uses one floor, face.ID_FACE_FLOOR
(VERIFY_ID_FACE_FLOOR, default 0.30): on LFW 99.2% of same-person pairs reach it and 0.67% (20 of 3000)
different-person pairs do. The name and the birth date are the strict checks (app/verify/decide.py).
"""
from app.config import settings
from app.verify import decide, face


def test_the_floor_is_light_but_still_rejects_clearly_different_people():
    assert face.ID_FACE_FLOOR == settings.verify_id_face_floor == 0.30
    # LFW different-person scores: median 0.08, 95th percentile 0.225 (verifytests/results/faces.json)
    assert face.ID_FACE_FLOOR > 0.225
    # and well under what the 8 Dec rule asked for
    assert face.ID_FACE_FLOOR < face.REVIEW_ID < face.MATCH_ID


def test_the_floor_is_what_the_decision_uses(monkeypatch):
    assert decide.band(0.31) == "match" and decide.band(0.29) == "below_review"
    monkeypatch.setattr(face, "ID_FACE_FLOOR", 0.25)
    assert decide.face_floor() == 0.25 and decide.band(0.26) == "match"
