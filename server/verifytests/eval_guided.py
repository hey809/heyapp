"""6.0.1 guided face challenge with REAL face photos, through the HTTP API (temporary SQLite database).

    python verifytests/eval_guided.py <lfw image dir>

No live video was available, so a "session" is built from different real photos of one person (LFW, not shipped):
looking ahead, turned left, turned right, head down, ahead again. Each photo goes to POST /api/verify/face/pose as a
320 px frame, in the order the server asks; the frames the server accepts are then sent, at 720 px, to
POST /api/verify/face. Measured: (1) do such sessions get through the guidance and then pass the final check;
(2) a still photo, re-photographed 30 times, never gets past the first turn; (3) how often a flat photo TILTED
through 10..60 degrees gets past the first turn / through the whole guidance; (4) /face/pose latency.
Photos of one person taken on different days differ more than frames of one live session (identity, face
proportions), so (1) understates what live users should see; the passive anti-spoof model was not trained on press
photos. Writes results/guided.json."""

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
from fastapi.testclient import TestClient

from app.main import app
from app.verify import face, liveness, pipeline

lfw = sys.argv[1]
rng = random.Random(601)
nprng = np.random.default_rng(601)
counter = [0]


def jpg(img, side, q=85):
    return cv2.imencode(".jpg", cv2.resize(img, (side, side), interpolation=cv2.INTER_AREA if side < img.shape[0] else cv2.INTER_CUBIC), [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()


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


def new_person(c):
    from app.security import auth_limit

    auth_limit.hits.clear()  # the sign-in rate limit is per address; this script signs in hundreds of test people
    counter[0] += 1
    phone = f"+1000001{counter[0]:04d}"
    code = c.post("/api/auth/start", json={"phone": phone}).json()["demo_code"]
    h = {"Authorization": "Bearer " + c.post("/api/auth/verify", json={"phone": phone, "code": code}).json()["token"]}
    c.post("/api/verify/consent", json={"version": "2026-11"}, headers=h)
    return h


def pose(c, h, sid, step, img):
    r = c.post("/api/verify/face/pose", data={"session_id": sid, "step": step}, files={"frame": ("p.jpg", jpg(img, 320), "image/jpeg")}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ---- photos, measured once at guidance size ----------------------------------------------------------------------
people = {}
for d in sorted(glob.glob(f"{lfw}/*")):
    files = sorted(glob.glob(d + "/*.jpg"))
    if len(files) >= 24:
        people[os.path.basename(d)] = files
imgs, obs, lat = {}, {}, []
for files in people.values():
    for p in files:
        im = cv2.resize(cv2.imread(p), (720, 720), interpolation=cv2.INTER_CUBIC)
        imgs[p] = im
        data = jpg(im, 320)
        st = liveness.new_pose_state()
        t = time.perf_counter()
        pipeline.run_pose(data, st, ["front", "turn_left", "turn_right", "nod"])
        lat.append(time.perf_counter() - t)
        obs[p] = face.analyse(face.decode_image(data, 320), light=True)
lat = lat[20:]
res = {"note": "LFW proxy sessions, see the module text",
       "pose_server_ms": {"n": len(lat), "median": round(1000 * float(np.median(lat)), 1), "p95": round(1000 * float(np.percentile(lat, 95)), 1), "cpu_count": os.cpu_count()}}
print(res, flush=True)

sessions = []
for name, files in people.items():
    ok = [p for p in files if obs[p].n_faces and obs[p].issue is None]
    fronts = [p for p in ok if abs(obs[p].yaw) <= 0.06]
    for _ in range(8):
        if len(fronts) < 3:
            break
        f = rng.sample(fronts, 2)
        y0, p0 = np.median([obs[q].yaw for q in f]), np.median([obs[q].pitch for q in f])
        pick = lambda cond: [p for p in ok if p not in f and cond(obs[p])]  # noqa: E731
        left, right = pick(lambda o: o.yaw - y0 >= 0.14), pick(lambda o: y0 - o.yaw >= 0.14)
        down = pick(lambda o: o.pitch - p0 >= 0.07 and abs(o.yaw - y0) < 0.12)
        back = pick(lambda o: abs(o.pitch - p0) <= 0.03 and abs(o.yaw - y0) < 0.08)
        if len(left) >= 2 and len(right) >= 2 and down and back:
            sessions.append((name, {"front": f, "turn_left": rng.sample(left, 2), "turn_right": rng.sample(right, 2), "nod": [rng.choice(down), rng.choice(back)]}))
print(len(sessions), "sessions from", len({s[0] for s in sessions}), "people", flush=True)

with TestClient(app) as c:
    # (1) genuine proxy sessions
    guided, final, why, http = Counter(), Counter(), Counter(), []
    for name, plan in sessions:
        h = new_person(c)
        s = c.post("/api/verify/face/start", headers=h).json()
        kept, done = [], False
        for step in s["challenges"]:
            for p in plan[step]:
                t = time.perf_counter()
                r = pose(c, h, s["session_id"], step, imgs[p])
                http.append(time.perf_counter() - t)
                if r["ok"]:
                    kept.append((step, p))
                done = r["done"]
                if r["next"] != step:
                    break
            else:
                break
        guided["completed" if done else "stuck at " + (r["next"] or "?") + ": " + str(r["hint"])] += 1
        if not done:
            continue
        files = {f"frame_{i}": (f"{i}.jpg", jpg(imgs[p], 720, 88), "image/jpeg") for i, (_, p) in enumerate(kept)}
        r = c.post("/api/verify/face", data={"session_id": s["session_id"], "meta": json.dumps({"frames": [{"step": st} for st, _ in kept]})}, files=files, headers=h).json()
        final[r["status"]] += 1
        why[f'{r["status"]}: {r["reason"]}'] += 1
    res["genuine_proxy"] = {"sessions": len(sessions), "people": len({s[0] for s in sessions}), "guidance": dict(guided),
                            "final_check_of_completed": dict(final), "final_reasons": dict(why),
                            "pose_rejected_after_guidance_accepted": why.get("retry: Follow the prompts", 0)}
    res["pose_http_round_trip_ms_in_process"] = {"n": len(http), "median": round(1000 * float(np.median(http)), 1), "p95": round(1000 * float(np.percentile(http, 95)), 1)}
    print(res["genuine_proxy"], flush=True)

    # (2) + (3) flat photos
    stills = [p for p in obs if obs[p].n_faces and obs[p].issue is None and abs(obs[p].yaw) <= 0.05]
    rng.shuffle(stills)
    static_past, tilt_past_turn, tilt_done, n_static, n_tilt = 0, 0, 0, 0, 0
    for n, p in enumerate(stills[:100]):
        im = imgs[p]
        h = new_person(c)
        s = c.post("/api/verify/face/start", headers=h).json()
        r = None
        for _ in range(4):
            r = pose(c, h, s["session_id"], "front", im)
            if r["next"] != "front":
                break
        if r["next"] == "front":
            continue
        n_static += 1
        turn = r["next"]
        for _ in range(30):  # the photo, held as still as a hand can: shift, brightness, noise
            m = np.float32([[1, 0, rng.uniform(-6, 6)], [0, 1, rng.uniform(-6, 6)]])
            j = cv2.warpAffine(im, m, (720, 720), borderMode=cv2.BORDER_REPLICATE).astype(np.float32) * rng.uniform(0.93, 1.07) + nprng.normal(0, 3, im.shape)
            r = pose(c, h, s["session_id"], turn, np.clip(j, 0, 255).astype(np.uint8))
        static_past += r["next"] != turn
        if n >= 60:
            continue
        n_tilt += 1
        for step in s["challenges"][1:]:  # the attacker now tilts the photo every way for each step
            if r["next"] != step:
                break
            for deg in (10, 20, 30, 40, 50, 60, 15, 25, 35, 45, 55):
                for sgn in (1, -1):
                    for _ in range(2):
                        if r["next"] == step and not r["done"]:
                            r = pose(c, h, s["session_id"], step, tilt(im, sgn * deg, step != "nod"))
            if step == "nod" and r["next"] == "nod":
                r = pose(c, h, s["session_id"], "nod", im)  # back to flat for the "up"
        tilt_past_turn += r["next"] != turn
        tilt_done += bool(r["done"])
        if n % 20 == 0:
            print("flat", n, static_past, tilt_past_turn, tilt_done, flush=True)
    res["static_photo"] = {"n": n_static, "frames_per_photo": 30, "got_past_first_turn": static_past}
    res["tilted_flat_photo"] = {"n": n_tilt, "tilts_tried_per_step": "10..60 degrees, both directions, twice each", "got_past_first_turn": tilt_past_turn,
                                "completed_whole_guidance": tilt_done,
                                "note": "guidance only; the final check adds same-person, replay and the passive anti-spoof model"}
(_common.RESULTS / "guided.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
