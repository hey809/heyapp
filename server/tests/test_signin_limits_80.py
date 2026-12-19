"""Sign-in codes: limits per phone number, and a banned number that looks like any other.

Before 8.0 the only limit on /auth/start was 20 requests per 5 minutes per IP ADDRESS. Each request can send a
paid SMS, so anyone with a few addresses could (a) run up the SMS bill without end and (b) bomb one person's phone
with codes. Limits keyed on the PHONE NUMBER close both, whatever the attacker's addresses.

And /auth/start answered 403 "This account has been suspended." for a banned number to anyone who typed it — a
free oracle for "does this number belong to a banned account?". Now a banned number gets exactly what any number
gets; only someone who then types the right code (i.e. holds the phone) is told it is suspended.
"""

import pytest

from app import sms as sms_mod
from app.security import phone_code_limit, phone_verify_limit


@pytest.fixture
def twilio(monkeypatch):
    """The production path: Twilio sends and checks the code. Counts real sends (each one costs money)."""
    sent: list[str] = []

    async def send(phone):
        sent.append(phone)
        return True, "pending"

    async def check(phone, code):
        return code == "123456", "approved" if code == "123456" else "pending"

    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)
    monkeypatch.setattr(sms_mod, "send_verification", send)
    monkeypatch.setattr(sms_mod, "check_verification", check)
    return sent


def _start(client, phone, **kw):
    return client.post("/api/auth/start", json={"phone": phone, **kw})


def _sentence(r):
    d = r.json().get("detail")
    assert isinstance(d, str) and d.strip(), r.text
    return d


# ---- per phone number ---------------------------------------------------------------------------------

def test_one_number_cannot_be_sent_codes_without_end(client, twilio):
    """The SMS-bombing case: one victim, many requests. The IP limit is cleared between calls to stand in for an
    attacker rotating addresses — the per-number limit must hold by itself."""
    from app.security import auth_limit

    phone = "+919100000001"
    codes = []
    for _ in range(12):
        auth_limit.hits.clear()  # a fresh address every time
        codes.append(_start(client, phone).status_code)
    assert codes.count(200) == phone_code_limit.limit, codes
    assert codes[-1] == 429, codes
    assert len(twilio) == phone_code_limit.limit, f"{len(twilio)} paid SMS went to one number"


def test_the_refusal_is_a_sentence_the_app_can_show(client, twilio):
    phone = "+919100000002"
    for _ in range(phone_code_limit.limit):
        assert _start(client, phone).status_code == 200
    r = _start(client, phone)
    assert r.status_code == 429
    assert "number" in _sentence(r).lower()


def test_another_number_is_not_affected(client, twilio):
    for _ in range(phone_code_limit.limit + 1):
        _start(client, "+919100000003")
    assert _start(client, "+919100000004").status_code == 200


def test_review_accounts_are_exempt_because_they_cost_nothing(client, monkeypatch, twilio):
    """App Store reviewers sign in over and over with a fixed code and no SMS. Locking them out mid-review would
    be a self-inflicted rejection."""
    from app.config import settings

    monkeypatch.setattr(settings, "review_phone", "+10000000001")
    monkeypatch.setattr(settings, "review_code", "424242")
    for _ in range(phone_code_limit.limit + 3):
        assert _start(client, "+10000000001").status_code == 200
    assert twilio == []


def test_guessing_codes_for_one_number_is_bounded_on_every_provider(client, twilio):
    """Twilio limits attempts per verification, but each new /auth/start makes a new verification — so the server
    bounds guesses per NUMBER itself."""
    phone = "+919100000005"
    _start(client, phone)
    results = [client.post("/api/auth/verify", json={"phone": phone, "code": f"{i:06d}"}).status_code
               for i in range(phone_verify_limit.limit + 3)]
    assert results[:phone_verify_limit.limit] == [400] * phone_verify_limit.limit, results
    assert results[-1] == 429, results
    # even the right code waits now: otherwise the limit is just a speed bump for a guesser
    r = client.post("/api/auth/verify", json={"phone": phone, "code": "123456"})
    assert r.status_code == 429
    _sentence(r)


def test_the_limits_are_forgotten_between_tests(client):
    """conftest must clear these, or the suite becomes order-dependent (it has been, twice)."""
    assert not phone_code_limit.hits and not phone_verify_limit.hits


# ---- a banned number looks like any number --------------------------------------------------------------

def _ban(client, phone):
    from sqlalchemy import update

    from app.db import SessionLocal, utcnow
    from app.models import User

    async def run():
        async with SessionLocal() as s:
            await s.execute(update(User).where(User.phone == phone).values(banned_at=utcnow(), ban_reason="test"))
            await s.commit()

    client.portal.call(run)


def test_start_does_not_reveal_a_banned_number(client):
    from test_two_phones import sign_in

    banned, fresh = "+919100000010", "+919100000011"
    sign_in(client, banned, "Ban Ned", "banned80x")
    _ban(client, banned)
    a, b = _start(client, banned), _start(client, fresh)
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert set(a.json()) == set(b.json()), "the shape of the answer gives the banned number away"
    assert a.json()["is_new"] == b.json()["is_new"]


def test_a_wrong_code_does_not_reveal_a_banned_number_either(client):
    from test_two_phones import sign_in

    banned = "+919100000012"
    sign_in(client, banned, "Ban Two", "bantwo80x")
    _ban(client, banned)
    _start(client, banned)
    r = client.post("/api/auth/verify", json={"phone": banned, "code": "000000"})
    assert r.status_code == 400, f"verify answered {r.status_code} to a wrong code: {r.text}"


def test_the_holder_of_the_phone_is_told_after_the_right_code(client):
    """Someone who proves they hold the number gets the real answer, worded for a person."""
    from test_two_phones import sign_in

    banned = "+919100000013"
    sign_in(client, banned, "Ban Three", "banthree80x")
    _ban(client, banned)
    code = _start(client, banned).json()["demo_code"]
    r = client.post("/api/auth/verify", json={"phone": banned, "code": code})
    assert r.status_code == 403
    assert _sentence(r) == "This account has been suspended."


def test_a_banned_number_cannot_sign_up_again_by_saying_signup(client):
    """`intent` already answers "this number has an account" by design (7.3 F); a banned account still has one."""
    from test_two_phones import sign_in

    banned = "+919100000014"
    sign_in(client, banned, "Ban Four", "banfour80x")
    _ban(client, banned)
    assert _start(client, banned, intent="signup").status_code == 409
