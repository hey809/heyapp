"""Night 5 (BL, team B): the rules the apps SHIP, against a hostile server and against today's Hey for web.

tools/crypto_n3_attacks.py has two rule sets: `Rules.current()` (the apps before night 3) and `Rules.proposed()`
(what SEC2 asked for). The apps now carry the night-3 rules, but two things differ from "proposed", and both are
about Hey for web as it is built today (server/web/assets/index-*.js):

1. **Linking a browser (night 3 N3-C1, PROTOCOL.md 4.2).** "Proposed" refuses a link code with no key hash after
   '#'. The apps check the hash only when the code carries one (Android HeyViewModel.approveLink:
   `binding != null && !LinkRules.bindingMatches(...)`; iPhone E2ee.approveLink: `binding != nil, !LinkRules...`),
   and Hey for web prints none. So the key swap still works as shipped. `test_today_*` below shows it EXPLOITED;
   the same phone rule with a browser that prints the hash is BLOCKED, so the web change alone closes it.

2. **Chat context (PROTOCOL.md 2.1, REQUIRED).** Hey for web seals `{v, sent_at, t, text}` with neither `to` nor
   `g`. A phone on the shipped rule must not open such a message: nothing a browser sends can be read on a phone
   until the web client writes the field. The receiving rule is the one tested here; that the bundle writes no
   field was read in the bundle (it cannot be run here).

Convention, as in test_crypto_n3_attacks.py: a `test_today_*` test documents an OPEN finding. Whoever closes it
changes `shipped_approve_link` (or the web client) and flips the expected outcome in the same change.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import crypto_n3_attacks as atk  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
ANDROID_VM = REPO / "android" / "app" / "src" / "main" / "java" / "co" / "peacehaven" / "hey" / "HeyViewModel.kt"
IOS_E2EE = REPO / "ios" / "Hey" / "Core" / "E2ee.swift"


def shipped_approve_link(self: atk.Phone, qr_text: str) -> dict:
    """HeyViewModel.approveLink / E2ee.approveLink as shipped: the key hash is checked only when the code has one."""
    secret, _, key_hash = qr_text.partition("#")
    d = self.api("POST", "/api/devices/link/approve", {"code": secret})
    k = d.get("keys")
    if not k:
        return {"certified": False}
    if key_hash and atk.link_key_hash(atk.unb64u(k["sign_pk"])) != key_hash:
        raise atk.ApiError(0, "refused: the key the server sent is not the key in the browser's QR")
    return self._certify(k["device_id"], k["sign_pk"], kind=d.get("kind", "web"))


@pytest.fixture(scope="module")
def world(client):
    return atk.World.make(atk.TestClientNet(client))


@pytest.fixture
def shipped_phone(monkeypatch):
    monkeypatch.setattr(atk.Phone, "approve_link", shipped_approve_link)


# ---- 1. linking a browser ------------------------------------------------------------------------------------------

def test_the_port_above_is_what_both_apps_do():
    """If this fails, an app changed its link rule: bring `shipped_approve_link` in line and re-judge the tests below."""
    if not ANDROID_VM.is_file() or not IOS_E2EE.is_file():
        pytest.skip("the app sources are not in this checkout")
    android = ANDROID_VM.read_text(encoding="utf-8")
    ios = IOS_E2EE.read_text(encoding="utf-8")
    # Android asks LinkRules.mayLink, which lets a code with no binding through while REQUIRE_BINDING is off.
    rules = (ANDROID_VM.parent / "crypto" / "ServerDistrust.kt").read_text(encoding="utf-8")
    assert re.search(r"if \(!LinkRules\.mayLink\(binding, linkKeyHash\(k\.signPk\)\)\)", android) \
        and "const val REQUIRE_BINDING = false" in rules \
        and "if (binding.isNullOrEmpty()) !requireBinding else bindingMatches(binding, expected)" in rules, \
        "Android approveLink no longer skips the check for a code with no binding"
    assert re.search(r"if binding != nil, !LinkRules\.bindingMatches\(binding, expected: LinkRules\.keyHash\(signPkB64: k\.signPk\)\)", ios), \
        "iPhone approveLink no longer skips the check for a code with no binding"


def test_today_linking_todays_web_certifies_the_servers_key(world, shipped_phone, monkeypatch):
    """N5-BL-1 (High, open): today's web prints no key hash, the shipped phones accept that, the server swaps the key."""
    start = atk.Browser.start
    monkeypatch.setattr(atk.Browser, "start", lambda self, bind_key: start(self, False))  # Hey for web today
    r = atk.SCENARIOS["S1"](world, atk.Rules.proposed())
    assert r["outcome"] == "EXPLOITED", r
    # The certificate Alice's own phone signed is valid, the server read Bob's message and wrote as Alice, and Bob's
    # sealed line shows nothing.
    assert r["cert_valid_under_alice_identity"] and r["bob_line_still_sealed"]
    assert "S1 the safe code is 4417" in r["server_read"]
    assert all(kind != "CHANGED" for _, kind in r["bob_alerts"])


def test_a_web_that_prints_its_key_hash_closes_it_with_the_shipped_phone_rule(world, shipped_phone, monkeypatch):
    """The other half: the phones need no change for a browser that prints the hash (the server never sees the QR)."""
    start = atk.Browser.start
    monkeypatch.setattr(atk.Browser, "start", lambda self, bind_key: start(self, True))
    r = atk.SCENARIOS["S1"](world, atk.Rules.proposed())
    assert r["outcome"] == "BLOCKED", r


# ---- 2. chat context -----------------------------------------------------------------------------------------------

def test_today_a_message_sealed_the_way_web_seals_it_cannot_be_opened_by_a_phone(world):
    """N5-BL-2 (High, open): no `to`, so the shipped rule refuses it; the same text with `to` opens."""
    world.reset(atk.Rules.proposed())
    a, b = world.alice, world.bob
    a.send_text(b.user_id, "N5 sealed the way Hey for web seals", context=False)
    a.send_text(b.user_id, "N5 sealed the way the apps seal", context=True)
    shown = [m["text"] for m in b.read_chat(a.user_id)]
    assert "N5 sealed the way the apps seal" in shown
    assert "N5 sealed the way Hey for web seals" not in shown
