"""Liveness: does the active challenge accept real head movement and refuse flat photos?

    python verifytests/eval_liveness.py <lfw image dir>

We have no consented live video, so this is a PROXY built from LFW (not shipped): for people with many photos, a
"session" is assembled from different real photos of the same person — two looking ahead, two turned to their left,
two to their right. That is real 3-D pose change of a real person, but it is harder than a live session in two ways
(photos taken on different days; press photos instead of a phone camera, which the passive anti-spoof model was not
trained on) and easier in one (each photo was picked to satisfy the pose). Read the "genuine" numbers as a sanity
check of the logic, not as the pass rate real users will see.
THE NOD IS NOT COVERED BY REAL DATA: press photos hardly ever show a head tipped 15 degrees (the script reports how
far pitch varies per person). In the proxy sessions the two "nod" frames are real photos whose pitch value is
overwritten with a passing one — so the proxy says nothing about how easily a real nod reaches the threshold.

Attacks (these are what the check is for):
  A  the same still, byte-identical, in every frame
  B  the same still "re-photographed" per frame: noise, brightness, 1-3 px shift, new JPEG
  C  a flat photo TILTED for each step (perspective-correct warps, 35 and 50 degrees, both directions, the attacker
     keeps whichever works best)
  D  a real session answered in the wrong left/right order (a replay of an earlier session)
  E  front frames of one person, movement frames of another
Frames are 720 px like the apps send. Writes verifytests/results/liveness.json."""

import glob
import json
import os
import random
import sys
import time
from collections import Counter

import _common  # noqa: F401
import cv2
import numpy as np

from app.verify import face, liveness, pipeline

lfw = sys.argv[1]
rng = random.Random(60)
nprng = np.random.default_rng(60)


def frame(img):
    return cv2.resize(img, (720, 720), interpolation=cv2.INTER_CUBIC)


def jpeg(img, q=88):
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()


def tilt(img, deg, yaw_axis):
    H, W = img.shape[:2]
    ang, foc = np.deg2rad(deg), 1.6 * W
    pts = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    out = []
    for px, py in pts:
        X, Y, Z = px - W / 2, py - H / 2, 0.0
        if yaw_axis:
            X, Z = X * np.cos(ang), X * np.sin(ang)
        else:
            Y, Z = Y * np.cos(ang), Y * np.sin(ang)
        out.append([foc * X / (foc + Z) + W / 2, foc * Y / (foc + Z) + H / 2])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(pts, np.float32(out)), (W, H), borderValue=(120, 120, 120))


def pose_only(obs):
    return [face.FrameObs(**{**o.__dict__, "real": None}) for o in obs]


people = {}
for d in sorted(glob.glob(f"{lfw}/*")):
    files = sorted(glob.glob(d + "/*.jpg"))
    if len(files) >= 24:
        people[os.path.basename(d)] = files
print(len(people), "people with >= 24 photos")

# ---- observations of every photo, once -----------------------------------------------------------------------
obs, imgs = {}, {}
t0 = time.perf_counter()
for name, files in people.items():
    for p in files:
        im = cv2.imread(p)
        if im is None:
            continue
        im = frame(im)
        data = jpeg(im)
        obs[p] = face.analyse(face.decode_image(data, 720), spoof=True, data=data)
per_frame = (time.perf_counter() - t0) / max(1, len(obs))
print(len(obs), "photos analysed,", round(per_frame * 1000, 1), "ms per 720 px frame (detect + align + embed + passive)")

STEPS = ["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 2
ORDER = ["front", "turn_left", "turn_right", "nod"]
sessions = []
for name, files in people.items():
    ok = [p for p in files if p in obs and obs[p].issue is None]
    fronts = [p for p in ok if abs(obs[p].yaw) < 0.08]
    for _ in range(12):
        if len(fronts) < 2:
            break
        f = rng.sample(fronts, 2)
        y0, p0 = np.median([obs[q].yaw for q in f]), np.median([obs[q].pitch for q in f])
        left = [p for p in ok if obs[p].yaw - y0 >= liveness.YAW_TURN + 0.02 and p not in f]
        right = [p for p in ok if y0 - obs[p].yaw >= liveness.YAW_TURN + 0.02 and p not in f]
        nod = [p for p in ok if p not in f and abs(obs[p].yaw - y0) < 0.15]
        if len(left) >= 2 and len(right) >= 2 and len(nod) >= 2:
            sessions.append((name, f + rng.sample(left, 2) + rng.sample(right, 2) + rng.sample(nod, 2)))
print(len(sessions), "genuine proxy sessions from", len({s[0] for s in sessions}), "people")

res = {"note": "LFW proxy, see the module text", "frames_px": 720}

spread = [float(np.ptp([obs[p].pitch for p in files if p in obs and obs[p].issue is None and abs(obs[p].yaw) < 0.15])) for files in people.values()]
res["pitch_range_per_person_in_press_photos"] = {"people": len(spread), "median": round(float(np.median(spread)), 3), "max": round(max(spread), 3),
                                                  "threshold_PITCH_NOD": liveness.PITCH_NOD}


def session_obs(ps):
    """Real observations; the two nod frames get a passing pitch written in (see the module text)."""
    o = [obs[p] for p in ps]
    p0 = float(np.median([x.pitch for x in o[:2]]))
    return o[:6] + [face.FrameObs(**{**x.__dict__, "pitch": p0 + liveness.PITCH_NOD + 0.03}) for x in o[6:]]


gen, gen_pose, gen_why = Counter(), Counter(), Counter()
for name, ps in sessions:
    o = session_obs(ps)
    r = liveness.evaluate(ORDER, STEPS, o)
    gen[r.status] += 1
    gen_why[(r.status, r.reason, r.detail.get("why"))] += 1
    gen_pose[liveness.evaluate(ORDER, STEPS, pose_only(o)).status] += 1
res["genuine_proxy"] = {"sessions": len(sessions), "people": len({s[0] for s in sessions}), "as_deployed": dict(gen),
                        "without_passive_model": dict(gen_pose), "reasons": {str(k): v for k, v in gen_why.items()}}

# D: wrong order
wrong = Counter(liveness.evaluate(["front", "turn_right", "turn_left", "nod"], ["front"] * 2 + ["turn_right"] * 2 + ["turn_left"] * 2 + ["nod"] * 2,
                                  session_obs(ps)).status for _, ps in sessions)
res["attack_D_wrong_order"] = {"n": len(sessions), "outcomes": dict(wrong), "accepted": wrong.get("passed", 0)}

# E: mixed identities
mixed = Counter()
for i, (name, ps) in enumerate(sessions):
    other = next((s for s in sessions[i + 1:] + sessions[:i] if s[0] != name), None)
    if other:
        mixed[liveness.evaluate(ORDER, STEPS, pose_only(session_obs(ps)[:2] + session_obs(other[1])[2:])).status] += 1
res["attack_E_two_people"] = {"n": sum(mixed.values()), "outcomes": dict(mixed), "accepted": mixed.get("passed", 0), "passive_model": "off (pose + identity only)"}

# A, B, C on stills of frontal, good-quality photos
stills = [p for p in obs if obs[p].issue is None and abs(obs[p].yaw) < 0.08]
rng.shuffle(stills)
stills = stills[:200]
a_out, b_out, c_out, c_pose = Counter(), Counter(), Counter(), Counter()
timings = []
for n, p in enumerate(stills):
    im = frame(cv2.imread(p))
    data = jpeg(im)
    a_out[pipeline.run_face([data] * 8, STEPS, ORDER).status] += 1
    fr = []
    for _ in range(8):
        m = np.float32([[1, 0, rng.uniform(-3, 3)], [0, 1, rng.uniform(-3, 3)]])
        j = cv2.warpAffine(im, m, (720, 720), borderMode=cv2.BORDER_REPLICATE).astype(np.float32) * rng.uniform(0.94, 1.06) + nprng.normal(0, 3, im.shape)
        fr.append(jpeg(np.clip(j, 0, 255).astype(np.uint8), rng.randint(75, 92)))
    b_out[pipeline.run_face(fr, STEPS, ORDER).status] += 1
    if n < 100:
        flat = face.analyse(im, spoof=True, data=jpeg(im, 87))
        best, best_pose = "retry", "retry"
        for deg in (35, 50):
            for s in (1, -1):
                seq = [obs[p], flat, face.analyse(tilt(im, s * deg, True), data=b"l%d%d" % (deg, s)), face.analyse(tilt(im, s * deg * 0.9, True), data=b"l2%d%d" % (deg, s)),
                       face.analyse(tilt(im, -s * deg, True), data=b"r%d%d" % (deg, s)), face.analyse(tilt(im, -s * deg * 0.9, True), data=b"r2%d%d" % (deg, s)),
                       face.analyse(tilt(im, deg, False), data=b"n%d%d" % (deg, s)), face.analyse(tilt(im, -deg, False), data=b"n2%d%d" % (deg, s))]
                if liveness.evaluate(ORDER, STEPS, seq).status == "passed":
                    best = "passed"
                if liveness.evaluate(ORDER, STEPS, pose_only(seq)).status == "passed":
                    best_pose = "passed"
        c_out[best] += 1
        c_pose[best_pose] += 1
    if n % 50 == 0:
        print("stills", n, flush=True)
res["attack_A_identical_still"] = {"n": sum(a_out.values()), "outcomes": dict(a_out), "accepted": a_out.get("passed", 0)}
res["attack_B_rephotographed_still"] = {"n": sum(b_out.values()), "outcomes": dict(b_out), "accepted": b_out.get("passed", 0)}
res["attack_C_tilted_flat_photo"] = {"n": sum(c_out.values()), "accepted_as_deployed": c_out.get("passed", 0), "accepted_pose_check_alone": c_pose.get("passed", 0),
                                     "note": "4 tilt strategies per photo, success if any passes"}
(_common.RESULTS / "liveness.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
