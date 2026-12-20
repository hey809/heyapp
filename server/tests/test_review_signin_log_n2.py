"""Night 2 (lead's request): every sign-in to a reviewer account leaves a WARNING in the server log, so the operator
can see when an App Store / Play reviewer — or anyone who learnt the fixed code — used it. The phone number is
masked the v8.0 way (app/sms.py mask_phone: last 4 digits only); the code never appears."""

import logging

from app.config import settings


def test_a_reviewer_sign_in_is_logged_masked(client, monkeypatch, caplog):
    monkeypatch.setattr(settings, "review_phone", "+1 000 000 7781")
    monkeypatch.setattr(settings, "review_code", "975310")
    caplog.set_level(logging.INFO)
    client.post("/api/auth/start", json={"phone": "+10000007781"})
    r = client.post("/api/auth/verify", json={"phone": "+10000007781", "code": "975310"})
    assert r.status_code == 200, r.text
    hits = [rec for rec in caplog.records if rec.levelno >= logging.WARNING and "review" in rec.getMessage().lower()]
    assert hits, [rec.getMessage() for rec in caplog.records]
    msg = hits[-1].getMessage()
    assert "…7781" in msg
    assert "10000007781" not in msg and "975310" not in msg


def test_a_wrong_code_for_a_reviewer_number_is_not_logged_as_a_sign_in(client, monkeypatch, caplog):
    monkeypatch.setattr(settings, "review_phone", "+1 000 000 7782")
    monkeypatch.setattr(settings, "review_code", "975310")
    caplog.set_level(logging.INFO)
    r = client.post("/api/auth/verify", json={"phone": "+10000007782", "code": "111111"})
    assert r.status_code == 400
    assert not [rec for rec in caplog.records if "review account signed in" in rec.getMessage().lower()]
