# Hey — security audit

Audited 18 December 2026, against the tree at `/home/claude/heyapp` (server v8.0.0). Read-only: nothing in this
audit was fixed, by design — other agents were editing the same files.

**Baseline at the time of audit, all re-run by me:** server `750 passed`; Android JVM unit tests `OK (60 tests)`;
iOS Linux harness `38 tests, 0 failures`; `tools/check-vectors.sh` — all three copies of `PROTOCOL-vectors.json`
byte-identical (`8b5d2d1f1c75…`).

> **The server suite was red when I finished: `6 failed, 801 passed`.** None of it is mine — I wrote only this
> file. The failures are all in the privacy/terms page tests (`test_store_80.py`, `test_verify_71_api.py`,
> `test_legal_pages.py`) and come from another agent's in-flight rewrite of `server/app/routers/legal.py`:
> phrases the existing tests assert on (for example "cannot be turned back into the number", and the
> "what Hey cannot see" section) are no longer in the rendered page, and a newly added test expects
> `docs/legal/REVIEW-NOTES.md`, which does not exist yet. **This matters to this audit specifically:** §5 below
> verifies that the privacy policy accurately described the implementation *as it stood when I read it*. That
> document is being rewritten right now, so those claim-by-claim checks need re-running against the final text
> before launch. Whoever owns the legal pages should land their work and get the suite back to green.

**On line numbers.** Nine agents were editing this repository while I audited it, and `routers/auth.py`,
`routers/devices.py` and `routers/legal.py` all changed under me. I re-checked every citation in those files
against the tree as it stood when I finished and corrected the ones that had moved, but if a line number below
no longer points where it should, search for the quoted code — the findings are about the code, not the line.

How to read this: **§1 blockers** must be closed before launch. **§2–§4** are real but not launch-stopping.
**§5** is what I checked and found sound — the owner needs to know which parts were actually examined.
**§6** is what I could not examine at all. Everything is marked *verified* (I read the code or ran something),
or *suspected* (reasoned, not confirmed).

---

## 1. Blockers — fix before launch

### B1. A view-once photo can be silently turned into an ordinary one. *(verified, with a working proof)*

**Severity: high.** This is the finding that matters most, because it is not a bug in the cryptography — it is a
user-facing security promise that the cryptography was never asked to protect.

**Where.** `PROTOCOL.md` §2 (line 70) defines the envelope's associated data as

```
ad = utf8( S.device_id + "|" + R.device_id + "|" + b64url(eph.pk) + "|" + str(R.spk_id) )
```

and all three implementations build exactly that, faithfully:
`android/.../crypto/HeyCrypto.kt:323-325`, `ios/Hey/Core/Crypto/HeyCrypto.swift:328-330`, and on the server
`server/app/e2ee.py:174-194` (`check_envelopes`, which validates `eph`, `n` and `spk` but binds nothing else).

The AD binds **routing** — which device sent it, which device it is for, the ephemeral key, the prekey id. It does
**not** bind the message's *meaning*: not `kind`, not `attachment_id`, not the conversation. `Message.kind` is
stored in the clear, in a column the server owns (`server/app/routers/messages.py:234`).

Both clients decide view-once behaviour from that server-owned column, never from the `kind` inside the sealed
plaintext — which §2.1 already carries:

- Android: `ui/screens/Chat.kt:859`, `ui/screens/Chats.kt:87,222`, `HeyViewModel.kt:1274,1282,1816,2483`
- iOS: `UI/Screens/Chat/Bubbles.swift:191`, `UI/Screens/Tabs/ChatsTab.swift:11,150`, `App/AppModel.swift:1343,1351,1657`

I grepped both trees for any cross-check of the authenticated `Plain.kind` against the server's `kind`. There is
none, on either platform.

**What an attacker achieves.** Anyone who can write one column — a compromised server, a hosting-provider
administrator, anyone with database access, or a lawful-access order — flips `kind` from `viewonce` to `image`.
The recipient's app then renders an ordinary photo: no single-open enforcement, no destroy-after-view, no
screenshot/camera flag sent back. **The sender is still told "Sent as view once".** The server-side guard in
`server/app/routers/attachments.py:68-72` keys off the same column, so it lifts too.

**Reproduce.** I ran this end-to-end against the server's own test client, changing one column on a throwaway
test database and touching no envelope:

```
B's view BEFORE tampering: kind='viewonce' envelope.c='c2VhbGVkLXZpZXdvbmNlLWJ5dGVz'
B's view AFTER  tampering: kind='image'    envelope.c='c2VhbGVkLXZpZXdvbmNlLWJ5dGVz'

envelope ciphertext unchanged: True
kind changed viewonce -> image: True
recipient can now download the blob repeatedly: 200 200
```

The tamper is a single `UPDATE messages SET kind='image' WHERE id=?`. No AEAD failure, nothing the client can
detect. The probe script is at `/tmp/heyaudit/probe_relabel.py` (outside the repo; it needs
`server/tests/e2ee_helpers.py` on the path).

**Fix — the surgical one, no protocol change.** §2.1 already seals `kind` inside the plaintext. Make the clients
trust that and ignore the server's `kind` for every security-relevant decision (view-once rendering, the
single-open guard, the camera flag). The server's `kind` stays only as a routing/permissions hint, which is all
it was ever entitled to be. This is a client-side change in the files listed above and needs no new vectors.

**Fix — the thorough one, for a future protocol version.** Add `kind` and `attachment_id` to the envelope AD.
This changes every test vector and breaks compatibility with v8 clients, so it is a v9 change, not a tonight
change.

> **A note on the brief.** I was asked to check "the `ctx {k,c,m}` binding that is supposed to stop relabelling".
> I grepped the whole tree: **no such construct exists anywhere in this repository** — not in `PROTOCOL.md`, not
> in the server, not in either client, not in the vectors. There is no `ctx` object and no `{k,c,m}` binding. The
> protection the brief assumed was in place is simply absent, and B1 is what its absence costs. If `ctx {k,c,m}`
> was specified somewhere outside this repository, that document and this code have diverged completely.

### B2. The shipped configuration *is* an authentication bypass, and startup does not refuse it. *(verified)*

**Severity: high, operational.** `server/.env.example:35-36` ships:

```
HEY_ENV=development
DEMO_OTP=true
```

With both on, `POST /api/auth/start` returns `demo_code` — the sign-in code for **any** phone number — in the
reply (`server/app/routers/auth.py:101,115`). Anyone who can reach the server signs in as anyone.

The refusal in `server/app/readiness.py:78-91` fires only when `DEMO_OTP=true` **and** `HEY_ENV != development`.
The dangerous combination is both-on, and the server starts happily with it. `HEY_ENV` also defaults to
`"development"` when unset (`server/app/config.py:55`) — which `readiness.py:61-65` itself names as "the most
likely accident there is".

So `cp .env.example .env`, fill in the database, deploy: the bypass is live. I confirmed the behaviour directly —
both my probe scripts signed in as arbitrary numbers using the returned `demo_code`.

**In fairness, this is already well defended:** a loud multi-line stderr banner every start
(`readiness.py:103-152`), a red banner on `/admin` (`readiness.py:155-161`), and a thorough `READY-CHECK`
(`readiness.py:236-274`) that catches demo codes, a non-production `HEY_ENV`, the shipped `SECRET_KEY`, the
shipped `VERIFY_KEY` and the shipped `ADMIN_PASSWORD`. The defences are good. The default is still unsafe.

**Fix.** Two things, both small:
1. Flip the template to `HEY_ENV=production` / `DEMO_OTP=false` and make the developer opt *in* to the bypass.
2. Make `python -m app.tools.ready` a gate the owner actually passes before pointing a store reviewer or a real
   user at the server, and record that it passed. **Treat "READY-CHECK is green on the production host" as a
   launch checklist item, not advice.**

---

## 2. High

### H1. `GET /api/users/{user_id}/avatar` ignores the profile-photo privacy setting. *(verified, with a proof)*

`server/app/routers/auth.py:348-359` serves the raw image to any signed-in caller who knows the user id. It never
consults `profile_photo_visibility`, although `server/app/services.py:201,277` and
`server/app/routers/groups.py:244` all honour it when deciding whether to *admit the photo exists*.

So the setting hides the flag and the profile, and serves the bytes anyway.

**Reproduce.** Owner uploads an avatar, sets visibility to `nobody`; a stranger with no connection:

```
set visibility=nobody: 200 nobody
profile endpoint: 404                      <- profile correctly hidden
stranger GET /api/users/<owner>/avatar -> 200 72 bytes
RESULT: LEAK - bytes served despite visibility=nobody
```

Script: `/tmp/heyaudit/probe_avatar.py`.

**Scope.** User ids are `uuid4().hex` (`server/app/models.py:11,17`), so this is not mass-harvestable — the
attacker needs the id, which they get from people search, a group member list, or a connection request. It is
still a stated privacy control that does not hold, on a privacy app.

**Fix.** Apply the same `_visible(u.profile_photo_visibility, conn)` check used in `services.py:201` inside
`get_avatar`, and return 404 when it fails. (Also worth checking: `Cache-Control: private, no-cache` plus a
stable `ETag` of the attachment id means a shared cache could retain it.)

### H2. Account deletion can leave encrypted blobs on disk forever. *(verified by reading)*

`server/app/account.py:171` calls `delete_blobs(...)` **after** `await session.commit()`. `delete_blobs`
(`server/app/lifecycle.py:56-60`) is a bare loop with no error handling, and `delete_blob` is
`path.unlink(missing_ok=True)` (`server/app/routers/attachments.py:22-23`) — `missing_ok` covers a missing file,
not a `PermissionError` or any other `OSError`.

Consequences, in order of likelihood:
- One `OSError` on one blob aborts the loop, and **every remaining blob in the list stays on disk**. This matters
  more than it looks: the owner deploys on Windows (`docs/WINDOWS-no-mac.md`, the `.bat` scripts), where an open
  file handle — a concurrent `FileResponse` serving that very attachment — makes `unlink` raise.
- A crash or restart between the commit and the loop has the same effect.
- Either way the database rows are already gone, so **nothing will ever find those files again**: I grepped the
  whole server for any orphan reconciliation (`iterdir`/`glob`/`listdir`) and there is none outside
  `app/tools/reset_db.py`. The sweeper (`lifecycle.py:362-371`) does not do it.

The user is told deletion "immediately and permanently removes your account, profile, …"
(`server/app/routers/legal.py:365,513`). For chat files and profile photos that can quietly be untrue.

**Fix.** Wrap each `delete_blob` in its own try/except so one failure cannot abort the rest; record what failed;
and add a periodic sweeper pass that deletes blobs in `attachments_dir` with no `Attachment` row. The same
treatment suits `store.delete_review` (`server/app/verify/store.py:115-117`).

Note the encrypted *review* images are safer by accident: `forget_user` deletes them *inside* the transaction
(`server/app/routers/verify.py:654-655`), so a failure there fails the whole deletion rather than losing track
of the file.

---

## 3. Medium

### M1. Message order is taken from the server's clock, not the sealed `sent_at`. *(verified by reading)*

Both clients sort a conversation by the server-supplied `created_at`, tie-broken by the server-supplied `id`:
`android/.../HeyViewModel.kt:1798-1799`, `ios/Hey/App/AppModel.swift:1410,1414`. The authenticated `sent_at`
from §2.1 is used **only** for replay de-duplication (`HeyViewModel.kt:1768-1793`, `AppModel.swift:1615-1641`),
never for ordering.

A malicious server can therefore reorder a conversation without breaking any signature — enough to invert the
meaning of a short exchange ("yes" / "no" moved around a question). Same class as B1: the sealed plaintext holds
the trustworthy value and the client prefers the server's.

**Fix.** Sort by the sealed `sent_at` where it is available, falling back to `created_at` only for messages that
have not been opened yet. Cheap, client-side, no protocol change.

### M2. `/admin` session cookie: no `Secure` unless `HEY_ENV=production`, and logout does not revoke. *(verified by reading)*

- `server/app/routers/admin.py:100-101` — `_secure()` is `settings.hey_env == "production"`. Since `HEY_ENV`
  defaults to `development` when unset (B2), a deployed-but-unconfigured server sets the operator session cookie
  **without `Secure`** (`admin.py:478`). That cookie opens the site holding photographs of government ID.
- `server/app/routers/admin.py:483-493` — logout only calls `delete_cookie`. The session JWT stays valid for its
  full 8 hours (`SESSION_SECONDS`, `admin.py:64`); there is no server-side session store or nonce blocklist. An
  operator who logs out of a shared or borrowed machine has not actually ended the session.

**Fix.** Default `_secure()` to true and require an explicit opt-out for local HTTP. For logout, keep a small
table (or a `meta` row) of spent session nonces — `_sign` already puts a random `n` in every token
(`admin.py:475`), so revocation needs only a set membership test in `_signed_in`.

### M3. Bearer-equivalent secrets travel in URLs. *(verified by reading)*

- `GET /api/devices/link/{link_id}` (`server/app/routers/devices.py:56-71`) is unauthenticated and returns a
  **full account token** to whoever presents `link_id`. The id is `uuid4` and the token is handed out exactly
  once, so this is not easily attacked — but it is in a URL *path*, which means reverse-proxy access logs,
  browser history and (for any same-page subresource) `Referer`.
- `/api/ws?token=…` (`server/app/routers/ws.py:61`) puts the session token in a query string, for the same
  reason — browsers cannot set headers on a WebSocket handshake. Standard, but it does land in logs.

**Fix.** For linking: bind the poller to the browser that called `link/start` with an `HttpOnly` cookie set at
`start`, so `link_id` alone is not enough. For the socket: a short-lived single-use ticket exchanged for the
real token, or accept that this is logged and make sure the deployment does not log query strings
(document it in `DEPLOY.md`).

---

## 4. Low

| | |
|---|---|
| **L1** | `CORS_ORIGINS` defaults to `*` (`server/app/config.py:74`, applied `main.py:75`). `allow_credentials=False` and auth is a Bearer token, so a browser attacker cannot ride a victim's session — low. Not covered by READY-CHECK; it should be. *(verified)* |
| **L2** | No security headers on the API or the web SPA — no CSP, HSTS, `X-Content-Type-Options` or `X-Frame-Options` on anything served from `/` (`main.py:127-137`). `/admin` has a full set (`admin.py:82-89`); the app the users actually load has none. *(verified)* |
| **L3** | `server/app/sms.py:55,72,74,77` logs `phone[:-4]` — that masks only the **last four** digits and writes the rest of the number to the log. The usual convention is the opposite. Everything else in the logs is disciplined (see §5). *(verified)* |
| **L4** | Sign-in codes are compared with `!=`, not constant time (`server/app/routers/auth.py:147,164`). Impractical to exploit over a network against a 6-digit code with a 5-attempt cap, and the review-account path already uses `secrets.compare_digest` (`auth.py:137`). Worth making uniform. *(verified)* |
| **L5** | `POST /api/devices/link/start` is unauthenticated and creates a database row per call, rate-limited only per IP (20 / 5 min, `security.py:136`). Row growth, nothing more. *(verified)* |
| **L6** | `AdminAudit` keeps `user_id` after the account is deleted (`account.py`, `verify.py:595-596`). Deliberate and defensible — ids are pseudonymous and the recovery deletion must be auditable — but it should be named in the retention section of the privacy policy, which currently does not mention it. *(verified by reading; the policy claim is the suspect part)* |

---

## 5. Checked and sound — what the owner can rely on

I want to be plain about this, because it is most of the codebase and it is genuinely good work.

**The encryption does what §2 claims, with the one exception in B1.** *(verified by reading all three
implementations against `PROTOCOL.md`)*

- **The server cannot see plaintext.** `Message.text` is `NULL` on every path (`models.py:191`,
  `messages.py:234`, `groups.py:444`); group `text` is populated only for server-generated `kind:"system"` rows
  (`groups.py:113`). The server stores `eph`, `nonce`, `ciphertext` and nothing else.
- **The server never receives a private key.** I grepped every schema in `schemas.py` for a secret-key-shaped
  field: there is none. No endpoint accepts one.
- **Key generation and randomness** go straight to libsodium `randombytes_buf` / `crypto_*_keypair`
  (`HeyCrypto.kt:110-154`); no home-made RNG, no seeded keypairs outside tests.
- **Signature checks are real.** `spk_sig` and `cert` are verified on the server (`e2ee.py:82-105`) *and*
  independently on the client before a device is ever encrypted to (`HeyCrypto.kt:407-426`,
  `checkBundleDevice`). A device whose cert does not verify is dropped.
- **Malicious-server key substitution is handled as well as TOFU allows, and better than I expected in one
  place:** `android/.../crypto/E2ee.kt:52-64` checks *my own* account's devices against the identity key this
  phone holds — "never the server's word for it". That closes the nastiest variant, where the server injects a
  rogue device into *your* bundle and silently receives a copy of everything you send, since the sender always
  encrypts to its own devices. Contacts' keys are TOFU with a re-issue alert (`KeyStore.kt:162-171`), per-device
  verified state, and a QR that refuses to seal a mismatched key (`KeyStore.kt:175-180`). The residual — a
  substitution on *first* contact, before any QR scan — is inherent to TOFU, is documented in `PROTOCOL.md`
  §1.3, and is what the verify QR exists to close.
- **Prekey reuse:** `spk_id` is forced monotonic on every path (`keys.py:43-44,61-62,111-112`) and the previous
  secret is kept exactly 14 days (`KeyStore.kt:110-114,214`). A re-registered phone with a new key invalidates
  every other device's cert (`keys.py:68-72`).
- **Replay:** de-duplication by `(sender, sealed sent_at)` is implemented on both clients exactly as §2.1
  requires — `HeyViewModel.kt:1768-1793`, `AppModel.swift:1615-1641`. It is a display-time filter, so a replay
  may still have fired a push notification before being dropped; that is cosmetic.
- **Attachment substitution is properly closed.** The file AEAD uses a constant AD (`"HeyFile/v1"`, §2.2), which
  looks alarming on its own — but the real binding is the `hash` carried inside the *sealed* plaintext, and both
  production call sites **require** it and verify it before decrypting: `HeyViewModel.kt:1613-1618` throws if
  `hash` is absent, `ios/Hey/Core/E2ee.swift:353` likewise. Swapping a blob, or repointing `attachment_id` at
  another message's blob, fails the hash check. Good.
- **Key storage matches what §1.1 promises.** Android: `EncryptedSharedPreferences` with an Android Keystore
  master key, AES-256-GCM (`KeyStore.kt:216-234`). iOS: Keychain with
  `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` (`Keychain.swift:35`) — so device keys are **not** in iCloud
  backups and cannot be restored to another device, which is what the privacy page says.

**Biometric and ID data — careful, and better than most. No serious finding.** *(verified by reading)*

- Face templates are sealed with XChaCha20-Poly1305 under `VERIFY_KEY`, with **the user id as associated data**
  (`verify/store.py:66-75`), so a sealed template copied onto another account's row will not open.
- The document number is **never stored**. What is kept is `HMAC-SHA256(VERIFY_KEY, "type|country|NUMBER")`
  (`store.py:80-91`) — keyed, so without `VERIFY_KEY` nobody can test a guessed number against the database —
  plus at most the last four characters.
- Review images: sealed the same way, random 16-byte filenames, the path sanitised by an `isalnum` filter
  (`store.py:96-107`), kept at most 7 days (`REVIEW_DAYS`), and deleted on approve, reject, a date-of-birth
  change (`verify.py:638-639`), account deletion (`verify.py:654`) and by the sweeper. All other frames and ID
  photos never touch disk — `images.clear()` and `del frames` on every path (`verify.py:388,435,544`).
- `VERIFY_KEY` handling: validated as exactly 32 bytes, hex or base64url, with a clear 503 when absent
  (`store.py:32-50`, `_need_key()`), and READY-CHECK refuses the shipped placeholder (`readiness.py:175-190`).
- **Nothing sensitive reaches a log.** I read every `log.*` call in the server. Outcomes only, ids truncated to
  8 characters, and `verify.py:410` is annotated "no ids, no scores". Error paths return a type name, never the
  data (`admin.py:584,802`). Face scores do go into `VerifyState.id_why` for the operator (`verify.py:536`),
  which is the intended purpose and is disclosed.
- `/admin` serves ID photos correctly: session cookie **and** a short-lived signed per-image token, unsealed into
  memory for one response, never written to disk, `Cache-Control: no-store`, full security headers
  (`admin.py:775-808`, `82-89`). Every operator decision is audited before it happens (`admin.py:166-172`).
- The data is never in an API response: `IdOut` carries statuses, scores and the name on the ID back to its own
  owner only — no template, no image, no document number.

**Identity recovery is the best-designed part of this codebase.** *(verified by reading)* A recovery token is
HS256 over `SECRET_KEY` with its own `typ` and **no `sub`**, so it can never be used as a session token and
`auth_from_token` explicitly rejects it (`security.py:61-62`, `verify/recover.py:52-69`). It is bound to both
user ids, carries a keyed digest of the full state both accounts were in, expires in 15 minutes in the token
*and* in a database row, and is spent by **one conditional UPDATE** before anything irreversible happens, so two
racing requests cannot both delete (`verify.py:590-594`). All three comparisons are redone at redemption, every
refusal returns the identical message, it is rate-limited per account (5/hour) and audited. The face bar is
deliberately raised to 0.55 from the ordinary 0.40 because the operation deletes an account, and a **suspended
account is never recoverable** so a ban cannot be shed (`verify.py:218-219`). I tried to find a hole here and
did not.

**Authentication and sessions** *(verified by reading)*: tokens carry a user `token_version` and a per-device
`token_version`, so logout signs out everything and device revocation is immediate
(`security.py:47-73`, `devices.py:107-121`). A linked web device cannot register the account identity or certify
anything (`keys.py:36-50,78-98`). `/auth/start` deliberately always reports `is_new=True` and only discloses
whether a number is registered for the intent the caller already named (`auth.py:61-78`). OTP attempts are
capped at 5 per code, plus a per-IP limiter.

**The usual web surface** *(verified)*:

- **SSRF — excellent, and I say that having tried to break it.** `server/app/links.py` resolves the host itself,
  vets **every** address it resolves to, then connects **to the vetted IP** with the name only in the `Host`
  header and TLS SNI — so DNS rebinding cannot swap in an internal address. It covers IPv4-mapped, 6to4, NAT64,
  Teredo and site-local IPv6; refuses credentials in the URL, odd ports, `.local`/`.internal`/`localhost` and
  legacy numeric IPv4 forms; never follows a redirect in the HTTP library but re-vets each hop; never reads the
  body; ignores environment proxies. Authenticated and rate-limited at 10/min per account (`routers/links.py:35`).
- **No SQL injection.** Everything is SQLAlchemy ORM with bound parameters. The only raw SQL is static migration
  DDL in `db.py`, interpolating a module-level constant list of table and column names — no user input reaches it.
- **No path traversal.** `blob_path` reduces an id to `[A-Za-z0-9]` (`attachments.py:17-19`), as does
  `_review_path` (`store.py:96-98`). The web catch-all resolves the candidate and requires `WEB_DIR` to be among
  its parents (`main.py:131-132`), which is correct.
- **No code-execution sinks.** No `eval`, `exec`, `pickle`, `os.system` or `subprocess` anywhere in `server/app`.
- **Authorisation on id-bearing endpoints** holds everywhere I checked except H1: `GET /api/messages/{user_id}`
  is scoped to the pair *and* requires an active connection (`messages.py:190-193`); attachment download requires
  owner or recipient (`attachments.py:63`); group files require membership (`groups.py:508-510`); key bundles go
  only to connections, pending requests and fellow group members (`e2ee.py:151-169`).
- **Admin HTML is escaped.** Every interpolation goes through `html.escape` via `_t`/`_mark`, and `_mark`'s CSS
  class comes from a fixed dictionary (`admin.py:284-306`). This matters because the name on an ID is OCR of a
  user-supplied image — a stored-XSS path straight into the operator's browser. It is closed.

**Secrets — the repository is clean.** *(verified)* I scanned every tracked file for high-signal credential
patterns (Google/AWS/Stripe/SendGrid/GitHub/Slack keys, PEM private keys, JWTs) and for assignment-shaped
`password=`/`secret=`/`token=` literals: **nothing.** `server/.env` is absent as required; `.gitignore` covers
`.env` and `.env.*` with an exception for the template; `server/.env.example` has every value blank. The history
is a single squashed commit (`4b365ee`), so there is no earlier history to mine — which also means I could not
check whether anything leaked before the squash.

Two deliberate, documented exceptions, which are **not** findings but are worth the owner knowing: the shipped
placeholder `SECRET_KEY` and `VERIFY_KEY` are written in plain text in `server/app/readiness.py:32-33` so the
readiness check can recognise them, and the shipped `ADMIN_PASSWORD` is kept only as a SHA-256 digest
(`readiness.py:40`) precisely because it looks like a real password. That reasoning is sound. It does mean:
**if the production `.env` still holds any of those three values, they are public.** READY-CHECK catches all
three — run it.

**The privacy policy matches the code.** *(verified by reading `routers/legal.py` against the implementation)*
This was the thing most likely to end the product, so I checked the claims one by one: messages end-to-end
encrypted and unreadable by the server ✓; face template encrypted with a key kept outside the database ✓; name on
the ID, document type, country, expiry, scores and last four characters kept ✓; full document number never stored,
only the keyed fingerprint ✓; camera frames and ID photos dropped when the check answers ✓; review images
encrypted for at most 7 days ✓; recovery expires in 15 minutes, single use, masked number, nothing disclosed on a
mismatch ✓; three-year retention ✓; database backups kept up to `BACKUP_DAYS` and disclosed ✓; reports carry only
the messages the user chooses to include, decrypted on the device ✓. I found **no overclaim** — with one
qualification: the "immediately and permanently" deletion language (`legal.py:365,513`) is undermined by H2, and
B1 means the "view once" promise shown in the UI is not one the cryptography keeps.

---

## 6. Not examined — please do not read this audit as covering it

1. **The byte-for-byte vector test has never been executed here.** `PROTOCOL.md` §7 says `HeyProtocolTest` "must
   reproduce every value byte-for-byte". It is **excluded from every runnable harness in this workspace** —
   `/home/claude/kc/run-unit.sh` says so in a comment ("HeyProtocolTest is left out: it needs the desktop
   libsodium build, which isn't here"), and `run-crypto.sh` only *type-checks* `HeyCrypto.kt` and the shared
   checks without running them. On iOS, `HeyTests/ProtocolVectorTests.swift` needs a real Xcode bundle
   (`Bundle(for:)`) and the Linux harness runs only `CoreTests.swift`. So: the three vector files are
   byte-identical (I verified), the Kotlin and Swift read correctly against the spec (I verified by reading), and
   iOS does round-trip real sodium in `testTwoPhonesSealAndOpenThroughE2ee` — but **no machine has confirmed that
   either client reproduces the fixed vectors.** That confirmation should happen on the owner's first real build,
   before launch. It is the single cheapest piece of assurance still outstanding.
2. **Neither app has ever been compiled**, per the team brief. Every client finding above is from reading source.
   I could not run them, instrument them, or observe them against a real server.
3. **The web app** (`server/web/`) is a minified production build; its source is not in this repository. I did not
   audit it. It is a third implementation of the protocol and the one that holds keys in IndexedDB — it deserves
   its own pass.
4. **Everything outside the repository**: TLS termination and certificates, the reverse proxy, hosting, database
   encryption at rest, who can read the backups, the actual contents of the production `.env`, and operating-system
   hardening. Several findings above (B2, M2, M3) land differently depending on these.
5. **Live third-party behaviour**: Twilio Verify, APNs, FCM, and the UIDAI Aadhaar certificate path. I read the
   client code; I sent no real request.
6. **The ONNX face and liveness models** (`server/models/`) — I did not evaluate their accuracy, their bias across
   skin tones and ages, or their resistance to presentation attacks. The 0.55 recovery threshold and the 0.40 ID
   threshold are only as good as the embedding behind them, and a false match there deletes somebody's account.
   That is a model-evaluation task, not a code review, and it is a real gap before a biometric product launches.
7. **Rate limiting does not survive more than one process.** Every limiter is in-memory
   (`security.py:117-161`, `routers/links.py:17-35`). The moment the server runs two workers or sits behind more
   than one instance, every limit above is effectively multiplied. *(suspected — I did not test it, but the
   data structures are plain dicts in process memory and the docstring says "one server process".)*

---

## Summary

| | Finding | Status |
|---|---|---|
| **B1** | View-once can be relabelled to an ordinary photo; `kind` is not cryptographically bound | verified, proof included — **blocker** |
| **B2** | Shipped `.env` template is an auth bypass; startup does not refuse the both-on case | verified — **blocker (operational gate)** |
| **H1** | Avatar endpoint ignores `profile_photo_visibility` | verified, proof included |
| **H2** | Deletion can strand encrypted blobs on disk, with no reconciliation | verified by reading |
| **M1** | Conversation order comes from the server's clock, not the sealed `sent_at` | verified by reading |
| **M2** | `/admin` cookie not `Secure` by default; logout does not revoke the session | verified by reading |
| **M3** | Account token in a URL path (`link/{id}`) and query string (`ws?token=`) | verified by reading |
| **L1–L6** | CORS `*`, no app security headers, phone digits in logs, non-constant-time OTP compare, unauthenticated link rows, audit retention not disclosed | verified |

The cryptography, the biometric handling, the SSRF defence, the identity-recovery flow and the honesty of the
privacy policy are all in good shape — better than I expected going in. **B1 is the one that would hurt**, because
it turns a printed promise into something the server can quietly take back, and the fix is a client-side change
that needs no protocol version bump: stop trusting the server's `kind` and read the one that is already sealed
inside the message.

---

# Night 2 — 21 Dec

Fresh adversarial pass on the tree as of `ad04a05` plus the uncommitted work of the night-2 team (nine agents were
editing; where a file changed under me I re-read it — line numbers are as I last saw them, so search for the quoted
code if one has moved). Threat model: a malicious server operator, a malicious other user, a network attacker, a thief
with the phone. Focus: what changed since the first audit (`git log -40 --stat`: view-once local record, FCM push, M1
ordering, sign-up changes, CI walks) and what the first audit did not cover (iOS URL scheme, client caches, socket
lifetime, group fan-out, token lifetime, the web catch-all on Windows, dependencies, CI).

Every server finding has a failing test in `server/tests/test_sec_n2_server.py`, marked `xfail(strict=True)` with the
finding id. I ran that file with `--runxfail` and every test fails for the stated reason, not on set-up. **When an
owner fixes one, its test will start passing and strict-xfail will turn the suite red — delete the marker then;
the test stays as the regression guard.** Client findings are from reading the code (neither app runs here).

## Status of the first audit's findings

| | Then | Now |
|---|---|---|
| B1 view-once relabel | blocker | **Fixed** both apps (`SealedKind`, local view-once record). |
| B2 `.env.example` ships the bypass | blocker | **Still open.** `server/.env.example:35-36` still read `HEY_ENV=development` / `DEMO_OTP=true`; startup refuses only the non-development combination. READY-CHECK remains the gate. |
| H1 avatar privacy | high | **Fixed** (`auth.py` `get_avatar`). |
| H2 stranded blobs | high | **Fixed** (`delete_blob` no longer raises; `purge_orphan_blobs`). |
| M1 server-clock ordering | medium | **Fixed** both apps (`MessageOrder`). |
| M2 admin cookie / logout | medium | **Fixed** (Secure by default, session epoch). |
| M3 secrets in URLs (`link/{id}`, `ws?token=`) | medium | Still open. |
| L1 CORS `*` / L2 no security headers on `/` / L4 OTP `!=` | low | Still open (READY-CHECK now reports CORS). |
| L3 phone digits in SMS logs | low | Fixed. |

## High

### N2-H1. A sign-in token with no device is a 30-day master key that survives a new identity. *(verified — test)*

`POST /api/auth/verify` returns `create_token(user)` with no `dev` claim (`server/app/routers/auth.py`, end of
`verify`). `keys.py:_is_phone()` treats a token with no device as the phone, so it may call `POST /api/keys/device`
and **replace the account identity**, and `POST /api/keys/certify`. When the phone re-registers with a new key,
`keys.py:68-72` bumps only the *phone device's* `token_version`; the user's `token_version` is untouched, so every
deviceless token ever issued for the number stays valid for `TOKEN_DAYS` (30).

**Exploit.** A thief with the locked phone reads the sign-in SMS on the lock screen (or a SIM-swapper), completes
`/auth/verify` once and keeps the token. The owner gets the number back and signs in on a new phone — the documented
recovery, which the protocol says signs earlier installs out. The attacker's token still works: it reads the account's
metadata and, at will, re-registers the identity with the attacker's key, which signs the owner's new phone out and
starts receiving their messages. The owner's only escape is "sign out everywhere", which nothing tells them to use.

**Test:** `test_old_signin_token_cannot_retake_identity_after_owner_re_registers` (today: 200, identity replaced).
**Fix (server-qa):** in `register_device`, when `new_key`, also `me.token_version += 1` (the response already
mints the replacement token after the bump). Better still, give deviceless tokens a short life (minutes) and allow
them only `POST /api/keys/device`.

### N2-H2. iPhone: any web page or message can link an attacker's browser to the account with one tap. *(verified by reading)*

`ios/Hey/App/RootView.swift` `handle(_:)` accepts `hey://link/<secret>` from **any** app (the `hey` scheme is
registered in `ios/project.yml`) and shows "Link this device?"; **Link** runs `approveLink`, which certifies the
browser's key with the account identity (`AppModel.approveLink` → `E2ee.approveLink`). `POST
/api/devices/link/start` needs no account. Night 2's change (hold the link until Hey is unlocked) does not touch this.

**Exploit (malicious anyone, fully automatable).** The attacker's server calls `link/start`, gets a fresh secret and
redirects the victim's iPhone browser (or an SMS "Confirm your Hey account" link) to `hey://link/<secret>`. Hey opens
on "Link this device?". The dialog does not name the device or say "only if you are looking at Hey for web on your
own computer right now". One tap: the attacker's browser is a certified device, receives an envelope for **every
future message**, and polls `link/{id}` for its token. Contacts get no alert — the cert is genuine. This is the
WhatsApp-Web QR-jacking pattern without even needing the QR.

Same entry point, `hey://invite/<alias>/…`: sends a connection request with no confirmation (`model.joinWithAlias`),
and if the attacker had already sent the victim a request, the server treats asking back as **accepting**
(`people.py` `send_request`, "They already asked me") — one tap and the attacker is a connection (messages, calls,
presence, "contacts-only" profile photo). Android is not affected: it registers no deep links.

**Fix (ios-core, `RootView.swift`):** drop `hey://link/` from `onOpenURL` entirely — linking only from the in-app
camera scan (Linked devices → Link a device), as Android does. For `hey://invite/`, show a confirmation sheet naming
the person before sending anything.

### N2-H3. The "sealed line" (verification) can be granted from a link or pasted text, not only an in-person scan. *(verified by reading)*

Verification exists for one reason: to catch a server that handed you the wrong identity key. So a seal must come
only from a channel the server cannot touch — the camera reading the other person's screen.

- **iOS** (`Core/Crypto/KeyStore.swift:319-331`, `markVerified`): a `.openedLink` proof "may only CONFIRM a key this
  phone already holds". But the held key is exactly what is in doubt. `verifyScanned` (`AppModel.swift:1928-1943`,
  reached from `RootView` for any opened `hey://verify/…`) calls `markVerified` with the default `.scannedInPerson`
  once the link's key equals the held one; `joinWithAlias` from an opened or typed `hey://invite/<alias>/<pk>`
  (`RootView`, `PeopleTab.swift:159`, `LineAndCode.swift:182`) seals the same way.
- **Android** (`crypto/KeyStore.kt:177-182`, `HeyViewModel.kt` `joinWithAlias`): the iOS 8.0 restriction was never
  ported. A pasted `hey://invite/<alias>/<pk>` in the "type a code" box (`ui/screens/MyCode.kt:118`) seals the line,
  **even for a key this phone has never seen**.

**Exploit (malicious server).** The server substitutes Alice's key in Bob's bundle (Bob's phone now holds the
server's key K). The server, sitting in the middle, rewrites the verify link Alice pastes into the chat — or sends
Bob one by SMS/email — as `hey://verify/<alice>/<K>`. Bob taps it: "Line sealed. You and Alice compared codes." The
one feature that would have exposed the interception now vouches for it.

**Fix:** a seal only from the camera. iOS: `markVerified` returns false for `.openedLink` always, and
`verifyScanned` takes a proof and passes it through (RootView: `.openedLink`; `LineAndCode` camera: `.scannedInPerson`;
typed codes: `.openedLink`). Android: add the same proof parameter to `KeyStore.markVerified` and pass
"not in person" from `MyCode.kt:118` (typed) — keep sealing only for the scanner path (`MyCode.kt:282`).

## Medium

### N2-M1. Revoking a device or "signing out everywhere" leaves its live socket streaming. *(verified — tests)*

The WebSocket authenticates once, at connect (`server/app/routers/ws.py`). `revoke_device` / `logout_device`
(`devices.py:138,161`), `/auth/logout` (`auth.py:225`) and re-registration (`keys.py:70`) bump token versions but never
close sockets (`hub.close_user` is used only by deletion, wipe and ban). **Exploit:** the owner removes a lost laptop
from Linked devices; HTTP calls from it now fail with 401, but its open tab keeps receiving every event for the
account — who sends requests (with names), presence and typing of contacts, read receipts, call offers, message
metadata (sender, time, kind, size) — until it disconnects on its own. Same for a stolen phone after the owner signs out
everywhere. **Tests:** `test_revoked_device_socket_is_closed`, `test_sign_out_everywhere_closes_sockets`.
**Fix (server-qa):** a `hub.close_device(user_id, device_id)` (close the sockets whose device matches) after revoke
and device logout, and `hub.close_user(user_id)` after `/auth/logout` and after `register_device` with a new key
(then the new phone reconnects with its new token).

### N2-M2. Both apps: decrypted-attachment caches are keyed by the server's `attachment_id`, bypassing the sealed hash. *(verified by reading)*

§2.2's protection against a swapped file is the `hash` inside the sealed message. Both apps check it on download —
but look in their caches **first**, by the server-supplied id:
Android `HeyViewModel.kt` `image()` / `groupImage()` (`images.get(id)` before anything), `attachmentBytes()` and
`decryptedFile()` (`mediaFile(attachmentId, plain.name)` read with no hash check); iOS `AppModel.swift`
`image(for:)` (`imageCache.object(forKey: id)`), `decryptedFile` / `attachmentBytes` (`MediaStore.read`).
File names are often constant (`photo.jpg`, `voice-note.m4a`), so the disk cache key collides too.

**Exploit (malicious server).** Set a new message's `attachment_id` to the id of any photo, video or voice note this
phone has already shown or sent. Bob's genuine photo message now displays Alice's photo (or the victim's own) as
Bob's; Bob's voice note plays someone else's. No hash is ever checked. Same class as B1/M1: authenticated content,
server-chosen pointer.

**Fix (android-core, ios-core):** key every cache — in memory and on disk — by the sealed `hash` (plus the file
`key`), not by `attachment_id`; or store the hash beside the cached bytes and compare before returning a hit.

### N2-M3. Both apps: nothing sealed says which conversation a message belongs to. *(verified by reading)*

The envelope AD binds sender device, recipient device, `eph`, `spk` (§2); the §2.1 plaintext carries no recipient
user or group id (Android `crypto/HeyCrypto.kt` `Plain`, iOS `Plain`). `E2ee.open(env, senderId)` on both platforms
accepts any envelope addressed to this device from that sender, whatever chat the server files it under, and the
replay filter (`visible` / `visibleGroup`) only de-duplicates within one conversation.

**Exploit (malicious server).** Move Alice's message from the family group into her 1:1 chat with Bob ("I love you"
— now said privately), or a private 1:1 message into a group thread, or between two groups both are in. It opens
cleanly; nothing is flagged.

**Fix (both core owners + PROTOCOL.md):** seal the context — `"to": "<recipient user id>"` for 1:1, `"g": "<group
id>"` for groups — and, when present, refuse (show as tampered, as B1 does) a message whose sealed context differs
from where the server put it. Backward-compatible: old clients ignore unknown fields; enforce absence once both apps
have shipped it. (A protocol-v2 alternative: put it in the AD.)

### N2-M4. The web catch-all resolves any absolute path in the URL — on Windows, a UNC path leaks the server's NTLM hash. *(verified — test; Windows impact by reasoning)*

`server/app/main.py:172` — `candidate = (WEB_DIR / path).resolve()` runs **before** the containment check. `path`
is percent-decoded, so `/%2Fetc%2Fhostname` makes `WEB_DIR / path` == `/etc/hostname` (joining an absolute path
discards the base). Serving is still refused, but the filesystem was touched. On Windows — the owner's documented
deployment (`DEPLOY.md` §A, the `.bat` scripts) — `/%5C%5Cattacker.example%5Cshare%5Cx` becomes
`\\attacker.example\share\x`, and `resolve()`/`is_file()` open an SMB (or WebDAV) connection to the attacker,
handing over the service account's NTLMv2 challenge-response for offline cracking or relay. This is exactly
CVE-2026-48818, fixed in Starlette's `StaticFiles` in 1.1.0 — our own catch-all re-implements the bug. Outbound 445 is
often blocked on residential lines, which lowers but does not remove the risk. **Test:**
`test_web_catch_all_never_touches_paths_outside_web_dir`. **Fix (server-qa):** before joining, reject (serve
`index.html` for) any `path` containing `\`, `:` or a leading `/`, or any segment `..`; or serve the build with
`StaticFiles(directory=WEB_DIR, html=True)` and a 404 handler that falls back to `index.html`.

### N2-M5. Both apps encrypt group messages to whatever bundles the server lists — an invisible extra recipient is possible. *(verified by reading)*

`E2ee.groupBundles(groupId)` (Android `crypto/E2ee.kt`, iOS `Core/E2ee.swift:178`) seals to every bundle
`GET /api/groups/{id}/keys` returns; neither app checks those users against the member list it displays. **Exploit
(malicious server):** add the server's own account to the keys response for a group but not to `/members`; every
member's phone then encrypts every group message to it, and nobody sees a new member. **Fix (core owners):** seal
only to users present in the member list the UI shows (and announce membership changes from the client's own diff).
Full fix needs signed group membership — a protocol item; state the limit in `docs/trust/` until then.

## Low

| | |
|---|---|
| **N2-L1** | `GET /api/groups/{id}/avatar` (`groups.py:439`) has no membership check: any signed-in user with a group id gets its photo. **Test:** `test_group_photo_is_for_members_only`. Fix (server-qa): `_require_member` (or the parent-community rule `get_group` uses). |
| **N2-L2** | Profile and group photos keep the uploader's `Content-Type` (`auth.py:313`, `groups.py:426`) and are served with it, without `nosniff`: a "photo" uploaded as `text/html` comes back as `text/html; charset=utf-8`. Bearer auth keeps browsers from navigating to it, but the web app (unaudited, holds keys in IndexedDB) must never render it. **Test:** `test_avatar_is_never_served_as_active_content`. Fix (server-qa): accept only `image/jpeg|png|webp` (check magic bytes), serve as stored type with `X-Content-Type-Options: nosniff`. |
| **N2-L3** | Android: the Recents thumbnail is taken with no `FLAG_SECURE` on the chat list, so a thief at the PIN screen opens Recents and reads message previews; iOS covers the app switcher (`RootView`). Night 2 already added group chats to the screenshot block. Fix (android-ui/core): `activity.setRecentsScreenshotEnabled(false)` (API 33+) in `MainActivity`, plus a cover for older versions. Also `ui/screens/Lock.kt:110` accepts `BIOMETRIC_WEAK` (spoofable class-2 face unlock) — use `BIOMETRIC_STRONG`. |
| **N2-L4** | App-lock PIN: 4–6 digits, cool-down capped at 30 s after the 3rd miss, no escalation (`ui/screens/Lock.kt:183-186`, `ios/Hey/UI/Lock/LockViews.swift:110-114`). A thief with the unlocked phone gets ~2,900 guesses a day — a 4-digit PIN falls in under four days. Android also keeps the salted SHA-256×5000 hash and the miss counter in plain `SharedPreferences` (`security/AppLock.kt`); iOS keeps them in the Keychain. Fix: escalating delays (e.g. doubling past 5 misses, persisted), optional wipe after N, Android hash in the Keystore-backed store. |
| **N2-L5** | Android `HeyViewModel.kt:1709` builds the cache path from the server's raw `attachmentId` (`File(dir, "$attachmentId-$safe")`); a malicious server's `../../…` id writes decrypted files elsewhere in the app sandbox. iOS sanitises (`MediaStore.filePrefix`). Fix (android-core): keep only `[A-Za-z0-9]` of the id, as the server's `blob_path` does. Moot if N2-M2 is fixed by hash-keyed caches. |
| **N2-L6** | Dependencies (advisories checked 20 Dec): `PyNaCl==1.5.0` bundles libsodium affected by CVE-2025-69277 (`crypto_core_ed25519_is_valid_point`, fixed in PyNaCl 1.6.2) — Hey only verifies signatures, so impact is minimal; upgrade anyway. `lazysodium-android 5.2.0` / swift-sodium ship libsodium 1.0.20, same advisory, same reasoning. `stream-webrtc-android 1.3.10` is the newest release but based on WebRTC m125 (2024); calls parse media from the other party, so track a newer build. Starlette 1.10.0, python-multipart 0.0.32, PyJWT 2.15.0 and Pillow 13.0.0 are past every advisory I found (Starlette CVE-2026-48818/54282/54283, python-multipart CVE-2026-53537/53540, PyJWT CVE-2026-48526, Pillow's 13.0.0 batch). Starlette is not pinned in `requirements.txt` — pin it. |
| **N2-L7** | CI: no `permissions:` block in `.github/workflows/*.yml` (the token gets the repository default) and actions are pinned by tag, not commit SHA. Add `permissions: contents: read` at the top of each workflow. Triggers are `pull_request`, not `pull_request_target`, and secrets are used only on `workflow_dispatch` — good. |

## Secrets

`git log --all -p` (44 commits, 7.6 MB) searched for AWS/Google/GitHub/Slack/Stripe keys, PEM private keys, JWTs,
Twilio SIDs/tokens, URLs with credentials and assignment-shaped `PASSWORD|TOKEN|SECRET|API_KEY=` values, plus every
file ever tracked for `.env`, keystores, `.p8/.p12/.pem`, databases, zips: **nothing real.** Only CI throwaway keys,
test fixtures and documented placeholders, and fictional phone numbers. History before the squash `4b365ee` is not
in the repository; per `docs/STATUS.md` the old `.env` (Twilio token, PostgreSQL and admin passwords) travelled in
zips — rotating those is still item 1 for the owner.

## Checked tonight and sound

- **Sender binding:** both apps resolve `from_dev` only inside the claimed sender's verified bundle
  (`senderIdxCandidates`), and my own devices are checked against my local identity, never the server's.
- **Attachments:** every decrypt path requires the sealed `hash` (Android `attachmentBytes`, iOS
  `E2ee.decryptAttachment`) — except via the caches (N2-M2). Fresh random key and nonce per file and per envelope;
  fresh ephemeral per envelope.
- **Android surface:** only the launcher activity is exported; no deep links; FCM service and FileProvider not
  exported; cloud backup and device-to-device transfer fully excluded; release config refuses cleartext and user CAs;
  push notifications are content-free; no secrets in `Log` calls.
- **iOS storage:** keys and session token in the Keychain, `AfterFirstUnlockThisDeviceOnly`; app switcher covered;
  media cache `completeUntilFirstUserAuthentication`.
- **Server authorisation** on every id-taking endpoint in messages, attachments, groups (except N2-L1), calls, devices,
  keys, people, reports, push, SOS and verify; recovery and admin as the first audit found them.
- **OTP:** 5 tries per code, 10 tries per number per 15 min, 5 codes per number per hour, plus per-IP; review codes
  compared in constant time. Rate limits see the real client IP behind Caddy/cloudflared (uvicorn trusts
  `X-Forwarded-For` only from 127.0.0.1).

## Night 2 verification pass — 21 Dec (after the fixes)

Review only. I read each fix commit (`git show`) against the exploit I described, looked for ways round it, and ran
the server suite. The six server tests above stopped being xfail in `7f4e0e8` and pass; two new strict-xfail tests in
`server/tests/test_sec_n2_server.py` pin the server gaps below (V1, V2). Both fail today for the stated reason
(checked with `--runxfail`).

### Status

| Finding | Status | Where | What is left |
|---|---|---|---|
| B2 template auth bypass | **Fixed** | `0cf2bc3` (`.env.example` now `HEY_ENV=production`, `DEMO_OTP=false`) | — |
| N2-H1 deviceless token re-takes identity | **Partly** | `7f4e0e8` (`pv` claim, `security.py` `_deviceless_ok`) | V2: a same-key re-sign-in does not bump `pv`. Legacy no-`pv` tokens live until expiry while the phone is at version 0. Deviceless tokens still last 30 days with full API access. |
| N2-H2 iOS `hey://link` one-tap linking | **Fixed** | `6b3b8dd` (`DeepLink`: `link` ignored; camera only) | — |
| N2-H2 iOS `hey://invite` silent request / auto-accept | **Fixed, with a residual** | `6b3b8dd` (confirmation sheet) | See "Is the invite sheet enough?" |
| N2-H3 seal from link / typed code | **Fixed** on iOS (`6b3b8dd`, `ea017af`) and Android (`61ff211`, `SealRule`) | | **Android regression V3:** a camera scan of a verify QR no longer seals at all. |
| N2-M1 sockets survive revoke / logout | **Partly** | `7f4e0e8` (`close_device`, `close_user` on logout) | V1: re-registering the identity closes nothing. |
| N2-M2 caches keyed by server id | **Fixed** both | iOS `6b3b8dd` (`E2ee.fileCacheId` = H(hash‖key)); Android `61ff211` (`media/MediaKey`) | Old id-keyed cache files are orphaned, not read. Fine. |
| N2-M3 no sealed chat context | **Partly (by design)** | iOS `6b3b8dd` (`ChatContext`); Android `61ff211` (`SealedContext`); PROTOCOL.md §2.1 | Context-less messages are still accepted; see "Omitting both fields". V4: one iOS path skips the check. |
| N2-M4 web catch-all / UNC | **Fixed** | `7f4e0e8` (`main.py`: no `/`, `\`, `:`, NUL, empty, `.` or `..` segments before any filesystem call) | I found no way round the textual check: alternate data streams need `:`, and drive letters and UNC need `:` or `\`. Windows reserved names (`CON`…) resolve locally. |
| N2-M5 invisible group recipient | **Fixed as scoped** both | iOS `6b3b8dd` (`onlyMembers`); Android `61ff211` (`GroupRecipients`) | A server can still add a recipient it also lists as a member (unsigned membership; now stated in `docs/trust`, `7837b8e`). |
| N2-L1 group photo to non-members | **Fixed** | `7f4e0e8` | — |
| N2-L2 photo Content-Type | **Fixed** | `7f4e0e8` (magic bytes, `nosniff`, legacy types served as octet-stream) | — |
| N2-L3 Android Recents / weak biometrics | **Partly** | `61ff211` (`BIOMETRIC_STRONG`; `setRecentsScreenshotEnabled(!blockScreenshots)`) | Android 8–12 (minSdk 26) still show chat previews in Recents. |
| N2-L4 PIN cool-down | **Partly** | iOS `6b3b8dd`, Android `61ff211` (3 s → 1 h, persisted) | V5: setting the clock forward skips the wait. The Android PIN hash is still in plain SharedPreferences. |
| N2-L5 Android raw id in cache path | **Fixed** | `61ff211` (cache file named by `MediaKey`) | — |
| N2-L6 dependencies | **Fixed** (server) | `7f4e0e8` (PyNaCl 1.6.2, Starlette pinned) | App libsodium / WebRTC: unchanged, no newer build exists. |
| N2-L7 CI permissions | **Fixed** | `4cc5c00` (`permissions: contents: read` in all three workflows) | Actions are still pinned by tag. |
| M3 (first audit) secrets in URLs | Open | | |

### New findings from this pass

**N2-V1 (Medium, server — test `test_re_registering_the_identity_closes_the_old_installs_socket`).**
`register_device` with a new key bumps the phone's token version (HTTP from the old install now gets 401), but no
socket is closed. The phone's device id *is* the user id, so the old install's socket is indistinguishable from the new
phone's in the hub. It keeps the whole event stream: requests with names, presence, typing, call offers, and `message`
events carrying the *new* phone's envelopes (unreadable to it, but full metadata). That is the stolen-phone case the
owner is recovering from. `close_user(..., keep_device=...)` was added but is never called, and it could not tell
the two installs apart anyway. **Fix (server-qa):** record the token's `dver`/`pv` per socket in `Hub.add`. After the
commit in `keys.py` (`if new_key:` block), close every socket of the user whose recorded version is now stale. The
re-registering app reconnects with the token in the HTTP answer, and Android `d647bfd` already ignores a 401 for a
replaced token.

**N2-V2 (Low–Medium, server — test `test_signing_in_again_with_the_same_key_kills_earlier_signin_tokens`).**
`pv` changes only when the identity key changes. iOS keeps its keys in the Keychain across reinstalls, and a
signed-out Android phone keeps its key store. So an owner who notices a stray sign-in code and simply signs in again
re-registers the *same* key, and a deviceless token the attacker took earlier stays valid for up to 30 days. That
token can still re-register the identity. **Fix (server-qa):** in `register_device`, bump `phone.token_version`
whenever the call is made with a deviceless token (that is, a fresh sign-in), not only when the key changed. Also give
deviceless tokens a life of minutes, not `TOKEN_DAYS`. Legacy tokens without `pv`: refuse them once a phone row exists
(`current != NO_PHONE`). An app past onboarding uses a device token, so nobody real is affected.

**N2-V3 (Medium — functional regression of the verification feature, Android).** `ui/screens/MyCode.kt:281`, the
camera scanner's verify branch, calls `vm.verifyScanned(target, code)` without `scannedInPerson = true`. The new
default is false, so scanning a contact's verify QR in person now says "Scan … with the camera to seal the line" and
never seals. Only the invite-QR path (`MyCode.kt:284`) still seals. iOS had the same regression and fixed it in
`ea017af`. **Fix (android-ui):** `vm.verifyScanned(target, code, scannedInPerson = true)`.

**N2-V4 (Low, iOS).** `AppModel.refreshScheduled()` (around `AppModel.swift:3029`) opens my scheduled messages with
`e2ee.open` directly and writes the result into the shared `opened` cache. `openNow` then returns that cached value
without the `inContext` check, so a scheduled message of mine that the server files under another chat shows there
unchallenged if Settings → Scheduled ran first. **Fix (ios-core):** wrap that call in `inContext(…, notice: false)`,
using `.group(gid)` or `.direct(recipientId: to)` from the scheduled item. Alternatively, don't write `opened` there.

**N2-V5 (Low, both apps).** The escalating PIN wait is measured on the wall clock. Both implementations refuse
to *lengthen* the wait when the clock goes back, but a thief holding the unlocked phone sets the date an hour
forward and the wait is gone (`AppLock.cooldown` on iOS, `PinCooldown.remainingMs` on Android). Then the guess rate
is no better than before the fix. **Fix (android-core `security/PinCooldown.kt` / `AppLock.kt`, ios-core
`Core/Security/AppLock.swift`):** also store a monotonic reading (Android `SystemClock.elapsedRealtime()`, iOS
`clock_gettime(CLOCK_MONOTONIC_RAW)`) beside `failedAt` and use whichever elapsed time is *smaller*. After a
reboot (the monotonic clock went back) start the full wait again.

### Omitting both `to` and `g` — the residual risk, and what to do

Neither field can be stripped by the server: both sit inside the AEAD. A context-less message therefore comes only
from a sender whose client never wrote one: a pre-night-2 app, or **Hey for web** (`server/web`, no source in this
repository), which neither writes nor checks the context. So the residual is:

1. every message sent before the sender upgraded, forever — the server can still move any of them between chats; and
2. every message sent from a linked browser, until the web app is updated.

**Should a client refuse context-less messages from a sender it has seen send context before?** Yes, but per
*sending device* (`from_dev`), not per user. A user with an upgraded phone and an old web tab would otherwise have
every web message refused. Rule: per `(sender user, from_dev)`, remember the earliest sealed `sent_at` of a message
that carried `to`/`g`. Refuse (as tampered, like a mismatch) a context-less message from that device whose `sent_at`
is at or after that moment. Keep showing older context-less ones. That closes refiling of everything new from
upgraded devices. Only pre-upgrade history stays movable, and the server cannot forge more of it. The cost is one
small local map; if it is lost on reinstall, the phone falls back to today's behaviour. Requests: android-core
(`HeyViewModel.openIn`, `crypto/SealedContext.kt`), ios-core (`AppModel.inContext`, `ChatContext`). Then, once the
web app writes the fields, make them mandatory (PROTOCOL.md already says "a later version may require them").

### Does the `pv` scheme leave an old-token path?

- **Deviceless token issued before a new key:** dead (`pv` mismatch). Verified by the H1 test and
  `test_deviceless_tokens_n2.py`.
- **Deviceless token issued before a same-key re-sign-in:** alive. That is V2.
- **Legacy token without `pv`:** alive while the phone is at version 0, which is every account that never re-keyed,
  until the token's own expiry (≤ 30 days from issue, all issued before the deploy). V2's last fix closes it.
- **Linked-browser tokens:** deliberately kept across a re-key; the device goes inactive until the phone taps
  "Confirm". If an attacker linked a browser before H2 was fixed, it is still signed in, streaming metadata, and
  listed as "waiting for Confirm" after the owner re-keys. The owner must not confirm a browser they don't
  recognise. Worth one sentence on the Linked devices screen after a re-key (ios-ui / android-ui).
- **Device tokens of the old phone:** dead (`dver`). Their sockets: V1.
- Recovery tokens and admin tokens are unaffected (no `sub`, or a different key). Checked again.

### Is the iOS invite confirmation sheet enough?

For the attack as reported, yes. Nothing is sent without a tap. The sheet says plainly that it accepts if that person
already asked, and tells the person to continue only if they know who sent the link. Invite aliases are
server-generated (`services.new_alias`), so an attacker cannot pick a reassuring code like `HEY-SUPPORT`. What
remains is plain social engineering. The sheet cannot name the person, because the server has no look-up by code
on purpose. The one improvement worth having: when the tap would *accept*, the app can see the incoming request
(it holds `/api/requests`). The sheet could then say "This accepts <name>'s request", or the auto-accept could be
routed through the normal Requests screen. Low priority (ios-ui / ios-core).

### Checked and sound in the fixes

The magic-byte photo check: a JPEG/HTML polyglot is served as `image/jpeg` with `nosniff`, so it cannot run. The group
photo rule matches `GET /api/groups/{id}`. `close_device` matches on device id only, so it cannot close a different
user's sockets. Both platforms route every message-open through the context check (Android `openIn` is the only
`e2ee.open` caller), except V4. Both cache keys depend on the sealed key *and* hash, so a sender cannot alias another
sender's cached file by reusing a known blob hash. Neither scanner reads QR codes from photo-library images, so
"scanned in person" means the camera.

## Wave 3 check — 21 Dec (server 18d6c40, Android 80b7334, iOS f42629e, deploy 2d1393b)

Short review only. The verification-pass items V1–V5 were closed in 631dcad (server V1/V2; their tests no longer carry
xfail and pass), cfa06e2 (Android V3), 6fcd48f (iOS V4/V5, per-device context rule), e400dbb (Android V5,
per-device rule, Recents on 8–12) and 69be4c7 (actions pinned by SHA). I read those commit messages but not their
diffs; their tests pass. New strict-xfail tests: `test_unauthenticated_sockets_are_capped_per_address` (W1) and
`test_a_blocked_sender_gets_no_answer_for_a_repeated_client_id` (W2).

**`client_id` dedupe — no cross-user or cross-chat answer.** The unique index is `(sender_id, client_id)`.
`find_repeat` looks up by the caller's own id. A repeat is returned only if the stored row has the same recipient
(1:1) or group, and the same kind, and is under 24 h old; anything else is a 409. The answer carries the envelope
for the *calling* device. So a client_id can never fetch another user's message or one from another chat, and
guessing ids gains nothing. The apps send a fresh UUID per message, keep it only for one network retry, and take a
new one only on a 409 (`SendAttempt`).
- **N2-W2 (Low — test).** The repeat check runs *before* `require_allowed` (`messages.py` `send_message`) and
  `_require_member` (`groups.py` `send_group_message`). A sender who has since been blocked or removed from the group
  can keep re-posting the same client_id for 24 h and read the stored message's current state (read time, opened,
  deleted) — the state that `GET /api/messages/{id}` refuses them. **Fix (server-qa):** move the `find_repeat`
  calls (both the early one and the one in the `IntegrityError` branch) after the authorisation checks.

**First-frame auth window.**
- **N2-W3 / test W1 (Low–Medium, availability).** A socket with no token is accepted and held up to 10 s
  (`AUTH_MESSAGE_SECONDS`). There is no cap per address or overall, and uvicorn's default `--ws-max-size` (16 MiB)
  lets that unauthenticated first frame be a 16 MiB JSON document the server buffers and parses. A few hundred
  connections in a loop pin memory and file descriptors on a 2-core home server. Before this change a socket without
  a valid token was closed at once. **Fix (server-qa):**
  - cap pending (unauthenticated) sockets per client address (say 20) and in total (say 500), and refuse beyond that
    with 4429;
  - cut the wait to 5 s;
  - run uvicorn with `--ws-max-size 1048576` (client frames are typing / signalling / world events, all small) in
    `START-SERVER.bat`, `DEPLOY.md` and the Docker command (server-qa / lead).

**Is the subprotocol token echoed or logged?** Not echoed: the server selects only `hey.v1`
(`_token_from_subprotocols`). Both apps now send the token only in `Sec-WebSocket-Protocol` (Android
`net/Api.kt` `wsProtocols`, iOS `Live.handshake` strips `?token=`). Uvicorn logs no request headers. Caddy keeps no
access log, and its error log now drops the whole `request` object, headers included (`deploy/Caddyfile`
`log default`). The Windows/cloudflared path has no Caddy, and that is fine: uvicorn does not log headers.

**Does the redaction cover all log paths? No — N2-W4 (Low).** `RedactSecrets` is attached as a *logger* filter to
`uvicorn`, `uvicorn.error`, `uvicorn.access` and `hey`. Python applies a logger's filters only to records logged on
that exact logger, not to records from its children, and the filter rewrites only `getMessage()`. I checked this with
the real `install_log_redaction()`:
- `hey.auth`, `hey.errors` and every other `hey.*` logger: **not redacted**;
- a traceback (`exc_info`) whose exception text contains `?token=`: **not redacted**;
- `uvicorn.error` handshake lines and direct `hey` lines: redacted.

No current `hey.*` call site logs a token (`errors.py` logs `request.url.path`, never the query), so nothing leaks
*today*. But the "redacted at any level" guarantee in 18d6c40 does not hold for the next log line someone adds.
Also, the first-frame `{"type":"auth","token":…}` form is not matched by the `token=` pattern. **Fix (server-qa,
`app/errors.py`):** attach the filter to the root logger's *handlers* (`for h in logging.getLogger().handlers +
uvicorn's handlers: h.addFilter(f)`). Handler filters see every propagated record. Redact the formatted output
including `exc_text` (or use a redacting `Formatter`). Extend the pattern to `"token"\s*:\s*"…"` and
`hey.token.<jwt>`.

### First audit M3 — final status: **Partly fixed**

- **Done:** the apps no longer put the session token in a URL (subprotocol). `POST /api/devices/link/status` takes
  the link id in the body. Uvicorn's own handshake and access lines are redacted. Caddy logs no request.
- **Open:**
  1. `GET /api/devices/link/{id}` and `/api/ws?token=` are still accepted. The web app (`server/web`, source not in
     this repository) still uses both, so its tokens and link ids still travel in URLs through any proxy or tunnel
     in front of the server. Remove both once the web app is rebuilt (lead / web owner); until then, say so in
     `DEPLOY.md`.
  2. The redaction gaps in N2-W4.
  3. `link_id` still grants a device token to whoever polls first — binding it to the starting browser (a cookie
     set at `link/start`), as recommended originally, is not done. Low now that iOS can't approve links from a
     URL (N2-H2).

### Wave 3 follow-up — fixed 21 Dec (server 67cdb60, deploy 67cdb60^)

| Finding | Status |
|---|---|
| N2-W2 client_id repeat before the block/membership check | **Fixed** — repeats answered only after `require_allowed` / `_require_member`; test un-xfailed. |
| N2-W3 unauthenticated sockets held open | **Fixed** — ≤ 20 pending per address, ≤ 500 total (4429), 5 s auth window, first frame ≤ 8 KB; uvicorn `--ws-max-size 1048576` in every start command; test un-xfailed. |
| N2-W4 redaction gaps | **Fixed** — filter on the handlers (child loggers covered), traceback text redacted, `"token": …` and `hey.token.<jwt>` forms covered (`test_log_redaction_n2.py`). |
| First-audit M3 secrets in URLs | **Partly** — both apps now send the socket token as a subprotocol (CI shows `/api/ws` accepted with no query); the server still accepts `?token=` and `GET /link/{id}` for Hey for web until it is rebuilt. |

---

# Night 3 — 22 Dec

Five security testers worked tonight: SEC1 (server), SEC2 (protocol against a hostile server), SEC3 (Android),
SEC4 (iPhone) and SEC5 (deployment and supply chain; SEC5 also edited this section). Each finding has an ID, a
severity and a status:
- **Fixed** — the change is in the tree with a test that reproduced the problem first.
- **Open** — not fixed; a strict-xfail test pins it where a test was possible.

A fix makes its strict-xfail test fail, so whoever lands the fix deletes the marker. That happened tonight to
N3-I1–I7 and I10.

**Status as of 03:15 IST:** every "Fixed" below is in the working tree, and the lead commits it. Android's
HeyViewModel, MainActivity and notification classes have not been compiled yet, so CI is their first build. iOS
items that depend on real Face ID, file-protection and pasteboard behaviour need the Xcode CI run.

### Summary
| | High | Medium | Low |
|---|---|---|---|
| Fixed tonight | N3-I1, N3-I2, N3-i1 | N3-1, 2, 3, 4, 15; I3, I4, I5, I6 (proxy), I7 (opt-in), I10, I1b; A1, A2; i2–i7 | the rest of SEC1's list, A3–A7, i8, I19 |
| Open | N3-C1, C2, C3 (hostile server: link and device certification, old keys); call-signalling MITM (disclosed) | C4, C5, C10; I8, I9, I11, I16; block evasion; iOS PIN KDF; Android WebRTC age and call IP exposure | see the tables |

The biggest remaining risk is a **malicious or compromised server** (C1–C3, C5, C10): the apps trust device lists
and link keys that the server hands them. SEC2's tool shows each attack and checks each fix. These need app and
protocol changes on both platforms, and they are the first work for night 4.

## Deployment and supply chain (SEC5)

Scope: `deploy/` (compose, Caddyfile, Dockerfile, make_env.py, backup/restore/upgrade, cron, logrotate, monitoring),
`docs/DEPLOY.md`, `deploy/README.md`, `.github/workflows/`, and the Python, Gradle and Swift dependency pins.
Tests: `server/tests/test_infra_n3_deploy.py`, `test_infra_n3_supply_chain.py`, `test_infra_n3_body_limits.py`.
These run without Docker, but the suite runs only when `server/**` changes (N3-I21).

### High

**N3-I1. One anonymous request could OOM-kill the server.** *(verified — measured, tests)* FastAPI reads and parses
the whole body before dependencies like `current_user` run, and Caddy allowed 70 MiB on every route. An anonymous
32 MiB JSON array sent to `/api/messages` raised peak RSS by ~220 MB before the 401, against a container
`mem_limit` of 1500m. An anonymous multipart upload was spooled to /tmp in full before its 401.
**Fixed** in two layers:
- Caddy now has a `request_body` limit per route: 1 MiB by default; 11/16 MiB for photos, verification and
  messages; `CADDY_MAX_BODY` for files.
- `app/bodyguard.py` (SEC1) answers 401 when a request has no bearer token, and 413 when a request is over the
  route's ceiling, before reading any of the body.

The body-limit tests now pass (no longer xfail).
**N3-I1b (Medium).** At first BodyGuard checked only the token's shape, so `Bearer a.b.c` still bought a
16 MiB body read. **Fixed** (SEC1): BodyGuard now verifies the HS256 signature and `exp`;
`test_a_made_up_token_does_not_buy_a_full_body_read` passes.

**N3-I2. The documented "test a restore" replaced the live database.** *(verified — reproduced on PostgreSQL 16)*
`docs/DEPLOY.md` said `pg_restore -d hey_restore --clean --create <dump>`. With `--create`, `-d` is used only to
DROP and re-CREATE the database named *inside the dump* — the live `hey` — and the dump is restored into it.
Everything written since the dump is lost. Repro: the live database had 5 rows; after the command it had the dump's
2, and the scratch database stayed empty.
**Fixed:** DEPLOY.md now creates a scratch database and restores without `--clean/--create`, and warns against
them. `restore.sh --drill` was already correct. A test bans that flag pair from every documented pg_restore.

### Medium

| ID | Finding | Status |
|---|---|---|
| N3-I3 | `/admin` (ID photographs) was open to every address by default (`ADMIN_ALLOW_IPS` defaulted to `0.0.0.0/0 ::/0`). | **Fixed** — the allowlist now fails closed: nobody gets in until `.env` names the operator's address. Test. |
| N3-I4 | All IPv6 clients reached Caddy through docker-proxy as `172.30.250.1`. They shared one bucket for sign-in, admin-login and pending-socket limits, and an IPv6 operator could never match the allowlist. | **Fixed** — `enable_ipv6` with a ULA /64 on the published network; Caddy talks to the server over IPv4 only. Existing installs need one `down && up` (upgrade.sh says so). Test. Not reproduced here: no Docker daemon. |
| N3-I5 | Hey for web keeps `hey.keys` and `hey.web.token` in localStorage, but it and the legal pages had no CSP, no frame-ancestors and no Permissions-Policy. | **Fixed** — Caddy sends default `?Content-Security-Policy` (`script-src 'self' 'wasm-unsafe-eval'`, `frame-ancestors 'none'`…), `X-Frame-Options` and `Permissions-Policy`; `/admin` keeps its own stricter CSP. Test. Checked in headless Chrome: the web client's first screen ran under the exact Caddyfile headers with no CSP violation (scripts, styles, fonts, manifest). Not exercised: the face-model worker/wasm and calls. Cosmetic: Chrome rejects `interest-cohort` in Permissions-Policy; use `browsing-topics=()`. |
| N3-I6 | `/docs` and `/redoc` were public and loaded `swagger-ui-dist@5` / `redoc@2` (floating majors, no SRI) from cdn.jsdelivr.net on Hey's own origin, where the web client keeps its keys. | **Fixed at the proxy** — Caddy answers 404 for `/docs*`, `/redoc*`, `/openapi.json` and `/metrics*`. Still open in the app (Low): turn off `docs_url`/`redoc_url`/`openapi_url` when `HEY_ENV=production`; development keeps them (test_two_phones). |
| N3-I7 | Backups were plaintext, and the README's off-site advice was plain `rsync -a`. | **Fixed (opt-in)** — with `BACKUP_AGE_RECIPIENT`, backup.sh writes `offsite/` encrypted with `age` and prunes it to `BACKUP_DAYS`; the README ships only that folder. Remaining: `ready` should warn while no recipient is set. |
| N3-I8 | 33 of the image's 58 Python packages are transitive and unpinned, and no package is hash-checked. upgrade.sh builds the image as root on the production host. | **Open** — DO3 + server owner: commit `requirements.lock` (`uv pip compile --universal --generate-hashes`; it resolves and downloads with `--require-hashes`) and install it with `--require-hashes` in the Dockerfile. Strict xfail. |
| N3-I9 | Upgrades deploy whatever is on `main` of a public repository. No signed tag or commit is checked. | **Open** — DO4: `git verify-tag` / `REQUIRE_SIGNED=1` in upgrade.sh. |
| N3-I10 | `restore.sh --live` dropped the live database before it knew the dump would restore; backup.sh checks only the TOC. | **Fixed** — it restores into a new database while the old one keeps serving, swaps by rename, and keeps the old database. Test. Remaining (Low): a sha256 next to each dump. |
| N3-I11 | Hey for web (it holds E2EE keys) ships as a minified bundle with no source in the repository: it cannot be reviewed or rebuilt reproducibly. | **Open** — web owner / lead. |
| N3-I16 | No guard on total disk use. Accounts may store 5 GB each, and the backup mirror on the same disk doubles usage, so ~4–8 SMS-verified accounts fill the recommended 40 GB disk, and PostgreSQL stops. | **Open** — server owner: refuse uploads (507) below a free-space floor. Monitoring now alerts on disk (detection only). |

### Low

| ID | Finding | Status |
|---|---|---|
| N3-I12 | The app connects to PostgreSQL as a superuser, so a SQL injection reaches `COPY … TO PROGRAM`. | Open (DO4: a NOSUPERUSER app role made in initdb). |
| N3-I13 | Container privileges. | Mostly fixed: no-new-privileges, pids and memory limits on db and caddy; Prometheus, Alertmanager, the exporters and Redis are read-only with capabilities dropped. Open: caddy's capabilities, `read_only` for hey, and Prometheus sitting on both `backend` and the egress network. |
| N3-I14 | Gradle: no `distributionSha256Sum`, no `verification-metadata.xml`. | Open (DO3 / Android). Strict xfail. |
| N3-I15 | Swift packages pinned to movable tags: swift-sodium 0.11.0 = `cfd195c7…db00`, WebRTC 157.0.0 = `c6cde72c…0720`. | Open (iOS owner: `revision:`). Strict xfail. |
| N3-I17 | Release secrets are repository secrets, not GitHub Environment secrets with reviewers. | Open (DO3). |
| N3-I18 | DEPLOY.md path B: `.env` and dumps are created under the default umask (world-readable); `PGPASSWORD` sits in BACKUP.bat; the `/admin` snippet never uses its allowlist matcher. | Open (DO4). |
| N3-I19 | Per-address limits counted each single IPv6 address. | **Fixed** (SEC1 N3-8) — `security.client_key` counts IPv6 per /64. |
| N3-I20 | No `read_body` timeout in Caddy; no per-user cap on authenticated sockets; `signal` frames have no budget. | Open (DO4 / server owner). By reading the code only. |
| N3-I21 | server.yml does not run on a `deploy/**`-only change. | Open (DO3). Strict xfail. |
| N3-I22 | A rolling upgrade without Redis runs two processes for a few seconds: rate limits restart from zero, and two 1500m containers on a 4 GB VPS can OOM. | Open (documentation). |
| N3-I24 | Medium→Low | docs/RUNBOOK.md §6 "Key compromise": the server-compromise row says "no server key opens a chat". But a hostile server can certify its own device key or list extra devices (N3-C1, C2, C5), so after an intrusion users must be told to check Linked devices and re-verify contacts in person. There is also no row for Caddy's TLS key and ACME account (the caddy-data volume): revoke and re-issue. Minor: a SECRET_KEY rotation also ends pending identity recoveries and /admin sessions. | Open (DO4). Strict xfail. |
| N3-I23 | `START-SERVER.bat` binds uvicorn to `0.0.0.0` (plain HTTP to the LAN); `SETUP.bat` downloads cloudflared "latest" with no checksum. | Open (server owner). |
| — | Grafana: if `setup.sh` is skipped, `GRAFANA_ADMIN_PASSWORD` is empty and Grafana falls back to admin/admin (loopback only). | Open (DO4: `${GRAFANA_ADMIN_PASSWORD:?}`). |

### Checked and sound (SEC5)
- **Ports:** only Caddy publishes; the monitoring UIs listen on 127.0.0.1; PostgreSQL and Redis are on an internal
  network, behind SCRAM or a password.
- **Images and repository:** no secret in the image (allow-list `COPY` plus `.dockerignore`), in the tracked tree or
  in any of the 94 commits.
- **make_env.py:** `O_EXCL`, mode 0600, prints no secret, refuses to overwrite. upgrade.sh keeps `.env` at 0600.
- **Logs:** Caddy drops the request from error logs; there is no access log anywhere.
- **Forwarding headers:** `FORWARDED_ALLOW_IPS` is Caddy's address only; no `trusted_proxies`.
- **/metrics:** needs a token, and Caddy answers 404 for it.
- **GitHub Actions:**
  - every action is pinned to a 40-hex SHA;
  - no `pull_request_target`, `workflow_run` or `issue_comment` triggers;
  - `contents: read` everywhere;
  - secrets only in jobs gated on `workflow_dispatch`;
  - no artifact downloads;
  - no `${{ github.event… }}` inside `run:`;
  - caches from fork PRs are scoped to the PR ref.
- **Caddy CVE-2026-77281** (fixed in 2.11.4) needs `{http.request.body}`, a rewrite with `?`, or `file_server hide`.
  This Caddyfile uses none of them.

## Server (SEC1)

Method: live attacks against a throwaway server, a test for each finding, then the fix, then the attack scripts run
again. Tests: `server/tests/test_sec_n3_server.py`, `test_sec_n3_bodyguard.py`. Also re-checked tonight and still
holding: the IDOR sweep over ~40 endpoints that take an id, mass assignment, view-once after "opened", JWT
algorithm pinning, /admin CSRF and session revocation, the link resolver's SSRF rules.

| ID | Sev. | Finding | Status |
|---|---|---|---|
| N3-1 | Med–High | A linked browser could approve further device links, and the second device outlived revoking the first. | **Fixed** — only a phone may approve (403). |
| N3-2 | Medium | JSON nested 5,000 deep (10 KB, no sign-in, no rate limit on `/link/status`) gave a 500 plus a ~2,500-line traceback per request. | **Fixed** — iterative scan, 32 levels max → 422. |
| N3-3 | Medium | Someone removed from a community group could re-join it with one tap. | **Fixed** — the removal is remembered (interim `meta` rows; a proper table is requested). |
| N3-4 | Medium | Someone removed from a community could still read and post in all its groups. | **Fixed** — removal cascades to its groups. |
| N3-15 | Medium | One SIM could hold two accounts via a trunk 0 (`+91 0…`): ban, block and limit evasion. | **Fixed** — trunk 0 dropped for listed countries. |
| N3-5 | Low–Med | Bidi and invisible characters in names, bios, group and device names (look-alike names). | **Fixed** — cleaned; a name with nothing visible → 422. |
| N3-8 | Low–Med | Per-address limits counted single IPv6 addresses (same as N3-I19). | **Fixed** — /64. Open: the pending-socket cap in ws.py should use `client_key` too (DO2). |
| N3-11 | Low–Med | A non-ASCII code to the review number gave a 500 (other numbers 400): an oracle that finds the review account. | **Fixed** — bytes compare. |
| N3-12 | Low–Med | A device-less sign-in token lived 30 days (N2-V2's second half). | **Fixed** — 24 h. |
| N3-6 | Low | The profile website accepted `javascript:`, `data:`, `hey://` and `file:`. | **Fixed** — http(s) or a bare host only. |
| N3-7 | Low | Sign-in codes compared with `!=` (first-audit L4). | **Fixed** — constant time. |
| N3-9 | Low | /admin login ran PBKDF2 on the event loop (froze every socket). | **Fixed** — thread pool. |
| N3-10 | Low | A promoted admin could remove the group's creator. | **Fixed** — 400. |
| N3-13 | Low | RLO in attachment file names (`invoice‮fdp.exe`). | **Fixed** — cleaned. |
| N3-14 | Low | Staff-looking usernames (`hey.support`, `a.d.m.i.n`) were free. | **Fixed** — reserved. |
| — | Medium | Block evasion: the blocked person deletes the account and signs up again on the same number. | **Open** — needs a retention decision (keyed hash of the phone) and privacy-policy wording. |
| — | Low–Med | No registration lock: whoever gets the SMS code can take the identity. | **Open** — product decision. |
| — | Low | No per-account limit on message volume or storage; any community member can create groups in it; a linked browser can sign out all devices or delete the account; the `/auth/start` intent oracle (bounded per /64); view-once is client-enforced (by design). | **Open.** |
| — | Info | `RedactSecrets` blanks `record.args`, so uvicorn's access formatter crashes on every redacted line (log noise, nothing leaks). | **Open** (errors.py owner). |

## Protocol against a hostile server (SEC2)

Review only. `server/tools/crypto_n3_attacks.py` plays the hostile operator in front of an honest server, and the
phones in it follow the Android and iOS rules line by line. Each scenario runs twice: under today's rules it shows
EXPLOITED, under the proposed rules BLOCKED. `server/tests/test_crypto_n3_attacks.py` runs the same scenarios
in-process (25 passed, 1 xfailed, on both databases). Android and iOS behave the same on every item.

| ID | Sev. | Finding | Status |
|---|---|---|---|
| N3-C1 | High | Linking a browser certifies whatever key the server returns in `/link/approve`. The QR does not bind the browser's key, so the server reads Alice's chats and writes as her; contacts' lines stay sealed and nobody is alerted. | **Open.** Fix: put `#H20("HeyLink/v1"‖web.sign_pk)` in the QR and check it before certifying; ask "Link {name}?" (Android, iOS, web client). |
| N3-C2 | High | "Confirm" on a device row the server lists can certify a key into the phone's own slot (`device_id == user id`). One tap; Bob sees no key change. | **Open.** Fix: refuse own id and `kind=phone`; confirming requires scanning the browser's QR. |
| N3-C3 | High | Previous identity keys open messages forever, even after an in-person seal, so a key planted once keeps working. | **Open.** Fix: record `retiredAt` per previous key, accept a previous-key message only if its sealed `sent_at` is earlier, and clear `previous` on `markVerified`. |
| N3-C4 | Medium | When a verified line's key changes, the message being sent is sealed to the new key. | **Open.** Fix: hold the line until the user taps "Accept new key". |
| N3-C5 | Medium | Removing a browser is enforced only by the server: certs never expire, and contacts keep encrypting to the removed device. | **Open.** Fixes: client side, remember removed devices (closes your own side only); protocol v2, a device list signed by the phone; server, clear `cert` on revoke (`test_removed_device_loses_its_cert`, strict xfail). |
| N3-C10 | Medium | The N2-M5 hidden-member fix can be bypassed by a "flash" member who is in one `/members` answer only. | **Open.** Fix: hold a send to someone new and show "X was added"; signed membership for the full fix. |
| N3-C6 | Low | A message with no sealed context can still be moved between chats. | **Open.** Fix: require `to`/`g` now (pre-launch flag day; PROTOCOL.md §2.1). |
| N3-C7 | Low | Replays come back after "Clear chat", outside the loaded page, and for view-once. | **Open.** Fix: a persistent seen-set of `from_dev|n`. |
| N3-C9 | Low | The exact plaintext length is visible to the server. | **Open.** Fix: pad to size buckets (`"p"` field). |
| — | Low | Prekey rollback is accepted; group `system` lines are free text from the server; the disappearing timer and delete-for-everyone are enforced only by the server; KCI (by design); QR-jacking of `link/start`. | **Open** (by reading the code). |
| — | High (disclosed) | **Call signalling MITM.** SDP and DTLS fingerprints are relayed unauthenticated, so the server can sit in the middle of call media (also SEC3 and SEC4). | **Open**, protocol work. Already disclosed ("no safety number for calls"). Fix: seal offer and answer, or sign `a=fingerprint` with the identity key. |

Checked and sound: nonces and ephemeral keys are fresh per envelope (libsodium); the AD binds both devices; a
spoofed sender fails; re-filing a message that has a context fails; the attachment hash is checked before
decrypting; cert and prekey signatures use separate domains; there is no plaintext downgrade; the test vectors are
unchanged.

## Android app (SEC3)

All fixes are in the Android working tree. 207 JVM unit tests pass (26 new: `PinVaultTest`, `SecurityN3Test`).
`HeyViewModel.kt`, `MainActivity.kt` and the notification classes have **not been compiled yet: CI is their first
build**, so treat these as fixed pending a green CI run.

| ID | Sev. | Finding | Status |
|---|---|---|---|
| N3-A1 | Medium | The PIN salt, hash and miss counter were in plain prefs: a copy of the app folder brute-forced the PIN in seconds, and editing the file reset the miss counter (N2-L4). | **Fixed** — EncryptedSharedPreferences backed by Keystore (`PinVault`), moved on first start, fails closed. |
| N3-A2 | Medium | A fingerprint enrolled later by a thief (who knows the screen PIN) opened Hey. | **Fixed** — `BiometricKey` (invalidated by new enrolment); the PIN is needed once. |
| N3-A3 | Low–Med | Other apps could drive the exported MainActivity with `decline_call` / `open_chat` extras. | **Fixed** — per-install secret in every Hey PendingIntent (`Tap.PROOF`). |
| N3-A4 | Low–Med | Confused deputy: an answer to the implicit CROP intent could make Hey upload its own decrypted files. | **Fixed** — `UriGuard` accepts only another app's `content://`. UI request: drop the implicit CROP. |
| N3-A5 | Low–Med | The session token was in plain prefs. | **Fixed** — `SessionVault` (encrypted). |
| N3-A6 | Low | The relock timer was defeated by setting the clock back. | **Fixed** — monotonic clock. |
| N3-A7 | Low | Decrypted media survived sign-out; lock-screen notifications showed names; the clipboard was not marked sensitive. | **Fixed** (the clipboard helper still has to be adopted by the UI). |
| — | Medium | ICE exposes your IP to callers; stream-webrtc-android 1.3.10 is on Chromium M125 (2024). | **Open** (evaluate relay-only for unverified callers; evaluate the LiveKit WebRTC build). |
| — | Low | libsodium 1.0.20 CVE-2025-69277 (function not reachable); security-crypto alpha06; FLAG_SECURE gaps (group info, calls, ID camera); tapjacking on API ≤ 30; task affinity on API ≤ 28; FCM call push carries the caller's name; minify off. | **Open** (requests in SEC3's report). |

## iPhone app (SEC4)

All fixes are in the iOS working tree. The Linux harness type-checks 52 files and runs 128 tests with 0 failures
(13 new in `SecurityNight3Tests`). The KeyStore bug was reproduced against HEAD (5 failures there). Face ID
enrolment state, `UIPasteboard` and file protection are stubbed on Linux, so they are confirmed only by a real
Xcode CI run.

| ID | Sev. | Finding | Status |
|---|---|---|---|
| N3-i1 | High | A Face ID enrolment added by a thief opened Hey. | **Fixed** — `evaluatedPolicyDomainState` must match the state recorded at the last PIN entry. |
| N3-i2 | Medium | Setting the clock back kept Hey unlocked. | **Fixed** — max(wall clock, uptime); a reboot locks. |
| N3-i3 | Medium | The lock was decided late on return: one frame of chats showed, and a link could reach an unlocked model. | **Fixed** — decided on `willEnterForeground`. |
| N3-i4 | Medium | Decrypted media was protected only "until first unlock" (exposed to AFU extraction). | **Fixed** — `completeUnlessOpen`, existing copies migrated. |
| N3-i5 | Medium | Disappearing media stayed on disk if it expired while the app was closed. | **Fixed** — expiry index, swept at launch and foreground. |
| N3-i6 | Medium | Changing the server sent the bearer token to the typed address before checking it. | **Fixed** — tokenless `health(at:)` check. UI request: ask for the PIN first. |
| N3-i7 | Medium | A KeyStore started before first unlock flagged nothing, and could overwrite the real TOFU table. | **Fixed** — no learning or writes until the Keychain is read. Still open: SEC2's request that `accept()` return no devices while the Keychain is not yet read. |
| N3-i8 | Low | Release builds accepted http:// servers; an `idx()` race; crash-left temp files; clipboard. | **Fixed** (the clipboard helper still has to be adopted by the UI). |
| — | Medium | The app PIN is SHA-256×5000 in an `AfterFirstUnlock` Keychain item, so an extracted item is brute-forced offline. | **Open** (Secure Enclave or memory-hard KDF, with Android parity). |
| — | Low | `hey://` custom scheme can be hijacked (needs universal links); ICE exposes your IP; picker temp files use the default protection class. | **Open.** |

## Not examined tonight
- The Hey for web source: it is not in the repository (N3-I11). Only the built bundle was read, for the CSP.
- A real Docker or Caddy run of the new deploy kit: no daemon here, and fetching a Caddy binary was refused by this
  machine's safety check. Run `deploy/check-config.sh` and README step 9's `caddy validate` on the first VPS.
- Real-device behaviour of the Android Keystore and BiometricPrompt changes and the iOS Face ID enrolment check:
  CI and a device test are the proof.
- Load testing of the WebSocket paths beyond reading the code (N3-I20; DO5 covered capacity, not abuse).

# Night 5 — 24 and 29 Dec

Scope: security, performance and scale testing by a team of agents on 24 Dec (stopped part-way), finished by one
reviewer on 29 Dec. Everything listed as fixed has a test that failed before the fix and passes after it, and the
whole server suite passes on SQLite and on PostgreSQL 16 (1,989 and 1,991 tests). Android: 336 unit tests pass
here; the rest of the Android app and all of the iPhone app are compiled by CI only (no Android SDK, no Swift
compiler on the machine this was written on). `docs/ROUTES.md` is new: all 135 routes, who may call each, and what
the wrong person gets.

## Fixed on the server

| Id | Was | Now | Test |
|---|---|---|---|
| N5-A8-1..6 (High) | Every sign-in code is a paid SMS and asking needs no account. One address could ask for 240 an hour, a botnet had no limit, any country. | Caps per address, IPv6 /48, number, block of 1,000 numbers, country and whole server; a country allow-list; the server-wide budgets are counted in the database so a restart gives no fresh allowance (`app/smsguard.py`, RUNBOOK "The SMS bill"). | `test_sec_n5_a8_sms_cost.py` |
| N5-A3-1 (High) | One socket that never reads held every sender to that account for ever: a contact's send never answered, the contact's own socket went deaf, the sweeper stopped for everyone. | One event waits at most 5 s on one socket; the socket is then cut off and closed in the background (`app/realtime.py`). | `test_sec_n5_a3_ws_slow_reader.py` |
| N5-B1-1 (High) | A device could register a prekey or signing key the apps refuse (small-order point, key with no X25519 form), or roll a prekey id back through a change of identity. Nobody could then seal to it, so every send to that account and to each of its groups failed. | The server refuses what the apps refuse; a replaced key's highest prekey id is remembered (`prekey_marks`). | `test_crypto_n5_b1_server_rules.py` |
| N5-B1-2 | Keys were compared as text, and base64 has several spellings of the same bytes: a phone's own key respelled counted as a new identity. | One spelling only (canonical base64url) for keys, signatures, nonces and ciphertexts; a ciphertext must be longer than its tag. | same |
| N5-A1-1 | A device-less sign-in token could approve a browser link and buy a 30-day self-renewing session. | Only the phone's own device token approves. | `test_sec_n5_a1_signin_sessions.py` |
| N5-A1-2 | Digits in other scripts made many spellings of one number (separate limits, separate accounts). | Folded to 0-9; `/auth/verify` checks the number like `/auth/start`. | same |
| N5-A1-3, -7 | Unlimited linked devices; link requests never deleted. | 5 linked devices; old link requests are purged. "Sign out everywhere" now revokes linked browsers too. | same |
| N5-A1-5, -6 | A failed SMS quoted Twilio's error (service id, account state) to any caller; the blocking Twilio call froze the whole server while it waited. | One sentence; Twilio runs on its own small thread pool, "busy" is a 503. | same |
| N5-A4-1 | A group photo was a free, uncounted 10 MB file and groups are unlimited; replaced photos kept their rows; two uploads at once leaked a file for ever. | Counted against the account, limited per account, swapped with one conditional UPDATE (`app/photos.py`). | `test_sec_n5_a4_photos.py` |
| N5-A4-2 | Profile and group photos kept EXIF (GPS position, camera, time), XMP and anything glued on after the image. | Stripped without decoding; only orientation is kept. A header claiming more than 40 megapixels is refused. | same |
| N5-A4-3 | Someone you blocked could no longer open your profile but still got your photo. | 404, the profile's own rule. | same |
| N5-A5 | A 17 KB PNG claiming 12,000 x 12,000 cost 690 MB per call in the face check. Guidance frames needed no consent, had no real limit, and could fill the two worker slots everyone's checks share. | Header check before decoding (JPEG, PNG, WebP, at most 25 MP); consent first; 40 sessions and 1,800 frames per account per 10 minutes; 2 frames of one account at a time. | `test_sec_n5_a5_verify_images.py`, `test_sec_n5_a5_verify_guidance.py` |
| N5-A6-1 | The service worker could store the operator's `/admin` page. | `/admin` and `/legal` are never stored. | `test_sec_n5_a6_service_worker.py` |
| N5-A6-2 | A form value that is not text (`charset=unicode_escape`) crashed `/admin/login` with a 500 before the limiter counted it. | A wrong value like any other. `/admin` also sends same-origin opener and resource policies. | `test_sec_n5_a6_admin.py` |
| N5-A9-1 (closes N3-I9) | `upgrade.sh` built whatever was on `main` as root. | `RELEASE_SIGNING_KEYS` and `upgrade.sh --pull` build only signed code (deploy/README "Signed upgrades"). | `test_infra_n5_a9_signed_upgrade.py` |
| N5-B8-1 | The browser security headers came from the proxy only; served any other way the web client had none, and no `/api` answer said "do not store". | The app sets them itself (`app/webheaders.py`) and never replaces what a route set. | `test_sec_n5_b8_web_headers.py` |
| N5-B9-1..4 | In a community group, people on either side of a block could be added; the last admin could be dismissed; a creator who had left and come back could never be removed; a new member could list every earlier message's metadata and fetch earlier sealed files. | Each refused; a member's view starts when they joined. | `test_sec_n5_b9_groups.py` |
| A2 | The recipient of a scheduled message that was not delivered yet got 200 on unpinning it, which told them it existed. | 404. | `test_sec_n5_a2_routes.py` |
| C1 | One query per member, per group in a community, per person added; the member list read three times per group send. | A fixed number of queries whatever the size (the member list: 6 statements, where a group of 250 took 254). | `test_perf_n5_c1_queries.py` |

## Fixed in the Android app

| Id | Was | Now |
|---|---|---|
| N5-B2-1 (High) | A key bundle answered under ANOTHER user id was used for the person asked for. A hostile server could read a verified line, write into it, or add itself as a reader, with no alert. | The answer must be about the user asked for, or nothing in it is used (`BundleOwner`). The attack is run end to end in `server/tests/test_crypto_n5_b2_bundle_owner.py`. |
| N5-B2-2 | A replayed envelope with its nonce respelled opened as a new message. | The replay ledger keys on the nonce bytes. |
| N5-B3-2 | A file named "Invoice.pdf" could open as an app to install or a web page, and hidden right-to-left marks could disguise a name. | Shown without hidden characters; opened as what its name says (`media/ReceivedFile.kt`). |
| N5-B3-4 | A call id from the server could turn a "New message" notification into "Answer" for that call. | Each kind of notification tap has its own intent action. |
| N5-B3-1, -5 | A backslash in a link hid the real site name; a caller name from the server reached the notification unchanged (any length, line breaks, direction marks). | Flagged; cleaned to one visible line of 60 characters. |
| N5-B4-1, -2 | After a restart the wrong-PIN wait stood still (possibly for days); a view-once photo could be drawn on a stale camera check after coming back from Home. | The wait runs from the boot; a pass counts for 2 seconds and never across leaving the app. |
| G8 | The encrypted key store was deleted after ONE failure to open it, whatever the reason: a busy Keystore cost the identity key. | Three tries first. (Still deleted if all three fail; see open items.) |

## Changed in the iPhone app (NOT compiled yet: CI is the first build)

N5-B5-1 bundle owner check (as Android N5-B2-1), N5-B5-2 replay ledger keyed on nonce bytes, N5-B5-3 a prekey id
outside 32 bits never verifies, N5-B6-1 Swift packages pinned by commit (both commits checked against their tags),
N5-B6-3 nothing written to the system log in a release build, N5-B6-4 the invite code is copied through
SecureClipboard, N5-B6-5 the https gate also guards the sign-in step.

## Still open

- **N5-BL-1 (High).** Hey for web prints no key hash in its link QR, both phones accept that, so a hostile server
  can swap the browser's key while it is being linked. The phones' rule is written and switched off
  (`LinkRules.REQUIRE_BINDING`, `bindingRequired`): it can only be switched on in the release in which the web client
  prints the hash, and the web client's source is not in this repository.
- **Group membership is not signed.** The server keeps the member list, so a hostile server can add a member of its
  own to a group; apps show the member list, nothing more. A protocol change, not started.
- **iPhone app lock (B7), held back.** A stronger PIN check value (Argon2id), a clock that counts while the phone
  sleeps, and removing the way a newly added face could be trusted without the PIN were written but did not compile
  as left (a caller still used a removed function). Not in the repository.
- **N5-B6-2 (iPhone).** After sign-out or an emergency wipe, Hey's delivered notifications and badge stay in
  Notification Centre. Marked as an expected failure in `test_sec_n5_b6_ios_surface.py`.
- **iPhone parity with Android N5-B3-2, -4, -5** (file names and types, notification taps, caller names) was not
  examined.
- **Android key store (G8), second half.** When all three tries fail the store is still deleted. Telling a lost key
  from a passing error, and keeping the file in the second case, needs a state the screens can show and a phone to
  test on.
- **More than one server process.** The per-address SMS caps and the face-guidance limits are per process unless
  `REDIS_URL` is set; the per-account "two frames at a time" is always per process. The database-backed SMS budgets
  hold across processes.
- **Not done on night 5:** the load and scale tests (team D), and most of the app and deployment review (teams C
  and E, part). The capacity figures in docs/CAPACITY.md are still those of night 3.

