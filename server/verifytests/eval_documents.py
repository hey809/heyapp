"""ID documents: how often is a (synthetic, clearly fake) document read correctly, and does the whole ID check
decide correctly?

    python verifytests/eval_documents.py [<lfw image dir> <pairs.txt>] [--n 30]

Part 1  MRZ: pages rendered from ICAO-format data for the specimen state UTO (TD3 / TD2 / TD1), photographed
        "badly" at four levels (blur, noise, rotation, perspective, JPEG). Counts: MRZ found, all check digits hold,
        name and expiry exactly right — and the dangerous case: check digits hold but name or expiry is WRONG.
Part 2  Aadhaar-format Secure QR signed with a TEST key made on the spot (not a real card, not UIDAI's key):
        decode + signature check through a photographed QR.
Part 3  (needs LFW, not shipped) the whole ID check, pipeline.run_id, on TD3 pages carrying a real face photo:
        genuine  = the enrolled face is ANOTHER photo of the same person, the profile name is the name on the page;
        impostor = the enrolled face is a different person;  wrong name;  expired.
Rendered pages are far cleaner than real documents (no holograms, laminate glare, security print, worn corners):
these numbers are an UPPER bound for reading and say nothing about real ID layouts. Writes results/documents.json."""

import datetime as dt
import json
import random
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import _common  # noqa: F401
import numpy as np
import synth
from PIL import Image

from app.config import settings
from app.verify import aadhaar, face, ocr, pipeline

N = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 30
args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.isdigit()]
TODAY = dt.date(2026, 11, 28)
LEVELS = {
    "clean": dict(background=True),
    "mild": dict(blur=0.6, noise=3, rotate=3, perspective=0.02, jpeg=85),
    "medium": dict(blur=1.2, noise=6, rotate=6, perspective=0.04, jpeg=70),
    "hard": dict(blur=2.0, noise=10, rotate=10, perspective=0.06, jpeg=50),
}
rng = random.Random(600)
res = {"note": "synthetic documents, see the module text", "per_cell": N}


def bgr(im):
    return np.asarray(im)[:, :, ::-1].copy()


# ---- 1. MRZ ---------------------------------------------------------------------------------------------------
res["mrz"] = {}
for fmt in ("TD3", "TD2", "TD1"):
    for level, kw in LEVELS.items():
        c = Counter()
        for i in range(N):
            k = rng.randrange(len(synth.SURNAMES))
            lines, truth = synth.mrz_lines(fmt, synth.SURNAMES[k], synth.GIVEN[rng.randrange(len(synth.GIVEN))], rng)
            photo = synth.distort(synth.render_mrz_document(lines, truth, rng), rng, **kw)
            card, _, _ = ocr.crop_card(bgr(photo))
            rows, img = ocr.read_card(card)
            m = pipeline._find_mrz(img, rows, TODAY)
            if m is None:
                c["not_found"] += 1
                continue
            name_ok = sorted(m.name.split()) == sorted(truth["name"].split())
            right = name_ok and m.expiry == truth["expiry"]
            if m.checksums_ok and right:
                c["read_correctly"] += 1
            elif m.checksums_ok:
                c["checksums_ok_but_wrong_name" if not name_ok else "checksums_ok_but_wrong_expiry"] += 1
            else:
                c["checksum_failed"] += 1
        res["mrz"][f"{fmt}/{level}"] = dict(c)
        print(fmt, level, dict(c), flush=True)

# ---- 2. Aadhaar-format Secure QR (TEST key) --------------------------------------------------------------------
tmp = Path(tempfile.mkdtemp())
key, cer = synth.make_test_certificate(tmp)
settings.aadhaar_cert_path = str(cer)
res["secure_qr_test_key"] = {}
for level in ("clean", "mild", "medium", "hard"):
    c = Counter()
    for i in range(N):
        portrait = Image.fromarray(np.random.default_rng(i).integers(0, 255, (72, 60, 3), dtype=np.uint8))
        digits = synth.secure_qr_digits(key, f"{synth.GIVEN[i % 15].title()} Test", f"{rng.randrange(10000):04d}", photo=portrait,
                                        version=("V2" if i % 2 else None), tamper=(i % 5 == 0))
        photo = synth.distort(synth.aadhaar_back(synth.qr_image(digits)), rng, **LEVELS[level])
        a = aadhaar.from_qr_texts(aadhaar.read_qr(bgr(photo)))
        if a is None:
            c["not_decoded"] += 1
        elif i % 5 == 0:
            c["tampered_rejected" if a.signature_ok is False else "TAMPERED_ACCEPTED"] += 1
        else:
            c["decoded_signature_ok" if a.signature_ok else "decoded_signature_wrong"] += 1
    res["secure_qr_test_key"][level] = dict(c)
    print("secure qr", level, dict(c), flush=True)

# ---- 3. the whole ID check, with real faces ----------------------------------------------------------------------
if len(args) >= 2:
    lfw, pairs_file = args[0], args[1]
    same, diff = [], []
    for line in open(pairs_file).read().splitlines()[1:]:
        p = line.split("\t")
        f = lambda n, i: f"{lfw}/{n}/{n}_{int(i):04d}.jpg"  # noqa: E731
        if len(p) == 3:
            same.append((f(p[0], p[1]), f(p[0], p[2])))
        elif len(p) == 4:
            diff.append((f(p[0], p[1]), f(p[2], p[3])))
    rng.shuffle(same)
    rng.shuffle(diff)

    def template(path):
        im = bgr(Image.open(path).convert("RGB"))
        faces = face.detect(im, 0.5)
        c = np.array([im.shape[1] / 2, im.shape[0] / 2])
        f = min(faces, key=lambda z: np.linalg.norm(np.array([z.box[0] + z.box[2] / 2, z.box[1] + z.box[3] / 2]) - c))
        return face.embed(im, f)

    def page(portrait_path, level, expiry=None):
        k = rng.randrange(15)
        lines, truth = synth.mrz_lines("TD3", synth.SURNAMES[k], synth.GIVEN[rng.randrange(15)], rng, expiry=expiry)
        photo = synth.distort(synth.render_mrz_document(lines, truth, rng, portrait=Image.open(portrait_path).convert("RGB")), rng, **LEVELS[level])
        return synth.jpeg_bytes(photo, 88), truth

    out = {"genuine": Counter(), "impostor_face": Counter(), "wrong_name": Counter(), "expired": Counter()}
    scores = {"genuine": [], "impostor_face": []}
    seconds = []
    M = max(30, 2 * N)
    for i in range(M):
        level = ("clean", "mild", "medium")[i % 3]
        a, b = same[i]
        jpg, truth = page(b, level)
        t = time.perf_counter()
        r = pipeline.run_id(jpg, None, "auto", truth["name"].title(), template(a), TODAY)
        seconds.append(time.perf_counter() - t)
        out["genuine"][f"{r.status}:{r.reason}" if r.reason else r.status] += 1
        scores["genuine"].append(r.face_score)
        a, b = diff[i]
        jpg, truth = page(b, level)
        r = pipeline.run_id(jpg, None, "passport", truth["name"].title(), template(a), TODAY)
        out["impostor_face"][f"{r.status}:{r.reason}" if r.reason else r.status] += 1
        scores["impostor_face"].append(r.face_score)
        if i < M // 2:
            a, b = same[M + i]
            jpg, truth = page(b, level)
            r = pipeline.run_id(jpg, None, "auto", "Zebedee Quux", template(a), TODAY)
            out["wrong_name"][f"{r.status}:{r.reason}" if r.reason else r.status] += 1
            jpg, truth = page(b, level, expiry=dt.date(2021, 3, 9))
            r = pipeline.run_id(jpg, None, "auto", truth["name"].title(), template(a), TODAY)
            out["expired"][f"{r.status}:{r.reason}" if r.reason else r.status] += 1
        if i % 20 == 0:
            print("id check", i, {k: dict(v) for k, v in out.items()}, flush=True)
    res["id_check_end_to_end"] = {k: {"n": sum(v.values()), "outcomes": dict(v)} for k, v in out.items()}
    res["id_check_end_to_end"]["levels"] = "one third each: clean, mild, medium"
    res["id_check_end_to_end"]["face_score_card_portrait"] = {k: {"pct_5_50_95": [round(float(x), 3) for x in np.percentile(v, [5, 50, 95])]} for k, v in scores.items()}
    # 7.2: the raw scores, so eval_decisions.py can sample the real distribution instead of guessing one
    res["id_check_end_to_end"]["face_score_raw"] = {k: [round(float(x), 4) for x in v] for k, v in scores.items()}
    res["id_check_end_to_end"]["verified_impostors"] = out["impostor_face"].get("verified", 0)
    res["seconds_per_id_check"] = {"n": len(seconds), "median": round(float(np.median(seconds)), 2), "p95": round(float(np.percentile(seconds, 95)), 2),
                                   "note": "measured while nothing else ran? see bench.py for the clean timing"}

(_common.RESULTS / "documents.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
