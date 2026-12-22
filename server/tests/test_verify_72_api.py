"""7.2 at the API: the decision breakdown is kept with the result (so the operator's review site can explain a case
and the thresholds can be tuned from real ones), the identity rules go through the same engine, and nothing personal
ends up in the breakdown. The models are the stand-in of test_verify_api.py."""
import json

import pytest
from test_verify_71_api import _enrolled, _show  # noqa: F401
from test_verify_api import DOB, _id, _id_result, _nobody_else_enrolled, _state, fake  # noqa: F401

from app.verify import decide

_seed = iter(range(7200, 7899))


def scored(**over):
    """An IdResult as pipeline.run_id hands it over: with the engine's own breakdown in `detail["why"]`."""
    sig = decide.signals(**{"name": "match", "face": 0.61, "face_found": True, "integrity": "signed",
                            "expiry": "valid", "number": True, "sharpness": 500.0, **over})
    d = decide.decide(sig)
    return _id_result(status=d.status, reason=d.reason, match=sig["name"], face=("match" if sig["face_band"] in ("strong", "match") else "mismatch"),
                      score=sig["face"] or 0.0, detail={"why": d.why})


def test_the_decision_breakdown_is_kept_with_the_result(client, fake):
    h = _enrolled(client, fake, "+916200000001")
    fake.id = scored()
    assert _id(client, h).json()["status"] == "verified"
    why = json.loads(_state(client, h).id_why)
    assert why["signals"]["name"] == "match" and why["signals"]["dob"] == "match"
    assert why["total"] >= why["verify_at"] and "0.62" in why["rule"]
    assert set(why["points"]) >= {"name", "face", "integrity", "dates", "dob", "number", "sharpness"}


def test_the_breakdown_holds_no_name_no_number_and_no_date(client, fake):
    h = _enrolled(client, fake, "+916200000002", name="Anna Eriksson")
    fake.id = scored()
    _id(client, h)
    stored = _state(client, h).id_why
    for secret in ("anna", "eriksson", "02C3", DOB, "1990", "05-17"):
        assert secret.lower() not in stored.lower(), secret


def test_a_review_keeps_the_reason_it_is_in_review(client, fake):
    h = _enrolled(client, fake, "+916200000003")
    # day 4: a partial name fails now; a QR whose signature does not verify is still a person's decision
    fake.id = scored(integrity="tampered", face=0.39)
    out = _id(client, h).json()
    assert out["status"] == "review"
    why = json.loads(_state(client, h).id_why)
    assert "signature" in why["rule"] and why["signals"]["face_band"] == "match"


def test_an_agreeing_birth_date_lifts_a_card_that_was_just_short(client, fake, monkeypatch):
    """The pipeline cannot know the profile's birth date; the router can, and the engine re-scores with it.
    (Day 4: a card with no portrait only gets this far with VERIFY_ID_REQUIRE_PORTRAIT off.)"""
    monkeypatch.setattr(decide.settings, "verify_id_require_portrait", False)
    short = scored(face=None, face_found=False, integrity="guess", expiry="unknown", number=False, sharpness=10.0)
    assert short.status == "review" and short.detail["why"]["total"] < decide.VERIFY_AT
    h = _enrolled(client, fake, "+916200000004")
    fake.id = short
    assert _id(client, h).json()["status"] == "verified"
    assert json.loads(_state(client, h).id_why)["signals"]["dob"] == "match"


def test_the_operator_tool_prints_the_deciding_rule(client, fake):
    h = _enrolled(client, fake, "+916200000005")
    fake.id = scored(integrity="tampered", face=0.39)
    _id(client, h)
    shown = _show(client, client.get("/api/me", headers=h).json()["id"])
    assert "Why" in shown and "signature" in shown
    assert "name 0.42" in shown and "face 0.34" in shown  # the per-signal points, for tuning from real cases
    assert DOB not in shown


def test_an_older_database_without_the_column_still_works(tmp_path):
    """The 7.2 column is added to an existing database by app/db.py (as every column since 6.0 is)."""
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db import add_missing_columns

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/old.db")
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE verify_state (user_id TEXT PRIMARY KEY, id_status TEXT)"))
            await conn.execute(text("CREATE TABLE verify_sessions (id TEXT PRIMARY KEY)"))
            await conn.execute(text("CREATE TABLE users (id TEXT PRIMARY KEY)"))
            await add_missing_columns(conn)
            cols = [r[1] for r in (await conn.execute(text("PRAGMA table_info(verify_state)"))).all()]
        await engine.dispose()
        return cols

    assert "id_why" in asyncio.run(run())


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", __file__, "-p", "no:cacheprovider"]))
