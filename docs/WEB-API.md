# Hey server API — notes for the web app team

Base URL: the server's address (e.g. `https://xxxx.trycloudflare.com`). Interactive docs with every
endpoint and JSON shape: `<base>/docs`. All data lives on this server, so the web app sees the same
accounts, connections, groups and messages as the phone.

## v7.0: Twilio Verify, country detection, phone validation

- **SMS is now Twilio Verify** (not MSG91). `POST /api/auth/start` sends a code through Twilio;
  `POST /api/auth/verify` checks it. The server never generates or stores a code for real SMS sends.
  Review accounts and demo mode still use locally generated codes.
- **Phone validation**: `/api/auth/start` rejects numbers without a valid country code (422).
- `GET /api/geo` → `{"country":"IN","dial_code":"+91"}` based on the `CF-IPCountry` header
  (Cloudflare sets this). Falls back to `{"country":null,"dial_code":null}`.
- `GET /api/countries` → `[{"name":"India","code":"IN","dial_code":"+91"},...]` (~200 countries,
  sorted alphabetically). No auth required.
- `GET /api/health` → `"sms":"twilio"|"demo"` (string, not boolean); `demo_otp` field removed (SEC-001).
- `/api/auth/start` response: `is_new` always `true` (SEC-011); `demo_code` only present when
  `DEMO_OTP=true` AND `HEY_ENV=development`. Since 7.3 the request takes an optional `intent` — see "7.3" below.

## v5: end-to-end encrypted
Server v5 (`GET /api/health` → `"version": "5.2.0", "e2ee": true`) implements **PROTOCOL.md** — that file is the
contract; this page only lists the endpoints with example JSON. Binary values are base64url **without padding**
(32-byte keys = 43 chars, 64-byte signatures = 86 chars, 24-byte nonces = 32 chars). The server never sees message
text or file contents: messages carry one **envelope** per device, files are encrypted blobs.
Messages from before v5 were deleted on upgrade (one-time switch-over).

## Signing in on the web = linking a device (like WhatsApp Web)
1. Make the device keys in the browser (PROTOCOL.md §1.1), then (no auth):
   ```
   POST /api/devices/link/start
   {"name": "Chrome on Windows", "kind": "web",
    "sign_pk": "<43>", "spk_id": 1, "spk_pk": "<43>", "spk_sig": "<86>"}
   → {"link_id": "...", "qr_text": "hey://link/...", "expires_in": 300}
   ```
   `spk_sig` is verified. The key fields are optional only for old clients: a link started without keys creates a
   device that can **never become active** (it receives no envelopes and cannot send).
2. Render `qr_text` as a QR code. In the Hey app the user opens **⋮ → Linked devices → Link a device**
   and scans it. The phone calls `POST /api/devices/link/approve {"code": "<qr text>"}` →
   ```
   {"id": "<device id>", "name": "Chrome on Windows", "kind": "web", "created_at": "...", "last_seen": null,
    "current": false, "active": false, "fingerprint": "<27>", "sign_pk": "<43>",
    "keys": {"device_id": "<device id>", "sign_pk": "<43>"}}            // keys = null if the link carried none
   ```
   then certifies it: `POST /api/keys/certify {"device_id", "cert"}` (see below). Only then is the device active.
3. Poll `GET /api/devices/link/{link_id}` every 2 s (no auth):
   `{"status": "pending"}` → `{"status": "approved", "token": "...", "user": {...}, "device_id": "..."}` (token is
   given **once**; afterwards status is `used`) or `{"status": "expired"}` after 5 minutes.
   No history is sent to a newly linked browser: older messages come back with `"envelope": null`.
4. Store the token and send `Authorization: Bearer <token>` on every request. It stays valid until the
   user removes the device on the phone (then every request returns 401 → show the QR again).

## Keys (PROTOCOL.md §4, §5.1)
- **Phone registration** (the app, right after sign-in): `cert` is the phone's self-cert,
  `sign(sign.sk, "HeyDevice/v1" || <user id> || sign_pk)` — **the phone's device id is the user's id**.
  ```
  POST /api/keys/device
  {"kind": "phone", "name": "Pixel 8", "sign_pk": "<43>", "spk_id": 1, "spk_pk": "<43>", "spk_sig": "<86>", "cert": "<86>"}
  → {"device": {"id": "<user id>", "name": "Pixel 8", "kind": "phone", "created_at": "...", "last_seen": null,
                "current": true, "active": true, "fingerprint": "<27>", "sign_pk": "<43>"},
     "token": "<new JWT with dev = this device>"}
  ```
  The app replaces its token with the new one. A new `sign_pk` (re-install) replaces the account identity
  (`identity_pk`), signs out the previous install, and makes every other device of the user inactive until the
  phone certifies it again. A phone token without `dev` (old app) works for everything except sending
  (400 `"Update Hey to keep messaging."`).
  A linked web device may call it with `{"kind": "web", "sign_pk": <its own>, "spk_id", "spk_pk", "spk_sig"}` only
  to refresh its prekey (`sign_pk` must match the link; 400 otherwise).
- `POST /api/keys/certify {"device_id": "...", "cert": "<86>"}` — phone only (403 from a web device);
  `cert = sign(phone.sign.sk, "HeyDevice/v1" || device_id || web.sign_pk)` is verified against the account identity.
  → the `DeviceOut` with `"active": true`; a `devices_changed` event follows.
- `POST /api/keys/prekey {"spk_id": 2, "spk_pk": "<43>", "spk_sig": "<86>"}` — rotate this device's prekey;
  signature checked against the device's own `sign_pk`; `spk_id` must not go backwards. → `DeviceOut`.
- `GET /api/keys/{user_id}` → the bundle (only active, certified devices):
  ```
  {"user_id": "...", "identity_pk": "<43>",          // null until their phone registered
   "devices": [{"device_id": "...", "kind": "phone|web", "sign_pk": "<43>", "cert": "<86>",
                "spk_id": 1, "spk_pk": "<43>", "spk_sig": "<86>"}]}
  ```
  Allowed for: yourself, your connections, fellow group members, people with a pending request either way
  (403 otherwise). `devices: []` → "{Name} hasn't opened the new Hey yet".
- `GET /api/groups/{id}/keys` → `[<bundle>, …]` one per current member (members only).
- `GET /api/devices` → every non-revoked device of mine (phone included), each
  `{"id","name","kind","created_at","last_seen","current","active","fingerprint","sign_pk"}`;
  `fingerprint` = base64url(`H20("HeyFP/v1" || sign_pk)`). `GET /api/devices/current` → this token's device.

## Messages (PROTOCOL.md §5.2)
Envelope: `{"dev": "<recipient device>", "from_dev": "<my device>", "eph": "<43>", "spk": 1, "n": "<32>", "c": "<ciphertext>"}`.
```
POST /api/messages
{"to": "<user id>", "kind": "text|image|viewonce|file|audio|video", "attachment_id": null,
 "envelopes": [ <one per active device of `to` AND of me, my sending device included> ]}
```
`text` is no longer accepted (422). The set must match the bundles exactly: a missing device →
400 `"Missing a device — refresh keys and retry"` (refetch bundles and resend); an unknown/inactive/duplicate
device or a `from_dev` that isn't the calling device → 400. Sending needs a certified device token.
`MessageOut` (POST response, `GET /api/messages/{user_id}`, `ConversationOut.last_message`, WebSocket `message`):
```
{"id": 41, "sender_id": "...", "recipient_id": "...", "kind": "text", "text": null,
 "envelope": {"dev": "<this device>", "from_dev": "...", "eph": "...", "spk": 1, "n": "...", "c": "..."},
 "attachment_id": null, "filename": null, "size": 0, "duration_ms": 0, "created_at": "...",
 "read": false, "opened": false, "deleted": false, "flag": null}
```
`envelope` is only the copy for the requesting device; `null` when there is none for it (sent before this device
was linked), and after delete-for-everyone or an opened view-once. `text` is always `null`.
Groups: `POST /api/groups/{id}/messages {"kind", "attachment_id"?, "envelopes": [one per active device of every
member]}`; `GroupMessageOut` gains `envelope` the same way. `kind: "system"` messages keep plain `text` and
`envelope: null`. Delete-for-everyone also deletes the envelopes.
Attachments: upload the encrypted blob (PROTOCOL.md §2.2) as before; the server stores it as
`application/octet-stream` and serves it back as such. The real MIME type/name live in the encrypted message.

## v5.1 (FEATURES-5.1.md is the contract)
Everything content-related stays on the device; the server only stores timers, pins (a message id), schedule times
and the SOS clock. All times are ISO 8601 UTC. New fields are additive: older clients can ignore them.

### New fields
- `MessageOut` and `GroupMessageOut` (REST responses and the `message` / `group_message` events):
  `"expires_at": "2026-11-17T18:30:00Z" | null`, `"scheduled": false`, `"deliver_at": null`
  (`scheduled: true` + `deliver_at` only ever reach the sender's own devices).
- `ConversationOut`: `"disappearing_seconds": 0`, `"pinned_message_id": 41 | null`.
- `GroupOut`: `"disappearing_seconds": 0`, `"pinned_message_id": 77 | null` (null for non-members).
- `MeOut` (`GET /api/me`, sign-in, link status): `"sos_wiped_at": "2026-11-12T08:00:00Z" | null` → show
  "Your emergency wipe ran on {date}".

### Disappearing messages (§1)
Values: `0` (off), `300`, `3600`, `86400`, `604800` (anything else → 422).
```
PUT /api/conversations/{user_id}/disappearing   {"seconds": 86400}     // either person; also your own id ("Message yourself")
→ {"ok": true, "with": "<user_id>", "seconds": 86400}
PATCH /api/groups/{id}   {"disappearing_seconds": 3600}                // admins only (403 otherwise) → GroupOut
```
Every message delivered while the timer is on gets `expires_at = delivered_at + seconds` (scheduled ones at
delivery). Events:
```
{"type": "disappearing", "with": "<the other person>", "group_id": null, "seconds": 86400, "by": "<who changed it>"}
{"type": "disappearing", "with": null, "group_id": "<group id>", "seconds": 3600, "by": "<admin id>"}
```
The sweeper (every 30 s) deletes expired messages, their envelopes and files, and sends
```
{"type": "expired", "ids": [41, 42], "with": "<the other person>"}
{"type": "group_expired", "group_id": "<group id>", "ids": [77]}
```
If an expired message was pinned the pin is cleared too (`pinned` event with `message_id: null`, `by: null`).

### Pins (§4) — one per conversation; pinning another replaces it
```
POST   /api/messages/{id}/pin                          // either person of the 1:1 chat
DELETE /api/messages/{id}/pin                          // no-op if that message isn't the pinned one
POST   /api/groups/{gid}/messages/{id}/pin             // any member
DELETE /api/groups/{gid}/messages/{id}/pin
→ {"ok": true, "pinned_message_id": 41 | null}
```
Deleted and not-yet-delivered (scheduled) messages can't be pinned (404). Delete-for-everyone of the pinned message
clears the pin. Events (only one of `with` / `group_id` is present):
```
{"type": "pinned", "with": "<the other person>", "message_id": 41, "by": "<user id>"}
{"type": "pinned", "group_id": "<group id>", "message_id": null, "by": "<user id>"}
```

### Scheduled messages (§7)
Encrypt as usual (envelopes for the devices active now) and add `deliver_at` (≥ 1 minute — 45 s are accepted for
clock skew — and ≤ 7 days ahead, otherwise 400; any UTC offset is accepted):
```
POST /api/messages                {"to", "kind", "attachment_id"?, "envelopes": [...], "deliver_at": "2026-11-17T18:30:00+05:30"}
POST /api/groups/{id}/messages    {"kind", "attachment_id"?, "envelopes": [...], "deliver_at": "..."}
→ 201 MessageOut / GroupMessageOut with "scheduled": true, "deliver_at": "2026-11-17T13:00:00Z"
```
Until delivery only the sender's devices see it (list, `message`/`group_message` event, conversation preview); the
recipient(s) see nothing: not in lists, previews, unread counts, read marks or attachment downloads. At `deliver_at`
the sweeper delivers it exactly like a new message: same `id`, `created_at` = delivery time, `scheduled: false`,
`deliver_at: null`, the chat's disappearing timer applied, `message` / `group_message` events to every device
(the sender's devices get the update with the same id). If the sender can no longer reach the recipient by then
(connection ended, blocked, permission withdrawn, left the group) it is dropped and the sender gets `deleted` /
`group_deleted`. Devices linked after scheduling get `envelope: null` for it.
```
GET  /api/messages/scheduled      // my pending ones in every chat, soonest first
→ [{"id": 51, "chat": "direct", "to": "<user id>", "group_id": null, "kind": "text",
    "envelope": {<the copy for this device>}, "attachment_id": null,
    "created_at": "2026-11-17T09:00:00Z", "deliver_at": "2026-11-17T13:00:00Z"},
   {"id": 78, "chat": "group", "to": null, "group_id": "<group id>", ...}]
DELETE /api/messages/{id}                        // cancel (before delivery): removed for good → MessageOut with deleted: true
DELETE /api/groups/{gid}/messages/{id}           // cancel a group one (sender only)
POST   /api/messages/{id}/send-now               → MessageOut (delivered)
POST   /api/groups/{gid}/messages/{id}/send-now  → GroupMessageOut (delivered)
```
Cancelling sends `{"type":"deleted","id","sender_id","recipient_id"}` / `{"type":"group_deleted","group_id","id"}`
to the sender's devices only. Send-now on something that isn't a pending scheduled message of mine → 404.

### Emergency wipe — SOS (§5)
`after_seconds`: `0` (off), `86400`, `259200`, `604800`, `1209600`, `2592000` (anything else → 422). Any signed-in
device of mine may change it (the apps confirm the consequence before turning it on).
```
GET /api/me/sos
PUT /api/me/sos            {"after_seconds": 604800}
POST /api/me/sos/checkin   // "I'm here": resets the clock without sending a message
→ {"after_seconds": 604800, "last_sent_at": "2026-11-17T09:00:00Z", "wipe_at": "2026-11-24T09:00:00Z", "warned": false}
POST /api/me/sos/wipe-now  {"confirm": "WIPE"}       // anything else → 422
→ {"ok": true, "wiped_at": "2026-11-17T09:05:00Z", "deleted": {"direct": 12, "group": 3}}
```
`last_sent_at` moves on every send (1:1, group, and a scheduled one when it is created), on check-in, and when SOS is
turned on or its period changes (so turning it on never wipes at once). `wipe_at = last_sent_at + after_seconds`
(null when off). When 24 h are left (6 h for the 1-day setting) the server sends, once per period,
`{"type": "sos_warning", "wipe_at": "2026-11-24T09:00:00+00:00"}`; `warned: true` in `GET /api/me/sos` says the
same for a device that was offline. At `wipe_at` (or on wipe-now) the server deletes every 1:1 message the user sent
or received, every group message they sent (scheduled ones included), every envelope addressed to their devices,
their chat uploads and files, and pins pointing at any of them; revokes every linked browser, drops the phone's keys
from the bundle and bumps the token versions (every token of the account → 401), then sends `{"type": "sos_wiped"}`
to their sockets (and closes them), `contacts_changed` to their contacts / chat partners and `groups_changed` to the
members of groups they had messages in. Account, profile, photos and connections stay; the setting stays as it was
and its clock restarts. On the next sign-in the phone registers fresh keys and `MeOut.sos_wiped_at` is set.

### Link resolver (§9)
```
POST /api/links/resolve   {"url": "https://bit.ly/abc"}
→ {"final_url": "https://example.com/landing", "hops": ["https://bit.ly/abc", "https://example.com/landing"],
   "status": 200, "error": null}
```
`hops` is every URL in the chain, in order (fragments dropped), ending with `final_url`. The server follows at most
5 redirects (HEAD, then GET if HEAD isn't answered; the body is never read; no cookies; user-agent
`HeyLinkCheck/1.0`; 5 s per request, 10 s overall). Only http/https on ports 80/443/8080/8443, no `user@` part.
Every host is resolved by the server and every address must be public — private, loopback, link-local, CGNAT,
multicast, reserved, unspecified, IPv4-mapped/6to4/NAT64 forms of those, local names (`localhost`, `*.local`,
single-label names) and numeric tricks (`2130706433`, `0x7f.1`) are refused — and the request goes to that vetted
address (no second DNS lookup). Answers:
- 400 `{"detail": "..."}` — the link itself can't be checked (bad scheme, private/local address, odd port, `user@`);
- 200 with `"status": null` and `"error"` — the chain stopped early: a redirect into a private address or a
  non-http scheme (`final_url` = that hop, which was **not** visited), too many redirects, or the site didn't answer;
- 429 after 10 checks a minute per account; 401 without a token.

## v5.2 (App Store launch)
- `GET /api/health` also returns `"push": true|false` (APNs configured).
- **Delete account** — `DELETE /api/me {"confirm":"DELETE"}` → `{"ok":true}` (422 without the exact confirmation).
  Deletes the account and everything about it (messages both ways, group messages they sent, files, photos, verification data,
  connections, requests, blocks, calls, devices, push tokens, memberships — an orphaned group gets a new admin, an
  empty one is deleted). Their sockets get `{"type":"account_deleted"}` and are closed; every token stops working (401).
  Others get `contacts_changed` / `requests_changed` / `groups_changed`. The web app should offer it in Settings too.
- **Report** — `POST /api/reports {"user_id","group_id"?: null,"reason":"spam|harassment|illegal|other","note"?: "…",
  "messages":[{"id":123,"kind":"text","text":"<decrypted plaintext>","sent_at":"2026-11-18T10:00:00Z"}]}` → 201
  `{"ok":true,"id":"<report id>"}`. At most 20 messages, `text` ≤ 4000 characters, `note` ≤ 2000; only messages the
  user chose to include (they are disclosed to the operator in plain text — say so in the UI). With `group_id` the
  reporter must be a member. 400 reporting yourself, 404 unknown person/group, 429 after 10 reports in an hour.
- **Suspended accounts** — every authed request → 403 `{"detail":"This account has been suspended."}`; sign-in
  (`/api/auth/start|verify`) → the same 403; the WebSocket closes with code **4403** (an open socket first gets
  `{"type":"suspended"}`). Show the message and sign out locally. Suspended people are hidden from search/profiles.
- **Push (iPhone)** — `POST /api/push/register {"platform":"ios","token":"<hex>","voip_token":"<hex>"|null,"sandbox":false}`
  → `{"ok":true,"push":bool}`; `DELETE /api/push/register` → `{"ok":true}`; `GET /api/push/threads` →
  `{"threads":{"<thread-id>":{"chat":"direct","with":"<user id>"} | {"chat":"group","group_id":"<id>"}}}`.
  Needs a device token (400 for a pre-v5 token). Web: nothing to do.
- **Review accounts** — `REVIEW_PHONE` / `REVIEW_CODE` (and `REVIEW_PHONE_2`): `auth/start` answers normally with
  `demo_code: null` and sends no SMS; `auth/verify` accepts that code.
- Public pages (no auth, HTML): `/legal/privacy`, `/legal/terms`, `/legal/delete-account` (8.0), `/legal/support`.

## 6.0 / 6.0.1 Verification (real face + ID checks, on the server)
The verified badge (`verified` = `face_verified` and `id_verified`, unchanged fields in `GET /api/me`, people, contacts)
is now earned by two server-side checks. **A client can no longer set it**: `face_verified` in `PATCH /api/me` is
accepted and ignored; `POST /api/me/id-photo` answers 200, stores nothing, sets nothing (`GET` → 404).
How it works, the models, thresholds, measured accuracy and limits: `VERIFICATION.md`.

**Web app: nothing to build.** Every `/api/verify/*` endpoint is for the phone: a linked browser's token gets 403
`{"detail":"Only your phone can do this."}`. The web app only shows the badge as before; `contacts_changed` is sent
(to the person and their contacts) when someone's badge changes. `GET /api/health` has `"verify": true|false`
(is `VERIFY_KEY` set).

Phone flow (all authed, phone token):
1. `POST /api/verify/consent {"version":"2026-11"}` → `{"ok":true}` — explicit consent to face (biometric) and ID
   processing, after showing the consent screen. Uploads before it → 403 `"Agree to the face and ID check first."`.
2. `POST /api/verify/face/start` → `{"session_id":"…","challenges":["front","turn_right","turn_left","nod"],"expires_in":120}`.
   `"front"` first, the two turns in an order the server picks, `"nod"` last. One use, 120 s.
2b. **6.0.1 — guided challenge.** The app never advances a step on a timer: it sends what the camera sees to
   `POST /api/verify/face/pose` (multipart: `session_id`, `step` = the step it is showing, `frame` = one JPEG ≤ 320 px,
   ≤ 60 KB, not mirrored — or form field `mirrored=true`), 3–4 times a second, one request in flight →
   `{"face":true,"ok":true,"progress":0.5,"hint":null,"yaw":16.2,"pitch":0.4,"next":"turn_left","done":false}`.
   `ok` = this frame satisfies the step: keep its 720 px version for step 3. `progress` (0 / 0.5 / 1) drives the bar;
   at 1 `next` is the following step; `done:true` after the nod. `hint` when not ok: "Bring your face into the oval",
   "Move closer", "More light needed", "Only one face please", "Look straight", "Turn a little more", "Turn the other
   way", "Nod down, then up", "Hold still". Wrong `step` → 409 `{"detail":…,"next":"<server's step>"}`. Not an
   attempt; 600 calls per session (then 429); server time ≈ 6 ms per frame. `yaw`/`pitch`: rough degrees, debug only.
3. `POST /api/verify/face` — multipart: `session_id`; `meta` = JSON `{"frames":[{"step":"front"},{"step":"front"},
   {"step":"turn_right"},…],"mirrored":false}`; files `frame_0` … `frame_N` (JPEG, longest side ≤ 720 px, ≤ 600 KB each,
   1–4 per step (2–4 recommended), ≤ 16 in all, in challenge order, NOT mirrored — or say `"mirrored":true`).
   → `{"status":"passed"|"failed"|"retry","reason":str|null,"liveness":0..1,"quality":0..1}`.
   `passed` → the face template is stored (encrypted) and `face_verified` is true.
   `retry` reasons: "Move closer", "More light needed", "Only one face please", "Hold still", "Follow the prompts".
   `failed` reasons: "We couldn't confirm a live face", "This doesn't match your verified face".
4. `POST /api/verify/id` — multipart: `doc_type` = `auto|aadhaar|passport|national_id|driving_licence`, `front` (JPEG,
   ≤ 2000 px, ≤ 3 MB), optional `back`. Anything else (including `pan`, dropped in 7.3) → **422** `{"detail":"This
   ID isn't accepted"}`. Needs a passed face check (else 400 "Verify your face first.") →
   ```json
   {"status":"verified","reason":null,"doc_type":"passport","country":"UTO","name_on_id":"Anna Maria Eriksson",
    "name_match":{"result":"match","score":0.93,"profile_name":"Anna Eriksson"},
    "face_match":{"result":"match","score":0.61},
    "checks":{"mrz_checksums":true,"aadhaar_signature":null,"expiry":"valid"},
    "dob_match":{"result":"match"}, "recover":null}
   ```
   `status`: `verified` (→ `id_verified` true) | `review` (a person will decide; `reason` null) | `failed` | `retry`
   | `recover` (7.3, see below).
   Reasons: "Photo is blurry", "Whole card must be visible", "Couldn't read this ID", "Name doesn't match your profile",
   "Face doesn't match your ID", "This ID has expired", since 6.0.2 "That looks like your father's or guardian's
   name on the ID", and since 7.2 "Couldn't match this ID to you" (`failed`: too little on the card agreed to decide
   either way — the person retakes the photo or corrects their profile name). `name_on_id` is the cleaned holder name (title case). `name_match.result`: `match|partial|mismatch`;
   `face_match.result`: `match|mismatch|no_face`; `checks.expiry`: `valid|expired|unknown`;
   `mrz_checksums` / `aadhaar_signature`: `true|false`, or `null` when the document has none / it couldn't be checked.
5. `GET /api/verify/status` → `{"consented":bool,"face":"none|passed|failed","id":"none|verified|review|failed|recover",
   "doc_type":str|null,"name_on_id":str|null,"attempts_left":int,"updated_at":str|null,"dob_set":bool}`.
6. `POST /api/verify/face/check` — same body as step 3 with a fresh `session_id` →
   `{"match":bool,"score":float,"reason":str|null}`: the same live challenge, then the comparison with the stored
   template (new-phone sign-in, the per-chat face gate). Changes nothing on the account.

Rules: 5 face + 5 ID attempts per person per rolling 24 h → 429 with `Retry-After` (quality-only retries don't count,
hard cap 25 uploads; `/face/check`: 30). Changing the profile name re-checks it against the name on the ID: partly
matching → status `review`, not matching → `failed`, `id_verified` false either way.
Operator: `python -m app.tools.verify list | show <user> [--images DIR] | approve <user> | reject <user> | forget <user>`.
Stored: encrypted face template, name on the ID, document type, country, expiry, results and scores, last 4 characters
of the document number. Never: frames, ID photos (except encrypted ≤ 7 days while in `review`), the ID number, the
Aadhaar number, the date of birth read from the ID (7.1 adds a keyed fingerprint of the number and the profile's own
date of birth — see "7.1" below). All of it goes with `DELETE /api/me`.
Every error and every changed detail of the original contract: `VERIFY-CONTRACT.md`, "Changes".

## 7.1 Date of birth, positional ID reading, identity rules (VERIFY-CONTRACT.md "7.1")
**Web app:** one visible change — `MeOut` (`GET /api/me`, sign-in, link status) has `"dob": "YYYY-MM-DD" | null`, and
`PATCH /api/me` accepts `{"dob":"YYYY-MM-DD"}`. It is the person's own, private date of birth: **no object about
another person carries it** (people, profiles, contacts, requests, group members, world). Show / edit it only in the
person's own profile editor, with the note "must match your ID".
- `PATCH /api/me {"dob":"2005-06-15"}` → `MeOut`. Younger than 13 → 422 `{"detail":"You must be at least 13 to use Hey"}`;
  more than 120 years ago → 422 `{"detail":"Enter a valid date of birth"}`. `null` / absent = unchanged.
  Changing it after the ID was verified → `id_verified:false`, ID status `failed`, reason "Your date of birth no
  longer matches your ID" (verify again). `contacts_changed` is sent as for any profile edit.
- `POST /api/verify/id` (phone only): 409 `{"detail":"Add your date of birth first"}` when the profile has none.
  The answer has one more field, always present: `"dob_match":{"result":"match"|"mismatch"|"unknown"}`.
  New reasons: "Date of birth doesn't match your profile" (`failed`), "This ID is already linked to another account"
  (`failed`). `review` (reason null) also covers the same face found on another account; since **7.2** it no longer
  covers a birth date that could not be read, a portrait the detector could not find, a `partial` name next to a
  clear face, an Aadhaar card without the UIDAI certificate, or dates that contradict each other next to a clear
  name and face — those are decided (`VERIFICATION.md` §0c). No field was added or removed by 7.2: the apps are
  unchanged, they just see `verified` or `failed` where they used to see `review`.
- `GET /api/verify/status` has `"dob_set": bool`.
- ID cards and licences read by OCR are now read by position (a value belongs to the label above or beside it; the
  photo may be tilted). `checks.expiry` is `"expired"` only from a labelled validity date that is in the past and
  agrees with the issue and birth dates.
- Stored since 7.1: the date of birth on the profile; a keyed fingerprint (HMAC with `VERIFY_KEY`) of the document
  number — never the number; whether the ID's birth date matched. Not stored: the birth date read from the ID.
- Operator: `python -m app.tools.verify show <user>` adds `DOB match`, `Fingerprint present|none` (never the value),
  `Duplicate face` (the ids of both accounts).

## 8.0 Android push (FCM), alongside APNs

`POST /api/push/register` now takes `platform: "android"`:
```json
{"platform": "android", "token": "<FCM registration token>"}
```
- **An FCM token is not an APNs token.** It is mixed-case base64url with colons, up to a few thousand characters.
  The server stores it **exactly as sent** — it is never lower-cased and the iOS hex rule is never applied to it.
  iOS is unchanged: 64–200 hex characters, lower-cased, with an optional `voip_token`.
- Android has **no** `voip_token` (sending one is a 422): a call arrives as a high-priority data message on the
  same token.
- `{"ok":true,"push":bool}` — `push` now means "a device of THIS platform would actually receive something"
  (APNs configured for iOS, FCM configured for Android).
- `GET /api/push/threads` is unchanged and maps `thread_id` back to a chat on both platforms.

Every FCM message is **data-only** (no `notification` block, so Google never holds even the wording):

| what | `data` | `android` |
|---|---|---|
| a delivered message | `{"type":"message","title":"Hey","body":"New message","thread_id":"<tid>","badge":"3"}` | `{"priority":"high","collapse_key":"<tid>"}` |
| an incoming call | `{"type":"call","call_id":"…","from":"<user id>","name":"<caller>","kind":"audio"\|"video"}` | `{"priority":"high","ttl":"0s"}` |
| the call stopped ringing | `{"type":"call_end","call_id":"…"}` | `{"priority":"high","ttl":"0s"}` |

`badge` is a **string** (every FCM data value is) and counts conversations with unread messages, like the APNs
badge. `thread_id` is the same opaque per-chat hash as the APNs `thread-id`. A message push carries no content, no
sender name and no ids. `call_end` is sent when the call is cancelled, times out, or is declined or answered on
another device — never back to the device that declined it.

## 8.0 Explicit consent and the legal pages (VERIFY-CONTRACT.md "8.0 A / B")

**The versions the pages declare** — public, no token (the sign-in screen needs it before there is one):
```
GET /api/legal/version  ->  {"terms": "2026-12-16", "privacy": "2026-12-16"}
```
Date strings, `YYYY-MM-DD`. They come from `LEGAL_VERSIONS` in `app/routers/legal.py`, which sits next to the page
text and is printed on the page itself ("Version 2026-12-16"), so the page and this endpoint can never disagree
(`tests/test_store_80.py` pins each published version to the exact wording it was published with — change a page
and you MUST give it a new dated version).

**Recording the tick** — `POST /api/auth/verify` takes an optional `terms_version`:
```json
{"phone": "+919876543210", "code": "123456", "terms_version": "2026-12-16"}
```
- Send the `terms` value from `GET /api/legal/version` — the version string the checkbox was shown with.
- Optional: 7.x apps that send nothing still sign in and simply record no acceptance. Blank / whitespace-only → 422;
  longer than 32 characters → 422.
- The server stores it as `users.terms_accepted_version` with `terms_accepted_at`. Re-sending the **same** version
  does not move `terms_accepted_at` (it is the time *that version* was accepted); a different version is a new
  acceptance.
- This is the Terms/Privacy consent only. The biometric consent for face/ID verification is separate and additional
  (`POST /api/verify/consent`, version `2026-11`): neither implies the other.

**Knowing when to re-ask** — `GET /api/me` (and every `MeOut`, including the one inside `AuthOut`) gains:
```json
{"terms_current": true}
```
`false` when the account never accepted, or accepted a version that is no longer the one served. Show the one-screen
"We've updated our Terms" with the same **unticked** checkbox. `true` means there is nothing to show. Nothing on the
server is blocked by `false` — it is the apps that gate Continue.

**Recording the tick while already signed in** — `/auth/verify` only runs at sign-in, so an app that is already
signed in when a new version is published has nowhere to put the tick and would show the re-consent screen for ever.
Use this instead (bearer token, a linked browser may call it too):
```
POST /api/legal/accept   {"terms_version": "2026-12-16"}
  ->  {"ok": true, "terms_current": true, "terms": "2026-12-16"}
```
Same rules as `terms_version` above (blank / > 32 characters → 422; re-sending a version that is already stored
changes nothing and does not move `terms_accepted_at`). **This endpoint is not in VERIFY-CONTRACT.md §8.0 A** — it
was added because the contract's single write path cannot serve re-consent. An app that uses only `/auth/verify`
behaves exactly as the contract describes.

**Account deletion as a web page** — `GET /legal/delete-account` is public HTML explaining how to delete the account
in the app and how to ask by email if the app is gone. Google Play requires this URL for any app with accounts; it
is the one to put in the Play Console. Linked from the nav of every `/legal` page.

**Unfilled operator details are loud** — anything the operator left out of `.env` (`LEGAL_COMPANY`, `LEGAL_ADDRESS`,
`CONTACT_EMAIL`, `LEGAL_JURISDICTION`) renders as `TODO: [Company legal name]` and the page carries a banner naming
the missing keys, in production too. `LEGAL_UPDATED` is no longer used: the declared version is the date.

## 7.3 Strict view-once, identity recovery, Log in / Sign up (VERIFY-CONTRACT.md "7.3")

**Log in / Create account** — `POST /api/auth/start` takes an optional `intent`:
```json
{"phone": "+919876543210", "intent": "login"}      // or "signup"; absent = 7.2 behaviour
```
- `intent:"login"` and the number has **no** account → **404** `{"detail":"No Hey account on this number. Create one
  instead."}` (no SMS is sent, no code is stored).
- `intent:"signup"` and the number **has** one → **409** `{"detail":"This number already has a Hey account. Log in
  instead."}`.
- Anything else answers exactly as before — `{"phone":…,"is_new":true}`, `is_new` still always `true` (SEC-011).
  The server only ever confirms the case the caller named itself, so a caller cannot ask "is this number on Hey?".
- An unknown `intent` → 422. A suspended number still answers 403 first.

**The date of birth is compulsory** — `profile_complete` is now `name AND username AND dob` (it was `name AND
username`). Accounts made before 7.3 without a date of birth read `"profile_complete": false`: show them the
profile step. Their chats, messages, groups and notifications are untouched; `POST /api/requests` (400 "Finish your
profile (name, username and date of birth) first.") and `POST /api/groups` wait for it, as they already did for a
missing name.

**View-once closed by a camera or a screenshot** — `POST /api/messages/{id}/flag {"reason":"camera"|"screenshot"}`
(`screenshot` is new). Either way the photo is destroyed, the message reads `"flag":"camera"|"screenshot"` and
`"opened":true`, and the **sender** gets `{"type":"flagged","id":<message id>,"by":<user id>,"reason":…}` — show it
as a red system row in the chat, not a toast. Nothing is written to the viewer's account: no block, no strike. Only
the recipient of that view-once message can flag it (anybody else gets 404). Call it in the background, after the
viewer has closed.

**Identity recovery — the same person on a new number.** When `POST /api/verify/id` finds the document on one other
live account and the new account's **face, name and date of birth** all agree with it:
```json
{"status":"recover","reason":"You already have a Hey account on +91••••0001.",
 "doc_type":"passport","country":"UTO","name_on_id":"Anna Maria Eriksson",
 "name_match":{"result":"match","score":0.93,"profile_name":"Anna Eriksson"},
 "face_match":{"result":"match","score":0.61},
 "checks":{"mrz_checksums":true,"aadhaar_signature":null,"expiry":"valid"},
 "dob_match":{"result":"match"},
 "recover":{"masked_phone":"+91••••0001","created_at":"2026-11-02T09:14:03Z","token":"<opaque>"}}
```
`recover` is `null` on every other answer. Nothing has happened yet: `id_verified` is still false and
`GET /api/verify/status` reads `"id":"recover"`. Show a confirmation screen naming `masked_phone` and
`created_at`, listing what will be deleted, with a typed **DELETE** and a Cancel that leaves both accounts alone.

```
POST /api/verify/recover   {"token": "<from recover.token>", "confirm": "DELETE"}
```
→ the ordinary verified `IdOut` (`"status":"verified"`, `"recover":null`). The old account is **deleted
completely** — chats, messages, groups, connections, files, verification data, exactly like `DELETE /api/me` — and
this one is verified. Phone token only (a linked browser gets 403). Any other `confirm` → 422.
Every refusal is the same **400** `{"detail":"That recovery request is no longer valid. Take a photo of your ID
again."}`: the token is single-use, lasts **15 minutes**, is bound to both accounts, and dies if either account
changes (name, number, date of birth, enrolled face) — then start the ID check again. 5 attempts an hour → 429.
If the person never confirms, the check falls back to `failed`, "This ID is already linked to another account".
If any of the three comparisons disagrees, the answer is that `failed` straight away, as in 7.2.

**Only IDs that carry a date of birth** — `pan` is gone from `doc_type` (422 "This ID isn't accepted"), and a birth
date the server cannot read is now a `retry`, reason **"We couldn't read the date of birth on this ID. Take a
sharper photo of the whole card."** (it used to verify the card on everything else). It costs none of the five
daily attempts, and `dob_match.result` still says `unknown`. `VERIFICATION.md` §0e has the measured effect.

## 6.1 Privacy visibility settings and avatar cache-busting

### Privacy visibility (like WhatsApp)
Three new fields on the user, settable via `PATCH /api/me`, default `"everyone"`:
- `profile_photo_visibility`: `"everyone"` | `"connections"` | `"nobody"`
- `last_seen_visibility`: `"everyone"` | `"connections"` | `"nobody"`
- `about_visibility`: `"everyone"` | `"connections"` | `"nobody"`

`MeOut` (from `GET /api/me`, sign-in, link status) includes all three fields. The user always sees their
own full profile.

**Enforcement** — when the viewer is **not connected** and visibility is `"connections"`, or when visibility
is `"nobody"`:
- `has_avatar` → `false`, `avatar_id` hidden (GET /api/people/{id}, search, contacts, group members).
- `last_seen` → `null`, `online` → `false`.
- `headline`, `bio`, `company`, `title` → `""` (empty).

This applies to:
- `GET /api/people` (search results) and `GET /api/people/{id}` (profile).
- `GET /api/contacts` (contact list) and `ConversationOut.contact`.
- `GET /api/groups/{id}/members` (per member, based on viewer's connection status with that member).
- WebSocket `presence` events (`online`/`offline`) and `typing` events: suppressed when
  `last_seen_visibility` is `"nobody"`.

Connected = an active row in the `connections` table between the two users.

### `has_avatar` field
Every place that returns a person — `PersonOut`, `ProfileOut`, `ContactOut`, `GroupMemberOut` — includes
`has_avatar: bool` (derived from `avatar_id is not None`), subject to the `profile_photo_visibility` rule above.

### Avatar cache-busting
- `POST /api/me/avatar` and `DELETE /api/me/avatar` now also send an `avatar_changed` event to all
  connections over WebSocket:
  ```
  {"type": "avatar_changed", "user_id": "<user id>", "has_avatar": true|false}
  ```
  (in addition to the existing `contacts_changed`). Apps should use this to refresh cached photos.
- `GET /api/users/{id}/avatar` and `GET /api/attachments/{id}` now return `ETag` headers (the attachment id)
  and proper `Cache-Control` (`private, no-cache` for avatars; `private, max-age=31536000, immutable` for
  message attachments since their ids never change).

### New fields summary
- `MeOut`: `profile_photo_visibility`, `last_seen_visibility`, `about_visibility` (string, settable).
- `MePatch`: same three fields (optional).
- `PersonOut`: `last_seen` (datetime | null, new).
- `GroupMemberOut`: `headline` (string), `last_seen` (datetime | null, new).
- WebSocket: new event type `avatar_changed`.

## Live events
`GET /api/ws?token=<token>` (WebSocket). Sockets are keyed by (user, device): `message` and `group_message`
events carry the envelope for the socket's own device. Server → client JSON events (`"type"`):
`message`, `read`, `opened`, `deleted`, `flagged`, `typing`, `presence`, `contacts_changed`,
`requests_changed`, `groups_changed`, `group_message`, `group_deleted`, `devices_changed`,
`call` (`event`: incoming | answered | ended), `signal` (WebRTC offer/answer/ice relay), `ping`,
since v5.1 `disappearing`, `expired`, `group_expired`, `pinned`, `sos_warning`, `sos_wiped`, since v5.2
`account_deleted`, `suspended`, and since v6.1 `avatar_changed` (shapes above).
Client → server: `{"type":"typing","to":"<user id>"}`, `{"type":"signal","call_id":..,"signal":"offer|answer|ice","data":{..}}`, `{"type":"ping"}`.

### Fun Room (ephemeral presence in a group's room)
Who stands where in a group's room, kept in server memory only while people are connected — nothing is stored.
One entry per user per room (phone + web open = one person). Positions are `x`, `y` in `0..1` on the room floor —
an isometric diamond: `(0,0)` is the left corner, `x` runs along the back-left wall to the back corner, `y` along the
front-left edge to the front corner, `(1,1)` is the right corner — so every value in range is a point on the floor.
`emote` is one of `idle | wave | cheer | dance | hello | sit` (the web shows a badge for ~2.5 s and resets it with the
next move/heartbeat).
- Client → server: `{"type":"world_join","group_id":..,"x":0.5,"y":0.5,"emote":"idle"}`,
  `{"type":"world_move", ...same fields}` (also used as a heartbeat; ignored unless you joined),
  `{"type":"world_leave","group_id":..}`. You must be a member of the group; malformed or unauthorised
  messages are dropped silently.
- Server → everyone currently in that room: `{"type":"world_update","group_id":..,"user":{"id","name","x","y","emote","has_avatar","verified"}}`
  on every join/move, `{"type":"world_leave","group_id":..,"user_id":..}` when someone leaves, is removed from the
  group, or their last socket closes. Right after `world_join` the joiner also gets
  `{"type":"world_snapshot","group_id":..,"users":[...]}` (same user shape, including themselves).
- A reconnecting client re-sends `world_join` (the server forgets you when your last socket closes).
- `GET /api/groups/{id}/world` → the current users in that room (members only), e.g. to show who is there before joining.
- The Android app ignores these event types.

## Main endpoints (all need the bearer token)
- Verification (phone only): `/api/verify/consent|status|face/start|face|face/check|id` — see "6.0 Verification".
- Me / profile: `GET|PATCH /api/me`, `POST /api/me/avatar` (multipart `file`), `GET /api/users/{id}/avatar`,
  `GET /api/alias`, `POST /api/alias/rotate`, `PATCH /api/alias {"enabled": bool}`.
  `PATCH /api/me {"discoverable": false}` = private account (hidden from search).
- People: `GET /api/people?q=`, `GET /api/people/{id}` (profile incl. `pair_alias` when connected),
  `GET /api/requests`, `POST /api/requests {"to": id}` or `{"alias": "HEY-…"}`,
  `POST /api/requests/{id}/accept|decline|cancel`, `POST /api/users/{id}/block|unblock`, `GET /api/blocks`.
- Chats: `GET /api/conversations`, `GET /api/messages/{user_id}?limit=100&before=`,
  `POST /api/messages {"to","kind":"text|image|viewonce|file|audio|video","attachment_id"?,"envelopes":[…]}` (see above),
  `POST /api/attachments` (multipart `file`, `to`, `kind`, `duration_ms`) → `{"id"}`, `GET /api/attachments/{id}`,
  `POST /api/messages/read {"with_user","up_to"}`, `POST /api/messages/{id}/opened` (view-once),
  `POST /api/messages/{id}/flag {"reason":"camera"|"screenshot"}`, `DELETE /api/messages/{id}`.
  v5.1: `PUT /api/conversations/{user_id}/disappearing`, `POST|DELETE /api/messages/{id}/pin`,
  `GET /api/messages/scheduled`, `POST /api/messages/{id}/send-now`, `POST /api/links/resolve`.
- Permissions per contact: `GET|PATCH /api/contacts/{id}/permissions` (`mine` = what I allow them).
  The server refuses sends/calls that the other person hasn't allowed (403 with a readable `detail`).
  `theirs.require_face = true` means: show a face check before opening that chat (phones, since 6.0: `POST /api/verify/face/check`).
- Groups & communities: `GET|POST /api/groups`, `GET|PATCH /api/groups/{id}`, `GET|POST /api/groups/{id}/members`,
  `POST /api/groups/{id}/join|leave`, `POST /api/groups/{id}/members/{uid}/remove|admin`,
  `GET|POST /api/groups/{id}/messages`, `POST /api/groups/{id}/attachments?kind=`, `GET /api/groups/{id}/attachments/{att}`,
  `POST /api/groups/{id}/read?up_to=`, `DELETE /api/groups/{id}/messages/{mid}`, `GET /api/groups/{id}/world` (Fun Room, see above).
  v5.1: `PATCH /api/groups/{id} {"disappearing_seconds"}`, `POST|DELETE /api/groups/{id}/messages/{mid}/pin`,
  `POST /api/groups/{id}/messages/{mid}/send-now`.
  A community (`kind: "community"`) lists its groups in `groups`; only admins post in the community chat.
- Calls: `GET /api/calls`, `POST /api/calls {"to","kind":"audio|video"}`, `POST /api/calls/{id}/answer|decline|end`,
  `GET /api/calls/ice` (STUN/TURN servers). Media is WebRTC between the two clients; signalling goes over the WebSocket.
- Devices: `GET /api/devices`, `GET /api/devices/current`, `DELETE /api/devices/{id}` (not the phone itself),
  `POST /api/devices/logout`. Emergency wipe: `GET|PUT /api/me/sos`, `POST /api/me/sos/checkin`,
  `POST /api/me/sos/wipe-now`. Keys: `POST /api/keys/device|certify|prekey`, `GET /api/keys/{user_id}`,
  `GET /api/groups/{id}/keys` (see above).

Errors come back as `{"detail": "<readable message>"}` with 400/403/404/409/410/413/429.
