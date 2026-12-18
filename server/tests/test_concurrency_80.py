"""Races and lost updates that one owner on a laptop never sees and launch day does.

Every test here drives real concurrent requests into the app on the TestClient's own event loop
(`client.portal.call`), so the interleaving is genuine rather than simulated. They are written to be meaningful on
PostgreSQL, where two requests really do run at once, and to still pass on SQLite, where writes serialise.
"""

import asyncio

import httpx
import pytest
from e2ee_helpers import DeviceKeys
from test_two_phones import sign_in

from app import sms as sms_mod
from app.main import app


def _requests(calls):
    """Fire `calls` (method, url, kwargs) at the app at the same time. Returns the responses in order."""
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            return await asyncio.gather(
                *(ac.request(method, url, **kw) for method, url, kw in calls), return_exceptions=True
            )

    return run


# ---- 1. two devices finishing sign-in at the same moment --------------------------------------------------

@pytest.fixture
def twilio_path(monkeypatch):
    """Make the server take the path a launched server takes: Twilio Verify holds the code, so there is no local
    `otp_codes` row. That row matters more than it looks — deleting it takes a row lock that happens to serialise
    the whole of /auth/verify, which is why the demo path this suite otherwise runs cannot show the race below.
    Production has no such lock."""
    async def check(phone: str, code: str):
        return (code == "123456"), "approved"

    monkeypatch.setattr(sms_mod, "sms_enabled", lambda: True)
    monkeypatch.setattr(sms_mod, "check_verification", check)
    return "123456"


def test_signing_in_twice_at_once_makes_one_account_not_a_500(client, twilio_path):
    """The phone retries /auth/verify (flaky network, double tap, two devices) and the calls arrive together. Both
    find no account, both insert one, and the unique index on `phone` fails the loser — an IntegrityError escaping
    as a bare 500 with nothing the app can show a human. One phone must mean one account and a usable token."""
    phone = "+919000000101"
    body = {"phone": phone, "code": twilio_path}
    results = client.portal.call(_requests([("POST", "/api/auth/verify", {"json": body})] * 4))
    for r in results:
        assert not isinstance(r, BaseException), f"request raised instead of answering: {r!r}"
    bad = [r for r in results if r.status_code >= 500]
    assert not bad, f"a concurrent first sign-in returned {bad[0].status_code}: {bad[0].text}"
    ok = [r for r in results if r.status_code == 200]
    assert ok, "no sign-in succeeded: " + " / ".join(f"{r.status_code} {r.text}" for r in results)
    ids = {r.json()["user"]["id"] for r in ok}
    assert len(ids) == 1, f"the same phone got {len(ids)} accounts: {ids}"
    for r in ok:
        me = client.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
        assert me.status_code == 200, me.text
        assert me.json()["phone"] == phone
    # Whatever the losers got, it has to be something the app can put on screen.
    for r in results:
        if r.status_code >= 400:
            assert isinstance(r.json().get("detail"), str) and r.json()["detail"].strip(), r.text


# ---- 2. the one-time link token --------------------------------------------------------------------------

def test_an_approved_link_hands_its_token_out_exactly_once(client):
    """The web app polls GET /api/devices/link/{id} every 2 s. Two polls in flight at once (two tabs, a retry after
    a timeout) both saw `approved` with the token still set, both marked it `used`, and both were handed the same
    device token. The docstring on that endpoint promises exactly once; this holds it to it."""
    h = sign_in(client, "+919000000102", "Lin Ker", verify_all=False)
    keys = DeviceKeys()
    start = client.post("/api/devices/link/start", json={"name": "Chrome", "kind": "web", **keys.public()})
    assert start.status_code == 200, start.text
    link_id = start.json()["link_id"]
    assert client.post("/api/devices/link/approve", json={"code": start.json()["qr_text"]}, headers=h).status_code == 200

    url = f"/api/devices/link/{link_id}"
    polls = client.portal.call(_requests([("GET", url, {}), ("GET", url, {}), ("GET", url, {})]))
    for r in polls:
        assert not isinstance(r, BaseException), f"poll raised: {r!r}"
        assert r.status_code == 200, r.text
    with_token = [r.json()["token"] for r in polls if r.json().get("token")]
    assert len(with_token) == 1, f"the one-time token was handed out {len(with_token)} times"
    # Whoever missed it is told the link is spent, not left with a null token and no explanation.
    assert {r.json()["status"] for r in polls} <= {"approved", "used"}
    assert client.get(url).json()["token"] is None


def test_one_qr_code_approved_twice_links_one_device(client):
    """Two taps on "Link a device" against one QR used to create two device rows, only one of which the waiting
    browser could ever use — the other sat in the account's device list for good, certified by nothing."""
    h = sign_in(client, "+919000000103", "Dee Vice", verify_all=False)
    before = len(client.get("/api/devices", headers=h).json())
    keys = DeviceKeys()
    start = client.post("/api/devices/link/start", json={"name": "Chrome", "kind": "web", **keys.public()})
    qr = {"code": start.json()["qr_text"]}
    token = h["Authorization"]
    results = client.portal.call(_requests([
        ("POST", "/api/devices/link/approve", {"json": qr, "headers": {"Authorization": token}}),
        ("POST", "/api/devices/link/approve", {"json": qr, "headers": {"Authorization": token}}),
    ]))
    for r in results:
        assert not isinstance(r, BaseException), f"approve raised: {r!r}"
        assert r.status_code in (200, 400), r.text
        if r.status_code == 400:
            assert isinstance(r.json().get("detail"), str) and r.json()["detail"].strip(), r.text
    assert sum(r.status_code == 200 for r in results) == 1, "one QR code approved two devices"
    after = client.get("/api/devices", headers=h).json()
    assert len(after) == before + 1, f"{len(after) - before} devices appeared for one QR code"
