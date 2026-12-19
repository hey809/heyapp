"""The daily verification limit holds when attempts arrive together.

`_attempt` (app/routers/verify.py) counted today's attempts, then booked one — two statements. Its docstring said
"so parallel requests can't slip past the limit", but they could: three requests arriving at once with 4 of 5
attempts used all counted 4, all booked, and the person got 7 face checks (each one seconds of CPU on the server).
Now the person's row is locked before counting, so the count and the booking happen as one step.

The sleep inside the count holds every caller in the window between counting and booking, so the test shows the
interleaving deterministically instead of hoping for it.
"""

import asyncio

from sqlalchemy import func, select
from test_two_phones import sign_in

from app.db import SessionLocal
from app.models import VerifyAttempt
from app.routers import verify as verify_mod


def test_three_attempts_at_once_cannot_pass_a_limit_of_one_left(client, monkeypatch):
    h = sign_in(client, "+919370000001", "Att Empt", "attempt80x")
    uid = client.get("/api/me", headers=h).json()["id"]
    limit = verify_mod.DAILY["face"]

    async def setup():
        async with SessionLocal() as s:
            for _ in range(limit - 1):
                s.add(VerifyAttempt(user_id=uid, kind="face", counted=True))
            await s.commit()

    client.portal.call(setup)

    real_used = verify_mod._used

    async def slow_used(session, user_id, kind):
        out = await real_used(session, user_id, kind)
        await asyncio.sleep(0.2)  # everyone has counted before anyone books
        return out

    monkeypatch.setattr(verify_mod, "_used", slow_used)

    async def one():
        async with SessionLocal() as s:
            try:
                await verify_mod._attempt(s, uid, "face")
                return "booked"
            except Exception as exc:  # noqa: BLE001
                return getattr(exc, "status_code", repr(exc))

    async def three():
        return await asyncio.gather(one(), one(), one())

    results = client.portal.call(three)

    async def count():
        async with SessionLocal() as s:
            return (await s.execute(select(func.count()).select_from(VerifyAttempt).where(
                VerifyAttempt.user_id == uid, VerifyAttempt.kind == "face"))).scalar_one()

    assert sorted(map(str, results)) == ["429", "429", "booked"], results
    assert client.portal.call(count) == limit, "the daily limit was overshot by attempts that arrived together"
