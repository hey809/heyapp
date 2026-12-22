"""Day 4, the owner's report: "don't be too strict on the face in the ID, because most of us won't look similar to our
ID photo; just check it lightly and pass, but make sure the name and DOB are right", and "the face verification nod
your head step is not working properly".

The ID engine runs with the stand-in models of test_verify_72_decide.py (OCR fixture boxes, a chosen face score);
the nod runs through the real guidance (liveness.pose_step) and the real final check (liveness.evaluate) with
made-up frame observations, as test_verify_models.py does. All data is made up."""
from datetime import date

import numpy as np
import pytest
from test_verify_72_decide import PARTIAL_CARD, PARTIAL_PROFILE, apply, boxes, read  # noqa: F401  (fixture)
from test_verify_models import ORDER, _emb, _obs

from app.config import Settings
from app.routers import verify as verify_router
from app.verify import decide, face, liveness
from app.verify.face import FrameObs

# ---- the face on the ID: light ----------------------------------------------------------------------------------

@pytest.mark.parametrize("score", [0.30, 0.32, 0.36, 0.41, 0.6, 0.9])
def test_a_portrait_that_only_loosely_resembles_the_live_face_passes(read, score):
    res = apply(read(boxes("dl_in_tn_straight"), face_score=score), "match")
    assert (res.status, res.reason, res.face_result) == ("verified", None, "match"), res.detail["why"]


@pytest.mark.parametrize("score", [0.29, 0.2, 0.08, -0.1])
def test_a_clearly_different_face_fails(read, score):
    res = apply(read(boxes("dl_in_tn_straight"), face_score=score), "match")
    assert (res.status, res.reason) == ("failed", decide.FACE_REASON), res.detail["why"]
    assert res.face_result == "mismatch" and res.detail["why"]["hard_fail"] == "face_mismatch"


def test_no_face_on_the_card_is_a_retry_that_costs_no_attempt(read):
    res = read(boxes("dl_in_tn_straight"), face_score=None)
    assert (res.status, res.reason) == ("retry", decide.PORTRAIT_REASON)
    assert decide.PORTRAIT_REASON in verify_router.ID_QUALITY_RETRIES  # not one of the five attempts a day


def test_the_face_thresholds_come_from_config(monkeypatch):
    monkeypatch.setenv("VERIFY_ID_FACE_FLOOR", "0.25")
    monkeypatch.setenv("VERIFY_ID_REQUIRE_PORTRAIT", "false")
    monkeypatch.setenv("VERIFY_NOD_MIN", "0.05")
    s = Settings()
    assert (s.verify_id_face_floor, s.verify_id_require_portrait, s.verify_nod_min) == (0.25, False, 0.05)
    monkeypatch.setenv("VERIFY_ID_FACE_FLOOR", "0.01")  # a typo cannot switch the face check off ...
    monkeypatch.setenv("VERIFY_NOD_MIN", "5")  # ... or make the nod impossible
    s = Settings()
    assert s.verify_id_face_floor == 0.15 and s.verify_nod_min == 0.15
    for name in ("VERIFY_ID_FACE_FLOOR", "VERIFY_ID_REQUIRE_PORTRAIT", "VERIFY_NOD_MIN"):
        monkeypatch.delenv(name)
    s = Settings()
    assert (s.verify_id_face_floor, s.verify_id_require_portrait, s.verify_nod_min) == (0.30, True, 0.045)


def test_a_lower_floor_from_config_is_what_decides(read, monkeypatch):
    monkeypatch.setattr(face, "ID_FACE_FLOOR", 0.25)
    assert apply(read(boxes("dl_in_tn_straight"), face_score=0.27), "match").status == "verified"
    assert apply(read(boxes("dl_in_tn_straight"), face_score=0.24), "match").reason == decide.FACE_REASON


# ---- the name: strict -------------------------------------------------------------------------------------------

def test_a_different_name_fails_even_with_a_perfect_face(read):
    res = apply(read(boxes("dl_in_tn_straight"), profile="Zebedee Quux", face_score=0.99), "match")
    assert (res.status, res.reason) == ("failed", decide.NAME_REASON)


def test_a_name_with_a_word_that_is_not_on_the_id_fails_with_its_own_reason(read):
    # "MEERA RAJAN" on the card, "Meera Lakshmi Rajan" in the profile
    res = apply(read(boxes(PARTIAL_CARD), profile=PARTIAL_PROFILE, face_score=0.99), "match")
    assert res.name_match.result == "partial"
    assert (res.status, res.reason) == ("failed", decide.NAME_PARTIAL_REASON)


@pytest.mark.parametrize("profile", ["Arun Prakash K", "arun prakash k", "ARUN  PRAKASH K", "Prakash Arun K", "Arun Prakash",
                                     "Mr. Arun Prakash K"])
def test_what_passes_as_the_same_name(read, profile):
    """Case, spacing, word order, an honorific, and a lone initial that one side leaves out."""
    res = apply(read(boxes("dl_in_tn_straight"), profile=profile, face_score=0.35), "match")
    assert res.name_match.result == "match" and res.status == "verified", (profile, res.detail["why"])


# ---- the birth date: strict -------------------------------------------------------------------------------------

def test_a_different_birth_date_fails_even_when_everything_else_is_perfect(read):
    res = read(boxes("dl_in_tn_straight"), face_score=0.99)
    assert res.dob == date(2005, 6, 15)
    for profile_dob in (date(2005, 6, 16), date(2005, 7, 15), date(2004, 6, 15), date(2005, 6, 14)):
        born = verify_router.dob_match(res, profile_dob)
        d = decide.with_identity(res, born)
        assert (born, d.status, d.reason) == ("mismatch", "failed", decide.DOB_MISMATCH), profile_dob
    assert verify_router.dob_match(res, date(2005, 6, 15)) == "match"
    assert decide.with_identity(res, "match").status == "verified"


def test_day_and_month_swapped_is_a_different_date(read):
    res = read(boxes("dl_in_tn_straight"))
    res.dob = date(2005, 6, 7)  # 7 June on the card, 6 July in the profile
    assert verify_router.dob_match(res, date(2005, 7, 6)) == "mismatch"


def test_the_reasons_say_what_is_wrong_and_keep_what_the_apps_look_for():
    """The apps choose their buttons by these phrases (Android Verify.kt idActions, iOS IdResult.problem)."""
    assert decide.NAME_REASON.lower().startswith("name doesn't match")
    assert decide.NAME_PARTIAL_REASON.lower().startswith("name doesn't match")
    assert decide.DOB_MISMATCH.lower().startswith("date of birth doesn't match")
    assert "date of birth" not in decide.NAME_REASON.lower() + decide.NAME_PARTIAL_REASON.lower()
    assert "name" not in decide.FACE_REASON.lower() + decide.PORTRAIT_REASON.lower()
    for reason in (decide.NAME_REASON, decide.NAME_PARTIAL_REASON, decide.DOB_MISMATCH, decide.FACE_REASON,
                   decide.PORTRAIT_REASON, decide.NAME_UNREAD, decide.DOB_UNREAD, verify_router.DOB_CHANGED,
                   verify_router.NAME_CHANGED):
        assert "\u2014" not in reason and "\u2013" not in reason, reason


# ---- the nod ----------------------------------------------------------------------------------------------------

P0 = 0.58  # the front baseline pitch of _obs()
TURN = 0.47 * np.tan(np.radians(17))
SQUEEZE = float(np.cos(np.radians(17)))


def _to_nod():
    """front x2, left x2, right x2 (ORDER): the session is on the nod after these."""
    return [_obs(0.0, k=0), _obs(0.0, k=1), _obs(TURN, aspect=SQUEEZE, k=2), _obs(TURN, aspect=SQUEEZE, k=3),
            _obs(-TURN, aspect=SQUEEZE, k=4), _obs(-TURN, aspect=SQUEEZE, k=5)]


def _nod(shifts, aspects=None, **kw):
    aspects = aspects or [1.0] * len(shifts)
    return [_obs(0.0, P0 + s, k=100 + i, aspect=a, **kw) if s is not None else _obs(faces=0, k=100 + i)
            for i, (s, a) in enumerate(zip(shifts, aspects))]


def _session(nod_frames):
    st = liveness.new_pose_state()
    kept, kept_steps = [], []
    for i, o in enumerate(_to_nod() + nod_frames):
        if st["done"]:
            break
        step = ORDER[st["i"]]
        r = liveness.pose_step(st, ORDER, o)
        if r["ok"]:
            assert r["hint"] is None
            kept.append(FrameObs(**{**o.__dict__, "digest": f"kept{i}", "embedding": _emb(1, 0.35, i)}))
            kept_steps.append(step)
    return st, kept_steps, kept


def _final(kept_steps, kept, guided=True):
    if kept_steps.count("nod") > liveness.MAX_PER_STEP:  # the apps keep the first and the latest ones
        n = [i for i, s in enumerate(kept_steps) if s == "nod"]
        drop = set(n[1:len(n) - (liveness.MAX_PER_STEP - 1)])
        kept_steps = [s for i, s in enumerate(kept_steps) if i not in drop]
        kept = [o for i, o in enumerate(kept) if i not in drop]
    return liveness.evaluate(ORDER, kept_steps, kept, guided=guided)


NODS = {
    "down then up": [0.0, 0.03, 0.07, 0.08, 0.04, 0.0],
    "up then down (iOS / Android sign does not matter)": [0.0, -0.03, -0.07, -0.08, -0.04, 0.0],
    "small (about 7 degrees)": [0.0, 0.05, 0.02],
    "slow": [0.0, 0.006, 0.012, 0.018, 0.024, 0.03, 0.036, 0.042, 0.048, 0.05, 0.045, 0.04, 0.035, 0.028, 0.02],
    "head settled lower after the turns": [0.04, 0.045, 0.05, 0.1, 0.11, 0.07, 0.05],
    "started already looking down": [0.07, 0.075, 0.02, 0.0],
    "overshoots past the start": [0.0, 0.07, -0.05],
    "big nod (30 degrees, real squeeze)": [0.0, 0.1, 0.22, 0.1, 0.0],
}


@pytest.mark.parametrize("name", list(NODS))
def test_every_kind_of_real_nod_completes_and_passes_the_final_check(name):
    shifts = NODS[name]
    aspects = [1.0 / float(np.cos(np.radians(min(60, abs(s) / liveness.PITCH_PER_DEG)))) for s in shifts]
    st, steps, kept = _session(_nod(shifts, aspects))
    assert st["done"], (name, st)
    assert steps.count("nod") >= 2
    r = _final(steps, kept)
    assert r.status == "passed", (name, r)


def test_noisy_angles_and_missing_frames_do_not_stop_a_nod():
    rng = np.random.default_rng(7)
    shifts = [0.0, None, 0.02, None, None, 0.06, 0.065, None, 0.03, 0.0]
    shifts = [None if s is None else s + float(rng.uniform(-0.008, 0.008)) for s in shifts]
    nod = _nod(shifts)
    nod[2] = _obs(0.0, P0 + 0.02, k=150, issue="More light needed")  # looking down in a dim room: still measured
    nod[6] = _obs(0.0, P0 + 0.066, k=151, issue="Hold still")  # motion blur mid-nod: still measured
    st, steps, kept = _session(nod)
    assert st["done"]
    assert _final(steps, kept).status == "passed"


def test_a_landmark_glitch_is_skipped_not_counted():
    st, _, _ = _session(_nod([0.0, 0.6, 0.0, 0.01]))  # one frame "nodded" 80 degrees and straight back: a glitch
    assert not st["done"] and not st["nod_down"]


def test_a_held_photo_with_jittery_landmarks_never_nods():
    rng = np.random.default_rng(3)
    st, _, _ = _session(_nod([float(rng.uniform(-0.012, 0.012)) for _ in range(300)]))
    assert not st["done"] and not st["nod_down"] and st["i"] == 3


def test_a_tilted_flat_picture_does_not_count_as_a_nod():
    """A photo tilted ~40 degrees: the face looks much shorter (aspect 1.3) while the nose barely moves (0.06)."""
    st, _, _ = _session(_nod([0.0, 0.06, 0.0, 0.06, 0.0], [1.0, 1.3, 1.0, 1.3, 1.0]))
    assert not st["done"] and not st["nod_down"]
    # and straightened from a tilt: two-sided
    st, _, _ = _session(_nod([0.0, -0.06, 0.0], [1.0, 0.75, 1.0]))
    assert not st["done"]


def test_moving_the_phone_instead_of_the_head_is_not_a_nod():
    """Moving, rotating or zooming a flat picture is an affine map: the pitch does not change at all."""
    st, _, _ = _session(_nod([0.0] * 40))
    assert not st["done"] and not st["nod_down"]


def test_the_unguided_final_check_takes_either_direction_and_rejects_no_movement():
    base = _to_nod()
    base = [FrameObs(**{**o.__dict__, "digest": f"u{i}", "embedding": _emb(1, 0.35, i)}) for i, o in enumerate(base)]
    steps = ["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 2
    for nod in ((0.05, 0.0), (-0.05, 0.0), (0.03, -0.02)):
        frames = base + [_obs(0.0, P0 + nod[0], k=60), _obs(0.0, P0 + nod[1], k=61)]
        frames[-2:] = [FrameObs(**{**o.__dict__, "embedding": _emb(1, 0.35, 60 + j)}) for j, o in enumerate(frames[-2:])]
        assert liveness.evaluate(ORDER, steps, frames).status == "passed", nod
    frames = base + [_obs(0.0, P0 + 0.01, k=60), _obs(0.0, P0, k=61)]
    frames[-2:] = [FrameObs(**{**o.__dict__, "embedding": _emb(1, 0.35, 60 + j)}) for j, o in enumerate(frames[-2:])]
    assert liveness.evaluate(ORDER, steps, frames).status == "retry"


def test_a_session_saved_before_day_4_still_continues():
    """A guidance session already in the database has no nod_* keys yet."""
    st = liveness.new_pose_state()
    for o in _to_nod():
        liveness.pose_step(st, ORDER, o)
    for key in ("nod_lo", "nod_hi", "nod_dir", "nod_peak", "nod_rest"):
        st.pop(key)
    for o in _nod([0.0, 0.07, 0.0]):
        liveness.pose_step(st, ORDER, o)
    assert st["done"]
