"""Night 5, A5: the live guidance (POST /api/verify/face/start and /face/pose) as a free ride.

A guidance frame is "not an attempt" (VERIFY-CONTRACT.md 6.0.1), which is right for a person holding a phone: the
app sends 3 to 4 a second, one at a time. For somebody with a script it meant:

  * no consent was needed, although every frame is a picture of a face that the server runs a face detector on
    (the apps promise "Nothing is captured or uploaded before I agree"; VERIFICATION.md §6: consent "before any
    upload");
  * /face/start had no limit at all, and each new session brought 600 more pose calls, so the 600 was no limit;
  * the 600 itself was read, incremented and written back per request, so frames sent together all counted as one;
  * every pose frame waits for one of the two worker slots that the real face and ID checks also need, and one
    account could queue as many as it liked in front of everybody else.

Now: consent first; 40 sessions and 1,800 frames per account per 10 minutes (a person never comes near either);
at most two frames of one account in the queue at a time."""

import asyncio
import json
import time

import httpx
import pytest
from test_two_phones import JPG
from test_verify_api import CONSENT, _nobody_else_enrolled, _person, _pose, _start, fake  # noqa: F401  (fixtures)

from app.main import app
from app.routers import verify as verify_mod
from app.verify import pipeline

_n = iter(range(100, 999))


def _phone() -> str:
    return f"+919055100{next(_n):03d}"


def _reset():
    for name in ("start_limit", "pose_limit"):
        if hasattr(verify_mod, name):
            getattr(verify_mod, name).hits.clear()
    getattr(verify_mod, "_posing", {}).clear()


@pytest.fixture(autouse=True)
def _fresh_budgets():
    _reset()
    yield
    _reset()


# ---- consent ------------------------------------------------------------------------------------------------------

def test_no_face_frame_is_looked_at_before_consent(client, fake):
    h = _person(client, _phone(), "N5a5 Noconsent", consent=False)
    r = client.post("/api/verify/face/start", headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "Agree to the face and ID check first.", r.text
    # a session from before consent was withdrawn (or made by an older server) does not help either
    assert client.post("/api/verify/consent", json=CONSENT, headers=h).status_code == 200
    sid = _start(client, h)["session_id"]
    me = client.get("/api/me", headers=h).json()["id"]  # asked here: the helper below runs on the server's own loop

    async def withdraw(s):
        from sqlalchemy import update

        from app.models import VerifyState

        await s.execute(update(VerifyState).where(VerifyState.user_id == me).values(consent_version=None))
        await s.commit()

    from test_features_51 import _db

    _db(client, withdraw)
    r = _pose(client, h, sid, "front")
    assert r.status_code == 403 and r.json()["detail"] == "Agree to the face and ID check first.", r.text
    assert fake.calls == [], "a frame was analysed without consent"


# ---- how many ----------------------------------------------------------------------------------------------------

def test_sessions_are_limited_per_account(client, fake):
    h, other = _person(client, _phone(), "N5a5 Starter"), _person(client, _phone(), "N5a5 Bystander")
    limit = verify_mod.start_limit.limit
    assert 25 <= limit <= 60 and verify_mod.start_limit.window == 600  # a person restarting every 30 s makes 20
    for _ in range(limit):
        assert client.post("/api/verify/face/start", headers=h).status_code == 200
    r = client.post("/api/verify/face/start", headers=h)
    assert r.status_code == 429 and "\u2014" not in r.json()["detail"], r.text
    assert client.post("/api/verify/face/start", headers=other).status_code == 200  # per account, nobody else waits


def test_frames_are_limited_per_account_across_sessions(client, fake, monkeypatch):
    """600 a session was the only limit, and a new session was free: 600 x as many sessions as you like."""
    assert verify_mod.pose_limit.limit == 1800 and verify_mod.pose_limit.window == 600  # 3 a second, the app's pace
    monkeypatch.setattr(verify_mod.pose_limit, "limit", 5)
    h, other = _person(client, _phone(), "N5a5 Poser"), _person(client, _phone(), "N5a5 Neighbour")
    seen = []
    for _ in range(3):  # three sessions, three frames each
        sid = _start(client, h)["session_id"]
        seen += [_pose(client, h, sid, "front", faces=0).status_code for _ in range(3)]
    assert seen == [200] * 5 + [429] * 4, seen
    assert len([c for c in fake.calls if c[0] == "pose"]) == 5, "frames past the limit still reached the detector"
    sid = _start(client, other)["session_id"]
    assert _pose(client, other, sid, "front", faces=0).status_code == 200


def test_one_account_cannot_fill_the_queue(client, fake, monkeypatch):
    """Ten frames sent together: two are taken, the rest are told to wait. Before, all ten queued for the two worker
    slots that everybody's face and ID checks share, and all ten counted as ONE of the session's 600."""
    h = _person(client, _phone(), "N5a5 Flood")
    sid = _start(client, h)["session_id"]
    real = verify_mod._work

    async def slow_work(fn, *args):
        await asyncio.sleep(0.3)  # the frames are all in before the first one is answered
        return await real(fn, *args)

    monkeypatch.setattr(verify_mod, "_work", slow_work)
    body = {"session_id": sid, "step": "front"}
    frame = JPG + json.dumps({"faces": 0}).encode()

    async def flood():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
            return await asyncio.gather(*[c.post("/api/verify/face/pose", data=body, files={"frame": ("p.jpg", frame, "image/jpeg")},
                                                 headers=h) for _ in range(10)])

    answers = client.portal.call(flood)
    codes = sorted(r.status_code for r in answers)
    assert codes == [200] * verify_mod.MAX_POSING + [429] * (10 - verify_mod.MAX_POSING), codes
    refused = next(r for r in answers if r.status_code == 429)
    assert refused.headers.get("retry-after") == "1" and "\u2014" not in refused.json()["detail"]
    assert verify_mod._posing == {}, "the in-flight count leaked"
    # and afterwards the account works as before
    assert _pose(client, h, sid, "front", faces=0).status_code == 200


def test_the_in_flight_count_is_given_back_when_a_frame_fails(client, fake, monkeypatch):
    h = _person(client, _phone(), "N5a5 Crash")
    sid = _start(client, h)["session_id"]

    async def broken(fn, *args):
        raise pipeline.BadUpload("The frame must be a JPEG image.")

    monkeypatch.setattr(verify_mod, "_work", broken)
    for _ in range(verify_mod.MAX_POSING + 2):
        assert _pose(client, h, sid, "front", faces=0).status_code == 400
    assert verify_mod._posing == {}


def test_a_person_at_the_apps_pace_is_never_limited(client, fake):
    """One whole guided session, frame after frame as the app sends them, and the next one straight after."""
    h = _person(client, _phone(), "N5a5 Honest")
    t0 = time.monotonic()
    for _ in range(2):
        s = _start(client, h)
        sid, order = s["session_id"], s["challenges"]
        sign = 1 if order[1] == "turn_left" else -1
        frames = ([("front", {})] * 2 + [(order[1], {"yaw": 0.15 * sign, "aspect": 0.95})] * 2
                  + [(order[2], {"yaw": -0.15 * sign, "aspect": 0.95})] * 2
                  + [("nod", {"pitch": 0.58}), ("nod", {"pitch": 0.66}), ("nod", {"pitch": 0.59})])
        for step, spec in frames:
            r = _pose(client, h, sid, step, **spec)
            assert r.status_code == 200, r.text
        assert r.json()["done"] is True
    assert time.monotonic() - t0 < 30
