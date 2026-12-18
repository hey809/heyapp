"""The HTTP API with the REAL models, end to end (the unit tests replace the models by a stand-in).

    python verifytests/e2e_api.py <photo A of a person> <photo B of the same person> <photo of someone else>

Uses a temporary SQLite database. Steps: consent -> a still photo sent as all 8 frames must NOT pass -> (the face
template of photo A is then enrolled directly, because we have no live video to pass the challenge with) -> a fake
specimen passport carrying photo B and the profile name must come back "verified" -> the same page with someone
else's portrait must not -> /face/check with a still must not match. Prints each response."""

import asyncio
import datetime as dt
import json
import random
import sys

import _common  # noqa: F401
import cv2
import synth
from fastapi.testclient import TestClient
from PIL import Image

from app.db import SessionLocal
from app.main import app
from app.models import User, VerifyState
from app.verify import face, store

a, b, other = sys.argv[1:4]
STEPS = ["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 2
ok = True


def check(label, cond, shown):
    global ok
    ok &= bool(cond)
    print(("PASS  " if cond else "FAIL  ") + label + "  ->  " + json.dumps(shown))


def frames_of(path):
    im = cv2.resize(cv2.imread(path), (720, 720), interpolation=cv2.INTER_CUBIC)
    return [cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 80 + i])[1].tobytes() for i in range(8)]


def face_post(c, h, url, path):
    s = c.post("/api/verify/face/start", headers=h).json()
    order = s["challenges"]
    steps = [x for st in order for x in [st] * 2]
    files = {f"frame_{i}": (f"{i}.jpg", fr, "image/jpeg") for i, fr in enumerate(frames_of(path))}
    return c.post(url, data={"session_id": s["session_id"], "meta": json.dumps({"frames": [{"step": x} for x in steps]})}, files=files, headers=h)


with TestClient(app) as c:
    code = c.post("/api/auth/start", json={"phone": "+10000000071"}).json()["demo_code"]
    h = {"Authorization": "Bearer " + c.post("/api/auth/verify", json={"phone": "+10000000071", "code": code}).json()["token"]}
    c.patch("/api/me", json={"name": "Anna Eriksson", "username": "anna.e2e"}, headers=h)
    me_id = c.get("/api/me", headers=h).json()["id"]
    check("consent", c.post("/api/verify/consent", json={"version": "2026-11"}, headers=h).json() == {"ok": True}, {"ok": True})
    r = face_post(c, h, "/api/verify/face", a).json()
    check("a still photo as 8 frames does not pass the live check", r["status"] in ("retry", "failed"), r)
    check("ID before a passed face check is refused", c.post("/api/verify/id", data={"doc_type": "auto"}, files={"front": ("f.jpg", b"x", "image/jpeg")}, headers=h).status_code == 400, {})

    img = cv2.imread(a)
    emb = face.embed(img, face.detect(img, 0.5)[0])

    async def enrol():
        async with SessionLocal() as s:
            st = await s.get(VerifyState, me_id)
            st.face_status, st.face_template = "passed", store.seal_template(me_id, emb)
            (await s.get(User, me_id)).face_verified = True
            await s.commit()

    c.portal.call(enrol)
    rng = random.Random(5)
    lines, truth = synth.mrz_lines("TD3", "ERIKSSON", "ANNA MARIA", rng, expiry=dt.date.today() + dt.timedelta(days=900))
    # 7.1: the ID check compares the birth date on the document with the profile's, and since 7.3 a card whose
    # birth date cannot be read is a retry — so the test person's profile carries the document's own date.
    c.patch("/api/me", json={"dob": truth["birth"].isoformat()}, headers=h)

    def page(portrait):
        photo = synth.distort(synth.render_mrz_document(lines, truth, rng, portrait=Image.open(portrait).convert("RGB")), rng, blur=0.6, noise=3, rotate=3, perspective=0.02)
        return synth.jpeg_bytes(photo, 88)

    r = c.post("/api/verify/id", data={"doc_type": "auto"}, files={"front": ("front.jpg", page(other), "image/jpeg")}, headers=h).json()
    check("specimen passport with SOMEONE ELSE'S portrait is not verified", r["status"] != "verified" and r["face_match"]["result"] != "match", r)
    r = c.post("/api/verify/id", data={"doc_type": "auto"}, files={"front": ("front.jpg", page(b), "image/jpeg")}, headers=h).json()
    check("specimen passport with the same person's other photo is verified", r["status"] == "verified" and r["doc_type"] == "passport" and r["checks"]["mrz_checksums"] is True, r)
    me = c.get("/api/me", headers=h).json()
    check("badge", me["verified"] is True, {k: me[k] for k in ("face_verified", "id_verified", "verified")})
    r = face_post(c, h, "/api/verify/face/check", a).json()
    check("/face/check with a still of the right person does not match (no live movement)", r["match"] is False, r)
    r = c.patch("/api/me", json={"name": "Zebedee Quux"}, headers=h).json()
    check("renaming to another name drops the ID badge", r["id_verified"] is False and c.get("/api/verify/status", headers=h).json()["id"] == "failed", c.get("/api/verify/status", headers=h).json())
    check("delete account", c.request("DELETE", "/api/me", json={"confirm": "DELETE"}, headers=h).status_code == 200, {})

    async def gone():
        async with SessionLocal() as s:
            return await s.get(VerifyState, me_id) is None

    check("verification data gone with the account", c.portal.call(gone), {})
print("\nALL PASSED" if ok else "\nSOMETHING FAILED")
sys.exit(0 if ok else 1)
