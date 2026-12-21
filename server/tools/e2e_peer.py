#!/usr/bin/env python3
"""Scripted Hey users for the CI walks: real accounts, real keys, real sealed messages.

The screenshot walks (tools/android-screens.sh, ios/HeyUITests/SignUpWalkTests.swift) sign one person up in the app.
This script gives that person other people to talk to, on the same throwaway server, through the public API only:

  * Peer A "Meera Peer" (@peer_accepts) — accepts any connection request sent to it.
  * Peer B "Kiran Peer" (@peer_asks)    — sends a connection request to the app's user (found by --target username).

Both sign up the way the app does (POST /api/auth/start → the DEMO_OTP code the server returns → /api/auth/verify),
finish their profile, register a phone device with real Ed25519/X25519 keys (PROTOCOL.md §4.1), and then, once
connected, send one sealed greeting and answer every message they can open with a sealed reply (PROTOCOL.md §2).
Everything is printed as it happens; --status writes a JSON summary the workflow prints at the end.

Usage (CI starts it in the background before the walk):
    python server/tools/e2e_peer.py --server http://127.0.0.1:8000 --target asha_ci --minutes 30 \
        --status /tmp/heyci/peer-status.json
    python server/tools/e2e_peer.py --check-vectors   # the sealing code against PROTOCOL-vectors.json, then exit
    python server/tools/e2e_peer.py --server URL --selftest   # a scripted "app user" too: the whole exchange, no app

Needs only PyNaCl (already in server/requirements.txt) and the standard library. Nothing here is a secret: the
accounts exist on a server that lives for the length of one CI job. Never point this at a real server.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import nacl.bindings as sodium
from nacl.encoding import RawEncoder
from nacl.hash import blake2b
from nacl.signing import SigningKey, VerifyKey

# ---- protocol primitives (PROTOCOL.md §0–§2) ------------------------------------------------------------------


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def H(data: bytes) -> bytes:
    return blake2b(data, digest_size=32, encoder=RawEncoder)


def msg_key(dh1: bytes, dh2: bytes, dh3: bytes) -> bytes:
    return H(b"HeyMsgKey/v1" + dh1 + dh2 + dh3)


def envelope_ad(from_dev: str, to_dev: str, eph_pk: bytes, spk_id: int) -> bytes:
    return f"{from_dev}|{to_dev}|{b64u(eph_pk)}|{spk_id}".encode()


class Keys:
    """One device's keys: `sign` (Ed25519 identity), `idx` (its X25519 form) and `spk` (signed prekey)."""

    def __init__(self, sign_seed: bytes | None = None, spk_seed: bytes | None = None, spk_id: int = 1) -> None:
        self.sign = SigningKey(sign_seed or os.urandom(32))
        self.sign_pk = bytes(self.sign.verify_key)
        sign_sk64 = bytes(self.sign) + self.sign_pk  # libsodium's 64-byte secret key: seed || pk
        self.idx_pk = sodium.crypto_sign_ed25519_pk_to_curve25519(self.sign_pk)
        self.idx_sk = sodium.crypto_sign_ed25519_sk_to_curve25519(sign_sk64)
        self.spk_id = spk_id
        self.spk_pk, self.spk_sk = sodium.crypto_box_seed_keypair(spk_seed or os.urandom(32))

    def spk_sig(self) -> str:
        return b64u(self.sign.sign(b"HeySPK/v1" + self.spk_id.to_bytes(4, "big") + self.spk_pk).signature)

    def cert(self, device_id: str) -> str:
        return b64u(self.sign.sign(b"HeyDevice/v1" + device_id.encode() + self.sign_pk).signature)


def seal(plaintext: bytes, sender: Keys, from_dev: str, to_dev: str, to_idx_pk: bytes, to_spk_pk: bytes, to_spk_id: int,
         eph_seed: bytes | None = None, nonce: bytes | None = None) -> dict:
    """One envelope (PROTOCOL.md §2). `eph_seed`/`nonce` are only fixed by --check-vectors."""
    eph_pk, eph_sk = sodium.crypto_box_seed_keypair(eph_seed or os.urandom(32))
    dh1 = sodium.crypto_scalarmult(eph_sk, to_spk_pk)
    dh2 = sodium.crypto_scalarmult(sender.idx_sk, to_spk_pk)
    dh3 = sodium.crypto_scalarmult(eph_sk, to_idx_pk)
    key = msg_key(dh1, dh2, dh3)
    nonce = nonce or os.urandom(24)
    ad = envelope_ad(from_dev, to_dev, eph_pk, to_spk_id)
    c = sodium.crypto_aead_xchacha20poly1305_ietf_encrypt(plaintext, ad, nonce, key)
    return {"dev": to_dev, "from_dev": from_dev, "eph": b64u(eph_pk), "spk": to_spk_id, "n": b64u(nonce), "c": b64u(c)}


def open_envelope(env: dict, me: Keys, sender_idx_pk: bytes) -> bytes:
    eph_pk = unb64u(env["eph"])
    if env["spk"] != me.spk_id:
        raise ValueError(f"envelope uses prekey {env['spk']}, this device has {me.spk_id}")
    dh1 = sodium.crypto_scalarmult(me.spk_sk, eph_pk)
    dh2 = sodium.crypto_scalarmult(me.spk_sk, sender_idx_pk)
    dh3 = sodium.crypto_scalarmult(me.idx_sk, eph_pk)
    key = msg_key(dh1, dh2, dh3)
    ad = envelope_ad(env["from_dev"], env["dev"], eph_pk, env["spk"])
    return sodium.crypto_aead_xchacha20poly1305_ietf_decrypt(unb64u(env["c"]), ad, unb64u(env["n"]), key)


def chat_context_problem(plain: dict, recipient_id: str) -> str | None:
    """PROTOCOL.md §2.1 "Chat context" for a 1:1 message: a sealed `to` must equal the message's recipient_id, and a
    1:1 message must not carry `g`. Neither field present = an older client, accepted. None = fine."""
    if "g" in plain:
        return f"a 1:1 message carries a group id g={plain['g']!r}"
    if "to" in plain and plain["to"] != recipient_id:
        return f"sealed to={plain['to']!r} but the server filed it for {recipient_id!r}"
    return None


def group_context_problem(plain: dict, group_id: str) -> str | None:
    """PROTOCOL.md §2.1 "Chat context" for a group message: a sealed `g` must equal the group it was filed under, and
    a group message must not carry `to`. Neither present = an older client, accepted. None = fine."""
    if "to" in plain:
        return f"a group message carries a 1:1 recipient to={plain['to']!r}"
    if "g" in plain and plain["g"] != group_id:
        return f"sealed g={plain['g']!r} but the server filed it under group {group_id!r}"
    return None


def check_vectors(path: Path, quiet: bool = False) -> bool:
    """Seal and open the PROTOCOL-vectors.json message with this file's code: the same bytes as the three apps."""
    v = json.loads(path.read_text())
    a, b, m, p = v["users"]["alice"], v["users"]["bob"], v["message"], v["prekey_bob"]
    alice = Keys(sign_seed=unb64u(a["sign_seed"]["b64url"]))
    bob = Keys(sign_seed=unb64u(b["sign_seed"]["b64url"]), spk_seed=unb64u(p["spk_seed"]["b64url"]), spk_id=p["spk_id"])
    ok = True

    def expect(name: str, got: str, want: str) -> None:
        nonlocal ok
        good = got == want
        ok &= good
        if not (quiet and good):
            print(f"  {'ok ' if good else 'BAD'} {name}" + ("" if good else f": got {got}, want {want}"))

    expect("alice sign_pk", b64u(alice.sign_pk), a["sign_pk"]["b64url"])
    expect("alice idx_pk", b64u(alice.idx_pk), a["idx_pk"]["b64url"])
    expect("alice idx_sk", b64u(alice.idx_sk), a["idx_sk"]["b64url"])
    expect("alice cert_self", alice.cert(a["device_id"]), a["cert_self"]["cert"]["b64url"])
    expect("bob spk_pk", b64u(bob.spk_pk), p["spk_pk"]["b64url"])
    expect("bob spk_sig", bob.spk_sig(), p["spk_sig"]["b64url"])
    env = seal(m["plaintext"].encode(), alice, a["device_id"], b["device_id"], bob.idx_pk, bob.spk_pk, bob.spk_id,
               eph_seed=unb64u(m["eph_seed"]["b64url"]), nonce=unb64u(m["nonce"]["b64url"]))
    for k in ("dev", "from_dev", "eph", "spk", "n", "c"):
        expect(f"envelope.{k}", str(env[k]), str(m["envelope"][k]))
    try:
        expect("bob opens it", open_envelope(m["envelope"], bob, alice.idx_pk).decode(), m["receiver_check"]["expect_plaintext"])
    except Exception as e:  # noqa: BLE001
        expect("bob opens it", f"error {e}", m["receiver_check"]["expect_plaintext"])
    return ok


# ---- HTTP -------------------------------------------------------------------------------------------------------


class ApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status


def call(server: str, method: str, path: str, body: dict | None = None, token: str | None = None, timeout: float = 15) -> object:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(server.rstrip("/") + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            text = json.loads(text).get("detail", text)
        except Exception:  # noqa: BLE001
            pass
        raise ApiError(e.code, str(text)[:300]) from None
    return json.loads(raw) if raw else None


# ---- a longer conversation, for the UI team's screenshots -------------------------------------------------------

# When the walk's user writes a message containing BURST_TRIGGER, Meera answers with these, in order, so the chat
# screenshots show a real conversation: short and long bubbles, an emoji-only one, links, another script, line breaks.
# No ASCII double quotes (see tick()). The last one is what the walks wait for (BURST_END).
BURST_TRIGGER = "more please"
BURST_END = "end of the burst"
BURST = [
    "Sure - here is a longer conversation for the screenshots.",
    "How was your day?",
    "Mine was busy. We spent the whole morning moving the office to the new floor, and by lunch nobody could find "
    "the kettle, the spare chargers or the box with the good pens. In the afternoon the network went down twice, so "
    "we finally sat outside with tea and planned next week on paper instead. Honestly, it was the best meeting we "
    "have had all month.",
    "\U0001F600\U0001F389\U0001F44D",
    "Have a look at this: https://example.com/hey-ci",
    "Ok",
    "Line one\nLine two\nLine three",
    "Did you see the new design?",
    "Call me at 10:30 tomorrow, or after 6 pm.",
    "\u2764\ufe0f",
    "\u0928\u092e\u0938\u094d\u0924\u0947! Hindi text check.",
    "Let's meet at the caf\u00e9 on Friday.",
    "One more link: https://example.org/docs?a=1&b=2",
    "Almost done\u2026",
    "That's all from Meera - end of the burst.",
]
# Kiran's two follow-ups after the greeting: the chat list then shows an unread count, not a single line.
FOLLOW_UPS = ["Are you free this evening?", "\U0001F44B"]


# ---- a scripted person ------------------------------------------------------------------------------------------


def now_ms() -> int:
    return int(time.time() * 1000)


class Peer:
    def __init__(self, server: str, tag: str, phone: str, name: str, username: str, log_all: list[str]) -> None:
        self.server, self.tag, self.phone, self.name, self.username = server, tag, phone, name, username
        self.keys = Keys()
        self.token: str | None = None
        self.user_id = ""
        self.device_id = ""
        self.log_all = log_all
        self.greeted: set[str] = set()
        self.probed: set[str] = set()
        self.bursts: set[str] = set()             # users this peer has sent the BURST to (once each)
        self.follow_ups = False                   # peer B sends FOLLOW_UPS after its greeting
        self.groups: dict[str, str] = {}          # group id -> name, groups this peer is a member of
        self.group_seen: set[int] = set()
        self.group_received: list[dict] = []
        self.ignore_senders: set[str] = set()     # the other scripted peers: never answer them (no ping-pong)
        self.group_replies = False                # peer A answers in groups; peer B only reads
        self.seen: set[int] = set()
        self.received: list[dict] = []
        self.sent: list[dict] = []
        self.requests_sent: list[str] = []
        self.requests_accepted: list[str] = []
        self.connected: set[str] = set()
        self.errors: list[str] = []
        self.idx_cache: dict[tuple[str, str], bytes] = {}

    def log(self, text: str) -> None:
        t = time.time()
        stamp = time.strftime("%H:%M:%S", time.gmtime(t)) + f".{int(t * 1000) % 1000:03d}Z"
        line = f"{stamp} [peer {self.tag} @{self.username}] {text}"
        print(line, flush=True)
        self.log_all.append(line)

    def api(self, method: str, path: str, body: dict | None = None) -> object:
        return call(self.server, method, path, body, self.token)

    # -- sign-up, exactly like the app: start → demo code → verify → profile → device keys --
    def sign_up(self) -> None:
        start = self.api("POST", "/api/auth/start", {"phone": self.phone})
        code = start.get("demo_code")  # type: ignore[union-attr]
        if not code:
            raise RuntimeError("the server returned no demo code — it must run with DEMO_OTP=true and HEY_ENV=development")
        verify: dict = {"phone": self.phone, "code": code}
        try:
            verify["terms_version"] = call(self.server, "GET", "/api/legal/version")["terms"]  # type: ignore[index]
        except Exception:  # noqa: BLE001 — older servers: sign up without recording it
            pass
        out = self.api("POST", "/api/auth/verify", verify)
        self.token = out["token"]  # type: ignore[index]
        self.user_id = out["user"]["id"]  # type: ignore[index]
        self.api("PATCH", "/api/me", {"name": self.name, "username": self.username, "dob": "1990-01-15",
                                      "headline": "Scripted CI peer"})
        reg = self.api("POST", "/api/keys/device", {
            "kind": "phone", "name": "CI peer", "sign_pk": b64u(self.keys.sign_pk), "spk_id": self.keys.spk_id,
            "spk_pk": b64u(self.keys.spk_pk), "spk_sig": self.keys.spk_sig(), "cert": self.keys.cert(self.user_id),
        })
        self.token = reg["token"]  # type: ignore[index]
        self.device_id = reg["device"]["id"]  # type: ignore[index]
        self.log(f"signed up as {self.name} ({self.phone}), user {self.user_id}, device {self.device_id}")

    # -- people --
    def find(self, username: str) -> dict | None:
        q = urllib.parse.quote(username)
        for p in self.api("GET", f"/api/people?q={q}&limit=20") or []:  # type: ignore[union-attr]
            if (p.get("username") or "").lower() == username.lower():
                return p
        return None

    def ask(self, username: str) -> bool:
        p = self.find(username)
        if not p:
            return False
        if p["relation"] == "connected":
            return True
        if p["relation"] == "incoming" and p.get("request_id"):
            self.api("POST", f"/api/requests/{p['request_id']}/accept")
            self.log(f"@{username} had already asked; accepted")
            self.requests_accepted.append(username)
            return True
        if p["relation"] in ("none", None, ""):
            self.api("POST", "/api/requests", {"to": p["id"]})
            self.log(f"sent a connection request to @{username} ({p['name']})")
            self.requests_sent.append(username)
            return True
        return p["relation"] == "outgoing"

    def accept_all(self) -> None:
        reqs = self.api("GET", "/api/requests")
        for r in reqs.get("incoming", []):  # type: ignore[union-attr]
            who = r["person"].get("username") or r["person"]["name"]
            self.api("POST", f"/api/requests/{r['id']}/accept")
            self.log(f"accepted the connection request from @{who}")
            self.requests_accepted.append(who)

    # -- messages --
    def bundle(self, user_id: str) -> dict:
        return self.api("GET", f"/api/keys/{user_id}")  # type: ignore[return-value]

    def certified_devices(self, bundle: dict) -> list[dict]:
        """PROTOCOL.md §1.2: only devices whose cert verifies against the account identity key, and whose prekey
        signature verifies against the device key."""
        out = []
        ident = unb64u(bundle["identity_pk"]) if bundle.get("identity_pk") else None
        for d in bundle.get("devices", []):
            try:
                sign_pk = unb64u(d["sign_pk"])
                if ident is None:
                    raise ValueError("no identity key")
                VerifyKey(ident).verify(b"HeyDevice/v1" + d["device_id"].encode() + sign_pk, unb64u(d["cert"]))
                VerifyKey(sign_pk).verify(b"HeySPK/v1" + int(d["spk_id"]).to_bytes(4, "big") + unb64u(d["spk_pk"]),
                                          unb64u(d["spk_sig"]))
                out.append(d)
            except Exception as e:  # noqa: BLE001
                self.log(f"ignored device {d.get('device_id')}: its cert or prekey signature does not verify ({e})")
        return out

    def send_text(self, to: str, text: str, sealed_to: str | None = None) -> None:
        """`sealed_to` overrides the sealed chat context (only --selftest uses it, to play a tampering server)."""
        # "to": the chat this is for (PROTOCOL.md §2.1 chat context, N2-M3) — the recipient's user id in a 1:1 chat.
        plaintext = json.dumps({"v": 1, "t": "text", "text": text, "sent_at": now_ms(), "to": sealed_to or to}, separators=(",", ":"),
                               ensure_ascii=False).encode()
        envelopes = []
        for uid in dict.fromkeys([to, self.user_id]):
            for d in self.certified_devices(self.bundle(uid)):
                idx = sodium.crypto_sign_ed25519_pk_to_curve25519(unb64u(d["sign_pk"]))
                envelopes.append(seal(plaintext, self.keys, self.device_id, d["device_id"], idx, unb64u(d["spk_pk"]), int(d["spk_id"])))
        msg = self.api("POST", "/api/messages", {"to": to, "kind": "text", "envelopes": envelopes})
        self.seen.add(msg["id"])  # type: ignore[index]
        self.sent.append({"to": to, "text": text, "id": msg["id"], "envelopes": len(envelopes)})  # type: ignore[index]
        self.log(f"sent sealed message {msg['id']} to {to} ({len(envelopes)} envelopes): {text!r}")  # type: ignore[index]

    def send_group_text(self, group_id: str, text: str, sealed_g: str | None = None) -> None:
        """PROTOCOL.md §3: one envelope per certified device of every current member (mine included), each sealing
        `"g": <group id>` (§2.1 chat context). `sealed_g` overrides it (only --selftest, playing a tampering server)."""
        plaintext = json.dumps({"v": 1, "t": "text", "text": text, "sent_at": now_ms(), "g": sealed_g or group_id},
                               separators=(",", ":"), ensure_ascii=False).encode()
        envelopes, seen = [], set()
        for bundle in self.api("GET", f"/api/groups/{group_id}/keys") or []:  # type: ignore[union-attr]
            for d in self.certified_devices(bundle):
                if d["device_id"] in seen:
                    continue
                seen.add(d["device_id"])
                idx = sodium.crypto_sign_ed25519_pk_to_curve25519(unb64u(d["sign_pk"]))
                envelopes.append(seal(plaintext, self.keys, self.device_id, d["device_id"], idx, unb64u(d["spk_pk"]), int(d["spk_id"])))
        msg = self.api("POST", f"/api/groups/{group_id}/messages", {"kind": "text", "envelopes": envelopes})
        self.group_seen.add(msg["id"])  # type: ignore[index]
        self.sent.append({"group": group_id, "text": text, "id": msg["id"], "envelopes": len(envelopes)})  # type: ignore[index]
        self.log(f"sent sealed group message {msg['id']} to {self.groups.get(group_id, group_id)!r} ({len(envelopes)} envelopes): {text!r}")  # type: ignore[index]

    def read_group_new(self, group_id: str) -> list[tuple[str, str]]:
        """Opens every member message in the group not seen yet; returns (sender id, text) for each that opened and
        whose chat context is right. System lines (server-written, plaintext) are skipped."""
        out, newest = [], 0
        for m in self.api("GET", f"/api/groups/{group_id}/messages") or []:  # type: ignore[union-attr]
            newest = max(newest, m["id"])
            if m["id"] in self.group_seen or m.get("kind") == "system" or not m.get("sender_id") or m["sender_id"] == self.user_id:
                continue
            self.group_seen.add(m["id"])
            sender, env = m["sender_id"], m.get("envelope")
            if not env:
                self.log(f"group message {m['id']} from {m.get('sender_name')} has no envelope for this device")
                self.errors.append(f"no envelope for group message {m['id']}")
                continue
            try:
                try:
                    body = json.loads(open_envelope(env, self.keys, self.sender_idx(sender, env["from_dev"])))
                except Exception:  # noqa: BLE001 — their keys may have changed: refetch once
                    self.idx_cache = {k: v for k, v in self.idx_cache.items() if k[0] != sender}
                    body = json.loads(open_envelope(env, self.keys, self.sender_idx(sender, env["from_dev"])))
            except Exception as e:  # noqa: BLE001
                self.log(f"could NOT open group message {m['id']} from {m.get('sender_name')}: {type(e).__name__}: {e}")
                self.errors.append(f"could not open group message {m['id']}: {e}")
                continue
            problem = group_context_problem(body, group_id)
            if problem:
                self.log(f"REFUSED group message {m['id']} from {m.get('sender_name')}: {problem} (treated as tampered, PROTOCOL.md §2.1)")
                self.errors.append(f"group message {m['id']}: {problem}")
                continue
            text = body.get("text") or f"({body.get('t')})"
            ctx = "g=ok" if "g" in body else "no chat context (pre-night-2 client)"
            self.group_received.append({"group": group_id, "from": sender, "id": m["id"], "text": text, "context": ctx})
            self.log(f"opened group message {m['id']} in {self.groups.get(group_id, group_id)!r} from {m.get('sender_name')} [{ctx}]: {text!r}")
            out.append((sender, text))
        if out and newest:
            try:
                self.api("POST", f"/api/groups/{group_id}/read?up_to={newest}")
            except ApiError:
                pass
        return out

    def group_tick(self) -> None:
        for g in self.api("GET", "/api/groups") or []:  # type: ignore[union-attr]
            if not g.get("my_role") or g.get("kind") != "group":
                continue
            gid = g["id"]
            if gid not in self.groups:
                self.groups[gid] = g["name"]
                self.log(f"is a member of group {g['name']!r} ({g['member_count']} members)")
            for sender, text in self.read_group_new(gid):
                if self.group_replies and sender not in self.ignore_senders:
                    short = text if len(text) <= 50 else text[:47] + "..."
                    self.send_group_text(gid, f"{self.name.split(' ')[0]} here in {g['name']} - got: {short}")

    def sender_idx(self, sender_id: str, from_dev: str) -> bytes:
        key = (sender_id, from_dev)
        if key not in self.idx_cache:
            for d in self.certified_devices(self.bundle(sender_id)):
                self.idx_cache[(sender_id, d["device_id"])] = sodium.crypto_sign_ed25519_pk_to_curve25519(unb64u(d["sign_pk"]))
        if key not in self.idx_cache:
            raise ValueError(f"no certified device {from_dev} for {sender_id}")
        return self.idx_cache[key]

    def read_new(self, other: str) -> list[str]:
        """Opens every message from `other` not seen yet; returns their texts."""
        texts = []
        newest = 0
        for m in self.api("GET", f"/api/messages/{other}") or []:  # type: ignore[union-attr]
            if m["sender_id"] == other:
                newest = max(newest, m["id"])
            if m["id"] in self.seen or m["sender_id"] != other:
                continue
            self.seen.add(m["id"])
            env = m.get("envelope")
            if not env:
                self.log(f"message {m['id']} from {other} has no envelope for this device ({m['kind']})")
                self.errors.append(f"no envelope for message {m['id']}")
                continue
            try:
                try:
                    body = json.loads(open_envelope(env, self.keys, self.sender_idx(other, env["from_dev"])))
                except Exception:  # noqa: BLE001 — their keys may have changed (re-install): refetch once
                    self.idx_cache = {k: v for k, v in self.idx_cache.items() if k[0] != other}
                    body = json.loads(open_envelope(env, self.keys, self.sender_idx(other, env["from_dev"])))
            except Exception as e:  # noqa: BLE001
                self.log(f"could NOT open message {m['id']} from {other}: {type(e).__name__}: {e}")
                self.errors.append(f"could not open message {m['id']}: {e}")
                continue
            problem = chat_context_problem(body, m.get("recipient_id", ""))
            if problem:
                self.log(f"REFUSED message {m['id']} from {other}: {problem} (treated as tampered, PROTOCOL.md §2.1)")
                self.errors.append(f"message {m['id']}: {problem}")
                continue
            text = body.get("text") or f"({body.get('t')})"
            ctx = "to=ok" if "to" in body else "no chat context (pre-night-2 client)"
            self.received.append({"from": other, "id": m["id"], "text": text, "context": ctx})
            self.log(f"opened message {m['id']} from {other} [{ctx}]: {text!r}")
            texts.append(text)
        if texts:
            try:
                self.api("POST", "/api/messages/read", {"with_user": other, "up_to": newest})
            except ApiError:
                pass  # read receipts are a nicety here
        return texts

    def tick(self, target: str | None, asks: bool, accepts: bool) -> None:
        if accepts:
            self.accept_all()
        if asks and target and not self.requests_sent and not self.requests_accepted:
            self.ask(target)
        for c in self.api("GET", "/api/contacts") or []:  # type: ignore[union-attr]
            uid = c["id"]
            if uid not in self.connected:
                self.connected.add(uid)
                self.log(f"connected with @{c.get('username')} ({c['name']})")
            if uid not in self.greeted:
                self.greeted.add(uid)
                time.sleep(1)
                self.send_text(uid, f"Hi {c['name'].split(' ')[0]}, it's {self.name.split(' ')[0]}. This message was sealed by the CI peer.")
                if self.follow_ups:
                    for t in FOLLOW_UPS:
                        time.sleep(0.5)
                        self.send_text(uid, t)
            for text in self.read_new(uid):
                short = text if len(text) <= 60 else text[:57] + "..."
                # No ASCII double quotes here: on the 87a0c18 CI run Android's uiautomator dump left out exactly the
                # two texts that contained them (the open bubble and the chat-list preview) although both were on
                # screen, so the walk could not see a reply it was showing. The quote case is probed separately below.
                self.send_text(uid, f"Got it - reply from {self.name.split(' ')[0]}. You said: {short}")
                if uid not in self.probed:
                    self.probed.add(uid)
                    time.sleep(1)
                    self.send_text(uid, 'Quote check: she said "hi" and \'bye\'')
                if BURST_TRIGGER in text.lower() and uid not in self.bursts and uid not in self.ignore_senders:
                    self.bursts.add(uid)
                    self.log(f"sending the {len(BURST)}-message burst")
                    for t in BURST:
                        time.sleep(0.4)  # distinct sent_at, so both apps keep the order
                        self.send_text(uid, t)
        self.group_tick()

    def status(self) -> dict:
        return {"name": self.name, "username": self.username, "user_id": self.user_id, "device_id": self.device_id,
                "requests_sent": self.requests_sent, "requests_accepted": self.requests_accepted,
                "connected": sorted(self.connected), "received": self.received, "sent": self.sent, "errors": self.errors,
                "groups": self.groups, "group_received": self.group_received}


# ---- main -------------------------------------------------------------------------------------------------------


def wait_for_server(server: str, seconds: int = 60) -> None:
    deadline = time.time() + seconds
    while True:
        try:
            call(server, "GET", "/api/health", timeout=5)
            return
        except Exception as e:  # noqa: BLE001
            if time.time() > deadline:
                raise RuntimeError(f"server {server} not reachable: {e}") from None
            time.sleep(1)


def write_status(path: str | None, peers: list[Peer], extra: dict) -> None:
    if not path:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"peers": {p.tag: p.status() for p in peers}, **extra}, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def pair_up(a: "Peer", b: "Peer") -> None:
    """Peer A answers in groups; neither answers the other (two scripts replying to each other would never stop)."""
    a.group_replies = True
    b.follow_ups = True
    a.ignore_senders.add(b.user_id)
    b.ignore_senders.add(a.user_id)


def selftest(server: str, phone_base: int) -> bool:
    """No app: a scripted 'app user' plays the walk's part against both peers. Exercises sign-up, requests both ways,
    sealing to and opening from real server-issued device ids, and the server's envelope checks."""
    log: list[str] = []
    user = Peer(server, "U", f"+91{phone_base + 9}", "Selftest User", "selftest_user", log)
    a = Peer(server, "A", f"+91{phone_base + 1}", "Meera Peer", "peer_accepts", log)
    b = Peer(server, "B", f"+91{phone_base + 2}", "Kiran Peer", "peer_asks", log)
    for p in (user, a, b):
        p.sign_up()
    pair_up(a, b)
    user.ask(a.username)                     # the app user asks A …
    for _ in range(3):
        a.tick(None, asks=False, accepts=True)
        b.tick(user.username, asks=True, accepts=False)   # … and B asks the app user
    user.accept_all()                         # the app user accepts B
    for _ in range(3):
        a.tick(None, asks=False, accepts=True)
        b.tick(user.username, asks=True, accepts=False)
    # The user reads the greetings, then writes to A; A replies.
    got_a = user.read_new(a.user_id)
    got_b = user.read_new(b.user_id)
    user.send_text(a.user_id, "Hello from the selftest user")
    for _ in range(2):
        a.tick(None, asks=False, accepts=True)
    reply = user.read_new(a.user_id)
    # Chat context: a message sealed for another chat (here: for Kiran) but filed by the server under Meera's chat
    # must be refused by Meera, and not answered.
    user.send_text(a.user_id, "This was sealed for Kiran's chat", sealed_to=b.user_id)
    a.tick(None, asks=False, accepts=True)
    refused = [e for e in a.errors if "sealed to=" in e]
    a.errors = [e for e in a.errors if e not in refused]
    late = user.read_new(a.user_id)
    print(f"selftest: chat-context tamper refused={bool(refused)}, answered={bool(late)}")
    # Groups (PROTOCOL.md §3): the app user makes "CI group" with both peers, writes, Meera answers in the group.
    g = user.api("POST", "/api/groups", {"name": "CI group", "members": [a.user_id, b.user_id]})
    gid = g["id"]  # type: ignore[index]
    user.groups[gid] = "CI group"
    user.log(f"created group 'CI group' ({g['member_count']} members)")  # type: ignore[index]
    user.send_group_text(gid, "Hello group, this is the selftest user")
    for _ in range(2):
        a.tick(None, asks=False, accepts=True)
        b.tick(user.username, asks=True, accepts=False)
    group_reply = [t for s_, t in user.read_group_new(gid) if s_ == a.user_id]
    b_got = [r for r in b.group_received if r["group"] == gid]
    # A group message sealed for ANOTHER group (a second one) but filed under "CI group": both peers refuse it.
    other = user.api("POST", "/api/groups", {"name": "Other group", "members": [a.user_id]})
    user.send_group_text(gid, "This was sealed for Other group", sealed_g=other["id"])  # type: ignore[index]
    a.tick(None, asks=False, accepts=True)
    b.tick(user.username, asks=True, accepts=False)
    g_refused = [e for e in a.errors + b.errors if "sealed g=" in e]
    a.errors = [e for e in a.errors if "sealed g=" not in e]
    b.errors = [e for e in b.errors if "sealed g=" not in e]
    g_late = [t for s_, t in user.read_group_new(gid) if s_ == a.user_id]
    print(f"selftest: group reply={group_reply}; Kiran read={[r['text'] for r in b_got]}; "
          f"group tamper refused by {len(g_refused)} peer(s), answered={bool(g_late)}")
    # The burst (BURST_TRIGGER): a reply, then the whole conversation in order; and only once.
    user.send_text(a.user_id, "Send more please")
    a.tick(None, asks=False, accepts=True)
    burst = user.read_new(a.user_id)
    user.send_text(a.user_id, "Send more please, again")
    a.tick(None, asks=False, accepts=True)
    again = user.read_new(a.user_id)
    burst_ok = (len(burst) == len(BURST) + 1 and burst[0].startswith("Got it - reply from") and burst[1:] == BURST
                and burst[-1].endswith(BURST_END + ".") and len(again) == 1)
    follow_ok = got_b[-len(FOLLOW_UPS):] == FOLLOW_UPS
    print(f"selftest: burst of {len(burst)} (want {len(BURST) + 1}) in order={burst[1:] == BURST}, not repeated={len(again) == 1}; "
          f"Kiran follow-ups={follow_ok}")
    ok = bool(group_reply) and bool(b_got) and len(g_refused) == 2 and not g_late and burst_ok and follow_ok
    ok = ok and bool(refused) and not late and bool(got_a) and bool(got_b) and any(t.startswith("Got it - reply from") for t in reply) and any("Quote check" in t for t in reply) and not (a.errors or b.errors or user.errors)
    print(f"selftest: greetings A={got_a} B={got_b}; reply={reply}; errors={a.errors + b.errors + user.errors}")
    print("selftest:", "PASS" if ok else "FAIL")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", default="http://127.0.0.1:8000")
    ap.add_argument("--target", help="username of the person the walk signs up in the app (peer B asks them)")
    ap.add_argument("--minutes", type=float, default=30, help="how long to keep answering (default 30)")
    ap.add_argument("--interval", type=float, default=2.0, help="seconds between polls")
    ap.add_argument("--status", help="write a JSON summary here after every change")
    ap.add_argument("--stop-file", help="exit when this file appears")
    ap.add_argument("--phone-base", type=int, default=9800000100,
                    help="peers use +91<base+1> and +91<base+2> (default 9800000100; the walks use 9000000001/2)")
    ap.add_argument("--check-vectors", action="store_true", help="check the sealing code against PROTOCOL-vectors.json and exit")
    ap.add_argument("--selftest", action="store_true", help="run the whole exchange against --server with a scripted app user")
    args = ap.parse_args()

    vectors = Path(__file__).resolve().parent.parent / "PROTOCOL-vectors.json"
    if args.check_vectors:
        print(f"checking {vectors}")
        ok = check_vectors(vectors)
        print("vectors:", "PASS" if ok else "FAIL")
        return 0 if ok else 1

    # Refuse to seal with code that disagrees with the apps: a mismatch here would show up as "could not open" in the
    # app, which looks like an app bug.
    if vectors.exists() and not check_vectors(vectors, quiet=True):
        print("the sealing code does not match PROTOCOL-vectors.json — refusing to run", flush=True)
        return 1

    wait_for_server(args.server)
    if args.selftest:
        return 0 if selftest(args.server, args.phone_base) else 1

    log: list[str] = []
    a = Peer(args.server, "A", f"+91{args.phone_base + 1}", "Meera Peer", "peer_accepts", log)
    b = Peer(args.server, "B", f"+91{args.phone_base + 2}", "Kiran Peer", "peer_asks", log)
    peers = [a, b]
    for p in peers:
        for attempt in range(5):
            try:
                p.sign_up()
                break
            except Exception as e:  # noqa: BLE001
                p.log(f"sign-up attempt {attempt + 1} failed: {e}")
                time.sleep(3)
        else:
            p.log("could not sign up; this peer stays idle")
    pair_up(a, b)
    write_status(args.status, peers, {"target": args.target, "state": "running"})
    print(time.strftime("%H:%M:%SZ", time.gmtime()) + f" [peers] ready. The app user can find @{a.username} (accepts requests) and is asked by @{b.username}"
          f"{' once @' + args.target + ' exists' if args.target else ''}.", flush=True)

    deadline = time.time() + args.minutes * 60
    last = ""
    while time.time() < deadline:
        if args.stop_file and os.path.exists(args.stop_file):
            print(time.strftime("%H:%M:%SZ", time.gmtime()), "[peers] stop file found", flush=True)
            break
        for p, asks, accepts in ((a, False, True), (b, True, False)):
            if not p.token:
                continue
            try:
                p.tick(args.target, asks=asks, accepts=accepts)
            except ApiError as e:
                if e.status == 401:
                    p.log("token no longer valid (signed out?); stopping this peer")
                    p.token = None
                else:
                    p.log(f"poll error: {e}")
            except Exception as e:  # noqa: BLE001
                p.log(f"poll error: {type(e).__name__}: {e}")
        snapshot = json.dumps([p.status() for p in peers], sort_keys=True)
        if snapshot != last:
            last = snapshot
            write_status(args.status, peers, {"target": args.target, "state": "running"})
        time.sleep(args.interval)
    write_status(args.status, peers, {"target": args.target, "state": "finished"})
    print(time.strftime("%H:%M:%SZ", time.gmtime()), "[peers] finished", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
