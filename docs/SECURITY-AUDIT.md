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
