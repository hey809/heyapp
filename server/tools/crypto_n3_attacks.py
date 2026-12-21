#!/usr/bin/env python3
"""Night 3 (SEC2) — a malicious Hey server against the apps' end-to-end encryption, as runnable proofs.

The honest server runs as usual. Between it and the scripted phones sits `Mitm`: every answer the phones get and
every request they make passes through it, so it can do anything a hostile server operator (or anyone who holds the
server's TLS key) can do — change a key bundle, swap a key in a link approval, swallow a certify call, add or strip
envelopes, replay old ones, re-file messages under other chats. Nothing here touches the database.

The phones are `Phone`: a line-by-line port of the apps' receiving and sending rules, Android first (the iPhone
code is the same rule for rule; where they differ it says so):

    TOFU table               crypto/KeyStore.kt observe/markVerified      Core/Crypto/KeyStore.swift
    checking a bundle        crypto/E2ee.kt accept, HeyCrypto.checkBundleDevice      Core/E2ee.swift accept
    opening an envelope      crypto/E2ee.kt open + senderIdxCandidates                Core/E2ee.swift open
    chat context             HeyViewModel.openIn + crypto/SealedContext.kt            AppModel.inContext + ChatContext.judge
    replays                  HeyViewModel.visible (sender|sent_at, loaded page only)  AppModel.visible
    linking a browser        HeyViewModel.approveLink/confirmDevice/certifyDevice     E2ee.approveLink, AppModel.confirmDevice

Each scenario runs twice: with `Rules.current()` (what the apps do today) and with `Rules.proposed()` (the fix this
report asks for), and says EXPLOITED or BLOCKED for each. The proposed rules are the exact change requested from the
Android (SEC3) and iOS (SEC4) owners, so the second run is evidence that the change closes the hole.

Usage (a throwaway server with DEMO_OTP=true, HEY_ENV=development — never a real one):
    python server/tools/crypto_n3_attacks.py --server http://127.0.0.1:8202
    python server/tools/crypto_n3_attacks.py --server http://127.0.0.1:8202 --only S1,S3 --json /tmp/sec2/out.json
tests/test_crypto_n3_attacks.py runs the same scenarios in-process (FastAPI TestClient) on every CI run.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nacl.bindings as sodium  # noqa: E402
from nacl.encoding import RawEncoder  # noqa: E402
from nacl.hash import blake2b  # noqa: E402
from nacl.signing import VerifyKey  # noqa: E402

from e2e_peer import Keys, b64u, open_envelope, seal, unb64u  # noqa: E402  (the protocol maths, vector-checked)

# ---- transport ------------------------------------------------------------------------------------------------


class ApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status


class Net:
    """The honest server over HTTP."""

    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def call(self, method: str, path: str, body: dict | None = None, token: str | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")
            try:
                text = json.loads(text).get("detail", text)
            except Exception:  # noqa: BLE001
                pass
            raise ApiError(e.code, str(text)[:300]) from None
        return json.loads(raw) if raw else None


class TestClientNet(Net):
    """The honest server in-process (tests): a FastAPI TestClient."""

    def __init__(self, client) -> None:  # noqa: D107
        self.client = client

    def call(self, method: str, path: str, body: dict | None = None, token: str | None = None):
        h = {"Authorization": f"Bearer {token}"} if token else {}
        r = self.client.request(method, path, json=body, headers=h)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except Exception:  # noqa: BLE001
                detail = r.text
            raise ApiError(r.status_code, str(detail)[:300])
        return r.json() if r.content else None


Hook = Callable[[str, str, "dict | None", "str | None"], object]


class Mitm(Net):
    """The hostile server. `before` hooks may answer a request themselves (return a value) or let it through (return
    None, possibly after editing `body` in place); `after` hooks may rewrite an answer. A hook is (method, path
    prefix, function). With no hooks it is an honest relay."""

    _MISS = object()

    def __init__(self, inner: Net) -> None:
        self.inner = inner
        self.before: list[tuple[str, str, Callable]] = []
        self.after: list[tuple[str, str, Callable]] = []
        self.log: list[str] = []

    def reset(self) -> None:
        self.before.clear()
        self.after.clear()

    def call(self, method: str, path: str, body: dict | None = None, token: str | None = None):
        body = copy.deepcopy(body)
        for m, p, fn in self.before:
            if m == method and path.startswith(p):
                out = fn(path, body, token)
                if out is not None:
                    return out
        resp = self.inner.call(method, path, body, token)
        for m, p, fn in self.after:
            if m == method and path.startswith(p):
                resp = fn(path, body, resp)
        return resp


# ---- the apps' rules ----------------------------------------------------------------------------------------------


@dataclass
class Rules:
    """Which receiving/sending rules a `Phone` follows. `current()` = the apps today; `proposed()` = SEC2's fix."""

    # S1/S2: a browser key is certified only if it matches the key hash the browser put in its QR, and never for
    # this phone's own device id (or a "phone"). Today: whatever key and id the server's answer names.
    link_binding: bool = False
    # S3: an earlier identity key opens only messages sealed before this phone saw it replaced; an in-person
    # verification forgets earlier keys. Today: up to 3 earlier keys open anything, forever, sealed line or not.
    strict_previous_keys: bool = False
    # S4: when the key of a VERIFIED line changes, nothing is sealed to the new key until the person accepts the
    # change. Today: the message being sent goes to the new key in the same moment the alert is raised.
    hold_on_verified_change: bool = False
    # S5: this phone drops devices it removed (Linked devices → Remove) from its own bundle. (Contacts need a signed
    # device list — protocol item; not modelled.)
    own_revoked_filter: bool = False
    # S6: a message with no sealed chat context is refused (flag day before launch). Today: accepted from any
    # device not yet seen sealing one, and from any device for messages sealed before its first one.
    require_context: bool = False
    # S7: an envelope nonce once opened is never shown again as another message (persistent). Today: only a second
    # copy with the same sender|sent_at in the same loaded page is dropped.
    persistent_replay_guard: bool = False
    # S9: plaintext padded to a bucket before sealing (an ignored "p" field). Today: exact length.
    pad_plaintext: bool = False
    # S10: a group send to someone who was not in the member list this phone last SHOWED is held until the chat has
    # said (a notice this phone writes, not the server) that they were added. Today: whatever /members says right now.
    hold_new_group_members: bool = False

    @staticmethod
    def current() -> "Rules":
        return Rules()

    @staticmethod
    def proposed() -> "Rules":
        return Rules(True, True, True, True, True, True, True, True)


def link_key_hash(sign_pk: bytes) -> str:
    """Proposed §4.2 binding: the browser's QR becomes `hey://link/<secret>#<b64url(H20("HeyLink/v1" || sign_pk))>`."""
    return b64u(blake2b(b"HeyLink/v1" + sign_pk, digest_size=20, encoder=RawEncoder))


def now_ms() -> int:
    return int(time.time() * 1000)


def iso(ms: int | None = None) -> str:
    t = (ms if ms is not None else now_ms()) / 1000
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat()


PAD_BUCKETS = (128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536)


def encode_plain(plain: dict, pad: bool) -> bytes:
    raw = json.dumps(plain, separators=(",", ":"), ensure_ascii=False).encode()
    if not pad:
        return raw
    base = len(raw) + len(',"p":""')
    target = next((b for b in PAD_BUCKETS if b >= base), base)
    return json.dumps({**plain, "p": "." * (target - base)}, separators=(",", ":"), ensure_ascii=False).encode()


@dataclass
class Line:
    """KeyStore.Line: a contact's identity key as this phone sees it."""

    pk: str
    verified: bool = False
    reissued: bool = False
    previous: list[str] = field(default_factory=list)
    # proposed (S3): when this phone saw each previous key replaced (pk -> unix ms)
    retired_at: dict[str, int] = field(default_factory=dict)
    # proposed (S4): the change on a verified line has not been accepted yet
    held: bool = False


class Phone:
    """A scripted phone that follows the apps' rules (module docstring). One account, device id = user id (§4.1)."""

    def __init__(self, net: Net, tag: str, rules: Rules | None = None) -> None:
        self.net, self.tag = net, tag
        self.rules = rules or Rules.current()
        self.keys = Keys()
        self.user_id = ""
        self.token: str | None = None
        self.tofu: dict[str, Line] = {}
        self.cache: dict[str, list[dict]] = {}          # user id -> checked devices (BundleCache, incl. stale)
        self.context_since: dict[str, int] = {}         # KeyStore.firstContextAt / contextSince
        self.alerts: list[tuple[str, str]] = []         # onLineSeen(user, FIRST|CHANGED)
        self.cleared_up_to: dict[str, int] = {}         # "Clear chat" (clearedUpTo), unix ms
        self.seen_nonces: set[str] = set()              # proposed (S7)
        self.revoked: set[tuple[str, str]] = set()      # proposed (S5): (device id, sign_pk) this phone removed
        self.opened: dict[str, dict | None] = {}        # "m:<id>" -> plaintext or None (failed)
        self.members_shown: dict[str, set[str]] = {}    # proposed (S10): group id -> member ids the chat has shown

    # -- account --
    def api(self, method: str, path: str, body: dict | None = None):
        return self.net.call(method, path, body, self.token)

    def sign_up(self, phone: str, name: str, username: str) -> "Phone":
        start = self.api("POST", "/api/auth/start", {"phone": phone})
        code = start.get("demo_code")
        if not code:
            raise RuntimeError("the server returned no demo code: run it with DEMO_OTP=true HEY_ENV=development")
        body: dict = {"phone": phone, "code": code}
        try:
            body["terms_version"] = self.api("GET", "/api/legal/version")["terms"]
        except Exception:  # noqa: BLE001
            pass
        out = self.api("POST", "/api/auth/verify", body)
        self.token, self.user_id = out["token"], out["user"]["id"]
        self.api("PATCH", "/api/me", {"name": name, "username": username, "dob": "1990-01-15"})
        reg = self.api("POST", "/api/keys/device", {
            "kind": "phone", "name": "SEC2 phone", "sign_pk": b64u(self.keys.sign_pk), "spk_id": self.keys.spk_id,
            "spk_pk": b64u(self.keys.spk_pk), "spk_sig": self.keys.spk_sig(), "cert": self.keys.cert(self.user_id),
        })
        self.token = reg["token"]
        return self

    def connect(self, other: "Phone") -> None:
        self.api("POST", "/api/requests", {"to": other.user_id})
        rid = next(r["id"] for r in other.api("GET", "/api/requests")["incoming"] if r["person"]["id"] == self.user_id)
        other.api("POST", f"/api/requests/{rid}/accept")

    def fresh_state(self, rules: Rules) -> None:
        """Forget everything local (a new run of a scenario on the same account)."""
        self.rules = rules
        self.tofu.clear(); self.cache.clear(); self.context_since.clear(); self.alerts.clear()
        self.cleared_up_to.clear(); self.seen_nonces.clear(); self.revoked.clear(); self.opened.clear()
        self.members_shown.clear()

    # -- TOFU (KeyStore.observe / markVerified) --
    def observe(self, uid: str, pk: str) -> str:
        known = self.tofu.get(uid)
        if known is None:
            self.tofu[uid] = Line(pk=pk)
            return "FIRST"
        if known.pk == pk:
            return "SAME"
        prev = list(dict.fromkeys([known.pk] + known.previous))[:3]
        retired = {**known.retired_at, known.pk: now_ms()}
        self.tofu[uid] = Line(pk=pk, reissued=True, previous=prev, retired_at=retired,
                              held=self.rules.hold_on_verified_change and known.verified)
        return "CHANGED"

    def verify_in_person(self, uid: str, pk: bytes) -> bool:
        """SealRule SCANNED_IN_PERSON: seals only if the scanned key is the key held."""
        known = self.tofu.get(uid)
        if known is not None and known.pk != b64u(pk):
            return False
        line = known or Line(pk=b64u(pk))
        line.verified, line.reissued, line.held = True, False, False
        if self.rules.strict_previous_keys:
            line.previous, line.retired_at = [], {}
        self.tofu[uid] = line
        return True

    def accept_change(self, uid: str) -> None:
        """Proposed S4: the person tapped "Accept the new key" on the pill."""
        if uid in self.tofu:
            self.tofu[uid].held = False

    # -- bundles (E2ee.accept + HeyCrypto.checkBundleDevice) --
    @staticmethod
    def check_device(anchor: bytes, d: dict) -> dict | None:
        try:
            sign_pk, cert = unb64u(d["sign_pk"]), unb64u(d["cert"])
            spk_pk, spk_sig = unb64u(d["spk_pk"]), unb64u(d["spk_sig"])
            if len(anchor) != 32 or len(sign_pk) != 32 or len(spk_pk) != 32 or not d["device_id"].strip():
                return None
            VerifyKey(anchor).verify(b"HeyDevice/v1" + d["device_id"].encode() + sign_pk, cert)
            VerifyKey(sign_pk).verify(b"HeySPK/v1" + int(d["spk_id"]).to_bytes(4, "big") + spk_pk, spk_sig)
            idx = sodium.crypto_sign_ed25519_pk_to_curve25519(sign_pk)
        except Exception:  # noqa: BLE001
            return None
        return {**d, "idx_pk": idx}

    def accept(self, b: dict) -> list[dict]:
        ident = b.get("identity_pk")
        ident_raw = unb64u(ident) if ident else None
        mine = b["user_id"] == self.user_id
        if not mine and ident_raw is not None and len(ident_raw) == 32:
            seen = self.observe(b["user_id"], b64u(ident_raw))
            if seen != "SAME":
                self.alerts.append((b["user_id"], seen))
        anchor = self.keys.sign_pk if mine else ident_raw
        devices, ids = [], set()
        for d in b.get("devices", []) if anchor else []:
            k = self.check_device(anchor, d)
            if k is None or k["device_id"] in ids:
                continue
            if mine and self.rules.own_revoked_filter and (k["device_id"], k["sign_pk"]) in self.revoked:
                continue
            ids.add(k["device_id"])
            devices.append(k)
        self.cache[b["user_id"]] = devices
        return devices

    def bundle(self, uid: str) -> list[dict]:
        return self.accept(self.api("GET", f"/api/keys/{uid}"))

    # -- sending (HeyViewModel.sendSealed / E2ee.sealAll) --
    def send_text(self, to: str, text: str, context: bool = True, sent_at: int | None = None) -> dict:
        plain = {"v": 1, "t": "text", "text": text, "sent_at": sent_at or now_ms()}
        if context:
            plain["to"] = to
        theirs = self.bundle(to)
        line = self.tofu.get(to)
        if line is not None and line.held:
            raise ApiError(0, "held: the key of a verified line changed and the change was not accepted")
        if not theirs:
            raise ApiError(0, "hasn't opened the new Hey yet")
        targets = theirs + ([] if to == self.user_id else self.bundle(self.user_id))
        data = encode_plain(plain, self.rules.pad_plaintext)
        envs, ids = [], set()
        for d in targets:
            if d["device_id"] in ids:
                continue
            ids.add(d["device_id"])
            envs.append(seal(data, self.keys, self.user_id, d["device_id"], d["idx_pk"], unb64u(d["spk_pk"]), int(d["spk_id"])))
        return self.api("POST", "/api/messages", {"to": to, "kind": "text", "envelopes": envs})

    def show_group_info(self, gid: str) -> set[str]:
        """The group info screen: the member list as the server gives it, now on screen."""
        ids = {m["id"] for m in self.api("GET", f"/api/groups/{gid}/members")}
        self.members_shown[gid] = ids
        return ids

    def send_group_text(self, gid: str, text: str) -> dict:
        """HeyViewModel.sendGroupSealed / AppModel.sendGroupSealed: members fetched fresh, keys only for them (N2-M5)."""
        members = {m["id"] for m in self.api("GET", f"/api/groups/{gid}/members")}
        if self.rules.hold_new_group_members:
            new = members - self.members_shown.get(gid, set()) - {self.user_id}
            if new:
                self.members_shown[gid] = self.members_shown.get(gid, set()) | new
                raise ApiError(0, f"held: {sorted(new)} not shown as members yet; the chat now says they were added")
        else:
            self.members_shown[gid] = members  # kept for the info screen (groupMembers[groupId] = it)
        bundles = [b for b in self.api("GET", f"/api/groups/{gid}/keys") if b["user_id"] in members or b["user_id"] == self.user_id]
        plain = {"v": 1, "t": "text", "text": text, "sent_at": now_ms(), "g": gid}
        data = encode_plain(plain, self.rules.pad_plaintext)
        envs, ids = [], set()
        for d in (d for b in bundles for d in self.accept(b)):
            if d["device_id"] in ids:
                continue
            ids.add(d["device_id"])
            envs.append(seal(data, self.keys, self.user_id, d["device_id"], d["idx_pk"], unb64u(d["spk_pk"]), int(d["spk_id"])))
        return self.api("POST", f"/api/groups/{gid}/messages", {"kind": "text", "envelopes": envs})

    # -- opening (E2ee.open + senderIdxCandidates) --
    def _candidates(self, sender: str, from_dev: str) -> list[tuple[bytes, str | None]]:
        out: list[tuple[bytes, str | None]] = []
        if sender == self.user_id and from_dev == self.user_id:
            out.append((self.keys.idx_pk, None))
        dev = next((d for d in self.cache.get(sender, []) if d["device_id"] == from_dev), None)
        if dev is None:
            try:
                dev = next((d for d in self.bundle(sender) if d["device_id"] == from_dev), None)
            except ApiError:
                dev = None
        if dev is not None:
            out.append((dev["idx_pk"], None))
        line = self.tofu.get(sender)
        if from_dev == sender and sender != self.user_id and line is not None:
            for old in line.previous:
                pk = unb64u(old)
                if len(pk) == 32:
                    out.append((sodium.crypto_sign_ed25519_pk_to_curve25519(pk), old))
        return out

    def open(self, env: dict | None, sender: str) -> dict | None:
        if env is None or env.get("dev") != self.user_id:
            return None
        for idx, old in self._candidates(sender, env["from_dev"]):
            try:
                plain = json.loads(open_envelope(env, self.keys, idx))
            except Exception:  # noqa: BLE001
                continue
            if plain.get("v") != 1 or plain.get("t") not in ("text", "file"):
                return None
            if old is not None and self.rules.strict_previous_keys:
                retired = self.tofu[sender].retired_at.get(old)
                if retired is None or int(plain.get("sent_at", 0)) >= retired:
                    return None
            return plain
        return None

    def open_in(self, m: dict, recipient_id: str | None, group_id: str | None) -> dict | None:
        """HeyViewModel.openIn: open, then the sealed chat context against where the server filed it."""
        env = m.get("envelope")
        p = self.open(env, m["sender_id"])
        if p is None:
            return None
        to, g = p.get("to"), p.get("g")
        ok = (to is None and (g is None or g == group_id)) if group_id is not None else (g is None and (to is None or to == recipient_id))
        if not ok:
            return None
        dev = env.get("from_dev") if env else None
        if dev:
            first = self.context_since.get(dev)
            if to is not None or g is not None:
                self.context_since[dev] = p["sent_at"] if first is None else min(first, p["sent_at"])
            elif self.rules.require_context or (first is not None and p["sent_at"] >= first):
                return None
        if self.rules.persistent_replay_guard and env:
            key = f"{env['from_dev']}|{env['n']}"
            if key in self.seen_nonces and self.opened.get(f"m:{m['id']}") is None:
                return None
            self.seen_nonces.add(key)
        return p

    def read_chat(self, other: str) -> list[dict]:
        """GET the 1:1 chat, open everything, and return what HeyViewModel.visible would show (oldest first)."""
        rows = self.api("GET", f"/api/messages/{other}") or []
        return self.visible(rows, f"u:{other}", lambda m: self.open_in(m, m["recipient_id"], None))

    def read_group(self, gid: str) -> list[dict]:
        rows = [m for m in (self.api("GET", f"/api/groups/{gid}/messages") or []) if m.get("kind") != "system" and m.get("sender_id")]
        return self.visible(rows, f"g:{gid}", lambda m: self.open_in(m, None, gid))

    def visible(self, rows: list[dict], chat: str, opener) -> list[dict]:
        shown, seen = [], set()
        cleared = self.cleared_up_to.get(chat, 0)
        for m in rows:
            key = f"{chat[0]}:{m['id']}"
            if key not in self.opened:
                self.opened[key] = opener(m)
            p = self.opened[key]
            t = datetime.fromisoformat(str(m["created_at"]).replace("Z", "+00:00"))
            created = int((t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp() * 1000)
            if cleared and created <= cleared:
                continue
            if p is None:
                continue  # "Couldn't open this message" (counted, not shown as text)
            if f"{m['sender_id']}|{p['sent_at']}" in seen:
                continue  # the replay rule of HeyViewModel.visible / AppModel.visible
            seen.add(f"{m['sender_id']}|{p['sent_at']}")
            shown.append({"id": m["id"], "from": m["sender_id"], "text": p.get("text"), "sent_at": p["sent_at"]})
        return shown

    # -- linking (HeyViewModel.approveLink / confirmDevice / certifyDevice) --
    def approve_link(self, qr_text: str) -> dict:
        secret, _, key_hash = qr_text.partition("#")
        d = self.api("POST", "/api/devices/link/approve", {"code": secret})
        k = d.get("keys")
        if not k:
            return {"certified": False}
        if self.rules.link_binding:
            if not key_hash or link_key_hash(unb64u(k["sign_pk"])) != key_hash:
                raise ApiError(0, "refused: the key the server sent is not the key in the browser's QR")
        return self._certify(k["device_id"], k["sign_pk"], kind=d.get("kind", "web"))

    def confirm_device(self, d: dict, scanned_key_hash: str | None = None) -> dict:
        if self.rules.link_binding and (scanned_key_hash is None or link_key_hash(unb64u(d["sign_pk"])) != scanned_key_hash):
            raise ApiError(0, "refused: Confirm needs the browser's QR scanned (its key hash)")
        return self._certify(d["id"], d["sign_pk"], kind=d.get("kind", "web"))

    def _certify(self, device_id: str, sign_pk: str, kind: str) -> dict:
        if self.rules.link_binding and (device_id == self.user_id or kind == "phone"):
            raise ApiError(0, "refused: a linked device can never take this phone's device id")
        cert = b64u(self.keys.sign.sign(b"HeyDevice/v1" + device_id.encode() + unb64u(sign_pk)).signature)
        out = self.api("POST", "/api/keys/certify", {"device_id": device_id, "cert": cert})
        return {"certified": True, "device": out}

    def remove_device(self, device_id: str, sign_pk: str) -> None:
        self.api("DELETE", f"/api/devices/{device_id}")
        self.revoked.add((device_id, sign_pk))


class Browser:
    """A Hey-for-web browser: its own device keys (§1.1), linked by QR (§4.2)."""

    def __init__(self, net: Net) -> None:
        self.net, self.keys = net, Keys()
        self.link_id = ""
        self.qr = ""

    def start(self, bind_key: bool) -> str:
        out = self.net.call("POST", "/api/devices/link/start", {
            "name": "Chrome on Windows", "kind": "web", "sign_pk": b64u(self.keys.sign_pk), "spk_id": self.keys.spk_id,
            "spk_pk": b64u(self.keys.spk_pk), "spk_sig": self.keys.spk_sig()})
        self.link_id = out["link_id"]
        self.qr = out["qr_text"] + (f"#{link_key_hash(self.keys.sign_pk)}" if bind_key else "")
        return self.qr

    def bundle_entry(self, device_id: str, cert: str) -> dict:
        return {"device_id": device_id, "kind": "web", "sign_pk": b64u(self.keys.sign_pk), "cert": cert,
                "spk_id": self.keys.spk_id, "spk_pk": b64u(self.keys.spk_pk), "spk_sig": self.keys.spk_sig()}


# ---- the hostile server's toolbox ------------------------------------------------------------------------------


class Attacker:
    """What the server operator holds: its own device keys, captured certs, and what it decrypted."""

    def __init__(self, mitm: Mitm) -> None:
        self.mitm = mitm
        self.dev = Keys()           # a key the server made and wants certified
        self.evil_identity = Keys()  # a fake account identity it serves instead of someone's real one
        self.certs: dict[str, str] = {}
        self.read: list[str] = []
        self._fake_id = 900_000 + random.randint(0, 50_000)

    def device_entry(self, device_id: str, kind: str = "web", keys: Keys | None = None, cert: str | None = None) -> dict:
        k = keys or self.dev
        return {"device_id": device_id, "kind": kind, "sign_pk": b64u(k.sign_pk), "cert": cert or self.certs[device_id],
                "spk_id": k.spk_id, "spk_pk": b64u(k.spk_pk), "spk_sig": k.spk_sig()}

    def strip_and_read(self, my_devices: set[str], keys_for: Callable[[str], Keys | None], sender_idx: Callable[[str, str], bytes]):
        """A before-hook for POST /api/messages: take the envelopes addressed to the server's own devices out of the
        request (the honest server would refuse them), open them, and pass the rest on."""
        def hook(path, body, token):
            keep = []
            for env in body.get("envelopes", []):
                k = keys_for(env["dev"]) if env["dev"] in my_devices else None
                if k is None:
                    keep.append(env)
                    continue
                try:
                    plain = json.loads(open_envelope(env, k, sender_idx(env["from_dev"], body["to"])))
                    self.read.append(plain.get("text", ""))
                except Exception as e:  # noqa: BLE001
                    self.read.append(f"<failed {e}>")
            body["envelopes"] = keep
            return None
        return hook

    def inject_into_chat(self, viewer_id: str, other_id: str, sender_id: str, envelope: dict, kind: str = "text"):
        """An after-hook for GET /api/messages/{other}: add a message the server made up."""
        self._fake_id += 1
        fake = {"id": self._fake_id, "sender_id": sender_id, "recipient_id": viewer_id if sender_id != viewer_id else other_id,
                "kind": kind, "text": None, "envelope": envelope, "attachment_id": None, "created_at": iso(),
                "read": False, "opened": False}

        def hook(path, body, resp):
            return list(resp) + [fake] if path.rstrip("/").endswith(other_id) else resp
        return hook


def forge(plain: dict, sender_keys: Keys, from_dev: str, victim: Phone) -> dict:
    """An envelope to `victim`'s phone, sealed with `sender_keys` (§2), as if from device `from_dev`."""
    data = json.dumps(plain, separators=(",", ":")).encode()
    return seal(data, sender_keys, from_dev, victim.user_id, victim.keys.idx_pk, victim.keys.spk_pk, victim.keys.spk_id)


# ---- scenarios --------------------------------------------------------------------------------------------------


@dataclass
class World:
    net: Net
    mitm: Mitm
    alice: Phone
    bob: Phone
    run: int = 0

    @staticmethod
    def make(net: Net) -> "World":
        mitm = Mitm(net)
        n = random.randint(1_000_000, 9_999_999)
        alice = Phone(mitm, "alice").sign_up(f"+919{n}01", "Alice Sec", f"alice_s2_{n}")
        bob = Phone(mitm, "bob").sign_up(f"+919{n}02", "Bob Sec", f"bob_s2_{n}")
        alice.connect(bob)
        return World(net, mitm, alice, bob)

    def reset(self, rules: Rules) -> Attacker:
        self.mitm.reset()
        self.alice.fresh_state(rules)
        self.bob.fresh_state(rules)
        return Attacker(self.mitm)

    def bob_meets_alice(self) -> None:
        """Bob fetches Alice's key and scans her QR in person: a sealed line."""
        self.bob.bundle(self.alice.user_id)
        assert self.bob.verify_in_person(self.alice.user_id, self.alice.keys.sign_pk)


def s1_link_key_swap(w: World, rules: Rules) -> dict:
    """S1 (High): the server swaps the browser key in the link approval; Alice's phone certifies the server's key."""
    atk = w.reset(rules)
    w.bob_meets_alice()
    a = w.alice
    browser = Browser(w.mitm.inner)  # the browser talks to the server directly; nothing to see there
    qr = browser.start(bind_key=rules.link_binding)

    def swap_key(path, body, resp):
        if resp.get("keys"):
            resp["keys"]["sign_pk"] = b64u(atk.dev.sign_pk)
            atk.mitm.log.append(f"approve: keys.sign_pk replaced for device {resp['keys']['device_id']}")
        return resp

    def capture_cert(path, body, token):
        atk.certs[body["device_id"]] = body["cert"]
        return {"id": body["device_id"], "name": "Chrome on Windows", "kind": "web", "active": True, "current": False}
    w.mitm.after.append(("POST", "/api/devices/link/approve", swap_key))
    w.mitm.before.append(("POST", "/api/keys/certify", capture_cert))
    try:
        a.approve_link(qr)
    except ApiError as e:
        return {"outcome": "BLOCKED", "why": str(e)}
    dev_id = next(iter(atk.certs))
    ok_cert = Phone.check_device(a.keys.sign_pk, atk.device_entry(dev_id)) is not None

    # From now on Alice's bundle carries the server's certified device, for everyone.
    def add_device(path, body, resp):
        if resp.get("user_id") == a.user_id:
            resp = {**resp, "devices": resp["devices"] + [atk.device_entry(dev_id)]}
        return resp
    w.mitm.after.append(("GET", f"/api/keys/{a.user_id}", add_device))
    w.mitm.before.append(("POST", "/api/messages", atk.strip_and_read(
        {dev_id}, lambda d: atk.dev, lambda from_dev, to: w.bob.keys.idx_pk)))
    w.bob.send_text(a.user_id, "S1 the safe code is 4417")
    # ...and the server can now write as Alice (its device is Alice's device).
    env = forge({"v": 1, "t": "text", "text": "S1 forged: please send me the OTP", "sent_at": now_ms(), "to": w.bob.user_id},
                atk.dev, dev_id, w.bob)
    w.mitm.after.append(("GET", f"/api/messages/{a.user_id}", atk.inject_into_chat(w.bob.user_id, a.user_id, a.user_id, env)))
    shown = [m["text"] for m in w.bob.read_chat(a.user_id)]
    line = w.bob.tofu[a.user_id]
    exploited = ok_cert and "S1 the safe code is 4417" in atk.read and "S1 forged: please send me the OTP" in shown
    return {"outcome": "EXPLOITED" if exploited else "BLOCKED", "cert_valid_under_alice_identity": ok_cert,
            "server_read": atk.read, "bob_sees": shown, "bob_line_still_sealed": line.verified,
            "bob_alerts": w.bob.alerts}


def s2_confirm_phone_slot(w: World, rules: Rules) -> dict:
    """S2 (High): a made-up "Needs confirming" browser whose id is Alice's own phone id: one tap on Confirm gives the
    server a cert for Alice's PHONE slot. It then replaces her phone in her bundle — no key change, no alert."""
    atk = w.reset(rules)
    w.bob_meets_alice()
    a = w.alice
    fake = {"id": a.user_id, "name": "Chrome on Windows", "kind": "web", "active": False, "current": False,
            "sign_pk": b64u(atk.dev.sign_pk), "fingerprint": None, "created_at": iso(), "last_seen": None}

    def capture_cert(path, body, token):
        atk.certs[body["device_id"]] = body["cert"]
        return {**fake, "active": True}
    w.mitm.before.append(("POST", "/api/keys/certify", capture_cert))
    try:
        a.confirm_device(fake)  # the user taps Confirm on the row the server listed
    except ApiError as e:
        return {"outcome": "BLOCKED", "why": str(e)}

    def phone_swapped(path, body, resp):
        if resp.get("user_id") == a.user_id:
            others = [d for d in resp["devices"] if d["device_id"] != a.user_id]
            resp = {**resp, "devices": [atk.device_entry(a.user_id, kind="phone")] + others}
        return resp
    w.mitm.after.append(("GET", f"/api/keys/{a.user_id}", phone_swapped))
    w.mitm.before.append(("POST", "/api/messages", atk.strip_and_read(
        {a.user_id}, lambda d: atk.dev if d == a.user_id else None, lambda from_dev, to: w.bob.keys.idx_pk)))
    w.bob.cache.clear()
    try:
        w.bob.send_text(a.user_id, "S2 meet at 6, gate 3")
    except ApiError:
        pass  # the honest server refuses the stripped request (Alice's real phone got no envelope); the server read it
    env = forge({"v": 1, "t": "text", "text": "S2 forged as Alice's phone", "sent_at": now_ms(), "to": w.bob.user_id},
                atk.dev, a.user_id, w.bob)
    w.mitm.after.append(("GET", f"/api/messages/{a.user_id}", atk.inject_into_chat(w.bob.user_id, a.user_id, a.user_id, env)))
    shown = [m["text"] for m in w.bob.read_chat(a.user_id)]
    exploited = "S2 meet at 6, gate 3" in atk.read and "S2 forged as Alice's phone" in shown
    return {"outcome": "EXPLOITED" if exploited else "BLOCKED", "server_read": atk.read, "bob_sees": shown,
            "bob_line_still_sealed": w.bob.tofu[a.user_id].verified, "bob_alerts": w.bob.alerts}


def s3_old_identity_after_seal(w: World, rules: Rules) -> dict:
    """S3 (High): a key the server once slipped in stays in Bob's "previous" list; after Bob re-verifies Alice in
    person, the server still writes as Alice with that key, in a sealed chat."""
    atk = w.reset(rules)
    a, b, evil = w.alice, w.bob, atk.evil_identity
    swap = {"on": True}

    def maybe_swap(path, body, resp):
        if swap["on"] and resp.get("user_id") == a.user_id:
            cert = evil.cert(a.user_id)
            resp = {**resp, "identity_pk": b64u(evil.sign_pk), "devices": [{
                "device_id": a.user_id, "kind": "phone", "sign_pk": b64u(evil.sign_pk), "cert": cert,
                "spk_id": evil.spk_id, "spk_pk": b64u(evil.spk_pk), "spk_sig": evil.spk_sig()}]}
        return resp
    w.mitm.after.append(("GET", f"/api/keys/{a.user_id}", maybe_swap))
    b.bundle(a.user_id)            # first contact: the fake key (TOFU, no alert possible)
    swap["on"] = False
    b.bundle(a.user_id)            # the real key: "Alice's line was re-issued" — Bob thinks she got a new phone
    sealed = b.verify_in_person(a.user_id, a.keys.sign_pk)  # and then they meet: sealed
    env = forge({"v": 1, "t": "text", "text": "S3 forged with the retired key", "sent_at": now_ms(), "to": b.user_id},
                evil, a.user_id, b)
    w.mitm.after.append(("GET", f"/api/messages/{a.user_id}", atk.inject_into_chat(b.user_id, a.user_id, a.user_id, env)))
    shown = [m["text"] for m in b.read_chat(a.user_id)]
    exploited = sealed and "S3 forged with the retired key" in shown
    return {"outcome": "EXPLOITED" if exploited else "BLOCKED", "bob_sealed_after_scan": sealed,
            "bob_line_still_sealed": b.tofu[a.user_id].verified, "bob_sees": shown, "bob_alerts": b.alerts}


def s4_verified_key_change(w: World, rules: Rules) -> dict:
    """S4 (Medium): on a sealed line, the server changes Alice's key at the moment Bob sends: the message goes to the
    server's key in the same instant the alert is raised."""
    atk = w.reset(rules)
    w.bob_meets_alice()
    a, b, evil = w.alice, w.bob, atk.evil_identity

    def swapped(path, body, resp):
        if resp.get("user_id") == a.user_id:
            resp = {**resp, "identity_pk": b64u(evil.sign_pk), "devices": [{
                "device_id": a.user_id, "kind": "phone", "sign_pk": b64u(evil.sign_pk), "cert": evil.cert(a.user_id),
                "spk_id": evil.spk_id, "spk_pk": b64u(evil.spk_pk), "spk_sig": evil.spk_sig()}]}
        return resp
    w.mitm.after.append(("GET", f"/api/keys/{a.user_id}", swapped))
    w.mitm.before.append(("POST", "/api/messages", atk.strip_and_read(
        {a.user_id}, lambda d: evil, lambda from_dev, to: b.keys.idx_pk)))
    try:
        b.send_text(a.user_id, "S4 my new address is 12 Park Road")
    except ApiError as e:
        if "held" in str(e):
            return {"outcome": "BLOCKED", "why": str(e), "bob_alerts": b.alerts}
    exploited = "S4 my new address is 12 Park Road" in atk.read
    return {"outcome": "EXPLOITED" if exploited else "BLOCKED", "server_read": atk.read, "bob_alerts": b.alerts}


def s5_removed_browser(w: World, rules: Rules) -> dict:
    """S5 (Medium): Alice removes a browser (lost laptop). The server keeps listing it in her bundle: her own phone
    and her contacts go on encrypting to it, because its cert never expires."""
    atk = w.reset(rules)
    a, b = w.alice, w.bob
    browser = Browser(w.mitm.inner)
    a.approve_link(browser.start(bind_key=rules.link_binding))
    entry = next(d for d in w.mitm.inner.call("GET", f"/api/keys/{a.user_id}", None, a.token)["devices"] if d["kind"] == "web")
    a.remove_device(entry["device_id"], entry["sign_pk"])

    def resurrect(path, body, resp):
        if resp.get("user_id") == a.user_id and all(d["device_id"] != entry["device_id"] for d in resp["devices"]):
            resp = {**resp, "devices": resp["devices"] + [entry]}
        return resp
    w.mitm.after.append(("GET", f"/api/keys/{a.user_id}", resurrect))
    w.mitm.before.append(("POST", "/api/messages", atk.strip_and_read(
        {entry["device_id"]}, lambda d: browser.keys,
        lambda from_dev, to: (a.keys.idx_pk if from_dev == a.user_id else b.keys.idx_pk))))
    b.send_text(a.user_id, "S5 from Bob after the removal")
    a.send_text(b.user_id, "S5 from Alice after the removal")
    return {"outcome": "EXPLOITED" if atk.read else "BLOCKED", "removed_browser_read": atk.read,
            "contacts_side": "EXPLOITED" if "S5 from Bob after the removal" in atk.read else "BLOCKED",
            "own_phone_side": "EXPLOITED" if "S5 from Alice after the removal" in atk.read else "BLOCKED"}


def s6_contextless_moved(w: World, rules: Rules) -> dict:
    """S6 (Low, pre-launch): a message with no sealed chat context (an older app, or any message sealed before the
    device's first one with context) is moved by the server from the 1:1 chat into a group, and opens there."""
    atk = w.reset(rules)
    a, b = w.alice, w.bob
    g = a.api("POST", "/api/groups", {"name": "S6 family", "members": [b.user_id]})
    # Sealed by Alice's app before it was updated (an old sent_at: before any message of hers with a context).
    old = a.send_text(b.user_id, "S6 yes, I agree", context=False, sent_at=now_ms() - 30 * 86_400_000)
    a.send_text(b.user_id, "S6 a later message, with context")              # after: Bob's phone now knows her device seals one
    before = [m["text"] for m in b.read_chat(a.user_id)]
    since = b.context_since.get(a.user_id)
    env = next(m for m in w.mitm.inner.call("GET", f"/api/messages/{a.user_id}", None, b.token) if m["id"] == old["id"])["envelope"]
    fake = {"id": 990_001 + random.randint(0, 9999), "group_id": g["id"], "sender_id": a.user_id, "sender_name": "Alice Sec",
            "kind": "text", "text": None, "envelope": env, "attachment_id": None, "created_at": iso(), "deleted": False}
    w.mitm.after.append(("GET", f"/api/groups/{g['id']}/messages", lambda p, body, resp: list(resp) + [fake]))
    shown = [m["text"] for m in b.read_group(g["id"])]
    return {"outcome": "EXPLOITED" if "S6 yes, I agree" in shown else "BLOCKED", "bob_saw_in_1to1": before,
            "bob_knows_device_seals_context_since": since, "bob_sees_in_group": shown}


def s7_replay_after_clear(w: World, rules: Rules) -> dict:
    """S7 (Low): Bob clears the chat; the server replays Alice's old envelope as a new message and it shows again
    (the replay check only looks at the loaded page). The same works for a message older than the loaded page and,
    since the view-once record is keyed by the server's message id, for an opened view-once photo."""
    atk = w.reset(rules)
    a, b = w.alice, w.bob
    sent = a.send_text(b.user_id, "S7 yes, transfer it")
    first = [m["text"] for m in b.read_chat(a.user_id)]
    b.cleared_up_to[f"u:{a.user_id}"] = now_ms() + 1
    time.sleep(0.01)
    env = next(m for m in w.mitm.inner.call("GET", f"/api/messages/{a.user_id}", None, b.token) if m["id"] == sent["id"])["envelope"]
    w.mitm.after.append(("GET", f"/api/messages/{a.user_id}", atk.inject_into_chat(b.user_id, a.user_id, a.user_id, env)))
    # the replay must come after the clear time: give it a fresh created_at
    time.sleep(0.01)
    again = [m["text"] for m in b.read_chat(a.user_id)]
    return {"outcome": "EXPLOITED" if "S7 yes, transfer it" in again else "BLOCKED", "before_clear": first, "after_clear_and_replay": again}


def s8_good_properties(w: World, rules: Rules) -> dict:
    """S8: what must stay BLOCKED (regression pins): a 1:1 message re-filed into a group; a message presented as from
    another sender; an envelope for another device; a flipped ciphertext bit; a bundle device with a bad cert."""
    atk = w.reset(rules)
    a, b = w.alice, w.bob
    g = a.api("POST", "/api/groups", {"name": "S8 group", "members": [b.user_id]})
    sent = a.send_text(b.user_id, "S8 hello")
    row = next(m for m in w.mitm.inner.call("GET", f"/api/messages/{a.user_id}", None, b.token) if m["id"] == sent["id"])
    env = row["envelope"]
    results = {}
    results["refiled_into_group"] = b.open_in({**row, "group_id": g["id"]}, None, g["id"]) is None
    results["other_sender"] = b.open(env, b.user_id) is None
    bad = dict(env); c = bytearray(unb64u(bad["c"])); c[0] ^= 1; bad["c"] = b64u(bytes(c))
    results["bit_flip"] = b.open(bad, a.user_id) is None
    results["other_device"] = b.open({**env, "dev": a.user_id}, a.user_id) is None
    fake = atk.device_entry("x1", cert=b64u(atk.dev.sign.sign(b"HeyDevice/v1" + b"x1" + atk.dev.sign_pk).signature))
    results["self_signed_device"] = Phone.check_device(a.keys.sign_pk, fake) is None
    results["opens_normally"] = (b.open(env, a.user_id) or {}).get("text") == "S8 hello"
    good = all(results.values())
    return {"outcome": "BLOCKED" if good else "EXPLOITED", **results}


def s9_length_leak(w: World, rules: Rules) -> dict:
    """S9 (Low): the server reads the exact length of every message from its envelope ("yes" vs "no")."""
    w.reset(rules)
    a, b = w.alice, w.bob
    lens = {}
    for text in ("yes", "no", "I'll be there at 9"):
        sent = a.send_text(b.user_id, text)
        env = next(m for m in w.mitm.inner.call("GET", f"/api/messages/{a.user_id}", None, b.token) if m["id"] == sent["id"])["envelope"]
        lens[text] = len(unb64u(env["c"])) - 16
    distinct = len(set(lens.values())) == len(lens)
    return {"outcome": "EXPLOITED" if distinct else "BLOCKED", "plaintext_bytes_seen_by_server": lens}


def s10_flash_member(w: World, rules: Rules) -> dict:
    """S10 (Medium): the hidden-member fix (N2-M5) only checks the /members answer fetched for the send. The server
    lists a reader in that one answer and its keys, and nowhere else: no "joined" line, gone from group info."""
    atk = w.reset(rules)
    a, b = w.alice, w.bob
    g = a.api("POST", "/api/groups", {"name": "S10 family", "members": [b.user_id]})
    shown_before = a.show_group_info(g["id"])
    spy, spy_id = atk.evil_identity, "spy" + os.urandom(6).hex()
    spy_bundle = {"user_id": spy_id, "identity_pk": b64u(spy.sign_pk), "devices": [atk.device_entry(spy_id, "phone", spy, spy.cert(spy_id))]}
    flash = {"on": True}

    def members(path, body, resp):
        if flash["on"] and path.endswith("/members"):
            flash["on"] = False  # one answer only
            return list(resp) + [{"id": spy_id, "name": "Bob Sec", "username": None, "headline": "", "verified": False,
                                  "has_avatar": False, "role": "member", "online": False}]
        return resp
    w.mitm.after.append(("GET", f"/api/groups/{g['id']}/members", members))
    w.mitm.after.append(("GET", f"/api/groups/{g['id']}/keys", lambda p, body, resp: list(resp) + [spy_bundle]))

    def strip(path, body, token):
        keep = []
        for env in body.get("envelopes", []):
            if env["dev"] == spy_id:
                atk.read.append(json.loads(open_envelope(env, spy, a.keys.idx_pk)).get("text", ""))
            else:
                keep.append(env)
        body["envelopes"] = keep
    w.mitm.before.append(("POST", f"/api/groups/{g['id']}/messages", strip))
    try:
        a.send_group_text(g["id"], "S10 the family PIN is 2580")
    except ApiError as e:
        return {"outcome": "BLOCKED", "why": str(e)}
    shown_after = a.show_group_info(g["id"])
    return {"outcome": "EXPLOITED" if atk.read else "BLOCKED", "spy_read": atk.read,
            "spy_in_group_info_before": spy_id in shown_before, "spy_in_group_info_after": spy_id in shown_after}


SCENARIOS = {"S1": s1_link_key_swap, "S2": s2_confirm_phone_slot, "S3": s3_old_identity_after_seal,
             "S4": s4_verified_key_change, "S5": s5_removed_browser, "S6": s6_contextless_moved,
             "S7": s7_replay_after_clear, "S8": s8_good_properties, "S9": s9_length_leak, "S10": s10_flash_member}


def run_all(net: Net, only: list[str] | None = None, quiet: bool = False) -> dict:
    w = World.make(net)
    out: dict = {}
    for name, fn in SCENARIOS.items():
        if only and name not in only:
            continue
        out[name] = {}
        for label, rules in (("current", Rules.current()), ("proposed", Rules.proposed())):
            try:
                r = fn(w, rules)
            except Exception as e:  # noqa: BLE001
                r = {"outcome": "ERROR", "error": f"{type(e).__name__}: {e}"}
            out[name][label] = r
            if not quiet:
                print(f"{name} [{label:8}] {r['outcome']:9} {fn.__doc__.strip().splitlines()[0][:96]}")
                for k, v in r.items():
                    if k != "outcome":
                        print(f"      {k}: {v}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", default="http://127.0.0.1:8202")
    ap.add_argument("--only", default="")
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    out = run_all(Net(args.server), [s.strip() for s in args.only.split(",") if s.strip()] or None)
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=2, default=str))
    errors = [k for k, v in out.items() if any(r["outcome"] == "ERROR" for r in v.values())]
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
