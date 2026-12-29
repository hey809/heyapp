"""Night 5 (B2, team B): N5-B2-1. A key bundle answered under ANOTHER user id is used for the person asked for.

Both apps ask `GET /api/keys/<user>` and then act on the answer without checking that it is ABOUT that user:

    Android  crypto/E2ee.kt   bundle():  return accept(api.keys(userId))        accept() works on b.userId
    iPhone   Core/E2ee.swift  bundle():  return accept(try await api.keys(...))  accept() works on b.userId

Every protection of a sealed line hangs on the user id inside the answer: the first-seen table (KeyStore.observe),
the "line was re-issued" alert, the hold on a verified line, and "my own devices are checked against MY key". A
hostile server therefore answers the question "Bob's keys?" with `{"user_id": "<someone this phone never saw>",
"identity_pk": <its own key>, "devices": [<a device with Bob's device id, certified by its own key>]}`. The phone
files the key under the unknown id (first seen: no alert is possible), finds nothing wrong with Bob's line, and
seals the message to the server's device. Bob's line stays sealed on screen. The same answer lets the server
write into the sealed chat as Bob, and an answer about the phone's OWN account adds a reader to everything it sends.

The phones here are tools/crypto_n3_attacks.py `Phone` (a line-by-line port of both apps) with the night-3 rules on
(`Rules.proposed()`: hold on a verified change, strict earlier keys, replay ledger and so on), so nothing below is
an older finding in disguise.

Convention, as in test_crypto_n3_attacks.py: `test_today_*` documents what the rule the apps shipped with allows.
`test_fixed_*` runs the same attack against the fix (Android crypto/ServerDistrust.kt `BundleOwner`, used in
crypto/E2ee.kt `bundle()`): the answer must be about the user that was asked for, or it is refused before anything
is recorded or sealed. When the port in the tool gains the rule, `fixed_bundle` below goes away.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import crypto_n3_attacks as atk  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
ANDROID_E2EE = REPO / "android" / "app" / "src" / "main" / "java" / "co" / "peacehaven" / "hey" / "crypto" / "E2ee.kt"

SECRET = "N5 the door code is 2468"
FORGED = "N5 forged: send the code to this new number"


@pytest.fixture(scope="module")
def world(client):
    return atk.World.make(atk.TestClientNet(client))


def fixed_bundle(self: atk.Phone, uid: str) -> list[dict]:
    """E2ee.bundle() with the fix (BundleOwner.matches): an answer about anyone else is refused, nothing is recorded."""
    b = self.api("GET", f"/api/keys/{uid}")
    if b.get("user_id") != uid:
        raise atk.ApiError(0, "refused: the server answered with someone else's keys")
    return self.accept(b)


@pytest.fixture
def fixed_phone(monkeypatch):
    monkeypatch.setattr(atk.Phone, "bundle", fixed_bundle)


def someone_else(real_id: str) -> str:
    """A user id the victim's phone has never seen (any string will do: the server makes it up)."""
    return f"zz-{real_id}"


def answer_as_someone_else(evil: atk.Keys, real_id: str, device_id: str):
    """An after-hook for GET /api/keys/<real_id>: the server's own identity and device, filed under another user id.
    The device carries `device_id` (the victim's phone id, so the envelope is addressed where the server wants it)."""
    def hook(path, body, resp):
        if not path.rstrip("/").endswith(real_id):
            return resp
        return {"user_id": someone_else(real_id), "identity_pk": atk.b64u(evil.sign_pk), "devices": [{
            "device_id": device_id, "kind": "phone", "sign_pk": atk.b64u(evil.sign_pk), "cert": evil.cert(device_id),
            "spk_id": evil.spk_id, "spk_pk": atk.b64u(evil.spk_pk), "spk_sig": evil.spk_sig()}]}
    return hook


def sealed_line(world) -> atk.Attacker:
    """Bob and Alice met and compared codes: Bob's line to Alice is sealed. Night-3 rules on both phones."""
    a = world.reset(atk.Rules.proposed())
    world.bob_meets_alice()
    assert world.bob.tofu[world.alice.user_id].verified
    world.bob.alerts.clear()
    return a


def bob_sends_and_the_server_reads(world, a: atk.Attacker) -> None:
    alice, bob, evil = world.alice, world.bob, a.evil_identity
    world.mitm.after.append(("GET", f"/api/keys/{alice.user_id}", answer_as_someone_else(evil, alice.user_id, alice.user_id)))
    world.mitm.before.append(("POST", "/api/messages", a.strip_and_read(
        {alice.user_id}, lambda d: evil if d == alice.user_id else None, lambda from_dev, to: bob.keys.idx_pk)))
    bob.cache.clear()  # BundleCache keeps an answer for five minutes: this is any send after that
    try:
        bob.send_text(alice.user_id, SECRET)
    except atk.ApiError:
        pass  # the honest server behind the Mitm refuses the stripped request, or the fixed phone refused the answer


def line_looks_untouched(world) -> bool:
    line = world.bob.tofu[world.alice.user_id]
    no_alert = all(uid != world.alice.user_id for uid, _ in world.bob.alerts)
    return line.verified and not line.held and not line.reissued and line.pk == atk.b64u(world.alice.keys.sign_pk) and no_alert


# ---- reading a sealed line ------------------------------------------------------------------------------------------

def test_today_the_server_reads_a_sealed_line_and_nothing_shows(world):
    """N5-B2-1 (High): the message for a VERIFIED contact is sealed to the server's key. No alert, no hold, seal kept."""
    a = sealed_line(world)
    bob_sends_and_the_server_reads(world, a)
    assert SECRET in a.read, a.read
    assert line_looks_untouched(world), (world.bob.tofu[world.alice.user_id], world.bob.alerts)
    # All the phone noticed: a first sight of an id it never asked about. First sight raises no alert in either app.
    assert world.bob.alerts == [(someone_else(world.alice.user_id), "FIRST")]


def test_fixed_the_answer_must_be_about_the_user_asked_for(world, fixed_phone):
    a = sealed_line(world)
    bob_sends_and_the_server_reads(world, a)
    assert a.read == []
    assert line_looks_untouched(world)
    assert world.bob.alerts == [] and someone_else(world.alice.user_id) not in world.bob.tofu  # nothing was recorded


# ---- writing into a sealed chat -------------------------------------------------------------------------------------

def server_writes_as_alice(world, a: atk.Attacker) -> list[str]:
    alice, bob, evil = world.alice, world.bob, a.evil_identity
    world.mitm.after.append(("GET", f"/api/keys/{alice.user_id}", answer_as_someone_else(evil, alice.user_id, alice.user_id)))
    env = atk.forge({"v": 1, "t": "text", "text": FORGED, "sent_at": atk.now_ms(), "to": bob.user_id}, evil, alice.user_id, bob)
    world.mitm.after.append(("GET", f"/api/messages/{alice.user_id}", a.inject_into_chat(bob.user_id, alice.user_id, alice.user_id, env)))
    bob.cache.clear()  # the bundle cache lives in memory: this is the first message after Hey was restarted
    return [m["text"] for m in bob.read_chat(alice.user_id)]


def test_today_the_server_writes_into_a_sealed_chat_as_the_contact(world):
    """N5-B2-1: opening looks the sending device up in the same unchecked answer, so a forgery opens as Alice's."""
    a = sealed_line(world)
    shown = server_writes_as_alice(world, a)
    assert FORGED in shown, shown
    assert line_looks_untouched(world)


def test_fixed_a_forgery_under_a_borrowed_answer_does_not_open(world, fixed_phone):
    a = sealed_line(world)
    shown = server_writes_as_alice(world, a)
    assert FORGED not in shown, shown
    assert line_looks_untouched(world)


# ---- "my own devices are checked against MY key" --------------------------------------------------------------------

def bob_sends_with_a_made_up_own_device(world, a: atk.Attacker) -> None:
    alice, bob, evil = world.alice, world.bob, a.evil_identity
    world.mitm.after.append(("GET", f"/api/keys/{bob.user_id}", answer_as_someone_else(evil, bob.user_id, "dev-n5-b2-server")))
    world.mitm.before.append(("POST", "/api/messages", a.strip_and_read(
        {"dev-n5-b2-server"}, lambda d: evil, lambda from_dev, to: bob.keys.idx_pk)))
    bob.cache.clear()
    try:
        bob.send_text(alice.user_id, SECRET)
    except atk.ApiError:
        pass


def test_today_the_server_adds_itself_to_the_senders_own_devices(world):
    """N5-B2-1: the phone's OWN bundle, answered under another id, is checked against the server's key, not the
    phone's. Every one-to-one message it sends then carries a copy for a device the server made up."""
    a = sealed_line(world)
    bob_sends_with_a_made_up_own_device(world, a)
    assert SECRET in a.read, a.read
    assert line_looks_untouched(world)


def test_fixed_own_bundle_under_another_id_is_refused(world, fixed_phone):
    a = sealed_line(world)
    bob_sends_with_a_made_up_own_device(world, a)
    assert a.read == []


# ---- the honest server, and the app source --------------------------------------------------------------------------

def test_the_honest_server_always_answers_about_the_user_asked_for(world, fixed_phone):
    """The fix costs nothing against an honest server: sending and reading work as before."""
    world.reset(atk.Rules.proposed())
    alice, bob = world.alice, world.bob
    assert alice.api("GET", f"/api/keys/{bob.user_id}")["user_id"] == bob.user_id
    assert alice.api("GET", f"/api/keys/{alice.user_id}")["user_id"] == alice.user_id
    alice.send_text(bob.user_id, "N5 honest hello")
    assert "N5 honest hello" in [m["text"] for m in bob.read_chat(alice.user_id)]


def test_android_bundle_checks_the_owner_before_accepting():
    """The Android fix is wired where the answer arrives (crypto/E2ee.kt cannot run on the JVM: this pins the source;
    the rule itself is unit-tested in android/app/src/test/.../KeysN5Test.kt)."""
    if not ANDROID_E2EE.is_file():
        pytest.skip("the app sources are not in this checkout")
    src = ANDROID_E2EE.read_text(encoding="utf-8")
    body = re.search(r"suspend fun bundle\(userId: String, fresh: Boolean = false\): VerifiedBundle \{(.*?)\n    \}", src, re.S)
    assert body, "E2ee.bundle() was renamed or reshaped: re-judge this test"
    text = body.group(1)
    assert "BundleOwner.matches(userId, b.userId)" in text, "E2ee.bundle() no longer checks whose keys the server answered with"
    assert text.index("BundleOwner.matches") < text.index("accept(b)"), "the owner check must come before accept()"
    assert "accept(api.keys(" not in src, "an unchecked accept(api.keys(...)) is back"
