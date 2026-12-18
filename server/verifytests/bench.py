"""Time per check on THIS machine (run it alone: nothing else busy).

    python verifytests/bench.py [<a face photo> ...]

Face check: 8 frames of 720 px through pipeline.run_face (decode, detect, align, embed, passive model on the front
frames, decision). ID check: a rendered 1250 px passport page through pipeline.run_id. Without face photos the face
part is skipped (no face images ship with the server). Prints JSON; also written to results/bench.json."""

import json
import os
import random
import sys
import time

import _common  # noqa: F401
import cv2
import numpy as np
import synth
from PIL import Image

from app.verify import face, ocr, pipeline

photos = [a for a in sys.argv[1:] if os.path.isfile(a)]
out = {"cpu_count": os.cpu_count(), "note": "wall-clock seconds, single request at a time"}

t = time.perf_counter()
face.warm_up()
ocr.warm_up()
out["model_load_seconds_once_per_process"] = round(time.perf_counter() - t, 2)

if photos:
    times = []
    for p in photos:
        im = cv2.resize(cv2.imread(p), (720, 720), interpolation=cv2.INTER_CUBIC)
        frames = [cv2.imencode(".jpg", np.clip(im.astype(np.float32) + np.random.default_rng(i).normal(0, 2, im.shape), 0, 255).astype(np.uint8),
                               [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes() for i in range(8)]
        t = time.perf_counter()
        pipeline.run_face(frames, ["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 2, ["front", "turn_left", "turn_right", "nod"])
        times.append(time.perf_counter() - t)
    out["face_check_8x720px"] = {"n": len(times), "median_s": round(float(np.median(times)), 3), "p95_s": round(float(np.percentile(times, 95)), 3)}

rng = random.Random(1)
times = []
template = np.ones(128, np.float32) / np.sqrt(128)
portrait = Image.open(photos[0]).convert("RGB") if photos else None
for i in range(12):
    lines, truth = synth.mrz_lines("TD3", "ERIKSSON", "ANNA MARIA", rng)
    jpg = synth.jpeg_bytes(synth.distort(synth.render_mrz_document(lines, truth, rng, portrait=portrait), rng, blur=0.6, noise=3, rotate=3, perspective=0.02))
    t = time.perf_counter()
    pipeline.run_id(jpg, None, "auto", "Anna Eriksson", template)
    times.append(time.perf_counter() - t)
out["id_check_passport_page"] = {"n": len(times), "median_s": round(float(np.median(times)), 2), "p95_s": round(float(np.percentile(times, 95)), 2)}
(_common.RESULTS / "bench.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
