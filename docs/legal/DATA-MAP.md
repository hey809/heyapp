# Hey — what is stored, where it is stored, and the code that proves it

The evidence behind `/legal/privacy`. Every claim on that page should appear here with the file that implements it.
Written for two readers: a solicitor who must check the policy against the product without reading the product, and
the next engineer who changes one of these and has to know which sentence now needs changing.

Server 8.0.0. Paths are relative to `server/`.

## The short version

- The server holds **sealed envelopes** it cannot open, plus the metadata needed to deliver them.
- It holds **profiles**, which are deliberately visible, and **profile photos in the clear**.
- It holds, only for people who choose to verify, an **encrypted face template** and the **result** of an ID check —
  never the camera frames, never a full document number, and ID photos only while a human review is pending.
- It holds an **audit trail of operator decisions** that outlives the account, on purpose.

## Encryption

| Thing | How | Key lives | Code |
|---|---|---|---|
| Message and file contents | XChaCha20-Poly1305, one envelope per recipient device; X25519 key agreement per envelope | Only on the devices | `docs/PROTOCOL.md` §2, `app/e2ee.py` |
| Attachments | Whole-file AEAD, key carried inside the encrypted message | Only on the devices | `docs/PROTOCOL.md` §2.2 |
| Face template | XChaCha20-Poly1305, user id as associated data | `VERIFY_KEY` in `.env` — never in the database or its backups | `app/verify/store.py::seal_template` |
| ID images awaiting review | Same, sealed to a file under `<DATA_DIR>/verify/` | `VERIFY_KEY` | `app/verify/store.py::save_review` |
| Document number | Not stored. HMAC-SHA256 keyed fingerprint instead, plus at most the last 4 characters | `VERIFY_KEY` | `app/verify/store.py::fingerprint` |
| Profile photo, group photo | **Not encrypted.** Written to disk as uploaded | — | `app/routers/auth.py::_store_photo` |
| Call media | DTLS-SRTP, device to device or via TURN | Negotiated by the two devices | WebRTC |
| Call signalling (offer / answer / ICE) | **Relayed in the clear by the server** | — | `app/routers/calls.py::relay_signal` |

Forward secrecy: per-envelope ephemeral keys on the sending side, prekeys rotated weekly and kept 14 days on the
receiving side. **No double ratchet in v1** (`docs/PROTOCOL.md` §2). Linked browsers keep their keys in IndexedDB,
which is weaker than a phone's hardware-backed store (`docs/PROTOCOL.md` §1.1). Both are now stated on the page.

## Retention — every number the page prints

| What | How long | Enforced by | Pinned by |
|---|---|---|---|
| ID images under manual review | **7 days**, or until the operator decides | `app/verify/store.py` `REVIEW_DAYS`; swept every 30 s by `routers/verify.py::purge` via `lifecycle.sweep_once` | `test_legal_pages.py::test_the_review_retention_…` |
| All verification data of a dormant account | **3 years** after last seen | `app/routers/verify.py` `RETENTION_DAYS`, same sweeper | `…::test_the_biometric_retention_limit_…` |
| Identity-recovery offer | **15 minutes**, single use | `app/verify/recover.py` `TOKEN_MINUTES` | `…::test_the_recovery_offer_window_…` |
| Face challenge | 120 s, single use | `app/models.py::VerifySession` | — |
| Verification attempt counters | 2 days | `purge()` | — |
| Sign-in code | 10 minutes. With Twilio configured, **Twilio holds it, not Hey** | `app/routers/auth.py`, `app/sms.py` | `…::test_the_sign_in_code_is_described_…` |
| Messages | Until deleted, expired by the chat's disappearing timer (5 min – 7 days), opened (view-once), or wiped | `app/lifecycle.py` | — |
| Everything else about an account | Until the account is deleted | `app/account.py::delete_account` | — |
| Database backups | `BACKUP_DAYS`, default **14** | The operator's own cron job / `BACKUP.bat` — **not the server** | `…::test_the_deletion_promise_…` |
| Deletion request from someone without the app | **30 days**, normally same day | The operator, `python -m app.tools.account` | `…::test_the_deletion_promise_…` |
| Operator audit trail | **No limit today.** Outlives the account by design | `app/models.py::AdminAudit` (no foreign key) | — |
| Reports about a deleted user | Kept. Reports *by* a deleted user kept with `reporter_id = NULL` | `app/account.py` | — |

The sweeper runs every 30 seconds from the app lifespan (`app/main.py`, `SWEEP_SECONDS = 30`), so "at most 7 days"
and "3 years" are enforced by the server itself, not by anyone remembering.

## Verification: what is kept and what is not

Stored on `verify_state` (`app/models.py`): the sealed face template; the name on the ID; document type and issuing
country; expiry and expiry state; pass/fail results and scores for name, face and date of birth; MRZ check digits and
the Aadhaar signature result; the deciding rule and the points behind it (`id_why`); the consent version and time; at
most the last four characters of the document number; the keyed fingerprint of the number; and the ids of other
accounts with the same face.

**Never stored**: camera frames; ID photos except encrypted during a review; any full document number; the Aadhaar
number; the date of birth read from the document (compared with the profile's, then dropped). Logs carry the outcome
and the duration only.

Face template = a 128-number L2-normalised SFace embedding (`app/verify/face.py::embed`,
`docs/VERIFICATION.md` §2). Aadhaar is offline only: the signed Secure QR or the printed front, with the RSA
signature checked against a UIDAI certificate the operator supplies. No UIDAI contact, no e-KYC
(`app/verify/aadhaar.py`).

## Push notifications — the exact payloads

| Event | What leaves the server | Code |
|---|---|---|
| Message | `{"title":"Hey","body":"New message"}`, an opaque per-chat collapse id (HMAC with the server secret), and the number of chats with something unread | `app/push.py` `MESSAGE_ALERT`, `app/fcm.py::message_push` |
| Incoming call | `call_id`, `from` (**the caller's account id**), `name` (the caller's display name), `kind` | `app/push.py::_ring_job`, `app/fcm.py::call_push` |
| Call ended | `call_id`, `ended` | same |

No message text and no sender ever appears in a message push. The call push names the caller because the phone's
call screen has to.

## Third parties

| Who | What they receive | When | Code |
|---|---|---|---|
| Twilio (US) | Phone number. Twilio generates, sends and holds the code | Every sign-in, if configured | `app/sms.py` |
| Apple APNs | Push token + the payloads above | Per undelivered message / call | `app/push.py` |
| Google FCM | Same, for Android — **in a Firebase-on build** (20 Dec: the Android FCM client exists, `android/.../notify/HeyPush.kt`, started only when the build has the four `hey.firebase.*` values). Also, from Google's Firebase SDK on the phone itself: the Firebase installation ID, the app version and a Firebase user agent. **The policy (2026-12-18) still says Android does not use FCM — publish a new version before a Firebase-on build ships** (`docs/store/CONFLICTS.md` #9) | Per undelivered message / call, Android | `app/fcm.py`; `android/app/build.gradle.kts:193-194` |
| Google public STUN | **The user's IP address** | Every call, unless `ICE_SERVERS` is set | `app/routers/calls.py::ice` |
| Cloudflare / host | Cloudflare **terminates TLS**: it sees IP addresses, request paths and timing, and the sign-in request **including the phone number**. Message contents stay sealed. Also supplies `CF-IPCountry`. Retention is Cloudflare's own | Always | `docs/DEPLOY.md`, `app/routers/geo.py` |

The country from Cloudflare is used to pre-fill a dialling code and is **not stored**.

## Account deletion — what `delete_account` touches

One transaction in `app/account.py`: 1:1 messages both directions with envelopes, attachment rows and blobs;
scheduled messages; group messages the person sent; every envelope addressed to their devices; uploads they own or
that were meant for them, their profile photo and legacy ID photo; group and community memberships (sole admin →
longest-standing member takes over; an empty group is deleted with everything in it); connections, pair aliases,
per-contact permissions, requests, blocks both ways; calls (live ones ended first); devices with push tokens; link
requests; the sign-in code row; Fun Room presence; and all verification data via
`routers/verify.py::forget_user`. Then the user row, then the blobs on disk, then `account_deleted` to their own
sockets and change events to everyone affected.

Kept, deliberately: reports about them, reports by them with the identity removed, and the audit trail.

The operator path (`python -m app.tools.account delete`) calls the same function, and adds one `AdminAudit` row in
the same transaction — so there can be no deletion without a record, and no record of a deletion that did not
happen.

## Things the policy says the server does NOT do, and why that is true

| Claim | Why |
|---|---|
| No address-book upload | There is no contacts endpoint. People are found by @username or invite code |
| Location never leaves the phone | Both apps request location **only** to set a place lock (Android `ui/screens/Slash.kt` `LocateSheet`, iOS `AppModel.swift` via `Locator.requestPermission`). The place and the distance check stay on the phone (`security/LocationLock.kt`, `LocalStores.swift`). No coordinate field exists in `app/schemas.py`; `test_no_location_can_reach_the_server` enforces it. The free-text profile `location` is the only location-like field, and it is public |
| No ads, analytics or tracking | No analytics SDK, no third-party script on any page; `/legal/*` loads only local fonts |
| View-once camera check never sends an image | The check runs on the viewing phone; the server receives a flag with one of two reasons (`app/routers/messages.py`) |
| The operator cannot read messages | Only reported messages arrive in readable form, sent by the reporter's own device |

## Metadata that is easy to forget

- **Message length.** Ciphertext is stored at its natural length; there is no padding in v1. The page says so.
- **Notification previews.** Off by default. When on, the *phone* adds the sender's name to notifications it
  shows; the server's push never carries it (`app/push.py` `MESSAGE_ALERT`).
- **Server logs.** The documented production setup runs uvicorn at `--log-level warning`, so no per-request access
  log. `server/START-SERVER.bat` uses the default level, which does write one (IP, time, path — some paths carry
  user ids). No code deletes logs on a schedule; the page says so.
