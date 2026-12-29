"""Night 5, A1: sign-in, sessions and device linking.

Each test pins one rule that did not hold before night 5 (the finding id is in the test's docstring; the write-up is
in docs/SECURITY-AUDIT.md, Night 5). They run in-process on the suite's own app, with the SMS provider stubbed:
nothing here can reach Twilio.
"""

import asyncio
import time
from datetime import timedelta

import pytest

from app import sms as sms_mod
from app.config import settings
from app.db import SessionLocal, utcnow
from app.models import Device, LinkRequest, User
from app.security import normalise_phone, phone_verify_limit
from e2ee_helpers import DeviceKeys, link_web, register_phone, token_of
from sqlalchemy import func, select
from test_two_phones import sign_in

_n = iter(range(100000))


def _phone() -> str:
    """A block nobody else uses: +91 9051 and six digits (A1)."""
    return f"+919051{next(_n):06d}"


def _person(client, name: str):
    """A signed-in phone with keys and a complete profile: (headers, user id, phone number, keys)."""
    phone = _phone()
    start = client.post("/api/auth/start", json={"phone": phone}).json()
    token = client.post("/api/auth/verify", json={"phone": phone, "code": start["demo_code"]}).json()["token"]
    h, _, keys = register_phone(client, {"Authorization": f"Bearer {token}"})
    r = client.patch("/api/me", json={"name": f"N5a1 {name}", "username": f"n5a1_{name.lower()}_{next(_n)}",
                                      "dob": "1990-05-17"}, headers=h)
    assert r.status_code == 200, r.text
    return h, r.json()["id"], phone, keys


def _sign_in_again(client, phone: str) -> dict:
    """What anyone holding a sign-in code for `phone` gets from /auth/verify: a token with no device."""
    code = client.post("/api/auth/start", json={"phone": phone}).json()["demo_code"]
    r = client.post("/api/auth/verify", json={"phone": phone, "code": code})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _start_link(client, keys: DeviceKeys | None = None, name: str = "N5a1 browser") -> dict:
    keys = keys or DeviceKeys()
    r = client.post("/api/devices/link/start", json={"name": name, "kind": "web", **keys.public()})
    assert r.status_code == 200, r.text
    return r.json()


def _db(client, fn):
    async def run():
        async with SessionLocal() as s:
            out = await fn(s)
            await s.commit()
            return out

    return client.portal.call(run)


# ---- N5-A1-1: a sign-in token with no device must not be able to link a browser -----------------------------------

def test_a_signin_token_without_a_device_cannot_link_a_browser(client):
    """N5-A1-1. /auth/verify hands back a token with no device. It lives 24 hours and dies when the phone registers
    its keys (N2-H1, N2-V2, N3-12). It could still approve a device link, and the linked browser's token lasts 30
    days, renews itself, and is deliberately kept when the phone re-registers. So one sign-in code read off a lock
    screen bought a session that outlived everything the earlier fixes did."""
    owner, owner_id, phone, keys = _person(client, "Owner")

    stray = _sign_in_again(client, phone)  # whoever saw one sign-in code
    link = _start_link(client)
    r = client.post("/api/devices/link/approve", json={"code": link["qr_text"]}, headers=stray)
    assert r.status_code == 403, f"a device-less sign-in token linked a browser: {r.status_code} {r.text}"
    assert client.post("/api/devices/link/status", json={"link_id": link["link_id"]}).json()["status"] == "pending"

    # the phone itself still links a browser
    web_h, web_id, _, _ = link_web(client, owner, keys)
    assert client.get("/api/me", headers=web_h).status_code == 200
    assert client.delete(f"/api/devices/{web_id}", headers=owner).status_code == 200


def test_no_session_made_from_a_signin_code_survives_the_owner_signing_in_again(client):
    """N5-A1-1, end to end: after the owner signs in again on their phone, nothing that the holder of an earlier
    sign-in code made is still signed in."""
    owner, owner_id, phone, keys = _person(client, "Recover")

    stray = _sign_in_again(client, phone)
    link = _start_link(client)
    client.post("/api/devices/link/approve", json={"code": link["qr_text"]}, headers=stray)
    got = client.post("/api/devices/link/status", json={"link_id": link["link_id"]}).json()

    # the owner notices the stray code and signs in again (same phone, same keys)
    again = _sign_in_again(client, phone)
    owner2, _, _ = register_phone(client, again, keys=keys)
    assert client.get("/api/me", headers=stray).status_code == 401
    if got.get("token"):
        r = client.get("/api/me", headers={"Authorization": f"Bearer {got['token']}"})
        assert r.status_code == 401, "a browser linked with the stray sign-in token is still signed in"
    kinds = [d["kind"] for d in client.get("/api/devices", headers=owner2).json()]
    assert kinds == ["phone"], kinds


# ---- N5-A1-2: one phone number, one spelling -----------------------------------------------------------------------

@pytest.mark.parametrize("typed", [
    "+٩١٩٠٥١٩٩٠٠٠١",          # Arabic-Indic digits
    "+۹۱۹۰۵۱۹۹۰۰۰۱",          # Extended Arabic-Indic (Persian, Urdu)
    "+९१९०५१९९०००१",          # Devanagari
    "＋９１９０５１９９０００１",  # full-width
    "+91 9051-99٠٠٠1",         # mixed
])
def test_a_number_typed_in_another_digit_script_is_the_same_number(typed):
    """N5-A1-2. `\\D` and `str.isdigit` are Unicode-aware, so a number typed with another script's digits stayed in
    that script: a different limiter key and a different account for the same SIM (the N3-15 class)."""
    assert normalise_phone(typed) == "+919051990001"


def test_guesses_in_another_digit_script_count_against_the_same_number(client):
    """N5-A1-2. /auth/verify did not validate the number at all, so each spelling had its own 10 tries."""
    phone = "+919051990002"
    other = "+٩١٩٠٥١٩٩٠٠٠٢"
    for i in range(phone_verify_limit.limit):
        r = client.post("/api/auth/verify", json={"phone": phone if i % 2 else other, "code": "000000"})
        assert r.status_code == 400, r.text
    for typed in (phone, other):
        assert client.post("/api/auth/verify", json={"phone": typed, "code": "000000"}).status_code == 429


@pytest.fixture
def provider_says_yes(monkeypatch):
    """An SMS provider that approves every code for every number it is asked about."""
    asked: list[str] = []

    async def check(phone: str, code: str):
        asked.append(phone)
        return True, "approved"

    async def send(phone: str):
        return True, "pending"

    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)
    monkeypatch.setattr(sms_mod, "check_verification", check)
    monkeypatch.setattr(sms_mod, "send_verification", send)
    return asked


@pytest.mark.parametrize("typed", ["+00919051990003", "+999905199000", "+0000000000"])
def test_verify_refuses_a_number_that_start_refuses(client, provider_says_yes, typed):
    """N5-A1-2. /auth/start refuses a number with no known country code (422). /auth/verify took anything of 8 to 15
    digits to the provider and, when the provider said yes, made an account for it."""
    assert client.post("/api/auth/start", json={"phone": typed}).status_code == 422
    r = client.post("/api/auth/verify", json={"phone": typed, "code": "123456"})
    assert r.status_code == 422, f"{r.status_code} {r.text}"
    assert provider_says_yes == [], "the provider was asked about a number the server itself calls invalid"


# ---- N5-A1-3: a ceiling on linked devices -------------------------------------------------------------------------

def test_an_account_cannot_link_devices_without_end(client):
    """N5-A1-3. Every certified device of a person is one more envelope in every message anyone sends them, and a
    send carries at most 500 envelopes. With no ceiling, one group member who linked a few hundred browsers made
    every send to the group impossible for everyone (and, before that, multiplied what every sender stores)."""
    from app.routers.devices import MAX_LINKED_DEVICES

    assert 1 <= MAX_LINKED_DEVICES <= 20
    owner, owner_id, phone, keys = _person(client, "Many")
    ids = []
    for i in range(MAX_LINKED_DEVICES):
        _, dev_id, _, _ = link_web(client, owner, keys, name=f"Browser {i}")
        ids.append(dev_id)
        client.cookies.clear()

    link = _start_link(client)
    r = client.post("/api/devices/link/approve", json={"code": link["qr_text"]}, headers=owner)
    assert r.status_code == 400, f"device {MAX_LINKED_DEVICES + 1} was linked: {r.status_code}"
    assert "\u2014" not in r.json()["detail"] and str(MAX_LINKED_DEVICES) in r.json()["detail"]
    # the refused QR is not burned: after removing a device the same scan works
    assert client.delete(f"/api/devices/{ids[0]}", headers=owner).status_code == 200
    r = client.post("/api/devices/link/approve", json={"code": link["qr_text"]}, headers=owner)
    assert r.status_code == 200, r.text
    assert len(client.get(f"/api/keys/{owner_id}", headers=owner).json()["devices"]) <= MAX_LINKED_DEVICES + 1


# ---- N5-A1-4: "sign out everywhere" really removes the linked devices -----------------------------------------------

def test_sign_out_everywhere_removes_linked_devices_from_the_account(client):
    """N5-A1-4. /auth/logout killed every token, but a linked browser's row stayed active with its certificate:
    it could never sign in again (only a new link makes a token, and that makes a new device), yet it stayed in the
    key bundle, so every contact kept encrypting a copy of every message to a device the owner had just thrown out,
    and it stayed in "Linked devices" as if it were still there."""
    owner, owner_id, phone, keys = _person(client, "Leaver")
    web_h, web_id, _, _ = link_web(client, owner, keys)
    assert web_id in [d["device_id"] for d in client.get(f"/api/keys/{owner_id}", headers=owner).json()["devices"]]

    assert client.post("/api/auth/logout", headers=owner).status_code == 200
    assert client.get("/api/me", headers=web_h).status_code == 401

    again = _sign_in_again(client, phone)
    owner2, _, _ = register_phone(client, again, keys=keys)  # same phone, same keys
    bundle = [d["device_id"] for d in client.get(f"/api/keys/{owner_id}", headers=owner2).json()["devices"]]
    assert bundle == [owner_id], "a signed-out browser is still a recipient of every message"
    assert [d["kind"] for d in client.get("/api/devices", headers=owner2).json()] == ["phone"]
    row = _db(client, lambda s: s.get(Device, web_id))
    assert row.revoked_at is not None and row.cert is None and not row.active


# ---- N5-A1-5: the SMS provider's own words stay on the server -------------------------------------------------------

class _Refusing:
    """A Twilio client whose every call fails the way the real one does when the service id is wrong."""

    TEXT = ("HTTP 404 error: Unable to create record: The requested resource "
            "/Services/VA0123456789abcdef0123456789abcdef/Verifications was not found")

    def __getattr__(self, _name):
        return self

    def __call__(self, *_a, **_k):
        return self

    def create(self, **_k):
        raise RuntimeError(self.TEXT)


def test_a_failed_sms_does_not_show_the_callers_the_providers_error(client, monkeypatch):
    """N5-A1-5. /api/health deliberately leaves the raw provider text out (SEC-001). /auth/start put it straight
    into the 502 it sends to anyone: the Verify service id, the account's state, which countries are switched off."""
    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)
    monkeypatch.setattr(sms_mod, "_twilio_client", lambda: _Refusing())
    monkeypatch.setattr(settings, "demo_otp", False)
    try:
        r = client.post("/api/auth/start", json={"phone": _phone()})
    finally:
        sms_mod.clear_last_failure()
    assert r.status_code == 502
    detail = r.json()["detail"]
    for leaked in ("VA0123456789abcdef", "/Services/", "404", "Unable to create record"):
        assert leaked not in detail, detail
    assert "SMS" in detail and "\u2014" not in detail


# ---- N5-A1-6: a slow SMS provider must not stop the server ----------------------------------------------------------

class _Watched:
    """A Twilio client that notes, for every call, whether the calling thread is running an event loop. Work handed
    to a worker thread runs where there is none, so this is exact: no clock, nothing to flake on a busy machine."""

    def __init__(self, hold=None) -> None:
        self.on_loop: list[bool] = []
        self.hold = hold  # a threading.Event the call waits for, to keep calls "under way"

    def __getattr__(self, _name):
        return self

    def __call__(self, *_a, **_k):
        return self

    def create(self, **_k):
        try:
            asyncio.get_running_loop()
            self.on_loop.append(True)
        except RuntimeError:
            self.on_loop.append(False)
        if self.hold is not None:
            self.hold.wait(10)
        return type("Answer", (), {"status": "approved"})()


@pytest.mark.parametrize("call", ["send", "check"])
def test_the_sms_provider_is_never_called_on_the_event_loop(monkeypatch, call):
    """N5-A1-6. The Twilio SDK is blocking. It was called straight from the event loop, so for as long as Twilio
    took to answer one /auth/start or /auth/verify, nothing else ran: no other request, no socket, no health check
    (measured before the fix: a 0.6 s answer held the loop for 0.61 s). Both endpoints work without an account."""
    fake = _Watched()
    monkeypatch.setattr(sms_mod, "_twilio_client", lambda: fake)
    try:
        if call == "send":
            assert asyncio.run(sms_mod.send_verification("+919051990009")) == (True, "approved")
        else:
            assert asyncio.run(sms_mod.check_verification("+919051990009", "123456")) == (True, "approved")
    finally:
        sms_mod.clear_last_failure()
    assert fake.on_loop == [False], "the blocking SMS call ran on the event loop's own thread"


def test_the_sms_provider_is_given_a_time_limit(monkeypatch):
    """N5-A1-6. With no timeout the SDK waits for ever on a stalled connection (its default is None)."""
    assert 1 <= sms_mod.TWILIO_TIMEOUT_SECONDS <= 30
    monkeypatch.setattr(settings, "twilio_account_sid", "ACn5a1")
    monkeypatch.setattr(settings, "twilio_auth_token", "n5a1-not-a-real-token")
    monkeypatch.setattr(sms_mod, "_client", None)
    built = sms_mod._twilio_client()  # builds the object only; nothing is sent
    assert built.http_client.timeout == sms_mod.TWILIO_TIMEOUT_SECONDS


def test_calls_to_the_sms_provider_do_not_queue_without_end(monkeypatch):
    """N5-A1-6. A sign-in waiting for Twilio holds a database connection. With Twilio slow and sign-ins arriving
    faster than it answers, an endless queue would take every connection away from the people who are signed in.
    Beyond SMS_WAITING_MAX the call is refused at once with BUSY."""
    import threading

    hold = threading.Event()
    fake = _Watched(hold)
    monkeypatch.setattr(sms_mod, "_twilio_client", lambda: fake)
    assert 1 <= sms_mod.SMS_THREADS <= sms_mod.SMS_WAITING_MAX <= 12  # under the default pool of 5 + 10 connections

    async def run():
        waiting = [asyncio.create_task(sms_mod.check_verification(f"+9190519901{i:02d}", "123456"))
                   for i in range(sms_mod.SMS_WAITING_MAX)]
        await asyncio.sleep(0.05)
        extra_check = await asyncio.wait_for(sms_mod.check_verification("+919051990199", "123456"), timeout=2)
        extra_send = await asyncio.wait_for(sms_mod.send_verification("+919051990198"), timeout=2)
        hold.set()
        return await asyncio.gather(*waiting), extra_check, extra_send

    try:
        done, extra_check, extra_send = asyncio.run(run())
    finally:
        hold.set()
        sms_mod.clear_last_failure()
    assert extra_check == (False, sms_mod.BUSY) and extra_send == (False, sms_mod.BUSY)
    assert done == [(True, "approved")] * sms_mod.SMS_WAITING_MAX  # the ones under way still finished
    assert sms_mod._under_way == 0
    assert sms_mod.last_failure() is None, "a refused call is not a Twilio failure and must not show on /api/health"


def test_a_busy_sms_provider_is_not_reported_as_a_wrong_code(client, monkeypatch):
    """N5-A1-6. The code was never checked, so the person is told to try again, not that they mistyped."""
    async def check(phone, code):
        return False, sms_mod.BUSY

    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)
    monkeypatch.setattr(sms_mod, "check_verification", check)
    r = client.post("/api/auth/verify", json={"phone": _phone(), "code": "123456"})
    assert r.status_code == 503 and "busy" in r.json()["detail"] and "\u2014" not in r.json()["detail"]


# ---- N5-A1-7: link requests do not stay in the database for ever ---------------------------------------------------

def test_old_link_requests_and_their_uncollected_tokens_are_swept(client):
    """N5-A1-7 (first audit L5, still open). POST /api/devices/link/start needs no account and wrote a row that was
    never deleted. An approved link whose browser never came back kept a working 30-day account token in that row
    (and so in every database backup)."""
    from app.lifecycle import sweep_once

    owner, owner_id, phone, keys = _person(client, "Sweeper")
    never_scanned = _start_link(client)
    approved = _start_link(client)
    r = client.post("/api/devices/link/approve", json={"code": approved["qr_text"]}, headers=owner)
    assert r.status_code == 200, r.text
    fresh = _start_link(client)

    async def age(s):
        for link in (never_scanned, approved):
            row = await s.get(LinkRequest, link["link_id"])
            assert row is not None
            row.created_at = utcnow() - timedelta(hours=2)
            row.expires_at = utcnow() - timedelta(hours=2) + timedelta(minutes=5)
        row = await s.get(LinkRequest, approved["link_id"])
        return row.token

    assert _db(client, age), "set-up: the approved link should be holding its token"
    client.portal.call(sweep_once)

    async def left(s):
        return [await s.get(LinkRequest, link["link_id"]) is not None for link in (never_scanned, approved, fresh)]

    assert _db(client, left) == [False, False, True]
    assert client.post("/api/devices/link/status", json={"link_id": approved["link_id"]}).status_code == 404
    assert client.post("/api/devices/link/status", json={"link_id": fresh["link_id"]}).json()["status"] == "pending"
