"""Night 3 (SEC2) — a hostile server against the apps' end-to-end encryption (docs: team/n3/SEC2-report.md).

Runs every scenario of tools/crypto_n3_attacks.py in-process: the honest server here, a `Mitm` playing the hostile
operator in front of it, and scripted phones that follow the Android/iOS receiving and sending rules line by line.

Two kinds of test:
- `test_today_*`  — the apps' CURRENT rules: a scenario that is a finding must still come out EXPLOITED. These are
  documentation of open findings, not of wanted behaviour: when SEC3/SEC4 ship the fix, the port in the tool is
  updated to the new rule (Rules.current() gains the flag) and the test flips to BLOCKED in the same change.
- `test_proposed_*` — the rule SEC2 asks for (Rules.proposed()) must BLOCK it: evidence the requested fix is enough.
- `test_still_blocked_*` — what already holds (chat context, sender binding, AEAD, cert checks): regression pins.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import crypto_n3_attacks as atk  # noqa: E402


@pytest.fixture(scope="module")
def world(client):
    return atk.World.make(atk.TestClientNet(client))


# Each scenario's finding (see the report): id -> severity.
FINDINGS = {"S1": "High", "S2": "High", "S3": "High", "S4": "Medium", "S5": "Medium", "S6": "Low", "S7": "Low", "S9": "Low", "S10": "Medium"}


@pytest.mark.parametrize("sid", sorted(FINDINGS))
def test_today_the_apps_rules_are_exploitable(world, sid):
    r = atk.SCENARIOS[sid](world, atk.Rules.current())
    assert r["outcome"] == "EXPLOITED", r


@pytest.mark.parametrize("sid", [s for s in sorted(FINDINGS) if s != "S5"])
def test_proposed_rules_block_it(world, sid):
    r = atk.SCENARIOS[sid](world, atk.Rules.proposed())
    assert r["outcome"] == "BLOCKED", r


def test_proposed_rules_s5_own_phone_only(world):
    """A removed browser: the proposed client rule stops the owner's own phone sealing to it; contacts still do —
    only a signed device list (protocol item) closes that side."""
    r = atk.SCENARIOS["S5"](world, atk.Rules.proposed())
    assert r["own_phone_side"] == "BLOCKED" and r["contacts_side"] == "EXPLOITED", r


def test_s1_details(world):
    """The cert Alice's phone signs for the swapped key is valid under her identity, Bob's line stays sealed and he
    gets no alert: nothing on any screen says a new reader was added."""
    r = atk.SCENARIOS["S1"](world, atk.Rules.current())
    assert r["cert_valid_under_alice_identity"] and r["bob_line_still_sealed"]
    assert all(kind != "CHANGED" for _, kind in r["bob_alerts"])


def test_s2_no_alert_and_seal_kept(world):
    r = atk.SCENARIOS["S2"](world, atk.Rules.current())
    assert r["bob_line_still_sealed"] and all(kind != "CHANGED" for _, kind in r["bob_alerts"]), r


def test_s3_forgery_lands_in_a_sealed_chat(world):
    r = atk.SCENARIOS["S3"](world, atk.Rules.current())
    assert r["bob_sealed_after_scan"] and r["bob_line_still_sealed"] and "S3 forged with the retired key" in r["bob_sees"], r


@pytest.mark.parametrize("rules", [atk.Rules.current(), atk.Rules.proposed()], ids=["current", "proposed"])
def test_still_blocked_regressions(world, rules):
    r = atk.SCENARIOS["S8"](world, rules)
    assert r["outcome"] == "BLOCKED", r


def test_padding_is_ignored_by_a_reader_that_ignores_unknown_fields(world):
    """The proposed padding field "p" is backward compatible: the apps' decoders ignore unknown fields (Android
    `ignoreUnknownKeys = true`, iOS Codable), so an old app opens a padded message as before."""
    import json
    raw = atk.encode_plain({"v": 1, "t": "text", "text": "yes", "sent_at": 1, "to": "u"}, pad=True)
    assert len(raw) in atk.PAD_BUCKETS
    assert {k: v for k, v in json.loads(raw).items() if k != "p"} == {"v": 1, "t": "text", "text": "yes", "sent_at": 1, "to": "u"}


def test_server_hands_the_phone_exactly_the_key_the_browser_sent(client, world):
    """What S1 rests on, on the honest server: the link approval relays the browser's key; nothing in the QR lets the
    phone check it. The proposed binding (QR fragment = H20("HeyLink/v1" || sign_pk)) holds for the honest relay."""
    a = world.alice
    a.fresh_state(atk.Rules.current())
    world.mitm.reset()
    b = atk.Browser(atk.TestClientNet(client))
    qr = b.start(bind_key=False)
    assert "#" not in qr and atk.b64u(b.keys.sign_pk) not in qr  # today: nothing about the key in the QR
    out = a.api("POST", "/api/devices/link/approve", {"code": qr})
    assert out["keys"]["sign_pk"] == atk.b64u(b.keys.sign_pk)
    assert atk.link_key_hash(atk.unb64u(out["keys"]["sign_pk"])) == atk.link_key_hash(b.keys.sign_pk)


@pytest.mark.xfail(reason="SEC2 request to SEC1: clear `cert` when a device is removed (defence in depth for S5)", strict=False)
def test_removed_device_loses_its_cert(client, world):
    import asyncio
    import os

    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: PLC0415

    from app.models import Device  # noqa: PLC0415

    a = world.alice
    a.fresh_state(atk.Rules.current())
    world.mitm.reset()
    b = atk.Browser(atk.TestClientNet(client))
    a.approve_link(b.start(bind_key=False))
    entry = next(d for d in a.api("GET", f"/api/keys/{a.user_id}")["devices"] if d["kind"] == "web")
    a.remove_device(entry["device_id"], entry["sign_pk"])

    async def cert_of(device_id):
        engine = create_async_engine(os.environ["DATABASE_URL"])  # its own engine: this runs on a new event loop
        try:
            async with AsyncSession(engine) as s:
                return (await s.get(Device, device_id)).cert
        finally:
            await engine.dispose()
    assert asyncio.run(cert_of(entry["device_id"])) is None
