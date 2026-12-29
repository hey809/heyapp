"""Night 5 (B1): what the SERVER must refuse about keys and envelopes (PROTOCOL.md 1.1, 4, 5.1, 5.2).

The server never opens a message, but it decides which keys are handed to senders and which envelopes are stored.
Every app checks a key bundle before it seals to it, and the server answers 400 "Missing a device" unless a message
carries one envelope per active device. So a key the server ACCEPTS and the apps REFUSE is not harmless: nobody can
build a complete envelope set any more, and every send to that account fails, in each group it is a member of.
One member with a modified client could silence a whole group that way (N5-B1-1). These tests pin the server to
the same checks the apps make:

  a. the signed prekey must be a usable X25519 key (libsodium refuses a small-order point when an app seals);
  b. the device's signing key must convert to X25519 (apps derive `idx` from it and drop the device if they cannot);
  c. a prekey id never goes backwards for the same device key, even across a change of identity and back (apps
     remember the highest id per device key and drop a lower one);
  d. keys and nonces arrive in ONE spelling: canonical base64url (N5-B1-2).

Real keys and signatures (PyNaCl / libsodium, the library both apps use). Scripted phones from the attack tools play
the apps where a test needs their receiving or sending rule.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import sys
from pathlib import Path

import nacl.bindings as sodium
import pytest
from nacl.signing import SigningKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import crypto_n3_attacks as atk  # noqa: E402
from e2ee_helpers import DeviceKeys, b64u, dummy_envelope, register_phone, send, unb64u  # noqa: E402
from test_two_phones import sign_in  # noqa: E402

B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"

# Every encoding of a small-order point on Curve25519 (RFC 7748 section 6.1 and the libsodium blocklist): X25519 with
# any of them gives all zeros, and libsodium (so both apps, and PyNaCl here) fails the call instead of returning it.
LOW_ORDER = [
    bytes(32),
    bytes([1]) + bytes(31),
    bytes.fromhex("e0eb7a7c3b41b8ae1656e3faf19fc46ada098deb9c32b1fd866205165f49b800"),
    bytes.fromhex("5f9c95bca3508c24b1d0b1559c83ef5b04445cc4581c8e86d8224eddd09f1157"),
    bytes.fromhex("ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
    bytes.fromhex("edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
    bytes.fromhex("eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
]

_n = [0]


def _phone() -> str:
    _n[0] += 1
    return f"+9195{os.getpid() % 100000:05d}{_n[0]:03d}"


def _me(client, h) -> str:
    return client.get("/api/me", headers=h).json()["id"]


def _signed_in(client, name: str):
    """A signed-in account with a profile and NO keys yet. Returns (headers, user id)."""
    tag = os.urandom(4).hex()
    h = sign_in(client, _phone(), f"{name} {tag}", f"{name.lower()}_{tag}", register=False)
    return h, _me(client, h)


def _connect(client, a, b) -> None:
    b_id, a_id = _me(client, b), _me(client, a)
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code in (200, 201)
    rid = next(r["id"] for r in client.get("/api/requests", headers=b).json()["incoming"] if r["person"]["id"] == a_id)
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


def _spk_sig(sign: SigningKey, spk_id: int, spk_pk: bytes) -> str:
    return b64u(sign.sign(b"HeySPK/v1" + spk_id.to_bytes(4, "big") + spk_pk).signature)


def _phone_body(sign: SigningKey, user_id: str, spk_id: int, spk_pk: bytes) -> dict:
    pk = bytes(sign.verify_key)
    return {"kind": "phone", "name": "N5 phone", "sign_pk": b64u(pk), "spk_id": spk_id, "spk_pk": b64u(spk_pk),
            "spk_sig": _spk_sig(sign, spk_id, spk_pk),
            "cert": b64u(sign.sign(b"HeyDevice/v1" + user_id.encode() + pk).signature)}


class MixedOrderKey:
    """An Ed25519 key pair whose PUBLIC key is A + T, T the point of order 2. Signatures made here verify under it with
    libsodium (the check is [s]B = R + [h]A', and [h]T vanishes when h is even: we pick R until it is), but the key is
    not in the prime-order group, so `crypto_sign_ed25519_pk_to_curve25519` refuses it. Only someone who wants to be
    un-sealable makes such a key; an honest app never does."""

    T2 = bytes.fromhex("ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f")

    def __init__(self) -> None:
        self.a = sodium.crypto_core_ed25519_scalar_reduce(os.urandom(64))
        self.pk = sodium.crypto_core_ed25519_add(sodium.crypto_scalarmult_ed25519_base_noclamp(self.a), self.T2)

    def sign(self, message: bytes) -> bytes:
        while True:
            r = sodium.crypto_core_ed25519_scalar_reduce(os.urandom(64))
            big_r = sodium.crypto_scalarmult_ed25519_base_noclamp(r)
            h = sodium.crypto_core_ed25519_scalar_reduce(hashlib.sha512(big_r + self.pk + message).digest())
            if int.from_bytes(h, "little") % 2 == 0:
                s = sodium.crypto_core_ed25519_scalar_add(r, sodium.crypto_core_ed25519_scalar_mul(h, self.a))
                return big_r + s

    def phone_body(self, user_id: str) -> dict:
        spk_pk, _ = sodium.crypto_box_keypair()
        return {"kind": "phone", "name": "N5 odd key", "sign_pk": b64u(self.pk), "spk_id": 1, "spk_pk": b64u(spk_pk),
                "spk_sig": b64u(self.sign(b"HeySPK/v1" + (1).to_bytes(4, "big") + spk_pk)),
                "cert": b64u(self.sign(b"HeyDevice/v1" + user_id.encode() + self.pk))}


def _set_device(device_id: str, **fields) -> None:
    """Write key fields straight into a device row: what the server would hold had it accepted them."""
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: PLC0415

    from app.models import Device, User  # noqa: PLC0415

    async def run():
        engine = create_async_engine(os.environ["DATABASE_URL"])  # its own engine: this runs on a new event loop
        try:
            async with AsyncSession(engine) as s:
                d = await s.get(Device, device_id)
                for k, v in fields.items():
                    setattr(d, k, v)
                if "sign_pk" in fields and d.kind == "phone":
                    (await s.get(User, d.user_id)).identity_pk = fields["sign_pk"]
                await s.commit()
        finally:
            await engine.dispose()
    asyncio.run(run())


# ---- the primitives behave here as they do in the apps (same library) ------------------------------------------


@pytest.mark.parametrize("point", LOW_ORDER, ids=lambda p: p.hex()[:12])
def test_libsodium_fails_x25519_on_a_small_order_point(point):
    with pytest.raises(Exception):
        sodium.crypto_scalarmult(os.urandom(32), point)


def test_a_mixed_order_signing_key_verifies_but_has_no_x25519_form():
    from app.e2ee import verify_signature  # noqa: PLC0415

    k = MixedOrderKey()
    assert verify_signature(k.pk, b"hello", k.sign(b"hello"))  # what the server checked until night 5
    with pytest.raises(Exception):
        sodium.crypto_sign_ed25519_pk_to_curve25519(k.pk)        # what every app does next (HeyCrypto.checkBundleDevice)


# ---- N5-B1-1a: a prekey nobody can seal to --------------------------------------------------------------------


@pytest.mark.parametrize("point", LOW_ORDER, ids=lambda p: p.hex()[:12])
def test_registering_a_small_order_prekey_is_refused(client, point):
    h, me = _signed_in(client, "Lowreg")
    r = client.post("/api/keys/device", json=_phone_body(SigningKey.generate(), me, 1, point), headers=h)
    assert r.status_code == 400, r.text
    assert "prekey" in r.json()["detail"].lower()
    assert client.get("/api/devices/current", headers=h).json() is None  # nothing was registered


def test_rotating_to_a_small_order_prekey_is_refused(client):
    h, me = _signed_in(client, "Lowrot")
    sign = SigningKey.generate()
    good, _ = sodium.crypto_box_keypair()
    out = client.post("/api/keys/device", json=_phone_body(sign, me, 1, good), headers=h)
    assert out.status_code == 200, out.text
    h = {"Authorization": f"Bearer {out.json()['token']}"}
    bad = LOW_ORDER[2]
    r = client.post("/api/keys/prekey", json={"spk_id": 2, "spk_pk": b64u(bad), "spk_sig": _spk_sig(sign, 2, bad)}, headers=h)
    assert r.status_code == 400, r.text
    assert client.get(f"/api/keys/{me}", headers=h).json()["devices"][0]["spk_pk"] == b64u(good)


def test_a_browser_link_with_a_small_order_prekey_is_refused(client):
    sign = SigningKey.generate()
    bad = LOW_ORDER[1]
    r = client.post("/api/devices/link/start", json={"name": "Chrome", "kind": "web", "sign_pk": b64u(bytes(sign.verify_key)),
                                                      "spk_id": 1, "spk_pk": b64u(bad), "spk_sig": _spk_sig(sign, 1, bad)})
    assert r.status_code == 400, r.text


# ---- N5-B1-1b: a signing key with no X25519 form --------------------------------------------------------------


def test_registering_a_signing_key_the_apps_cannot_use_is_refused(client):
    h, me = _signed_in(client, "Mixed")
    r = client.post("/api/keys/device", json=MixedOrderKey().phone_body(me), headers=h)
    assert r.status_code == 400, r.text
    assert client.get("/api/devices/current", headers=h).json() is None


def test_a_browser_link_with_such_a_signing_key_is_refused(client):
    k = MixedOrderKey()
    spk_pk, _ = sodium.crypto_box_keypair()
    r = client.post("/api/devices/link/start", json={
        "name": "Chrome", "kind": "web", "sign_pk": b64u(k.pk), "spk_id": 1, "spk_pk": b64u(spk_pk),
        "spk_sig": b64u(k.sign(b"HeySPK/v1" + (1).to_bytes(4, "big") + spk_pk))})
    assert r.status_code == 400, r.text


# ---- why it matters: one such member and nobody can post in the group ------------------------------------------


@pytest.fixture(scope="module")
def trio(client):
    """Alice, Bob and Mallory (scripted phones on the apps' rules), connected, in one group made by Alice."""
    net = atk.TestClientNet(client)
    n = int.from_bytes(os.urandom(3), "big") % 9_000_000 + 1_000_000
    people = [atk.Phone(net, tag, atk.Rules.proposed()).sign_up(f"+9196{n}{i}", f"{tag.title()} Nfive", f"{tag}_n5_{n}")
              for i, tag in enumerate(("alice", "bob", "mallory"))]
    alice, bob, mallory = people
    alice.connect(bob)
    alice.connect(mallory)
    g = alice.api("POST", "/api/groups", {"name": "N5 family", "members": [bob.user_id, mallory.user_id]})
    return alice, bob, mallory, g["id"]


def _restore(mallory: atk.Phone) -> None:
    _set_device(mallory.user_id, sign_pk=atk.b64u(mallory.keys.sign_pk), cert=mallory.keys.cert(mallory.user_id),
                spk_id=mallory.keys.spk_id, spk_pk=atk.b64u(mallory.keys.spk_pk), spk_sig=mallory.keys.spk_sig())


def test_a_listed_small_order_prekey_would_stop_every_send_in_the_group(trio):
    """The harm N5-B1-1a prevents, shown on the apps' own rule: were such a prekey ever in a bundle, sealing fails
    (libsodium) for every member, so the group is silent until someone works out who to remove."""
    alice, bob, mallory, gid = trio
    alice.fresh_state(atk.Rules.proposed())
    alice.show_group_info(gid)
    assert alice.send_group_text(gid, "before")["id"]
    bad = LOW_ORDER[2]
    _set_device(mallory.user_id, spk_id=mallory.keys.spk_id + 1, spk_pk=atk.b64u(bad),
                spk_sig=atk.b64u(mallory.keys.sign.sign(b"HeySPK/v1" + (mallory.keys.spk_id + 1).to_bytes(4, "big") + bad).signature))
    try:
        with pytest.raises(Exception) as err:
            alice.send_group_text(gid, "after")
        assert not isinstance(err.value, atk.ApiError), err.value   # it never reached the server: sealing itself failed
        with pytest.raises(Exception):
            bob.fresh_state(atk.Rules.proposed()); bob.show_group_info(gid); bob.send_group_text(gid, "after, from Bob")
    finally:
        _restore(mallory)
    alice.cache.clear()
    assert alice.send_group_text(gid, "healed")["id"]


def test_a_listed_signing_key_with_no_x25519_form_would_stop_every_send_in_the_group(trio):
    """N5-B1-1b on the apps' rule: the device fails the bundle check (no `idx`), so no envelope is made for it, and
    the honest server then refuses the message for every sender: "Missing a device"."""
    alice, bob, mallory, gid = trio
    alice.fresh_state(atk.Rules.proposed())
    alice.show_group_info(gid)
    odd = MixedOrderKey()
    body = odd.phone_body(mallory.user_id)
    _set_device(mallory.user_id, sign_pk=body["sign_pk"], cert=body["cert"], spk_id=1, spk_pk=body["spk_pk"], spk_sig=body["spk_sig"])
    try:
        assert atk.Phone.check_device(odd.pk, {"device_id": mallory.user_id, **{k: body[k] for k in ("sign_pk", "cert", "spk_id", "spk_pk", "spk_sig")}}) is None
        with pytest.raises(atk.ApiError) as err:
            alice.send_group_text(gid, "after")
        assert err.value.status == 400 and "Missing a device" in str(err.value)
    finally:
        _restore(mallory)
    alice.fresh_state(atk.Rules.proposed())
    alice.show_group_info(gid)
    assert alice.send_group_text(gid, "healed")["id"]


# ---- N5-B1-1c: the prekey id of a device key never goes backwards, also across identities ------------------------


def test_going_back_to_an_earlier_identity_key_cannot_roll_its_prekey_id_back(client):
    """Apps remember the highest prekey id per (device id, signing key) and DROP a device that shows a lower one (the
    night-3 rollback rule). The server refused a lower id only while the key stayed the same: register K1 with id 9,
    then K2, then K1 again with id 1, and every contact's app silently dropped the device from then on."""
    h, me = _signed_in(client, "Flip")
    k1, k2 = SigningKey.generate(), SigningKey.generate()
    spk = [sodium.crypto_box_keypair()[0] for _ in range(4)]

    def reg(sign, spk_id, pk, headers):
        r = client.post("/api/keys/device", json=_phone_body(sign, me, spk_id, pk), headers=headers)
        return r, ({"Authorization": f"Bearer {r.json()['token']}"} if r.status_code == 200 else headers)

    r, h = reg(k1, 9, spk[0], h)
    assert r.status_code == 200, r.text
    r, h = reg(k2, 1, spk[1], h)                 # a new identity starts again at any id: that is a reinstall
    assert r.status_code == 200, r.text
    r, h = reg(k1, 1, spk[2], h)                 # back to K1 below what K1 already showed: refused
    assert r.status_code == 400 and "backwards" in r.json()["detail"], r.text
    assert client.get(f"/api/keys/{me}", headers=h).json()["identity_pk"] == b64u(bytes(k2.verify_key))
    r, h = reg(k1, 9, spk[0], h)                 # the old phone coming back with what it had is fine
    assert r.status_code == 200, r.text
    r, h = reg(k2, 1, spk[1], h)                 # and so is K2 with what IT had
    assert r.status_code == 200, r.text
    r, h = reg(k1, 8, spk[3], h)
    assert r.status_code == 400, r.text


def test_the_same_rule_holds_on_the_scripted_phones(trio):
    """The receiving side of N5-B1-1c: a phone on the apps' rollback rule drops a device whose prekey id went down."""
    alice, bob, mallory, gid = trio
    seen: dict[str, int] = {}

    def accept_prekey(device_id: str, sign_pk: str, spk_id: int) -> bool:   # KeyStore.acceptPrekey, both apps
        k = f"{device_id}|{sign_pk}"
        if k in seen and spk_id < seen[k]:
            return False
        seen[k] = max(seen.get(k, 0), spk_id)
        return True
    d = alice.api("GET", f"/api/keys/{mallory.user_id}")["devices"][0]
    assert accept_prekey(d["device_id"], d["sign_pk"], 9) and not accept_prekey(d["device_id"], d["sign_pk"], 1)


# ---- N5-B1-2: one spelling per key ------------------------------------------------------------------------------


def _respell(text: str) -> str:
    """The same bytes, another last character: a 32-byte value is 43 characters whose last one carries two unused bits."""
    alt = text[:-1] + B64[B64.index(text[-1]) ^ 1]
    assert alt != text and unb64u(alt) == unb64u(text)
    return alt


def test_a_key_spelled_another_way_is_refused_not_stored(client):
    h, me = _signed_in(client, "Spell")
    keys = DeviceKeys()
    body = {"kind": "phone", "name": "N5", **keys.public(), "cert": keys.self_cert(me)}
    for field in ("sign_pk", "spk_pk", "spk_sig", "cert"):
        r = client.post("/api/keys/device", json={**body, field: _respell(body[field])}, headers=h)
        assert r.status_code == 400, (field, r.text)
    assert client.post("/api/keys/device", json=body, headers=h).status_code == 200


def test_the_same_identity_key_in_another_spelling_is_not_a_new_identity(client):
    """Before night 5 the server compared key STRINGS: the phone's own key sent again with its last character
    respelled counted as a new identity, which unlinked every browser and signed the phone's other session out."""
    h, me = _signed_in(client, "Same")
    h, _, keys = register_phone(client, h)
    body = {"kind": "phone", "name": "N5", **keys.public(), "cert": keys.self_cert(me)}
    r = client.post("/api/keys/device", json={**body, "sign_pk": _respell(keys.sign_pk)}, headers=h)
    assert r.status_code == 400, r.text
    assert client.get("/api/me", headers=h).status_code == 200  # still signed in: nothing was re-issued
    assert client.get(f"/api/keys/{me}", headers=h).json()["identity_pk"] == keys.sign_pk


def test_envelope_fields_must_be_canonical_and_long_enough_to_hold_a_tag(client):
    a = sign_in(client, _phone(), "Env Sender", f"env_{os.urandom(3).hex()}")
    me = _me(client, a)
    good = dummy_envelope(me, me)
    ok = client.post("/api/messages", json={"to": me, "kind": "text", "envelopes": [good]}, headers=a)
    assert ok.status_code == 201, ok.text
    # 18 bytes are 24 characters, so one more character is a length no base64 text can have. (17 bytes plus a
    # character would be a correct spelling of 18 bytes, and is accepted.)
    for field, value in (("eph", _respell(good["eph"])), ("c", b64u(b"x" * 16)), ("c", "A"), ("c", b64u(b"x" * 18) + "A"),
                         ("c", _respell(b64u(b"x" * 17)))):
        r = client.post("/api/messages", json={"to": me, "kind": "text", "envelopes": [{**good, field: value}]}, headers=a)
        assert r.status_code in (400, 422), (field, value, r.status_code, r.text)


# ---- prekey ids: what holds today (pins) -----------------------------------------------------------------------------


def test_a_repeated_prekey_upload_is_answered_the_same_and_changes_nothing(client):
    """An app whose first upload was stored but whose answer was lost sends it again: same id, same key, 200."""
    h = sign_in(client, _phone(), "Repeat Up", f"rep_{os.urandom(3).hex()}", register=False)
    h, _, keys = register_phone(client, h)
    body = keys.rotate()
    assert client.post("/api/keys/prekey", json=body, headers=h).status_code == 200
    assert client.post("/api/keys/prekey", json=body, headers=h).status_code == 200
    me = _me(client, h)
    assert client.get(f"/api/keys/{me}", headers=h).json()["devices"][0]["spk_id"] == body["spk_id"]


def test_a_prekey_id_beyond_the_range_or_signed_by_someone_else_is_refused(client):
    h = sign_in(client, _phone(), "Range Up", f"rng_{os.urandom(3).hex()}", register=False)
    h, _, keys = register_phone(client, h)
    other = DeviceKeys()
    for body in ({"spk_id": 2**31, "spk_pk": keys.spk_pk(), "spk_sig": keys.spk_sig(2**31)},
                 {"spk_id": 0, "spk_pk": keys.spk_pk(), "spk_sig": keys.spk_sig(0)},
                 {"spk_id": 2, "spk_pk": other.spk_pk(), "spk_sig": other.spk_sig(2)},
                 {"spk_id": 3, "spk_pk": keys.spk_pk(), "spk_sig": keys.spk_sig(2)}):
        r = client.post("/api/keys/prekey", json=body, headers=h)
        assert r.status_code in (400, 422), (body["spk_id"], r.text)


# ---- who may read a key bundle (pins) -------------------------------------------------------------------------------


def test_someone_i_blocked_can_no_longer_fetch_my_keys(client):
    a = sign_in(client, _phone(), "Keys Owner", f"ko_{os.urandom(3).hex()}")
    b = sign_in(client, _phone(), "Keys Reader", f"kr_{os.urandom(3).hex()}")
    _connect(client, b, a)
    a_id, b_id = _me(client, a), _me(client, b)
    assert client.get(f"/api/keys/{a_id}", headers=b).status_code == 200
    assert client.post(f"/api/users/{b_id}/block", headers=a).json()["ok"]
    assert client.get(f"/api/keys/{a_id}", headers=b).status_code == 403
    client.post("/api/requests", json={"to": a_id}, headers=b)          # asking again must not reopen the bundle
    assert client.get(f"/api/keys/{a_id}", headers=b).status_code == 403


def test_a_plaintext_message_body_is_not_accepted(client):
    """No downgrade on the wire: there is no field a client could put readable text in (PROTOCOL.md 5.2)."""
    a = sign_in(client, _phone(), "Plain Sender", f"pl_{os.urandom(3).hex()}")
    me = _me(client, a)
    r = client.post("/api/messages", json={"to": me, "kind": "text", "text": "hello", "envelopes": [dummy_envelope(me, me)]}, headers=a)
    assert r.status_code == 422, r.text
    assert send(client, a, me).status_code == 201
    row = client.get(f"/api/messages/{me}", headers=a).json()[-1]
    assert row["text"] is None and row["envelope"]["c"]
