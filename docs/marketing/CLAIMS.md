# Claim register

Every factual assertion made anywhere in `docs/marketing/` with the file it was checked against. This
exists because on a privacy product one overclaim found by one journalist is the whole brand, and because
copy drifts away from code silently.

**How to use it.** Before any launch post, store listing or press reply, check the claim against the
source named here. If the source has changed, the copy is wrong and the code wins — fix the copy, do not
argue with the code.

Checked at version 8.0 on 18 December 2026, against the repository at `/home/claude/heyapp`.

**One caveat on timing.** Nine other agents were working in this repository while this was written. The
legal pages (`server/app/routers/legal.py`) were rewritten by another agent mid-way through — the declared
privacy and terms versions moved from `2026-12-16` to `2026-12-18`. Every claim in this register that was
sourced to those pages was **re-checked against the rewritten text afterwards and all of them still hold**;
two are now stronger, because the 7-day review retention and the 128-number face template are named
constants (`REVIEW_DAYS`, `TEMPLATE_NUMBERS`) rather than numbers typed into prose. Re-check this register
after the push settles, because the server was still moving when it was written.

**20 Dec 2026 re-check:** the counts in this register and in `landing.html`, `FAQ.md`, `POSITIONING.md` were
updated, the keyed-fingerprint sentence now carries its "without the key" qualifier, the landing page's meta
description no longer implies an ID is required, and the Android server-address and "never compiled" statements were
corrected. Full audit: [`../trust/CLAIMS-CHECK.md`](../trust/CLAIMS-CHECK.md).

---

## Verified by running something

| Claim | How it was checked | Result |
|---|---|---|
| "More than 900 server tests" *(was "750", 18 Dec)* | GitHub Actions `server.yml`, 20 Dec (`docs/STATUS.md`: "901 tests, green on SQLite and PostgreSQL 16") | **901 passed** on both databases. Android: 136 `@Test` in `android/app/src/test`; iPhone: 104 `func test` in `ios/HeyTests` (counted 20 Dec) — copy says "over 130" / "over 100" |
| "Android, iPhone and server assert byte-identical protocol vectors" | `./tools/check-vectors.sh` | **All three copies identical** (`8b5d2d1f1c75…`) |
| Android pure-logic checks pass | `/home/claude/kc/run-pure.sh` | **ALL PURE CHECKS PASSED** |
| Android crypto sources type-check | `/home/claude/kc/run-crypto.sh` | `HeyCrypto.kt` + shared protocol-vector checks type-check |

---

## Verified by reading the code

| Claim | Source |
|---|---|
| The app prints the server's stored row for a message, with `"text": null` | `android/app/src/main/java/co/peacehaven/hey/HeyViewModel.kt` — `serverView()`; field order in the landing page's sample matches it exactly. iOS equivalent: `ios/Hey/App/AppModel.swift`. |
| "What the server sees" exists on both phone apps | `android/.../ui/screens/Chat.kt`, `ios/Hey/UI/Screens/Chat/Bubbles.swift` |
| "What the server holds for this line" exists on both | `android/.../ui/screens/Line.kt`, `ios/Hey/UI/Screens/People/LineAndCode.swift` |
| The send endpoint has no text field; a message carrying one is rejected with 422 | `server/tests/test_e2ee.py` — `assert post(full, text="plaintext").status_code == 422  # text is gone` |
| One sealed envelope per receiving device; each device is handed only its own | `server/tests/test_e2ee.py::test_envelope_set_is_checked_and_each_device_gets_its_own`; `server/app/models.py` — `Envelope` |
| `Message.text` is always NULL since v5 | `server/app/models.py` — `text: Mapped[str \| None] … # always NULL since v5` |
| The server knows sender, recipient, kind, time, size, device, read/opened/deleted | `server/app/models.py` — `Message`; `server/app/routers/legal.py` privacy page |
| **The Android app asks for no contacts permission** | `android/app/src/main/AndroidManifest.xml` — no `READ_CONTACTS`; grep of the manifest returns nothing |
| "Hey never uploads your phone's contacts" | `server/app/routers/legal.py`, privacy page |
| Phone numbers are never searchable or shown to others | `server/app/routers/people.py` — `search_people()` queries name, username, headline, company, title only; docstring: *"Phone numbers are never searchable or shown."* `models.py`: `phone … # never shown to others` |
| A release Android build is HTTPS-only and ignores user-installed certificate authorities | `android/app/src/main/res/xml/network_security_config.xml` — `cleartextTrafficPermitted="false"`, `<certificates src="system" />` |
| Android disables cloud backup of its own data | `android/app/src/main/AndroidManifest.xml` — `android:allowBackup="false"`, with the reasoning in a comment |
| "No backups. Your keys never leave this phone." | `ios/Hey/UI/Screens/Settings/SettingsScreens.swift`; `android/.../ui/screens/Line.kt` |
| Pair alias `PAIR-XXXX-XXXX-XXXX-XXXX`, computed on both devices, never produced by the server | `docs/PROTOCOL.md` §1.3 |
| TOFU key-change alert: *"{Name}'s line was re-issued — verify it again"*, shown before the new key is used | `docs/PROTOCOL.md` §1.3 |
| Verified state is per device and never on the server | `docs/PROTOCOL.md` §1.3 |
| Fresh ephemeral key per envelope; prekeys rotate weekly, previous kept 14 days; **no double ratchet in v1** | `docs/PROTOCOL.md` §2, §4.3 |
| Group admin/system messages are unencrypted plaintext | `docs/PROTOCOL.md` §3 |
| No history is sent to a newly linked browser | `docs/PROTOCOL.md` §4.2 |
| Health endpoint reports `e2ee: true` | `server/app/main.py` |
| Disappearing messages: 5 minutes to 7 days | `server/app/schemas.py` — `Literal[0, 300, 3600, 86400, 604800]` |
| Verification is optional; "Verify later" on both steps; unverified accounts work fully with no badge | `server/app/routers/legal.py` (privacy page and terms); `ios/Hey/App/AppModel.swift`; no endpoint gates on `User.verified` — it is a display flag only (grep of `app/` for `.verified` returns schema and display use only) |
| Consent for verification is separate from the terms, versioned `2026-11`, recorded before any upload | `server/app/routers/verify.py` — `CONSENT_VERSION`; `server/app/models.py` comment on `terms_accepted_version` |
| Face and ID checks run on the Hey server with self-hosted models; nothing is sent to another company | `docs/VERIFICATION.md` §0 opening and §2 (model table, licences, sizes) |
| Camera frames are never stored | `docs/VERIFICATION.md` §1 |
| ID photos deleted when the check answers; kept encrypted at most 7 days only under manual review | `server/app/verify/store.py` — `REVIEW_DAYS = 7`, mirrored as a named constant in `server/app/routers/legal.py:52`; `docs/VERIFICATION.md` §6 |
| A face template is 128 numbers, not a photograph | `server/app/routers/legal.py` — `TEMPLATE_NUMBERS = 128`, sourced to `app/verify/face.py` (SFace embedding) |
| Full document numbers are never stored — at most the last 4 characters plus an HMAC-SHA256 keyed fingerprint | `docs/VERIFICATION.md` §6, §0b |
| Aadhaar: offline verification only, no UIDAI contact, no e-KYC, number never stored | `docs/VERIFICATION.md` §6; privacy page |
| Face template encrypted (XChaCha20-Poly1305) with a key kept apart from the database | `docs/VERIFICATION.md` §6; privacy page, "What we keep" |
| Verification data deleted on account deletion, on request, and automatically 3 years after last seen | `docs/VERIFICATION.md` §6 |
| Cross-account face comparison is only for duplicate accounts, flags for human review, blocks nobody | `docs/VERIFICATION.md` §0c, §3 (`SAME_FACE` 0.60) |
| **The badge means "someone who can produce live-looking video of this face and a photo of this ID", not more** | `docs/VERIFICATION.md` §5, verbatim |
| **No Play Integrity / App Attest; camera injection is not stopped server-side** | `docs/VERIFICATION.md` §5 ("Camera injection") and §7 step 4 |
| Accuracy figures come from LFW research photos and documents drawn in-house, not real users | `docs/VERIFICATION.md` §0, paragraph 2 ("Read this first"), verbatim |
| Identity recovery deletes the other account on a biometric match, irreversibly, after typing DELETE | `docs/VERIFICATION.md` §0f, §0g, §5a; privacy page `#recovery` |
| A message notification says only "Hey — New message", with no text and no sender | `server/app/push.py`, `server/app/fcm.py` — `MESSAGE_ALERT` |
| View-once camera/screenshot check runs on the viewer's own phone; only a flag is sent | `server/app/routers/legal.py` privacy page `#viewonce`; `android/.../ui/Camera.kt` (FLAG_SECURE) |
| Reporting is the only route by which the operator ever sees message text, and only what the reporter discloses | privacy page `#reports`; terms, "Zero tolerance" |
| Account deletion removes the listed data; reports and the operator audit trail survive | privacy page, "How long we keep it" |
| Database backups kept up to `BACKUP_DAYS` (default 14) and contain the same unreadable envelopes | `server/app/config.py`; privacy page |
| Server logs record IP address, time and address requested; no message content | privacy page |
| STUN/TURN sees your IP; by default a public Google STUN service; the person you call learns your IP | privacy page, "Who else receives data" |
| 13+ minimum, date of birth self-declared and private | `server/app/models.py` — `dob`; privacy page, "Younger people" |
| **A Hey server is an island; the Android app asks for a server address; no federation** | `android/.../ui/screens/SignIn.kt`; `android/PLAYSTORE.md` §2 — *"Hey connects to a Hey server that you run."*; `android/.../net/Address.kt` |
| The iOS App Store build must have a built-in address | `ios/APPSTORE.md` — *"The App Store build must not ask for a server address."* |
| `DEMO_OTP=true` is an authentication bypass and `READY-CHECK.bat` refuses to pass while it is on | `README.md`, "Start here" |
| Neither app has ever been compiled; the first real build is still ahead | `docs/TEAM-BRIEF.md`, hard constraints |
| Open blockers: Apple Developer account, permanent HTTPS domain, Twilio SMS compliance, legal review | `README.md`, "Status" |
| 60 Android JVM tests, 38 iOS tests | `README.md`, `docs/TEAM-BRIEF.md` — **stated, not run here** (see below) |

---

## Cross-checked against `docs/trust/` (written in parallel by another agent on this push)

These three documents appeared after most of the copy was drafted. Every claim in `docs/marketing/` was
re-checked against them and none contradicted. Four facts they surfaced were folded into the copy:

| Fact | Where it came from | Where it now appears |
|---|---|---|
| **Cloudflare terminates TLS** in the documented deployment, so it sees the metadata and sees your phone number during sign-in | `docs/trust/WHAT-WE-CANNOT-SEE.md` §12, from `docs/DEPLOY.md` | `FAQ.md`, "Two third parties worth naming"; `landing.html`, "Read the full inventory" |
| **Message length is visible; there is no padding in v1** | same §12 | `FAQ.md`, metadata list |
| **Production runs with access logging off**; the laptop launcher does write one, and some paths contain user ids | same §12, from `docs/DEPLOY.md` and `server/START-SERVER.bat` | `FAQ.md`, metadata list — replaces the looser "like any web server" wording |
| **The audit trail records your own IP for an identity recovery**, and has no deletion schedule | same §12, from `app/models.py` `AdminAudit.actor_ip` | `FAQ.md`, "said before anyone finds it" |
| **Location never reaches the server** — no latitude/longitude field exists in the API; the place lock compares on the phone | `docs/trust/WHAT-WE-CANNOT-SEE.md` §10 | `landing.html`, "Look at the permissions before you install" |
| Message notifications also carry a scrambled per-chat code and an unread count; **call** notifications carry the caller's name and account id | same §12, from `app/push.py`, `app/fcm.py` | `FAQ.md`, "Notifications" |

`docs/trust/VERIFY-IT-YOURSELF.md` is now the page the landing page and the FAQ point sceptics at, because
it is a better artefact than any marketing copy: four layers from a ten-second check to what an independent
auditor would need.

---

## Not verified, and said so

Nothing in the marketing copy depends on these, but they are the gaps in this register.

- **The 60 Android JVM tests and the 38 iOS tests were not run.** There is no Android SDK, no Xcode and no
  device in this workspace. The numbers come from `README.md` and `docs/TEAM-BRIEF.md`. The copy only ever
  states them as test counts, never as evidence that the shipped apps work — which, per the README, the JVM
  tests could not show in any case, because they use desktop libsodium.
- **No app was built or run.** Every claim about in-app behaviour above was read from source, not observed.
- **No accuracy claim about the identity check is repeated as a number anywhere in the copy**, deliberately.
  `VERIFICATION.md` says its own figures are not the accuracy real users will see, so quoting them in
  marketing would be an overclaim even though the figures are real measurements.
- **The landing page's sample JSON is synthetic.** The field order, the key names and `"text": null` are
  taken from `serverView()`; the identifiers and base64 values are randomly generated for the page and the
  page says it is a sample. No real user's record is shown.

---

## Things wanted and not said, because the code does not support them

Kept here so nobody reaches for them later.

| Wanted | Why it was not said |
|---|---|
| "Open source" | There is no `LICENSE` file in the repository. The source is public and readable; that is a different statement and it is the one used everywhere. |
| "Audited" / "reviewed by security researchers" | Nobody has audited it. |
| "Your messages can never be read by anyone" | True of the server, not of the endpoints. A phone in someone else's hands reads everything, and a reporter can disclose messages. |
| "We can't see anything" | Explicitly forbidden. The metadata list is real and is printed on the landing page in full. |
| "Forward secrecy" without qualification | There is no double ratchet; a stolen prekey opens up to two weeks. Always qualified. |
| "Verified means a real human sent this" | Camera injection is unmitigated. The ceiling from `VERIFICATION.md` §5 is quoted instead. |
| "Nobody can screenshot a view-once photo" | The product's own privacy page calls it *"a courtesy, not a guarantee"*. |
| "Metadata-minimal" / "we know less than Signal" | False. Signal knows less. Said plainly in both directions. |
| "Works with your existing contacts" | It does not, by design — there is no address-book upload, and there is no federation either. |
| Any user count, growth figure, testimonial, press mention or endorsement | None exist. None invented. |
| A named founder, company or jurisdiction | `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL` and `LEGAL_JURISDICTION` are unset placeholders in the code. Left as visible bracketed blanks rather than invented. |
