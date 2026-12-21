# Hey Protocol v1 — end-to-end encryption and sealed lines

This is the contract between the server (`hey-server`), the Android app (`hey-app3`) and the web app (`hey-web4`).
All three must follow it exactly. Everything is built from libsodium primitives (libsodium.js in the browser,
lazysodium on Android); nothing is invented. In the user's words: locked boxes, serial numbers you can compare, and
a seal that only appears after you compared them.

What the server can see: who sent what to whom, when, how big, which device. What it cannot see: message text,
photos, videos, files, voice notes. Profiles are deliberately visible (people must be findable).

## 0. Conventions
- **Binary → text:** base64url without padding (RFC 4648 §5), everywhere (JSON fields, QR codes).
- **Strings:** UTF-8. JSON objects are encoded with no requirement on key order unless stated.
- **Hash:** `H(x) = crypto_generichash(32, x)` (BLAKE2b-256, no key). `H20(x) = crypto_generichash(20, x)`.
- **AEAD:** `crypto_aead_xchacha20poly1305_ietf_*` (24-byte nonce, 16-byte tag appended to the ciphertext).
- **Signatures:** Ed25519 `crypto_sign_detached` / `crypto_sign_verify_detached`.
- **DH:** X25519 `crypto_scalarmult`.
- **Random:** `randombytes_buf`.
- **Concatenation** `a || b` is raw byte concatenation. Domain strings are ASCII bytes without a terminator.

## 1. Keys

### 1.1 Device keys (every phone and every linked browser has its own)
Generated once on the device, stored only on the device (Android: Keystore-wrapped `EncryptedSharedPreferences`;
web: IndexedDB — a browser cannot do better, and the privacy page says so).

| Name | How | Lifetime |
|---|---|---|
| `sign` (identity, Ed25519) | `crypto_sign_keypair()` | forever (changing it = "line re-issued") |
| `idx` (identity for DH, X25519) | derived: `crypto_sign_ed25519_pk_to_curve25519(sign.pk)`, `crypto_sign_ed25519_sk_to_curve25519(sign.sk)` | same as `sign` |
| `spk` (signed prekey, X25519) | `crypto_box_keypair()`; `spk_sig = sign(sign.sk, "HeySPK/v1" || spk_id_be32 || spk.pk)` | rotate every 7 days; keep the previous one 14 days so late messages still open |

`spk_id` is an integer starting at 1, increased by one per rotation, encoded big-endian 32-bit in the signature input.

### 1.2 The account identity = the phone's `sign` key
The phone is the primary device. A linked browser's device keys are **certified** by the phone:

`cert = sign(phone.sign.sk, "HeyDevice/v1" || device_id_utf8 || web.sign.pk)`

Clients encrypt only to devices that carry a valid cert from the account's identity key (the phone certifies itself
with its own key when it registers, so the rule is uniform). A device whose cert does not verify is ignored.

### 1.3 Fingerprint, pair alias (the security code)
- `fp(user) = H20("HeyFP/v1" || account_sign_pk)` (20 bytes).
- `pair = H20("HeyPair/v1" || min(pkA, pkB) || max(pkA, pkB))` where `pkA, pkB` are the two account identity public
  keys (32 bytes each) and `min/max` compare the raw bytes lexicographically.
- **Pair alias display:** take the first 10 bytes of `pair`, encode base32 (RFC 4648 alphabet A–Z2–7, no padding)
  → 16 characters → `PAIR-XXXX-XXXX-XXXX-XXXX`. Both devices compute it independently; the server never produces it.
  The server's own `pair_alias` field (`ContactOut.pair_alias`, `ProfileOut.pair_alias` — a random per-connection
  string from `services.new_pair_alias()`, **not** this alias) is an opaque connection id; clients must ignore it
  for display. It was never renamed to `pair_id`: the field is still called `pair_alias` in the API, so the rule
  is about the field's meaning, not its name.
- **Verify QR:** `hey://verify/<user_id>/<account_sign_pk_b64url>`. Scanning compares the key in the QR with the key
  the device holds for that user; match → the line is **sealed** (verified) on this device.
- **Invite QR** (invite code screen): `hey://invite/<alias>/<account_sign_pk_b64url>`. A connection made by
  scanning it records the key as verified at once, so the line is sealed from the first message.
- **TOFU + alerts:** a device remembers the account identity key of every contact it has seen. If the server ever
  returns a different key for that user, the device shows "⟳ {Name}'s line was re-issued — verify it again",
  drops the sealed state, and uses the new key from then on (after the alert, not silently).
- Verified state is **per device** (stored locally), never on the server.
- **Earlier keys (night 3, SEC2 S3).** After a change, a device keeps up to 3 earlier keys of that contact, each with
  `retiredAt` (when THIS device saw it replaced), so messages from before a re-issue still open. A message that opens
  only with an earlier key is accepted only if its sealed `sent_at < retiredAt`. Switching back to a key removes it from
  the earlier keys. A scan in person (seal) forgets every earlier key.
- **Hold (night 3, SEC2 S4).** When the key of a **verified** line changes, the line is *held*: nothing is sealed to
  that contact (1:1, or as a group member — the group send leaves them out and the chat says so) until the person taps
  "Accept new key" (the line stays unsealed) or seals it again in person.
- **Fail closed:** before a device can read its own TOFU table (before the first unlock after a restart), it trusts no
  contact device at all.

## 2. Encrypting a message (one envelope per recipient device)
Sender device S (user A) → recipient device R (user B). S fetches B's device bundles (§5.1), verifies each cert and
`spk_sig`, and for every certified device R:

```
eph       = crypto_box_keypair()                       # fresh per envelope
dh1       = scalarmult(eph.sk,     R.spk.pk)
dh2       = scalarmult(S.idx.sk,   R.spk.pk)
dh3       = scalarmult(eph.sk,     R.idx.pk)
key       = H("HeyMsgKey/v1" || dh1 || dh2 || dh3)
nonce     = randombytes(24)
ad        = utf8( S.device_id + "|" + R.device_id + "|" + b64url(eph.pk) + "|" + str(R.spk_id) )
ciphertext= aead_encrypt(plaintext, ad, nonce, key)
```
Envelope (JSON): `{"dev": R.device_id, "from_dev": S.device_id, "eph": b64url(eph.pk), "spk": R.spk_id, "n": b64url(nonce), "c": b64url(ciphertext)}`

Receiver R computes `dh1 = scalarmult(R.spk.sk, eph.pk)`, `dh2 = scalarmult(R.spk.sk, S.idx.pk)`,
`dh3 = scalarmult(R.idx.sk, eph.pk)`, the same `key` and `ad`, and decrypts. `S.idx.pk` comes from S's device bundle,
whose cert R verifies against A's account identity key (TOFU, §1.3). `dh2` is what proves the message came from A.

The sender also encrypts to **its own other devices** (and, for self-chat, to all of its devices), so every device of
both people can read the message. Messages are small; one AEAD per device is fine (group cap: 50 members).

Forward secrecy in v1: per-envelope ephemeral keys on the sender side, weekly rotating prekeys on the receiver side
(a stolen prekey opens at most the last two weeks). No double ratchet in v1 — say so in the privacy page.

### 2.1 Plaintext (JSON, UTF-8)
```
{"v":1, "t":"text", "text":"…", "sent_at": <unix ms>}
{"v":1, "t":"file", "kind":"image|video|audio|file|viewonce", "key":b64url(32 bytes), "nonce":b64url(24 bytes),
 "hash":b64url(H(ciphertext)), "name":"…", "mime":"image/jpeg", "size":<plaintext bytes>, "duration_ms":<optional>,
 "text":"optional caption", "sent_at":…}
```
`sent_at` plus the server's message id make replays visible to clients (a duplicate `sent_at` from the same sender
within a conversation is dropped).

**Order (8.1, SECURITY-AUDIT.md M1).** Clients order a conversation by the sealed time, not the server's `created_at`:
an opened message goes at its `sent_at`; one not opened yet (or that failed to open) at `created_at`; ties by the
server's id. A scheduled message (5.1 §7) also seals `"deliver_at": <unix ms>`, the time it was scheduled for; it goes
at the server's delivery time held inside [`sent_at`, `deliver_at`], so it keeps its delivery position ("Send now"
included) and the server cannot place it outside the window the sender sealed. `deliver_at` is optional and older
clients ignore it. A message without it is placed at its `sent_at` however late the server says it arrived.
Rule and tests: Android `net/MessageOrder.kt`, iOS `Core/MessageOrder.swift`.

**Chat context (night 2, SECURITY-AUDIT.md N2-M3; REQUIRED since night 3, SEC2 S6).** The envelope binds sender and
recipient devices but not the conversation, so senders seal which chat the message is for: `"to": "<recipient user
id>"` in a 1:1 message (your own user id for "Message yourself"), `"g": "<group id>"` in a group message — never both.
**Rule (both apps, same words):** a message opens only if its sealed plaintext has exactly the field for the chat the
server filed it under — 1:1: `to == recipient_id` and no `g`; group: `g == group_id` and no `to`. Neither field, both
fields, or a mismatch → "Couldn't open", for every sender, every device and every `sent_at`. (Pre-launch: there are no
real context-less messages to keep. Hey for web must write the fields too.) The night-2 per-device "first context"
rule is retired. The test vectors are unchanged (they decode fixed bytes; they carry neither field and are not opened
through this rule). Rule and tests: iOS `Core/E2ee.swift` `ChatContext`; Android `crypto/SealedContext.kt`.

**Replays (night 3, SEC2 S7).** Each device remembers the envelopes it opened — `H(from_dev || "|" || n)` (first 12
bytes, hex) with the message they came as (`m:<id>` / `g:<id>`), the newest 20,000, kept across launches and
forgotten with the keys. The same envelope under ANOTHER message id or chat is a replay by the server and does not
open (this also stops a view-once photo from being shown again). iOS `NonceLedger`, Android `NonceLedger`.

**Padding (night 3, SEC2 S9, optional field).** A sender may add `"p": "…"` (only `.` characters) to bring the sealed
JSON to 128/256/…/65536 bytes. Readers ignore it.

### 2.2 Attachments
The file is encrypted **once**: `key = randombytes(32)`, `nonce = randombytes(24)`,
`blob = aead_encrypt(file_bytes, ad = utf8("HeyFile/v1"), nonce, key)`; upload `blob` with
`content_type = application/octet-stream`. The message plaintext (§2.1) carries `key`, `nonce`, `hash` and the real
`mime`/`name`. Receivers check `H(blob) == hash` before decrypting. View-once photos are the same with `kind:"viewonce"`;
the open/flag/destroy rules are unchanged (the server deletes the blob; the camera check runs on the receiving device).
Whole-file AEAD (limit stays 60 MB).

## 3. Groups
Group messages are fanned out exactly like 1:1: one envelope per certified device of every current member
(including the sender's other devices). `GET /api/groups/{id}/keys` returns all members' bundles.
Admin/system messages (joined, left, renamed…) stay unencrypted plaintext `kind:"system"` — they are generated by the
server and contain no user content.
**Flash members (night 3, SEC2 S10).** A device keeps the member set it last SHOWED for each group. A send whose fresh
member list contains someone not in that set adds a notice written by the device ("X was added to the group") and is
held once; the next send goes ahead. (The full fix is a signed member list — a protocol item.)

## 4. Device registration and linking

### 4.1 The phone (primary)
After sign-in, before anything else: `POST /api/keys/device` with
`{"kind":"phone","sign_pk","spk_id","spk_pk","spk_sig","cert"}` (`cert` made with its own key, §1.2).
Response: `{"device": DeviceOut, "token": "<new JWT carrying dev = this device id>"}`. The app replaces its token.
A phone that re-installs makes new keys → new cert → the server replaces that user's primary identity → every contact's
device raises the "line re-issued" alert the next time it fetches the bundle.

### 4.2 Linking a browser (QR)
1. Web makes its keys, then `POST /api/devices/link/start {"name","kind":"web","sign_pk","spk_id","spk_pk","spk_sig"}`
   → `{link_id, qr_text, expires_in}`. The QR text is `hey://link/<secret>` as before (keys travel via the server).
   **Night 3 (SEC2 S1):** web shows `hey://link/<secret>#<b64url(H20("HeyLink/v1" || own sign_pk))>`, computed by the
   browser itself. The phone sends only the part before `#`; when a binding is there, the key in the approve answer
   must hash to it or the link is refused. (Accepted without a binding until Hey for web prints one.)
2. Phone scans → `POST /api/devices/link/approve {"code"}` → response now includes `"keys": {"device_id","sign_pk"}`.
3. Phone computes `cert` (§1.2) → `POST /api/keys/certify {"device_id","cert"}`. Only then is the device **active**.
4. Web polls `GET /api/devices/link/{id}` → `approved` + token (unchanged) and starts; messages arrive from now on.
   **No history is sent to a newly linked browser** (product decision).
Removing a device (phone → Linked devices) revokes its token and drops it from bundles at once.
**Night 3 (SEC2 S2, S5):** a phone never certifies a device whose id is its own user id or whose kind is `phone`.
"Confirm" for a listed device certifies only after a fresh camera scan of that browser's QR whose binding matches the
listed key. The phone remembers each removed `(device_id, sign_pk)` and drops it from its own bundle even if the server
keeps listing it (contacts' side: needs a signed device list, v2).

### 4.3 Prekey rotation
Every device, at most once per 7 days: new `spk`, `POST /api/keys/prekey {"spk_id","spk_pk","spk_sig"}`.
Keep the previous `spk.sk` for 14 days to decrypt late envelopes; drop older ones.
**Night 3 (SEC2, prekey rollback):** senders remember the highest `spk_id` seen per `(device_id, sign_pk)` and refuse a
lower one (a reinstall with a new device key starts again).

## 5. Server API (added / changed)

### 5.1 Keys
- `POST /api/keys/device` — §4.1 (phone) . Also accepted from a linked web device with `kind:"web"` **only** to refresh
  `spk` fields; its `sign_pk` must match what the link carried.
- `POST /api/keys/certify {device_id, cert}` — phone only (token without a web `dev`, or `dev` = the phone's own device).
- `POST /api/keys/prekey {spk_id, spk_pk, spk_sig}` — rotate my device's prekey.
- `GET /api/keys/{user_id}` → `{"user_id", "identity_pk": <account sign pk>, "devices":[{"device_id","kind","sign_pk",
  "cert","spk_id","spk_pk","spk_sig"}]}` — only active, certified devices. Allowed for: myself, my connections, fellow
  group members, and people with a pending request between us (so the first message after accepting works).
- `GET /api/groups/{id}/keys` → `[<bundle as above> per member]` (members only).

### 5.2 Messages
- `POST /api/messages {"to", "kind", "attachment_id"?, "envelopes":[Envelope…]}` — `text` is gone. `kind` stays
  (`text|image|video|audio|file|viewonce`) so the server can keep its existing rules (view-once not to self,
  attachment required, etc.). The server verifies: each `dev` is an active certified device of `to` or of the sender;
  there is exactly one envelope per such device, or it rejects with 400 "Missing a device — refresh keys and retry"
  (clients then refetch bundles and resend). Stored: one `Message` row (`text = NULL`) + one `envelope` row per device.
- `GET /api/messages/{user_id}` and the WebSocket `message` event return each message **with only the envelope
  addressed to the requesting device** (`"envelope": {...}` or `null` if none — e.g. a message sent before this
  device was linked → shown as "Sent before this device was linked").
- `POST /api/groups/{id}/messages {"kind","attachment_id"?,"envelopes":[…]}` likewise; `group_message` events carry the
  device's envelope.
- `ConversationOut.last_message` / `GroupOut.last_message` carry the envelope for the requesting device; previews are
  decrypted client-side.
- Attachments: `POST /api/attachments` unchanged in shape; the server stores whatever bytes it gets with
  `content_type = application/octet-stream`.
- **Idempotent sends (night 2, wave 3).** Both send endpoints take an optional `"client_id"`: 8–64 characters of
  `A-Za-z0-9_-` (the apps send a UUID without dashes), made once per outgoing message and kept for all of its retries.
  Within 24 h the server answers a repeat of the same `client_id` by the same sender for the same chat and kind with
  the message it already stored (nothing is stored twice); the same id for something else, or an id older than 24 h,
  is 409. Clients: keys out of date (400 "Missing a device") → refresh and resend with the same id, once; no answer at
  all (network failure) → resend once after 1.5 s with the same id; 409 → a new id, once; anything else → give up.
  iOS `Core/Net/SendAttempt.swift`, Android `net/SendAttempt.kt`.
- Everything else (read, typing, delete-for-everyone, opened, flag camera, calls, presence, groups admin) is unchanged.

### 5.3 WebSocket delivery
Sockets are keyed by (user, device). A `message` / `group_message` event goes to every socket of a user, each with
its own device's envelope. Other events are unchanged.

**The token (night 2, first audit M3).** A token in the URL ends up in proxy and server logs, so `/api/ws` takes it, in
order of preference:
1. in the handshake's `Sec-WebSocket-Protocol: hey.v1, hey.token.<token>` — the server answers with `hey.v1` only and
   never echoes the token (what both apps send now);
2. with no token in the handshake, in the FIRST frame `{"type":"auth","token":"<token>"}` within 10 s — answered with
   `{"type":"auth_ok"}`, or closed with 4401 (session ended) / 4403 (suspended);
3. `?token=<token>` in the URL — still accepted for older clients.

A socket opened with a token whose version has since been replaced (the identity re-registered, a fresh sign-in) is
closed with 4401. Clients that opened it with a token they have since replaced just reconnect with the current one.

**Linking a browser.** Besides `GET /api/devices/link/{link_id}`, the browser may poll with
`POST /api/devices/link/status {"link_id": "<id>"}` (same answer), so the link id — a bearer secret until its token
is collected — stays out of URLs.

### 5.4 Switch-over
On first start of server v5 (`app.version = 5.0.0`) a one-time migration **deletes all messages, group messages
(except `kind:"system"`), attachment rows and blobs** (product decision: clean start), adds the `device_keys`,
`envelopes` tables and the `devices.kind = "phone"` rows as phones register. Health reports `"e2ee": true`.
Clients older than v5 cannot send (400 "Update Hey to keep messaging") — the app and web are shipped together.

## 6. What the user sees (both clients)
- **Composer line:** a small lock + "Encrypted · only you and {Name} can read this" (groups: "…and the N members").
  If a contact has no certified device yet: "{Name} hasn't opened the new Hey yet" and sending is disabled.
- **The line page** (tap the alias / the lock in a chat): alias in full, verify QR + "Scan their code", both people's
  devices (name, kind, fingerprint short), sealed since date or "Not verified yet", "What the server holds for this
  line" → the raw envelope JSON of the last message.
- **Seal:** `SealBadge` next to the name in the chat header and chat list when the line is verified on this device.
- **Alerts:** system-style pill in the conversation: "{Name}'s line was re-issued — verify again" (tap → line page).
- **Long-press a message → "What the server sees":** the envelope JSON for this message beside the readable text.
- **Privacy page** (Settings → Privacy & encryption, and `/privacy` on the web): plain sentences — what is encrypted,
  what the server stores, that verification is per device, no backups, forward secrecy limits, link to PROTOCOL.md.

## 7. Test vectors
`PROTOCOL-vectors.json` (generated by the web implementation with libsodium.js) contains fixed keys, a prekey with
its signature, an ephemeral key, nonce, plaintext, the expected envelope ciphertext, a sample file encryption and the
expected pair alias. The Android unit test `HeyProtocolTest` must reproduce every value byte-for-byte.
