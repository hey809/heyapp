"""Test helpers for end-to-end encryption (PROTOCOL.md): real Ed25519 keys and signatures made with PyNaCl, so the
server's `spk_sig` / `cert` checks are exercised for real. Envelope contents are dummies — the server never opens them."""

import base64
import os

from nacl.public import PrivateKey
from nacl.signing import SigningKey


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class DeviceKeys:
    """One device's keys: `sign` (Ed25519 identity) and `spk` (X25519 signed prekey), like a phone or a browser."""

    def __init__(self, spk_id: int = 1) -> None:
        self.sign = SigningKey.generate()
        self.sign_pk = b64u(bytes(self.sign.verify_key))
        self.spk_id = spk_id
        self.spk = PrivateKey.generate()

    def spk_pk(self) -> str:
        return b64u(bytes(self.spk.public_key))

    def spk_sig(self, spk_id: int | None = None, spk_pk: bytes | None = None) -> str:
        """sign(sign.sk, "HeySPK/v1" || spk_id_be32 || spk.pk)"""
        spk_id = self.spk_id if spk_id is None else spk_id
        spk_pk = bytes(self.spk.public_key) if spk_pk is None else spk_pk
        return b64u(self.sign.sign(b"HeySPK/v1" + spk_id.to_bytes(4, "big") + spk_pk).signature)

    def public(self) -> dict:
        return {"sign_pk": self.sign_pk, "spk_id": self.spk_id, "spk_pk": self.spk_pk(), "spk_sig": self.spk_sig()}

    def rotate(self) -> dict:
        """A new prekey with the next id → the body for POST /api/keys/prekey."""
        self.spk_id += 1
        self.spk = PrivateKey.generate()
        return {"spk_id": self.spk_id, "spk_pk": self.spk_pk(), "spk_sig": self.spk_sig()}

    def cert_for(self, device_id: str, sign_pk: str) -> str:
        """cert = sign(identity.sk, "HeyDevice/v1" || device_id || device.sign_pk) — this key acts as the identity."""
        return b64u(self.sign.sign(b"HeyDevice/v1" + device_id.encode() + unb64u(sign_pk)).signature)

    def self_cert(self, device_id: str) -> str:
        return self.cert_for(device_id, self.sign_pk)


def token_of(h: dict) -> str:
    return h["Authorization"].split()[1]


def register_phone(client, h: dict, name: str = "Pixel 8", keys: DeviceKeys | None = None):
    """POST /api/keys/device for the signed-in phone. Returns (headers with the new dev token, DeviceOut, keys)."""
    me_id = client.get("/api/me", headers=h).json()["id"]
    keys = keys or DeviceKeys()
    r = client.post("/api/keys/device", json={"kind": "phone", "name": name, **keys.public(), "cert": keys.self_cert(me_id)}, headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    return {"Authorization": f"Bearer {out['token']}"}, out["device"], keys


def link_web(client, phone_h: dict, phone_keys: DeviceKeys, name: str = "Chrome on Windows", certify: bool = True, with_keys: bool = True):
    """The §4.2 flow: web makes keys → link/start → phone approves → phone certifies → web gets its token.
    Returns (web headers, device id, web keys, approve response)."""
    web_keys = DeviceKeys()
    body = {"name": name, "kind": "web"}
    if with_keys:
        body.update(web_keys.public())
    start = client.post("/api/devices/link/start", json=body)
    assert start.status_code == 200, start.text
    appr = client.post("/api/devices/link/approve", json={"code": start.json()["qr_text"]}, headers=phone_h)
    assert appr.status_code == 200, appr.text
    appr = appr.json()
    st = client.get(f"/api/devices/link/{start.json()['link_id']}").json()
    assert st["status"] == "approved" and st["token"] and st["device_id"] == appr["id"]
    web_h = {"Authorization": f"Bearer {st['token']}"}
    if certify and with_keys:
        cert = phone_keys.cert_for(appr["keys"]["device_id"], appr["keys"]["sign_pk"])
        r = client.post("/api/keys/certify", json={"device_id": appr["keys"]["device_id"], "cert": cert}, headers=phone_h)
        assert r.status_code == 200, r.text
    return web_h, appr["id"], web_keys, appr


def dummy_envelope(dev: str, from_dev: str, spk: int = 1, c: bytes = b"ciphertext-with-tag") -> dict:
    return {"dev": dev, "from_dev": from_dev, "eph": b64u(os.urandom(32)), "spk": spk, "n": b64u(os.urandom(24)), "c": b64u(c)}


def envelopes_from_bundles(bundles: list[dict], from_dev: str) -> list[dict]:
    seen = {}
    for b in bundles:
        for d in b["devices"]:
            seen.setdefault(d["device_id"], d)
    return [dummy_envelope(d["device_id"], from_dev, d["spk_id"]) for d in seen.values()]


def my_device_id(client, h: dict) -> str:
    cur = client.get("/api/devices/current", headers=h).json()
    assert cur, "this token has no device: register the phone first"
    return cur["id"]


def send(client, h: dict, to: str, kind: str = "text", attachment_id: str | None = None, extra: dict | None = None):
    """POST /api/messages the v5 way: one dummy envelope per active device of the recipient and of me."""
    me = client.get("/api/me", headers=h).json()["id"]
    from_dev = my_device_id(client, h)
    bundles = []
    for uid in {to, me}:
        r = client.get(f"/api/keys/{uid}", headers=h)
        if r.status_code == 200:
            bundles.append(r.json())
    body = {"to": to, "kind": kind, "attachment_id": attachment_id, "envelopes": envelopes_from_bundles(bundles, from_dev)}
    body.update(extra or {})
    return client.post("/api/messages", json=body, headers=h)


def group_send(client, h: dict, group_id: str, kind: str = "text", attachment_id: str | None = None):
    from_dev = my_device_id(client, h)
    r = client.get(f"/api/groups/{group_id}/keys", headers=h)
    bundles = r.json() if r.status_code == 200 else []
    return client.post(f"/api/groups/{group_id}/messages", json={"kind": kind, "attachment_id": attachment_id, "envelopes": envelopes_from_bundles(bundles, from_dev)}, headers=h)
