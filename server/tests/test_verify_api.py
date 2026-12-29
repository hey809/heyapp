"""Hey 6.0 verification API (VERIFY-CONTRACT.md): shapes, phone-only, consent, limits, name re-check, encryption,
deletion, the operator tool. The model pipeline itself is replaced by a stand-in here (fast, no model files needed);
the real models are exercised in tests/test_verify_models.py and measured by verifytests/."""

import io
import json
from datetime import date, timedelta

import numpy as np
import pytest
from e2ee_helpers import link_web, register_phone
from test_features_51 import _db, _now, _sweep
from test_two_phones import JPG, sign_in

from app.config import settings
from app.models import User, VerifyAttempt, VerifySession, VerifyState
from app.tools import verify as verify_tool
from app.verify import pipeline, store
from app.verify.liveness import Liveness
from app.verify.names import NameMatch

CONSENT = {"version": "2026-11"}
DOB = "1990-05-17"  # 7.1: the birth date of every test person, on the profile and (unless a test says otherwise) on the ID


@pytest.fixture(autouse=True)
def _nobody_else_enrolled(client):
    """7.1 compares a new face with the faces of all other accounts. The stand-in model gives every test person the
    same face, so each test starts with no one else enrolled (the tests share one database)."""
    from sqlalchemy import delete, select

    async def wipe(s):
        for name in (await s.execute(select(VerifyState.review_blob).where(VerifyState.review_blob.is_not(None)))).scalars():
            store.delete_review(name)  # and their stored review photos
        await s.execute(delete(VerifyState))
        await s.commit()

    from app.db import SessionLocal

    async def run():
        async with SessionLocal() as s:
            await wipe(s)

    client.portal.call(run)


def _vec(seed: int) -> np.ndarray:
    v = np.random.default_rng(seed).normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v)


@pytest.fixture
def fake(monkeypatch):
    """Stand-in for the model pipeline: tests set `fake.face` / `fake.id` to what the models "saw"."""

    class Fake:
        face = Liveness("passed", None, 0.91, 0.8, template=_vec(1))
        id = None
        calls: list = []

    def run_face(frames, steps, challenges, mirrored=False, guided=False):
        Fake.guided = guided
        Fake.calls.append(("face", len(frames), steps, challenges, mirrored))
        return Fake.face

    def run_pose(frame, state, challenges, mirrored=False):
        from app.verify import liveness
        from app.verify.face import FrameObs

        Fake.calls.append(("pose", challenges[state["i"]], mirrored))
        spec = json.loads(frame[len(JPG):].decode())  # the test "photographs" a pose description
        return liveness.pose_step(state, challenges, FrameObs(n_faces=spec.get("faces", 1), yaw=spec.get("yaw", 0.0), pitch=spec.get("pitch", 0.58),
                                                              aspect=spec.get("aspect", 1.0), issue=spec.get("issue")), mirrored)

    def run_id(front, back, doc_type, profile_name, template, today=None):
        Fake.calls.append(("id", doc_type, profile_name, back is not None))
        return Fake.id

    Fake.calls = []
    monkeypatch.setattr(pipeline, "run_face", run_face)
    monkeypatch.setattr(pipeline, "run_id", run_id)
    monkeypatch.setattr(pipeline, "run_pose", run_pose)
    return Fake


def _id_result(status="verified", reason=None, name="Anna Maria Eriksson", match="match", face="match", score=0.61, **kw):
    return pipeline.IdResult(status=status, reason=reason, doc_type=kw.pop("doc_type", "passport"), country=kw.pop("country", "UTO"), name_on_id=name,
                             name_match=NameMatch(match, 0.93 if match == "match" else 0.6), face_result=face, face_score=score,
                             mrz_checksums=kw.pop("mrz", True), aadhaar_signature=None, expiry_state=kw.pop("expiry", "valid"),
                             number_masked="…02C3", dob=kw.pop("dob", date(1990, 5, 17)), **kw)


def _start(client, h):
    r = client.post("/api/verify/face/start", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _face(client, h, path="/api/verify/face", frames=8, session_id=None, steps=None):
    s = session_id or _start(client, h)["session_id"]
    steps = steps or (["front"] * 2 + ["turn_left"] * 2 + ["turn_right"] * 2 + ["nod"] * 2)[:frames]
    files = {f"frame_{i}": (f"f{i}.jpg", JPG + bytes([i]), "image/jpeg") for i in range(len(steps))}
    return client.post(path, data={"session_id": s, "meta": json.dumps({"frames": [{"step": x} for x in steps]})}, files=files, headers=h)


def _id(client, h, doc_type="auto", back=False):
    files = {"front": ("front.jpg", JPG, "image/jpeg")}
    if back:
        files["back"] = ("back.jpg", JPG + b"b", "image/jpeg")
    return client.post("/api/verify/id", data={"doc_type": doc_type}, files=files, headers=h)


def _person(client, phone, name="Anna Eriksson", consent=True, dob=DOB):
    # 7.1: the ID check needs the date of birth on the profile; 7.3: the profile isn't complete without it
    h = sign_in(client, phone, name, "u" + phone[-9:], verify_all=False, dob=dob)
    if consent:
        assert client.post("/api/verify/consent", json=CONSENT, headers=h).json() == {"ok": True}
    return h


def _state(client, h):
    me_id = client.get("/api/me", headers=h).json()["id"]
    return _db(client, lambda s: s.get(VerifyState, me_id))


# ---- who may call ------------------------------------------------------------------------------------------------

def test_phone_token_only(client, fake):
    h = sign_in(client, "+916000000001", "Web Person", "webperson", verify_all=False, register=False)
    h, _, keys = register_phone(client, h)
    web = link_web(client, h, keys)[0]
    calls = [("post", "/api/verify/consent", {"json": CONSENT}), ("post", "/api/verify/face/start", {}), ("get", "/api/verify/status", {}),
             ("post", "/api/verify/face", {"data": {"session_id": "x", "meta": "{}"}}), ("post", "/api/verify/face/check", {"data": {"session_id": "x", "meta": "{}"}}),
             ("post", "/api/verify/id", {"data": {"doc_type": "auto"}, "files": {"front": ("f.jpg", JPG, "image/jpeg")}}),
             # 7.3 D: identity recovery deletes an account, so it too is the phone's alone
             ("post", "/api/verify/recover", {"json": {"token": "x" * 40, "confirm": "DELETE"}})]
    for method, path, kw in calls:
        r = getattr(client, method)(path, headers=web, **kw)
        assert r.status_code == 403 and r.json()["detail"] == "Only your phone can do this.", (path, r.text)
        assert getattr(client, method)(path, **kw).status_code == 401  # and nobody without a token
    assert client.get("/api/verify/status", headers=h).status_code == 200  # the phone can
    assert fake.calls == []


def test_health_says_verification_is_set_up(client, monkeypatch):
    assert client.get("/api/health").json()["verify"] is True
    monkeypatch.setattr(settings, "verify_key", "")
    assert client.get("/api/health").json()["verify"] is False
    h = _person(client, "+916000000002")
    r = client.post("/api/verify/face/start", headers=h)
    assert r.status_code == 503 and "VERIFY_KEY" in r.json()["detail"]


# ---- consent, status ---------------------------------------------------------------------------------------------

def test_consent_is_required_before_any_upload(client, fake):
    h = _person(client, "+916000000003", consent=False)
    st = client.get("/api/verify/status", headers=h).json()
    assert st == {"consented": False, "face": "none", "id": "none", "doc_type": None, "name_on_id": None, "attempts_left": 5, "updated_at": None,
                  "dob_set": True}  # 7.1 contract: the status gained `dob_set`
    # Night 5 (A5): a session cannot even be started before consent, so the uploads are tried with a made-up one
    start = client.post("/api/verify/face/start", headers=h)
    for r in (start, _face(client, h, session_id="none"), _face(client, h, "/api/verify/face/check", session_id="none"), _id(client, h)):
        assert r.status_code == 403 and r.json()["detail"] == "Agree to the face and ID check first."
    assert fake.calls == []
    assert client.post("/api/verify/consent", json={"version": "1999-01"}, headers=h).status_code == 400
    assert client.post("/api/verify/consent", json={"version": "2026-11", "extra": 1}, headers=h).status_code == 422
    assert client.post("/api/verify/consent", json=CONSENT, headers=h).json() == {"ok": True}
    st = client.get("/api/verify/status", headers=h).json()
    assert st["consented"] is True and st["updated_at"]
    assert _face(client, h).status_code == 200


# ---- face --------------------------------------------------------------------------------------------------------

def test_face_start_shape_and_random_order(client):
    h = _person(client, "+916000000004")
    seen = set()
    for _ in range(24):
        s = _start(client, h)
        assert set(s) == {"session_id", "challenges", "expires_in"} and s["expires_in"] == 120
        c = s["challenges"]
        assert c[0] == "front" and c[-1] == "nod" and sorted(c[1:3]) == ["turn_left", "turn_right"] and len(c) == 4
        seen.add(tuple(c))
    assert len(seen) == 2  # the server picks the order of the turns


def test_face_passed_enrols_an_encrypted_template(client, fake):
    h = _person(client, "+916000000005")
    r = _face(client, h)
    assert r.status_code == 200 and r.json() == {"status": "passed", "reason": None, "liveness": 0.91, "quality": 0.8}
    kind, n, steps, challenges, mirrored = fake.calls[-1]
    assert (kind, n, mirrored) == ("face", 8, False) and challenges[0] == "front" and steps[0] == "front"
    me = client.get("/api/me", headers=h).json()
    assert me["face_verified"] is True and me["id_verified"] is False and me["verified"] is False
    st = _state(client, h)
    assert st.face_status == "passed" and st.face_template.startswith("v1.")
    raw = _vec(1).astype("<f4").tobytes()
    import base64
    blob = base64.urlsafe_b64decode(st.face_template[3:])
    assert raw not in blob and raw[:16] not in blob  # not the plain vector
    assert np.allclose(store.open_template(me["id"], st.face_template), _vec(1))
    with pytest.raises(Exception):
        store.open_template("someone-else", st.face_template)  # bound to this account
    tampered = "v1." + base64.urlsafe_b64encode(blob[:-1] + bytes([blob[-1] ^ 1])).decode()
    with pytest.raises(Exception):
        store.open_template(me["id"], tampered)
    status = client.get("/api/verify/status", headers=h).json()
    assert status["face"] == "passed" and status["id"] == "none" and status["attempts_left"] == 5  # now counts ID attempts


def test_template_needs_the_right_key(client, monkeypatch):
    sealed = store.seal_template("u1", _vec(7))
    assert np.allclose(store.open_template("u1", sealed), _vec(7))
    assert store.seal_template("u1", _vec(7)) != sealed  # a fresh nonce every time
    monkeypatch.setattr(settings, "verify_key", "b3RoZXIta2V5LW90aGVyLWtleS1vdGhlci1rZXktISE=")
    with pytest.raises(Exception):
        store.open_template("u1", sealed)
    monkeypatch.setattr(settings, "verify_key", "too-short")
    assert store.configured() is False


def test_face_retry_and_failed(client, fake):
    h = _person(client, "+916000000006")
    fake.face = Liveness("retry", "Move closer", 0.0, 0.2)
    assert _face(client, h).json() == {"status": "retry", "reason": "Move closer", "liveness": 0.0, "quality": 0.2}
    assert client.get("/api/verify/status", headers=h).json()["face"] == "none"
    fake.face = Liveness("failed", "We couldn't confirm a live face", 0.1, 0.7)
    assert _face(client, h).json()["status"] == "failed"
    st = client.get("/api/verify/status", headers=h).json()
    assert st["face"] == "failed" and client.get("/api/me", headers=h).json()["face_verified"] is False
    fake.face = Liveness("passed", None, 0.9, 0.8, template=_vec(2))
    assert _face(client, h).json()["status"] == "passed"
    fake.face = Liveness("failed", "We couldn't confirm a live face", 0.1, 0.7)
    assert _face(client, h).json()["status"] == "failed"
    assert client.get("/api/verify/status", headers=h).json()["face"] == "passed"  # a later failure doesn't un-verify


def test_challenge_is_single_use_and_expires(client, fake):
    h = _person(client, "+916000000007")
    other = _person(client, "+916000000008", "Other Person")
    s = _start(client, h)["session_id"]
    assert _face(client, other, session_id=s).status_code == 400  # someone else's challenge
    assert _face(client, h, session_id=s).status_code == 200
    r = _face(client, h, session_id=s)
    assert r.status_code == 400 and r.json()["detail"] == "This check has expired. Start again."
    s = _start(client, h)["session_id"]

    async def expire(session):
        vs = await session.get(VerifySession, s)
        vs.expires_at = _now() - timedelta(seconds=1)
        await session.commit()

    _db(client, expire)
    assert _face(client, h, session_id=s).status_code == 400
    assert _face(client, h, session_id="nope").status_code == 400
    first = _start(client, h)["session_id"]
    _start(client, h)
    assert _face(client, h, session_id=first).status_code == 400  # a new start cancels the old challenge


def test_face_upload_validation(client, fake):
    h = _person(client, "+916000000009")
    s = _start(client, h)["session_id"]
    files = {"frame_0": ("a.jpg", JPG, "image/jpeg")}
    assert client.post("/api/verify/face", data={"session_id": s, "meta": "not json"}, files=files, headers=h).status_code == 400
    meta = json.dumps({"frames": [{"step": "front"}, {"step": "front"}]})
    assert client.post("/api/verify/face", data={"session_id": s, "meta": meta}, files=files, headers=h).status_code == 400  # frame_1 missing
    meta17 = json.dumps({"frames": [{"step": "front"}] * 17})
    assert client.post("/api/verify/face", data={"session_id": s, "meta": meta17}, files=files, headers=h).status_code == 400
    big = {"frame_0": ("a.jpg", JPG + b"\0" * (600 * 1024), "image/jpeg")}
    r = client.post("/api/verify/face", data={"session_id": s, "meta": json.dumps({"frames": [{"step": "front"}]})}, files=big, headers=h)
    assert r.status_code == 413
    assert fake.calls == []
    assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == 5  # malformed uploads cost nothing
    # the mirrored flag reaches the pipeline
    s = _start(client, h)["session_id"]
    meta = json.dumps({"frames": [{"step": "front"}], "mirrored": True})
    assert client.post("/api/verify/face", data={"session_id": s, "meta": meta}, files=files, headers=h).status_code == 200
    assert fake.calls[-1][4] is True


def test_face_limit_5_a_day_with_retry_after(client, fake):
    h = _person(client, "+916000000010")
    fake.face = Liveness("retry", "Hold still", 0.0, 0.3)
    for _ in range(7):  # quality retries don't use up the 5
        assert _face(client, h).status_code == 200
    assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == 5
    fake.face = Liveness("retry", "Follow the prompts", 0.2, 0.7)
    for left in (4, 3, 2, 1, 0):
        assert _face(client, h).status_code == 200
        assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == left
    r = _face(client, h)
    assert r.status_code == 429 and 60 <= int(r.headers["Retry-After"]) <= 86400
    assert r.json()["detail"] == "Too many attempts today. Try again tomorrow."
    n_calls = len(fake.calls)
    assert _face(client, h).status_code == 429 and len(fake.calls) == n_calls  # refused before any work

    me_id = client.get("/api/me", headers=h).json()["id"]

    async def age(session):  # a day later
        from sqlalchemy import update

        await session.execute(update(VerifyAttempt).where(VerifyAttempt.user_id == me_id).values(created_at=_now() - timedelta(hours=25)))
        await session.commit()

    _db(client, age)
    assert _face(client, h).status_code == 200


def test_quality_retries_are_capped_too(client, fake):
    h = _person(client, "+916000000011")
    fake.face = Liveness("retry", "More light needed", 0.0, 0.1)
    codes = [_face(client, h).status_code for _ in range(27)]
    assert codes[:25] == [200] * 25 and codes[25:] == [429, 429]


def test_face_check_against_the_stored_template(client, fake):
    h = _person(client, "+916000000012")
    r = _face(client, h, "/api/verify/face/check")
    assert r.status_code == 400 and r.json()["detail"] == "Verify your face first."
    fake.face = Liveness("passed", None, 0.9, 0.8, template=_vec(3))
    assert _face(client, h).json()["status"] == "passed"
    r = _face(client, h, "/api/verify/face/check")
    assert r.status_code == 200 and set(r.json()) == {"match", "score", "reason"}
    assert r.json()["match"] is True and r.json()["score"] > 0.99 and r.json()["reason"] is None
    fake.face = Liveness("passed", None, 0.9, 0.8, template=_vec(4))  # somebody else, live
    out = _face(client, h, "/api/verify/face/check").json()
    assert out["match"] is False and out["score"] < 0.4 and out["reason"] == "Face doesn't match"
    fake.face = Liveness("retry", "Follow the prompts", 0.1, 0.8)  # a photo of the right person
    assert _face(client, h, "/api/verify/face/check").json() == {"match": False, "score": 0.0, "reason": "Follow the prompts"}
    assert np.allclose(store.open_template(client.get("/api/me", headers=h).json()["id"], _state(client, h).face_template), _vec(3))  # untouched
    assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == 5  # checks have their own counter


# ---- ID ----------------------------------------------------------------------------------------------------------

def test_id_needs_a_passed_face_first(client, fake):
    h = _person(client, "+916000000013")
    r = _id(client, h)
    assert r.status_code == 400 and r.json()["detail"] == "Verify your face first."
    assert fake.calls == []


def test_id_verified_shape_and_badge(client, fake):
    h = _person(client, "+916000000014", "Anna Eriksson")
    _face(client, h)
    fake.id = _id_result()
    r = _id(client, h, "passport", back=True)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "status": "verified", "reason": None, "doc_type": "passport", "country": "UTO", "name_on_id": "Anna Maria Eriksson",
        "name_match": {"result": "match", "score": 0.93, "profile_name": "Anna Eriksson"},
        "face_match": {"result": "match", "score": 0.61},
        "checks": {"mrz_checksums": True, "aadhaar_signature": None, "expiry": "valid"},
        "dob_match": {"result": "match"},  # 7.1 contract: the answer gained `dob_match`
        "recover": None,  # 7.3 D: the identity-recovery offer, null on every answer but "recover"
    }
    assert fake.calls[-1] == ("id", "passport", "Anna Eriksson", True)
    me = client.get("/api/me", headers=h).json()
    assert me["id_verified"] is True and me["verified"] is True
    st = client.get("/api/verify/status", headers=h).json()
    assert (st["face"], st["id"], st["doc_type"], st["name_on_id"], st["attempts_left"]) == ("passed", "verified", "passport", "Anna Maria Eriksson", 4)
    row = _state(client, h)
    assert row.id_number_masked == "…02C3" and row.review_blob is None and row.decided_by == "auto"
    assert not settings.verify_dir.exists() or not any(settings.verify_dir.iterdir())  # no ID image kept
    # what the database row holds: no birth date, no document number
    cols = {c.name for c in VerifyState.__table__.columns}
    assert not {"dob", "birth", "date_of_birth", "id_number", "aadhaar_number", "document_number"} & cols


def test_id_failed_retry_and_bad_input(client, fake):
    h = _person(client, "+916000000015")
    _face(client, h)
    # 7.3 C: an unknown document type (a library card, or `pan`, which is no longer accepted) answers 422
    r = client.post("/api/verify/id", data={"doc_type": "library_card"}, files={"front": ("f.jpg", JPG, "image/jpeg")}, headers=h)
    assert (r.status_code, r.json()["detail"]) == (422, "This ID isn't accepted"), r.text
    assert client.post("/api/verify/id", data={"doc_type": "auto"}, headers=h).status_code in (400, 422)
    big = {"front": ("f.jpg", JPG + b"\0" * (3 * 1024 * 1024), "image/jpeg")}
    assert client.post("/api/verify/id", data={"doc_type": "auto"}, files=big, headers=h).status_code == 413
    assert fake.calls[-1][0] == "face"
    fake.id = _id_result("retry", "Photo is blurry", name=None, match="mismatch", face="no_face", score=0.0, counted=False)
    out = _id(client, h).json()
    assert out["status"] == "retry" and out["reason"] == "Photo is blurry" and out["name_on_id"] is None
    assert client.get("/api/verify/status", headers=h).json() | {"updated_at": None} == {
        "consented": True, "face": "passed", "id": "none", "doc_type": None, "name_on_id": None, "attempts_left": 5, "updated_at": None, "dob_set": True}
    fake.id = _id_result("failed", "Name doesn't match your profile", name="Maria Svensson", match="mismatch")
    out = _id(client, h).json()
    assert out["status"] == "failed" and out["name_match"]["result"] == "mismatch"
    st = client.get("/api/verify/status", headers=h).json()
    assert st["id"] == "failed" and st["attempts_left"] == 4 and client.get("/api/me", headers=h).json()["id_verified"] is False
    fake.id = _id_result("failed", "This ID has expired", expiry="expired")
    assert _id(client, h).json()["checks"]["expiry"] == "expired"
    fake.id = _id_result()
    assert _id(client, h).json()["status"] == "verified"
    fake.id = _id_result("failed", "Face doesn't match your ID", face="mismatch", score=0.1)
    assert _id(client, h).json()["status"] == "failed"
    assert client.get("/api/verify/status", headers=h).json()["id"] == "verified"  # an earlier verification stands
    fake.id = _id_result()
    assert _id(client, h).status_code == 200
    r = _id(client, h)
    assert r.status_code == 429 and "Retry-After" in r.headers  # 5 ID attempts a day


def test_review_keeps_encrypted_images_for_the_operator(client, fake, tmp_path):
    h = _person(client, "+916000000016", "Anna Eriksson")
    me_id = client.get("/api/me", headers=h).json()["id"]
    _face(client, h)
    fake.id = _id_result("review", None, match="partial", score=0.34, face="mismatch")
    out = _id(client, h, back=True).json()
    assert out["status"] == "review" and out["reason"] is None
    assert client.get("/api/me", headers=h).json()["id_verified"] is False
    row = _state(client, h)
    blob = settings.verify_dir / f"{row.review_blob}.bin"
    assert blob.is_file() and JPG not in blob.read_bytes()  # sealed
    assert store.load_review(me_id, row.review_blob) == {"front": JPG, "back": JPG + b"b"}
    assert timedelta(days=6, hours=23) < row.review_until.replace(tzinfo=None) - _now().replace(tzinfo=None) <= timedelta(days=7)

    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["list"], out, False) == 0
    assert me_id[:8] in out.getvalue() and "review" in out.getvalue() and "Anna Maria Eriksson" in out.getvalue()
    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["show", me_id[:8], "--images", str(tmp_path / "look")], out, False) == 0
    assert "Name match    partial" in out.getvalue() and "0.34" in out.getvalue()
    assert (tmp_path / "look" / f"{me_id[:8]}-front.jpg").read_bytes() == JPG
    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["approve", "@" + client.get("/api/me", headers=h).json()["username"]], out, False) == 0
    assert not blob.exists()
    assert client.get("/api/me", headers=h).json()["verified"] is True
    assert client.get("/api/verify/status", headers=h).json()["id"] == "verified"
    assert _state(client, h).decided_by == "operator"
    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["reject", me_id, "--reason", "Photo edited"], out, False) == 0
    assert client.get("/api/me", headers=h).json()["id_verified"] is False
    assert _state(client, h).id_reason == "Photo edited" and client.get("/api/verify/status", headers=h).json()["id"] == "failed"
    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["list"], out, False) == 0 and me_id[:8] not in out.getvalue()


def test_operator_cannot_approve_without_a_face(client, fake):
    h = _person(client, "+916000000017")
    me_id = client.get("/api/me", headers=h).json()["id"]
    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["approve", me_id], out, False) == 1 and "face check" in out.getvalue()
    assert client.portal.call(verify_tool.run, ["show", "nobody"], io.StringIO(), False) == 1
    assert client.get("/api/me", headers=h).json()["id_verified"] is False


def test_review_images_are_purged_after_7_days(client, fake):
    h = _person(client, "+916000000018")
    _face(client, h)
    fake.id = _id_result("review", None, match="partial")
    _id(client, h)
    row = _state(client, h)
    blob = settings.verify_dir / f"{row.review_blob}.bin"
    assert blob.is_file()
    assert _sweep(client, _now() + timedelta(days=6, hours=23))["verify"]["review_images"] == 0 and blob.is_file()
    assert _sweep(client, _now() + timedelta(days=7, minutes=1))["verify"]["review_images"] == 1
    assert not blob.exists()
    row = _state(client, h)
    assert row.review_blob is None and row.id_status == "failed" and "timed out" in row.id_reason
    # a new review replaces the old images instead of piling up
    fake.id = _id_result("review", None, match="partial")
    _id(client, h)
    first = _state(client, h).review_blob
    _id(client, h)
    second = _state(client, h).review_blob
    assert first != second and not (settings.verify_dir / f"{first}.bin").exists() and (settings.verify_dir / f"{second}.bin").exists()


# ---- badges can't be set any other way ----------------------------------------------------------------------------

def test_client_cannot_set_badges(client):
    h = _person(client, "+916000000019")
    r = client.patch("/api/me", json={"face_verified": True}, headers=h)
    assert r.status_code == 200 and r.json()["face_verified"] is False  # accepted for old apps, ignored
    assert client.patch("/api/me", json={"id_verified": True}, headers=h).status_code == 422
    r = client.post("/api/me/id-photo", files={"file": ("id.jpg", JPG, "image/jpeg")}, headers=h)
    assert r.status_code == 200 and r.json()["id_verified"] is False and r.json()["verified"] is False
    assert client.get("/api/me/id-photo", headers=h).status_code == 404


def test_reenrolling_another_face_after_id_verification_is_refused(client, fake):
    h = _person(client, "+916000000020")
    fake.face = Liveness("passed", None, 0.9, 0.8, template=_vec(5))
    _face(client, h)
    fake.id = _id_result()
    _id(client, h)
    fake.face = Liveness("passed", None, 0.9, 0.8, template=_vec(6))  # a different live person
    out = _face(client, h).json()
    assert out["status"] == "failed" and out["reason"] == "This doesn't match your verified face"
    me_id = client.get("/api/me", headers=h).json()["id"]
    assert np.allclose(store.open_template(me_id, _state(client, h).face_template), _vec(5))
    assert client.get("/api/me", headers=h).json()["verified"] is True
    fake.face = Liveness("passed", None, 0.9, 0.8, template=_vec(5))  # the same person may refresh their template
    assert _face(client, h).json()["status"] == "passed"


# ---- name change --------------------------------------------------------------------------------------------------

def test_name_change_rechecks_the_verified_id(client, fake):
    h = _person(client, "+916000000021", "Anna Eriksson")
    _face(client, h)
    fake.id = _id_result(name="Anna Maria Eriksson")
    _id(client, h)
    # still the same person as far as the ID says
    assert client.patch("/api/me", json={"name": "Anna Maria Eriksson"}, headers=h).json()["id_verified"] is True
    assert client.patch("/api/me", json={"name": "Eriksson Anna"}, headers=h).json()["verified"] is True
    assert client.patch("/api/me", json={"headline": "CEO"}, headers=h).json()["verified"] is True
    # only partly -> the operator decides
    assert client.patch("/api/me", json={"name": "Anna Svensson Eriksson"}, headers=h).json()["id_verified"] is False
    st = client.get("/api/verify/status", headers=h).json()
    assert st["id"] == "review" and st["name_on_id"] == "Anna Maria Eriksson"
    assert _state(client, h).id_reason == "Your name no longer matches your ID" and _state(client, h).decided_by == "name_change"
    # changing back does not restore the badge by itself (it went to the operator)
    assert client.patch("/api/me", json={"name": "Anna Eriksson"}, headers=h).json()["id_verified"] is False
    assert client.portal.call(verify_tool.run, ["approve", client.get("/api/me", headers=h).json()["id"]], io.StringIO(), False) == 0
    assert client.get("/api/me", headers=h).json()["verified"] is True
    # another person's name -> failed
    r = client.patch("/api/me", json={"name": "Maria Svensson"}, headers=h).json()
    assert r["id_verified"] is False and r["verified"] is False and r["face_verified"] is True
    st = client.get("/api/verify/status", headers=h).json()
    assert st["id"] == "failed" and _state(client, h).id_reason == "Your name no longer matches your ID"


# ---- deletion -----------------------------------------------------------------------------------------------------

def test_delete_account_removes_all_verification_data(client, fake):
    h = _person(client, "+916000000022")
    me_id = client.get("/api/me", headers=h).json()["id"]
    _face(client, h)
    fake.id = _id_result("review", None, match="partial")
    _id(client, h)
    _start(client, h)
    blob = settings.verify_dir / f"{_state(client, h).review_blob}.bin"
    assert blob.is_file()

    async def counts(session):
        from sqlalchemy import func, select

        return [(await session.execute(select(func.count()).select_from(m).where(m.user_id == me_id))).scalar_one() for m in (VerifyState, VerifySession, VerifyAttempt)]

    assert all(n >= 1 for n in _db(client, counts))
    r = client.request("DELETE", "/api/me", json={"confirm": "DELETE"}, headers=h)
    assert r.status_code == 200, r.text
    assert _db(client, counts) == [0, 0, 0] and not blob.exists()
    assert _db(client, lambda s: s.get(User, me_id)) is None


def test_consent_withdrawn_and_three_year_retention(client, fake):
    h = _person(client, "+916000000023")
    me_id = client.get("/api/me", headers=h).json()["id"]
    _face(client, h)
    fake.id = _id_result()
    _id(client, h)
    assert client.get("/api/me", headers=h).json()["verified"] is True
    # "delete my verification data" (the operator does it on request): everything goes, the account stays
    out = io.StringIO()
    assert client.portal.call(verify_tool.run, ["forget", me_id], out, False) == 0
    assert _state(client, h) is None
    me = client.get("/api/me", headers=h).json()
    assert (me["face_verified"], me["id_verified"], me["name"]) == (False, False, "Anna Eriksson")
    assert client.get("/api/verify/status", headers=h).json()["consented"] is False  # the consent record went with it
    # verify again, then stay away for three years: the sweeper deletes the template
    client.post("/api/verify/consent", json=CONSENT, headers=h)
    _face(client, h)
    assert _state(client, h).face_template
    assert _sweep(client, _now() + timedelta(days=3 * 365 - 2))["verify"]["retention"] == 0
    assert _state(client, h).face_template
    assert _sweep(client, _now() + timedelta(days=3 * 365 + 2))["verify"]["retention"] >= 1
    assert _state(client, h) is None and client.get("/api/me", headers=h).json()["face_verified"] is False


def test_privacy_page_has_the_biometric_section(client):
    t = client.get("/legal/privacy").text
    for needle in ("Face and ID verification (biometric data)", "explicit consent", "at most 7 days", "never store your Aadhaar number",
                   "Withdrawing consent", "3 years", "face template"):
        assert needle in t, needle
    assert "runs on your device" not in t  # the 5.2 wording about an on-device face check is gone


# ---- 6.0.1: the guided challenge ---------------------------------------------------------------------------------

def _pose(client, h, session_id, step, extra=None, **spec):
    return client.post("/api/verify/face/pose", data={"session_id": session_id, "step": step, **(extra or {})},
                       files={"frame": ("p.jpg", JPG + json.dumps(spec).encode(), "image/jpeg")}, headers=h)


def test_guided_face_challenge(client, fake):
    h = _person(client, "+916000000024")
    s = _start(client, h)
    sid, order = s["session_id"], s["challenges"]
    r = _pose(client, h, sid, "front", faces=0)
    assert r.status_code == 200 and r.json() == {"face": False, "ok": False, "progress": 0.0, "hint": "Bring your face into the oval",
                                                 "yaw": 0.0, "pitch": 0.0, "next": "front", "done": False}
    assert _pose(client, h, sid, "front").json()["progress"] == 0.5
    r = _pose(client, h, sid, "front").json()
    assert r["ok"] is True and r["progress"] == 1.0 and r["next"] == order[1] and r["done"] is False
    # the app shows the wrong step -> 409 with the step the server is on
    r = _pose(client, h, sid, "front")
    assert r.status_code == 409 and r.json()["next"] == order[1] and "detail" in r.json()
    sign = 1 if order[1] == "turn_left" else -1
    r = _pose(client, h, sid, order[1], yaw=0.01).json()  # not moving: the bar stays where it is
    assert (r["ok"], r["progress"], r["hint"], r["next"]) == (False, 0.0, "Turn a little more", order[1])
    assert _pose(client, h, sid, order[1], yaw=-0.2 * sign, aspect=0.93).json()["hint"] == "Turn the other way"
    for want in (0.5, 1.0):
        r = _pose(client, h, sid, order[1], yaw=0.15 * sign, aspect=0.95).json()
        assert r["ok"] is True and r["progress"] == want and abs(r["yaw"]) > 15
    assert r["next"] == order[2]
    for _ in range(2):
        r = _pose(client, h, sid, order[2], yaw=-0.15 * sign, aspect=0.95).json()
    assert r["next"] == "nod"
    # day 4: the first usable nod frame is the rest position, kept (ok) so the final check sees the whole nod
    r = _pose(client, h, sid, "nod", pitch=0.58).json()
    assert (r["ok"], r["progress"], r["hint"]) == (True, 0.0, None)
    assert _pose(client, h, sid, "nod", pitch=0.59).json()["hint"] == "Nod down, then up"
    r = _pose(client, h, sid, "nod", pitch=0.66).json()
    assert (r["ok"], r["progress"], r["done"]) == (True, 0.5, False) and r["pitch"] > 9
    r = _pose(client, h, sid, "nod", pitch=0.59).json()
    assert r == {"face": True, "ok": True, "progress": 1.0, "hint": None, "yaw": 0.0, "pitch": 1.4, "next": None, "done": True}
    assert _pose(client, h, sid, "nod").json()["done"] is True  # asking again changes nothing
    assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == 5  # guidance is not an attempt
    # then the final upload with the kept frames, on the same session
    assert _face(client, h, session_id=sid, steps=[x for st in order for x in (st, st)]).json()["status"] == "passed"
    assert fake.guided is True  # the final check knows the server watched this session
    _face(client, h)
    assert fake.guided is False  # a session that skipped the guidance gets the full pose limits
    assert _pose(client, h, sid, "front").status_code == 400  # the session is used up


def test_pose_rules(client, fake):
    h = _person(client, "+916000000025")  # night 5 (A5): guidance needs consent too (it is a picture of a face)
    other = _person(client, "+916000000026", "Other Person")
    sid = _start(client, h)["session_id"]
    assert _pose(client, other, sid, "front").status_code == 400
    assert _pose(client, h, "nope", "front").status_code == 400
    assert client.post("/api/verify/face/pose", data={"session_id": sid, "step": "front"}, headers=h).status_code == 400  # no frame
    big = {"frame": ("p.jpg", JPG + b"\0" * (60 * 1024), "image/jpeg")}
    assert client.post("/api/verify/face/pose", data={"session_id": sid, "step": "front"}, files=big, headers=h).status_code == 413
    h2 = sign_in(client, "+916000000027", "Web Two", "webtwo", verify_all=False, register=False)
    h2, _, keys = register_phone(client, h2)
    web = link_web(client, h2, keys)[0]
    r = _pose(client, web, sid, "front")
    assert r.status_code == 403 and r.json()["detail"] == "Only your phone can do this."
    # mirrored preview frames: say so, and the final upload follows
    _pose(client, h, sid, "front", extra={"mirrored": "true"})
    assert fake.calls[-1] == ("pose", "front", True)
    # 600 calls per session
    async def many(session):
        vs = await session.get(VerifySession, sid)
        st = json.loads(vs.state)
        st["calls"] = 600
        vs.state = json.dumps(st)
        await session.commit()

    _db(client, many)
    assert _pose(client, h, sid, "front").status_code == 429
    # a guided session lives on while there is progress, but not for ever
    sid = _start(client, h)["session_id"]

    async def nearly_over(session, created_ago=100, left=5):
        vs = await session.get(VerifySession, sid)
        vs.created_at, vs.expires_at = _now() - timedelta(seconds=created_ago), _now() + timedelta(seconds=left)
        await session.commit()

    _db(client, nearly_over)
    assert _pose(client, h, sid, "front").json()["ok"] is True

    async def expiry(session):
        return (await session.get(VerifySession, sid)).expires_at

    left = (_db(client, expiry).replace(tzinfo=None) - _now().replace(tzinfo=None)).total_seconds()
    assert 50 < left <= 60
    _db(client, lambda s: nearly_over(s, created_ago=299, left=0.5))
    _pose(client, h, sid, "front")
    assert (_db(client, expiry).replace(tzinfo=None) - _now().replace(tzinfo=None)).total_seconds() < 2  # capped at 300 s in all
