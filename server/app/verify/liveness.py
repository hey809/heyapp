"""The active liveness challenge, decided from per-frame observations (face.FrameObs) — no pixels here, so the
logic is unit-tested with made-up observations.

Challenge: "front", then "turn_left" and "turn_right" in an order the SERVER picks per session, then "nod".
(The contract first said "blink". YuNet gives eye centres only, not eyelids; a blink lasts ~0.2 s and the client
sends 2-4 stills per step; we have no eyes-closed data to measure a detector on. A blink check we can't measure is
not a check, so it was replaced by a third head movement that the same geometry measures: see VERIFY-CONTRACT.md
"Changes".)

What is checked, in this order:
  1. shape: every step has 1-4 frames, in challenge order;
  2. replay: no two frames are the same file;
  3. the front frames pass the quality gates (one face, big enough, bright enough, sharp enough) and look ahead;
  4. pose: yaw moves >= YAW_TURN towards the asked side in each turn step, pitch moves >= PITCH_NOD in the nod step
     — measured as AFFINE nose coordinates (face.pose), which stay put when a flat photo is tilted or turned —
     and the face must not be "squeezed" the way a strongly tilted flat picture is;
     Since 6.0.1 the app is guided live, frame by frame, by pose_step() (POST /api/verify/face/pose): it only moves
     on when the server saw the pose, and keeps the frames the server accepted;
  5. the same person in every frame (embedding similarity to the front frames);
  6. passive anti-spoof (MiniFASNet) on the front frames, when the model is there.

What this does NOT stop (VERIFICATION.md): a video of the person doing the moves in the asked order, a 3-D mask, a
bent photo, and frames injected by a modified app — the server only sees files."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field

import numpy as np

from ..config import settings
from . import face
from .face import FrameObs

STEPS = ("front", "turn_left", "turn_right", "nod")
MAX_FRAMES = 16
MAX_PER_STEP = 4
# ---- 6.0.1: comfortable thresholds, in "affine nose units" (face.pose). yaw unit ~ 0.47 * tan(turn angle);
# pitch moves ~0.0073 per degree. The live guidance (/face/pose) uses the POSE_* values; the final upload is judged
# with the slightly looser FINAL_* values, so a frame the guidance accepted is never refused for pose afterwards
# (the 720 px frame and its 320 px preview give slightly different landmarks).
POSE_YAW = 0.12        # ~14-15 degrees from the front baseline
POSE_FRONT = 0.10      # "look straight": roughly +-12 degrees (a face's landmarks are never perfectly symmetric)
# Day 4 nod ("the nod your head step is not working properly"). The 6.0.1 rule wanted the head DOWN by 0.06 from the
# front-step baseline and then back to within 0.045 of that same baseline. Three ways that failed real people:
# nodding up first never counted; the baseline was taken before the two turns, and a head that settles a little
# lower or higher afterwards could never get "back"; and a quick nod, sampled 2-4 times a second, rarely had a frame
# inside the narrow "back" window. A big nod was also refused as a "tilted flat photo" (aspect > 1.12 fixed).
# Now: a nod is any THERE-AND-BACK movement of the head in pitch, either direction first:
#   there  the pitch moves POSE_NOD (VERIFY_NOD_MIN, ~6 degrees) away from the lowest / highest pitch seen so far in
#          this step (the front baseline counts as a frame), up or down;
#   back   it then comes back towards where it started by at least NOD_BACK_FRACTION of POSE_NOD (or further).
# Frames with no face, a blocking issue or an implausible jump are skipped and change nothing (missing frames are
# fine). A flat picture tilted to fake a nose shift is caught by not_flat_nod(), which allows the squeeze a real
# nod of that size makes, in both directions.
POSE_NOD = settings.verify_nod_min  # 0.045 by default
NOD_BACK_FRACTION = 0.5
NOD_JUMP_MAX = 0.40    # a pitch shift beyond ~50 degrees in one frame is a landmark glitch, not a nod: skipped
NOD_FLAT_MARGIN, FINAL_NOD_FLAT_MARGIN = 0.10, 0.14  # how much more squeeze than the nod explains (guidance, final)
POSE_NOD_DOWN = POSE_NOD  # 6.0.1 names, kept for older callers
POSE_NOD_BACK = POSE_NOD * NOD_BACK_FRACTION
POSE_WRONG_WAY = 0.06
FRAMES_PER_STEP = 2    # accepted frames that complete "front" and each turn
YAW_TURN = 0.09        # FINAL: ~11 degrees
PITCH_NOD = 0.045      # FINAL (unguided): ~6 degrees peak to peak, either direction
FRONT_YAW_MAX = 0.14   # FINAL
# A FLAT picture can fake a small nose shift only by being tilted a lot, and a tilt squeezes the whole face
# (measured: photos reaching POSE_YAW had a median eye-distance/face-height ratio of 0.68 of the baseline; real
# turned heads 0.91). So a turn only counts if the squeeze fits the turn; a nod only if the face didn't get "shorter".
FLAT_MARGIN, FLAT_NOD_MAX = 0.13, 1.12            # guidance
FINAL_FLAT_MARGIN, FINAL_FLAT_NOD_MAX = 0.17, 1.16  # final
YAW_K, PITCH_PER_DEG = 0.47, 0.0073
MAX_POSE_CALLS = 600
SPOOF_REASON = "We couldn't confirm a live face"
RETRY_ORDER = ("Only one face please", "Move closer", "More light needed", "Hold still")


def not_flat_turn(shift: float, aspect: float, aspect0: float, margin: float) -> bool:
    """Is the face's sideways squeeze plausible for a real head turned this far? (aspect 0 = not measured: yes)"""
    if not aspect or not aspect0 or shift <= 0:
        return True
    return aspect / aspect0 >= float(np.cos(np.arctan(shift / YAW_K))) - margin


def not_flat_nod(shift: float, aspect: float, aspect0: float, margin: float) -> bool:
    """Is the face's up-down squeeze plausible for a real head nodded this far? `shift` is the pitch change from the
    front baseline, `aspect` / `aspect0` the frame's and the baseline's eye distance / eye-to-mouth distance.
    A real nod of angle a foreshortens eye-to-mouth by cos(a), so the aspect grows by about 1 / cos(a); a flat
    picture tilted far enough to fake a small shift grows (or, tilted back, shrinks) far more than its shift explains.
    Two-sided, so starting the step on a tilted picture and straightening it is caught too. (Not measured: yes.)"""
    if not aspect or not aspect0:
        return True
    angle = min(60.0, abs(shift) / PITCH_PER_DEG)
    allowed = 1.0 / float(np.cos(np.radians(angle))) + margin
    return 1.0 / allowed <= aspect / aspect0 <= allowed


def degrees(yaw_shift: float, pitch_shift: float) -> tuple[float, float]:
    """Rough angles for the app's debug overlay: yaw > 0 = towards the person's left, pitch > 0 = down."""
    return round(float(np.degrees(np.arctan(yaw_shift / YAW_K))), 1), round(pitch_shift / PITCH_PER_DEG, 1)


def new_pose_state() -> dict:
    return {"i": 0, "n": 0, "yaw0": None, "pitch0": None, "aspect0": None, "front": [], "nod_down": False, "calls": 0, "done": False,
            "nod_lo": None, "nod_hi": None, "nod_dir": 0, "nod_peak": None, "nod_rest": False}


def pose_step(state: dict, challenges: list[str], o: FrameObs, mirrored: bool = False) -> dict:
    """One guidance frame against the session's current step. Mutates `state`; returns the /face/pose answer
    (without "next"/"done", which the caller fills from the state). Hints are the contract's strings."""
    step = challenges[state["i"]]
    out = {"face": o.n_faces > 0, "ok": False, "progress": 0.0, "hint": None, "yaw": 0.0, "pitch": 0.0}
    if o.n_faces == 0:
        out["hint"] = "Bring your face into the oval"
        out["progress"] = _progress(state, step)
        return out
    have_base = state["yaw0"] is not None
    yaw_shift = (o.yaw - state["yaw0"]) if have_base else o.yaw
    pitch_shift = (o.pitch - state["pitch0"]) if have_base else 0.0
    sign = -1.0 if mirrored else 1.0
    out["yaw"], out["pitch"] = degrees(sign * yaw_shift, pitch_shift)
    blocking = {"Only one face please", "Move closer", "More light needed"} | ({"Hold still"} if step == "front" else set())
    if step == "nod":  # looking down darkens the face and blurs it: only what makes the landmarks useless blocks
        blocking = {"Only one face please", "Move closer"}
    if o.issue in blocking:
        out["hint"] = o.issue
    elif step == "front":
        if abs(o.yaw) > POSE_FRONT:
            out["hint"] = "Look straight"
        else:
            state["front"].append([o.yaw, o.pitch, o.aspect])
            state["n"] += 1
            out["ok"] = True
            if state["n"] >= FRAMES_PER_STEP:
                f = np.array(state["front"])
                state["yaw0"], state["pitch0"], state["aspect0"] = (float(v) for v in np.median(f, axis=0))
    elif step in ("turn_left", "turn_right"):
        shift = sign * yaw_shift * (1.0 if step == "turn_left" else -1.0)
        if shift >= POSE_YAW and not_flat_turn(shift, o.aspect, state["aspect0"], FLAT_MARGIN):
            state["n"] += 1
            out["ok"] = True
        elif shift <= -POSE_WRONG_WAY:
            out["hint"] = "Turn the other way"
        else:
            out["hint"] = "Turn a little more" if shift < POSE_YAW else "Hold still"
    else:
        _nod_step(state, o, pitch_shift, out)
    out["progress"] = _progress(state, step)
    if out["progress"] >= 1.0:
        state["i"] += 1
        state["n"] = 0
        state["done"] = state["i"] >= len(challenges)
    return out


def _nod_step(state: dict, o: FrameObs, pitch_shift: float, out: dict) -> None:
    """One guidance frame of the nod: there (POSE_NOD either way from the lowest / highest pitch seen) and back
    (NOD_BACK_FRACTION of POSE_NOD towards where it started). Sets out["ok"] / out["hint"]; mutates the state.
    ok frames, which the app keeps for the final upload: the first usable frame of the step (the rest position),
    the frame that completes "there" and the frame that completes "back"."""
    if abs(pitch_shift) > NOD_JUMP_MAX:  # a landmark glitch: skip the frame, keep the progress
        out["hint"] = "Look straight"
        return
    if not not_flat_nod(pitch_shift, o.aspect, state.get("aspect0") or 0.0, NOD_FLAT_MARGIN):
        out["hint"] = "Hold still"  # squeezed more than a real nod explains: a tilted picture, or too far to measure
        return
    p = float(pitch_shift)
    lo = 0.0 if state.get("nod_lo") is None else float(state["nod_lo"])  # the front baseline counts as a frame
    hi = 0.0 if state.get("nod_hi") is None else float(state["nod_hi"])
    direction = int(state.get("nod_dir") or 0)
    if direction == 0:
        if p - lo >= POSE_NOD or hi - p >= POSE_NOD:
            state["nod_dir"] = 1 if p - lo >= POSE_NOD else -1
            state["nod_peak"], state["nod_down"] = p, True
            out["ok"] = True
        else:
            out["hint"] = "Nod down, then up"
            if not state.get("nod_rest"):  # the rest position: kept, so the final check sees the whole movement
                state["nod_rest"] = True
                out["ok"], out["hint"] = True, None
        state["nod_lo"], state["nod_hi"] = min(lo, p), max(hi, p)
        return
    peak = float(state["nod_peak"])
    if direction * (p - peak) > 0:  # still going the same way: the turning point is further out
        state["nod_peak"] = peak = p
    if direction * (peak - p) >= POSE_NOD * NOD_BACK_FRACTION:
        state["n"] = FRAMES_PER_STEP
        out["ok"] = True
    else:
        out["hint"] = "Look straight"


def _progress(state: dict, step: str) -> float:
    if step == "nod":
        return 1.0 if state["n"] >= FRAMES_PER_STEP else (0.5 if state["nod_down"] else 0.0)
    return min(1.0, state["n"] / FRAMES_PER_STEP)


def new_challenges() -> list[str]:
    turns = ["turn_left", "turn_right"]
    if secrets.randbelow(2):
        turns.reverse()
    return ["front", *turns, "nod"]


@dataclass
class Liveness:
    status: str  # passed | failed | retry
    reason: str | None
    liveness: float
    quality: float
    template: np.ndarray | None = field(default=None, repr=False)  # mean embedding of the good front frames
    detail: dict = field(default_factory=dict)


def _retry(reason: str, quality: float = 0.0, **detail) -> Liveness:
    return Liveness("retry", reason, 0.0, round(quality, 3), detail=detail)


# final check of a session the guidance completed. "nod": half the guidance amplitude; "flat_nod": the squeeze margin.
GUIDED = {"yaw": 0.06, "nod": round(POSE_NOD / 2, 4), "front": 0.18, "flat": 0.25, "flat_nod": 0.20}


def evaluate(challenges: list[str], steps: list[str], obs: list[FrameObs], mirrored: bool = False, guided: bool = False) -> Liveness:
    """`steps[i]` is the step frame i was taken for (the client's `meta`); `obs[i]` what we saw in it.
    guided=True: the server itself watched this session's poses live (/face/pose ran to "done"). The pose limits
    are then halved — enough to make sure these ARE frames of such movements, in the asked order, without ever
    refusing a frame the guidance accepted over a rounding difference. Replay, same-person and passive checks are
    unchanged."""
    yaw_min, nod_min, front_max, flat_margin, flat_nod = (
        (GUIDED["yaw"], GUIDED["nod"], GUIDED["front"], GUIDED["flat"], GUIDED["flat_nod"]) if guided
        else (YAW_TURN, PITCH_NOD, FRONT_YAW_MAX, FINAL_FLAT_MARGIN, FINAL_NOD_FLAT_MARGIN))
    if len(steps) != len(obs) or not obs or len(obs) > MAX_FRAMES:
        return _retry("Follow the prompts")
    order = {s: i for i, s in enumerate(challenges)}
    if any(s not in order for s in steps) or [order[s] for s in steps] != sorted(order[s] for s in steps):
        return _retry("Follow the prompts")
    by_step = {s: [o for st, o in zip(steps, obs) if st == s] for s in challenges}
    if any(not 1 <= len(v) <= MAX_PER_STEP for v in by_step.values()):
        return _retry("Follow the prompts")

    digests = [o.digest for o in obs if o.digest]
    if len(set(digests)) != len(digests):
        return Liveness("failed", SPOOF_REASON, 0.0, 0.0, detail={"why": "identical frames"})

    front = by_step["front"]
    quality = float(np.mean([o.quality for o in front]))
    issues = [o.issue for o in front if o.issue]
    if guided:  # the guidance already held these frames to the gates; only what makes a template unusable still blocks
        issues = [i for i in issues if i in ("Move closer", "More light needed")]
    if issues:
        return _retry(next(r for r in RETRY_ORDER if r in issues), quality)
    for o in obs:
        if o.n_faces == 0 or o.embedding is None:
            return _retry("Follow the prompts", quality, why="no face in a frame")
        if o.issue == "Only one face please" and not guided:
            return _retry(o.issue, quality)

    yaw0 = float(np.median([o.yaw for o in front]))
    pitch0 = float(np.median([o.pitch for o in front]))
    if abs(yaw0) > front_max:
        return _retry("Follow the prompts", quality, why="front frames not frontal")
    aspect0 = float(np.median([o.aspect for o in front])) or 1.0
    sign = -1.0 if mirrored else 1.0

    def turn(o, direction):  # the shift towards the asked side, or 0 when the frame looks like a tilted flat picture
        shift = direction * sign * (o.yaw - yaw0)
        return shift if not_flat_turn(shift, o.aspect, aspect0, flat_margin) else 0.0

    left = max(turn(o, 1.0) for o in by_step["turn_left"])
    right = max(turn(o, -1.0) for o in by_step["turn_right"])
    # day 4: the nod is the PEAK-TO-PEAK pitch range over the front baseline and the nod frames that look like a real
    # head (not_flat_nod), so up-first, down-first and a head that settled a little off the baseline all count
    nod_pitches = [0.0] + [o.pitch - pitch0 for o in by_step["nod"]
                           if abs(o.pitch - pitch0) <= NOD_JUMP_MAX and not_flat_nod(o.pitch - pitch0, o.aspect, aspect0, flat_nod)]
    nod = max(nod_pitches) - min(nod_pitches)
    detail = {"turn_left": round(left, 3), "turn_right": round(right, 3), "nod": round(nod, 3)}
    pose_score = float(min(1.0, max(0.0, min(left / yaw_min, right / yaw_min, nod / nod_min)) / 1.5))
    if left < yaw_min or right < yaw_min or nod < nod_min:
        return Liveness("retry", "Follow the prompts", round(min(pose_score, 0.49), 3), round(quality, 3), detail=detail)

    template = face.mean_embedding([o.embedding for o in front])
    sims = [face.cosine(template, o.embedding) for o in obs]
    detail["min_same_person"] = round(min(sims), 3)
    if min(sims) < face.SAME_PERSON_FRAMES:
        return Liveness("failed", SPOOF_REASON, 0.0, round(quality, 3), detail=detail | {"why": "different faces"})

    reals = [o.real for o in front if o.real is not None]
    live = pose_score
    if reals:
        real = float(np.mean(reals))
        detail["passive_real"] = round(real, 3)
        live = 0.5 * pose_score + 0.5 * real
        if real < face.SPOOF_MIN_REAL:
            return Liveness("failed", SPOOF_REASON, round(min(live, 0.49), 3), round(quality, 3), detail=detail | {"why": "passive anti-spoof"})
    return Liveness("passed", None, round(max(live, 0.5), 3), round(quality, 3), template=template, detail=detail)
