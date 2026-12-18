"""The owner chose zero impostors over a slightly easier pass (8 Dec 2026).

An ID portrait that scores below REVIEW_ID is a mismatch, so the cutoff is what an impostor must beat.
Measured on LFW: of 3000 different-person pairs, 20 scored above 0.30 and the highest of all was 0.378.
At 0.38 nothing in that set gets through; genuine acceptance falls from about 99.2% to about 98.3%.
"""
from app.verify import face


def test_no_different_person_pair_measured_on_lfw_can_reach_the_cutoff():
    assert face.REVIEW_ID > 0.378


def test_the_cutoff_still_leaves_room_below_a_confident_match():
    # Between REVIEW_ID and MATCH_ID a person decides; collapsing that band would send genuine users straight out.
    assert face.REVIEW_ID < face.MATCH_ID
