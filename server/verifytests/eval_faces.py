"""Face accuracy on LFW (Labeled Faces in the Wild), the standard 6,000-pair verification protocol.

    python verifytests/eval_faces.py <lfw image dir> <pairs.txt> [--limit N]

LFW is NOT shipped with the server (research dataset of press photos; we only measure on it). <lfw image dir> holds
<Name>/<Name>_0001.jpg. Writes verifytests/results/faces.json. What it measures:
  1. detection rate, SFace cosine scores of the 3,000 same / 3,000 different pairs -> TAR at fixed FAR, accuracy;
  2. the distribution of our quality numbers (sharpness, brightness) and of the pose coordinates on real photos;
  3. "tilted printed photo": each image warped by random perspective maps (what a flat photo turned in front of the
     camera looks like) -> how far the pose coordinates move (they should barely move; a live head moves them a lot);
  4. sharpness after Gaussian blur (to place the "Hold still" threshold);
  5. MiniFASNet "real" probability on these (re-photographed/press) images, for information only;
  6. time per image.
Numbers are only valid for this dataset: mostly adult public figures, press photos, 2000s. Real users, ID portraits
and phone cameras differ — measure again with consented user data before trusting the thresholds."""

import json
import sys
import time

import _common  # noqa: F401
import cv2
import numpy as np

from app.verify import face

lfw, pairs_file = sys.argv[1], sys.argv[2]
limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
rng = np.random.default_rng(6)


def path(name, i):
    return f"{lfw}/{name}/{name}_{int(i):04d}.jpg"


pairs = []
for line in open(pairs_file).read().splitlines()[1:]:
    p = line.split("\t")
    if len(p) == 3:
        pairs.append((path(p[0], p[1]), path(p[0], p[2]), True))
    elif len(p) == 4:
        pairs.append((path(p[0], p[1]), path(p[2], p[3]), False))
if limit:
    pairs = pairs[:limit] + pairs[-limit:]
images = sorted({p for a, b, _ in pairs for p in (a, b)})
print(len(pairs), "pairs,", len(images), "images")


def central(img):
    """LFW's subject is the face nearest the image centre."""
    faces = face.detect(img, min_score=0.5)
    if not faces:
        return None
    c = np.array([img.shape[1] / 2, img.shape[0] / 2])
    return min(faces, key=lambda f: np.linalg.norm(np.array([f.box[0] + f.box[2] / 2, f.box[1] + f.box[3] / 2]) - c))


emb, stats, tilt, blur, t_total = {}, [], [], {1.0: [], 2.0: [], 3.0: []}, 0.0
for n, p in enumerate(images):
    img = cv2.imread(p)
    if img is None:
        continue
    t0 = time.perf_counter()
    f = central(img)
    if f is None:
        continue
    crop = face.aligned(img, f)
    emb[p] = face.embed(img, f, crop)
    t_total += time.perf_counter() - t0
    yaw, pitch = face.pose(f.lm)
    sharp = float(cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    x, y, w, h = (int(v) for v in f.box)
    bright = float(cv2.cvtColor(img[max(0, y): y + h, max(0, x): x + w], cv2.COLOR_BGR2GRAY).mean())
    real = face.spoof_real_prob(img, f) if n % 4 == 0 else None
    stats.append((yaw, pitch, sharp, bright, min(w, h), real))
    if n % 8 == 0:  # tilted flat photo: 2x upscaled so the warped face stays detectable, then 3 random perspective maps
        big = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        H, W = big.shape[:2]
        for _ in range(3):
            ang = np.deg2rad(rng.uniform(15, 40)) * rng.choice([-1, 1])
            axis_yaw = rng.random() < 0.5
            foc = 1.6 * W  # phone-like field of view, photo held ~ arm's length
            pts = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
            out = []
            for px, py in pts:
                X, Y, Z = px - W / 2, py - H / 2, 0.0
                if axis_yaw:
                    X, Z = X * np.cos(ang), X * np.sin(ang)
                else:
                    Y, Z = Y * np.cos(ang), Y * np.sin(ang)
                out.append([foc * X / (foc + Z) + W / 2, foc * Y / (foc + Z) + H / 2])
            warped = cv2.warpPerspective(big, cv2.getPerspectiveTransform(pts, np.float32(out)), (W, H), borderValue=(127, 127, 127))
            g = central(warped)
            if g is not None:
                y2, p2 = face.pose(g.lm)
                tilt.append((abs(y2 - yaw), abs(p2 - pitch), axis_yaw, float(face.cosine(face.embed(warped, g), emb[p]))))
        for sigma in blur:
            b = cv2.GaussianBlur(img, (0, 0), sigma)
            g = central(b)
            if g is not None:
                blur[sigma].append(float(cv2.Laplacian(cv2.cvtColor(face.aligned(b, g), cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()))
    if n % 1000 == 0:
        print(n, flush=True)

same = np.array([face.cosine(emb[a], emb[b]) for a, b, s in pairs if s and a in emb and b in emb])
diff = np.array([face.cosine(emb[a], emb[b]) for a, b, s in pairs if not s and a in emb and b in emb])
st = np.array([s[:5] for s in stats])
real = np.array([s[5] for s in stats if s[5] is not None])
tl = np.array([t[:2] for t in tilt])
pct = lambda a, q: [round(float(v), 4) for v in np.percentile(a, q)]  # noqa: E731

res = {
    "dataset": "LFW, standard pairs.txt (10 folds x 300 same + 300 different)",
    "images": len(images), "faces_found": len(emb), "pairs_same": int(same.size), "pairs_different": int(diff.size),
    "ms_per_image_detect_align_embed": round(1000 * t_total / max(1, len(emb)), 1),
    "thresholds": {},
    "score_same_pct_1_5_50": pct(same, [1, 5, 50]), "score_diff_pct_50_95_99_max": pct(diff, [50, 95, 99, 100]),
    "yaw_abs_pct_50_90_99": pct(np.abs(st[:, 0]), [50, 90, 99]), "pitch_pct_1_50_99": pct(st[:, 1], [1, 50, 99]),
    "sharpness_pct_1_5_50": pct(st[:, 2], [1, 5, 50]), "brightness_pct_1_50_99": pct(st[:, 3], [1, 50, 99]),
    "face_px_pct_1_50": pct(st[:, 4], [1, 50]),
    "sharpness_after_blur": {str(k): {"n": len(v), "pct_50_95": pct(v, [50, 95])} for k, v in blur.items() if v},
    "tilted_photo": {"n": int(len(tl)), "yaw_shift_pct_50_95_99_max": pct(tl[:, 0], [50, 95, 99, 100]),
                     "pitch_shift_pct_50_95_99_max": pct(tl[:, 1], [50, 95, 99, 100]),
                     "same_person_score_pct_1_50": pct([t[3] for t in tilt], [1, 50])} if len(tl) else None,
    "minifasnet_real_prob_on_lfw": {"n": int(real.size), "pct_5_25_50": pct(real, [5, 25, 50]), "share_below_0.5": round(float((real < 0.5).mean()), 4)} if real.size else None,
}
for t in (0.30, 0.363, 0.40, 0.42, 0.45, 0.50):
    res["thresholds"][str(t)] = {"TAR": round(float((same >= t).mean()), 4), "FAR": round(float((diff >= t).mean()), 5),
                                 "false_accepts": int((diff >= t).sum()), "accuracy": round(float(((same >= t).sum() + (diff < t).sum()) / (same.size + diff.size)), 4)}
for far in (0.01, 0.001):
    t = float(np.sort(diff)[::-1][max(0, int(far * diff.size) - 1)]) + 1e-6
    res[f"TAR@FAR={far}"] = {"threshold": round(t, 4), "TAR": round(float((same >= t).mean()), 4)}
(_common.RESULTS / "faces.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
