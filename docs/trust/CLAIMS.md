# Claims register

Every privacy or security claim Hey intends to make in public, marked:

- ✅ **VERIFIED** — supported by code we read, with the location. Say it as written.
- ⚠️ **QUALIFIED** — true, but not as written. The qualifier is not optional; it is part of the claim.
- ⛔ **DO NOT MAKE** — not supported, not supportable, or supportable only after a fix that has not happened.

**This register is the source of truth for the store listings, the website, the App Store and Play Store privacy
answers, and the legal pages.** If a claim is not in here, do not ship it — add it here first and check it.

Accuracy outranks persuasiveness. A claim that is 80% as exciting and 100% true is worth more than the reverse,
because the reverse has a cost that arrives later and all at once.

Everything below was checked against the code at version 8.0 on 18 December 2026, and **re-checked on 20 December
2026** — the re-check changed four entries (marked *20 Dec*). The claim-by-claim audit of every public text, with
file:line evidence, is [CLAIMS-CHECK.md](CLAIMS-CHECK.md). Re-check before each release.

---

## ✅ VERIFIED — say these

### Encryption

| Claim | Where it is verified |
|---|---|
| **"Your messages are end-to-end encrypted. The Hey server stores them only as sealed envelopes it cannot read."** | `app/models.py` `class Message` (`text` is `NULL` on every row since v5) and `class Envelope`. Keys derive from three DH operations using private keys that exist only on the two devices (`PROTOCOL.md §2`). |
| **"The server cannot accept a readable message even if a client tried to send one."** | `app/schemas.py:259` `MessageIn(Strict)`, `Strict` sets `{"extra": "forbid"}`. Confirmed directly: a body with a `text` field raises `extra_forbidden`. |
| **"Photos, files, voice notes and videos are encrypted on your device before upload. The server stores unidentified bytes."** | `app/routers/attachments.py:26` — every chat file is stored as `application/octet-stream`. The file key, nonce, hash, real name, MIME type and size travel inside the sealed message (`PROTOCOL.md §2.2`; Android `HeyViewModel.sendFile`, iOS `E2ee.swift`). |
| **"Your private keys are generated on your device and never leave it."** | Android: `crypto/KeyStore.kt:217`, `EncryptedSharedPreferences` under a Keystore master key. iOS: `Core/Crypto/Keychain.swift:35`, every item `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`. No endpoint accepts a private key. |
| **"Each of your devices has its own keys, and only devices your phone has signed can receive your messages."** | `app/e2ee.py` `check_cert` / `is_active` (server refuses a device without a valid certificate); `HeyCrypto.checkBundleDevice` on both clients refuses any bundle entry whose certificate does not verify against the account identity key. Tested in `server/tests/test_e2ee.py::test_link_certify_and_bundle`. |
| **"Signing a browser out from your phone stops its keys working at once."** | `app/routers/devices.py` revoke → `revoked_at` set; `active_devices` excludes it, so it is dropped from key bundles immediately and receives no further envelopes. |
| **"Files you receive are checked before they are opened: a tampered file is refused."** | `PROTOCOL.md §2.2`; receivers compare `H(blob)` against the hash inside the sealed message. Vector `file.hash` reproduces. |

### The pair alias — the differentiator

| Claim | Where it is verified |
|---|---|
| **"Both devices work the pair alias out on their own. The server never produces it and never sees it."** | Android `HeyCrypto.pairAlias` / `HeyViewModel.pairAlias`; iOS `HeyCrypto.pairAlias` / `AppModel.pairAlias`. Both take the two identity public keys the device already holds. No request asks the server for it. |
| **"If anyone had substituted a key, the two codes could not match."** | The alias is `H20("HeyPair/v1" ‖ min(pk) ‖ max(pk))`, first 10 bytes, base32 (`PROTOCOL.md §1.3`). Changing either key changes the input and therefore the output. |
| **"You can reproduce the pair alias yourself from the published specification."** | Done, independently, in Python with `hashlib.blake2b` and a base32 table, calling no Hey code: produces `PAIR-HWUO-LKGY-KMLC-NG3F`, matching `PROTOCOL-vectors.json`. Recipe is in [VERIFY-IT-YOURSELF.md](VERIFY-IT-YOURSELF.md). |
| **"Verification is stored on your device, never on our server."** | `KeyStore.markVerified` (Android) / the iOS and web equivalents write locally. No server column or endpoint records a verified line. |
| **"If someone's key ever changes, Hey tells you and removes the seal."** | `KeyStore.observe` returns `CHANGED`, sets `reissued = true` and clears `verified`; the chat shows "⟳ {Name}'s line was re-issued — verify again". *(See the qualifier under QUALIFIED — it warns, it does not block.)* |
| **"The published test vectors are byte-identical across all three platforms."** | `./tools/check-vectors.sh` — we ran it; all three copies identical, `md5 8b5d2d1f1c75…`. |

### What is not collected

| Claim | Where it is verified |
|---|---|
| **"No ads, no tracking, no analytics, no crash reporting."** *(20 Dec: "no third-party SDKs" removed)* | No analytics, Crashlytics, Sentry, Mixpanel, Amplitude or AppsFlyer dependency exists in `android/app/build.gradle.kts`, `ios/project.yml` or `server/requirements.txt`. **But the Android app now links Google's `firebase-messaging`** (`build.gradle.kts:193-194`) for push, started only when the build has Firebase values (`notify/HeyPush.kt`). So "no third-party SDKs" / "no Google code" is **false for Android** — do not say it. iOS: only `swift-sodium` and `WebRTC`. |
| **"Hey never uploads your address book."** | No contacts permission and no contact-upload endpoint. You find people by @username or invite code. |
| **"The server stores no location. Place locks never leave your phone."** | No latitude/longitude/coordinate field exists in `app/schemas.py` or `app/models.py`. Coordinates live in `EncryptedSharedPreferences` (Android `security/LocationLock.kt`) or the Keychain (iOS `LocalStores.swift`); the distance check runs on the device. |
| **"We never store your Aadhaar number or any other full document number."** | `app/verify/store.py` `fingerprint()` stores `HMAC-SHA256(VERIFY_KEY, "type\|country\|NUMBER")`; `VerifyState.id_number_masked` holds at most the last four characters. |
| **"The camera frames from the face check are never stored."** | `app/routers/verify.py` `face_enrol` — frames live in memory for the request and are dropped (`del frames`). Nothing is written to disk. |
| **"Your face template is encrypted with a key that is not in the database and not in database backups."** | `app/verify/store.py` — XChaCha20-Poly1305 under `VERIFY_KEY` from `.env`, with the user id as associated data. |
| **"Nothing about verification happens until you agree to a separate consent screen. Ticking the Terms box is not enough."** | `app/routers/verify.py` `_need_consent` gates every upload on `consent_version == CONSENT_VERSION`, which is recorded separately from `terms_accepted_version`. |
| **"Your date of birth is never shown to other people."** | `app/models.py:35`; returned only in `MeOut` (`app/services.py` `me_out`), in no schema anyone else receives. |
| **"Your phone number is never shown to other people and cannot be searched."** | Same: `phone` appears only in `MeOut`. People search matches name and @username. |
| **"Nothing is written to a viewer's account when a view-once photo is closed by a camera or a screenshot — no mark, no strike, no ban."** | `app/routers/messages.py` `flag_message` — it sets `Message.flag` and notifies the sender. No field on the viewer's account is touched. |
| **"A view-once photo's file is deleted from the server the moment it is opened."** | `mark_opened` sets `att.deleted` and calls `delete_blob`. |
| **"Deleting your account deletes your messages in both directions, your group messages, your files, your face template and your ID result."** | `app/account.py` `delete_account` — hard-deletes `Message` rows both ways, `GroupMessage` rows they sent, every envelope for their devices, every attachment they own or that was for them, and calls `verify.forget_user`. |
| **"You can withdraw verification consent and keep your account."** | `verify.forget_user(session, user_id, user)` clears both badges and deletes the template, the result, the consent record and any review images. |
| **"Your face template is deleted automatically if you stop using Hey, after three years, without anyone having to remember."** | `app/routers/verify.py` `RETENTION_DAYS = 3 * 365` and `purge`, run by the sweeper every 30 seconds. |
| **"ID photos held for a human review are deleted after seven days whether anyone has looked or not."** | `REVIEW_DAYS = 7`; `purge` deletes the sealed file and sets the check to "Review timed out — try again". |
| **"There are no cloud backups of your chats."** | Android `android:allowBackup="false"`; iOS Keychain items are `…ThisDeviceOnly`. **Always pair this with the cost — see QUALIFIED.** |
| **"The release Android app accepts only HTTPS, and trusts only the system certificate store — a certificate installed on the phone cannot be used to intercept it."** | `res/xml/network_security_config.xml`: `cleartextTrafficPermitted="false"`, `<certificates src="system" />`. iOS uses App Transport Security's default (HTTPS only). |
| **"Message notifications carry no message text and no sender's name."** | `app/push.py:53` `MESSAGE_ALERT = {"title": "Hey", "body": "New message"}`; `app/fcm.py:180` is data-only with the same strings. The per-chat identifier is an HMAC under the server secret (`thread_id`), which Apple and Google cannot read back into a person or group. |
| **"The whole protocol is published."** | `docs/PROTOCOL.md` — every primitive, every domain string, every derivation. Served by the web app at `/PROTOCOL.md`. |

---

## ⚠️ QUALIFIED — true, but only with the qualifier attached

The qualifier is not fine print. Ship the claim with it or do not ship the claim.

### 1. "You can verify nobody is in the middle"

**Qualifier: for chats. Not for calls.**
Call audio and video go directly between the devices and are never recorded — but the two phones swap connection
details *through the server* (`app/routers/calls.py:177` `relay_signal`) and nothing binds those details to Hey's
identity keys. There is no pair alias for a call and nothing to read aloud. A call is private from everyone
except, in theory, a Hey server modified to attack it. Say it the way the privacy policy already does.

### 2. "Hey warns you if someone's key changes"

**Qualifier: it warns; it does not block.**
`E2ee.accept` anchors a contact's devices on the identity key the **server** supplies, records the change, shows
the red "line was re-issued" line, removes the seal — and then uses the new key. It has to: the commonest reason
a key changes is a reinstall. A user who ignores the warning is sending to whatever key the server just handed
over. Never imply the app refuses to send.

### 3. "All three platforms assert the test vectors byte for byte"

*20 Dec: largely resolved.* Android's `HeyProtocolAndroidTest` passed all 18 protocol checks on an emulator through
the `libsodium.so` the APK ships (CI "Crypto on a real Android", `docs/STATUS.md`), and the iOS CI job runs the
`Hey` scheme's tests with real Xcode (`.github/workflows/ios.yml:123-129`), which include `ProtocolVectorTests.swift`.
**Remaining qualifier: CI, not a physical phone.** The text below is the 18 Dec state, kept for the record.

~~**Qualifier: the assertions exist and are pinned to one identical file; the Android and iOS ones have not been
run yet.**~~
The Android Linux harness only type-checks `ProtocolVectorChecks.kt` against a libsodium stub and says so in its
own header: *"It asserts no bytes."* The iOS Linux harness runs `CoreTests.swift` (38 tests, passing) but not
`ProtocolVectorTests.swift` (18 tests). Running them needs a device or Xcode. Until then, say: *"The
specification is public and the vectors are fixed and identical across all three platforms — anyone can
reproduce every value."* That is true and we have done it.

### 4. "Forward secrecy"

**Qualifier: bounded at about two weeks, not per message.**
Per-envelope ephemeral keys on the sender's side, prekeys rotating weekly and kept two weeks on the receiver's
(`PROTOCOL.md §1.1`, §2). **There is no double ratchet in version 1.** A key stolen from a device opens at most
the last fortnight. Do not use "perfect forward secrecy", and do not leave the limit out — the protocol document
itself says to state it.

### 5. "No backups — your messages cannot be taken from the cloud"

**Qualifier: and so you lose your history if you lose your phone.**
This is true and it is a real feature, but it has a price the user discovers at the worst possible moment. Say
both halves in the same breath, every time.

### 6. "Your profile photo is private / you choose who sees it"

*20 Dec: the gap is fixed — see ⛔ #2.* **Qualifier now: you choose who sees it; it is not end-to-end encrypted.**
`GET /api/users/{id}/avatar` checks `profile_photo_visibility` (`server/app/routers/auth.py:367-380`) and answers
404 "No photo." to anyone the setting excludes. The server itself can still open the image, as the policy says.

### 7. "The server does not know what you say"

**Qualifier: it does know who you said it to, and when.**
`sender_id`, `recipient_id`, `created_at`, the message type and the ciphertext length are all in the clear,
because a delivery service must know the address. Add: **and the ciphertext is kept until something deletes it**
— there is no general retention limit. Only a disappearing timer, delete-for-everyone, a view-once open, the
emergency wipe or account deletion removes it.

### 8. "Verified real identities (face + ID)"

**Qualifier: optional, and it verifies a document, not a person's good intentions.**
Verification is opt-in; unverified accounts work fully and simply show no badge. The badge means a government
document was read, its portrait matched a live face check, and the name and date of birth agreed with the
profile. It does not mean Hey has checked anybody's character. Also state: the result is decided by software, you
can always try again, and you can ask a person to review it.

### 9. "Hey tells you if someone screenshots or photographs a view-once photo"

**Qualifier: a courtesy, not a guarantee.**
The check runs on the viewer's device and can be defeated by photographing the screen with another device out of
the camera's view. The app's own text already says this. Never promise it works.

### 10. "Push notifications reveal nothing"

**Qualifier: incoming-call notifications carry the caller's display name and account id**, because the phone's
call screen must show who is calling before you answer (`app/push.py:296`, `app/fcm.py:190`). Message
notifications genuinely reveal nothing.

### 11. "Encrypted in transit"

**Qualifier: the documented deployment puts Cloudflare in front, and Cloudflare terminates TLS.**
Message content stays sealed — Cloudflare sees the same ciphertext we do — but Cloudflare sees the metadata, and
sees your phone number during sign-in. The privacy policy already lists hosting and network providers; keep it
listed.

### 12. "The code is public"

**Qualifier: publicly readable. Not, today, open source.**
There is **no `LICENSE` file in the repository** and no licence statement in the README, so nobody has been
granted any rights to use, modify or redistribute it. "Source available" or "the code is public" is accurate.
"Open source" is not, until a licence is added — **a decision for the owner and the legal agent, not a
copy-writing decision.**

### 13. "Twilio never sees your messages"

**Qualifier: true, and Twilio does see your phone number.** The operator's SMS provider is sent your number so it
can text you a code, and it is a company in the United States. Already correctly stated in the privacy policy;
keep it in any shorter summary too.

### 14. "Only the people in the chat can read it" — for groups *(20 Dec, security review night 2)*

**Qualifier: for one-to-one chats this is checkable; for groups it rests on the server's member list.** Group
membership is not signed, and both apps encrypt a group message to every bundle `GET /api/groups/{id}/keys` returns
without checking it against the members shown (`docs/SECURITY-AUDIT.md` N2-M5, open). A hostile server could add a
hidden recipient. Comparing pair aliases does not catch it. Say: *"Group messages are end-to-end encrypted to the
group's members; group membership itself is not yet signed."*

### 15. "The server cannot tamper with messages" *(20 Dec)*

**Qualifier: it cannot read or alter them, and cannot relabel a message's kind or reorder a chat — but it can file a
message under a different conversation with the same sender.** Nothing sealed names the conversation (N2-M3, open).
Never say "the server cannot move, relabel or replay a message".

### 16. "A sealed line means you compared codes in person" *(updated 21 Dec)*

**Now true in the 21 Dec working tree — qualifier: only for builds from 21 Dec on.** N2-H3 (an opened link or a
typed code could seal a line) is fixed on both apps: iOS `KeyStore.markVerified` refuses `.openedLink`
(`ios/Hey/Core/Crypto/KeyStore.swift:~342`) and `verifyScanned` only compares for links; Android `markVerified` takes
a required `SealProof` and `SealRule.decide` seals only `SCANNED_IN_PERSON` (`crypto/SealProof.kt:25-28`). N2-H2
(iPhone `hey://link/…` one-tap browser linking) is fixed too: `RootView.handle` ignores link URLs. Say "only scanning
each other's code in person seals a line" once these builds ship. Parity note: on Android an in-person **invite**
QR scan (`MyCode.kt:282`) no longer seals (it does on iPhone) — requested from android-ui.

---

## ⛔ DO NOT MAKE — not supported by the code today

### 0. ~~"Report anyone, from any chat" — on Android~~ *(20 Dec; resolved 21 Dec)*

✅ **RESOLVED in the 21 Dec working tree.** Android now has Report (`android/.../ui/ReportActions.kt` →
`POST /api/reports`; chat ⋮ menu, long-press a message, profile, group settings). The claim may be made on both
platforms for builds from 21 Dec on.

### 1. "The pair alias is never produced by the server" — as an unqualified claim, while the web app contradicts it

🚩 **LAUNCH BLOCKER.** `app/services.py:21` `new_pair_alias()` generates a random `PAIR-XXXXXXXXXXXX` string per
connection and stores it in `Connection.alias`; the API returns it as `pair_alias` on `ContactOut` and
`ProfileOut`. `PROTOCOL.md §1.3` says clients must treat that field as an opaque id and ignore it for display.

- Android **ignores it** — `Profile.kt:348` uses `vm.pairAlias(userId)`, computed locally. ✅
- iOS **ignores it** — `ProfileScreens.swift:298` uses `model.pairAlias(userId)`. ✅
- **The web app does not.** Its profile panel renders `D?.pair_alias || n0.pair_alias` — the server's random
  string — inside a block **labelled "Pair alias"** (component `m5` in `server/web/assets/index-CBFQXtD6.js`).
  Its *line* page separately shows the correct locally-computed alias, and its privacy page states that the
  server never produces the alias. ❌

So in a browser, the same label shows a different, server-supplied string from the one an Android user sees on the
same screen, and comparing it would prove nothing. **Until this is fixed, do not publish any claim of the form
"the server never produces the code" in material that covers Hey for web.** Fix: show the computed alias in the
web profile panel too, or relabel the server's field "Connection id". Not in my scope — the web app source is not
in this repository.

### 2. "You control who can see your profile photo"

✅ **RESOLVED 20 Dec (SECURITY-AUDIT H1).** `get_avatar` now applies the visibility setting
(`server/app/routers/auth.py:367-380`). The claim may be made with QUALIFIED #6's qualifier. Original finding kept
below for the record.

~~🚩 **LAUNCH BLOCKER for this claim.**~~ `GET /api/users/{user_id}/avatar` (`app/routers/auth.py:327`) performs **no
visibility check**. `profile_photo_visibility` is applied only where the server *describes* a person
(`app/services.py:201`, `:277`; `app/routers/groups.py:244`), hiding the `has_avatar` flag. Any signed-in user who
knows a user id can fetch the image bytes regardless of the setting. The server tests only assert the flag
(`tests/test_privacy_61.py`).

The privacy policy currently lists "choose who sees your photo" among a user's rights, and the App Store / Play
Store privacy answers will be read against it. Either add the check to that endpoint or change the wording.

### 3. "Push notifications work on Android"

⚠️ **CHANGED 20 Dec.** The Android app now has an FCM client (`notify/HeyPush.kt`, `notify/HeyMessagingService.kt`,
`Api.registerPush`), **active only in a build that carries the four `hey.firebase.*` values**. So: say it of a
Firebase-on build, never of a Firebase-off one — and before a Firebase-on build ships, the privacy policy's "the
current Android app does not use it yet" must be replaced (`docs/store/CONFLICTS.md` #9). Original finding below.

~~**The Android app has no FCM client.**~~ No Firebase dependency in `android/app/build.gradle.kts`, no
`google-services.json`, no messaging service in the manifest, and no call to `POST /api/push/register` anywhere in
the Android source. `notify/HeyNotifications.kt:17` says so itself: *"FCM push (for when the app is killed) is a
separate future task."* The server side (`app/fcm.py`) is complete and waiting. Today only iOS receives push.

Consequences for other roles: do not claim background notifications on the Play listing; the Play Data safety
answer about sending a device token to Google is currently **no**; and Android users cannot receive calls while
the app is killed.

### 4. "Zero-knowledge"

Has a precise meaning in cryptography (a zero-knowledge proof) that Hey does not implement, and a vague marketing
meaning that invites exactly the journalist who knows the difference. Say what is true instead: the server holds
sealed envelopes and no keys.

### 5. "Military-grade encryption" / "unbreakable" / "NSA-proof" / "the most secure messenger"

Meaningless, unfalsifiable, and a tell. XChaCha20-Poly1305, Ed25519, X25519 and BLAKE2b are better described by
their names, which anyone can look up. A privacy app that reaches for superlatives is signalling that it has
nothing checkable to offer, which is the opposite of Hey's pitch.

### 6. "We collect no data" / "We know nothing about you"

False. The server holds your phone number, your profile, your connection graph and your message metadata, and
[WHAT-WE-CANNOT-SEE.md](WHAT-WE-CANNOT-SEE.md) lists all of it. The honest version is far more persuasive: *"Here
is exactly what we hold, and here is the part we cannot read."*

### 7. "Anonymous" / "no personal data needed"

Hey requires a phone number to create an account (`users.phone`, unique and indexed).

### 8. "Your data never leaves your device"

Your ciphertext does. Your profile does. Your phone number does. Your keys do not. Say that.

### 9. "Audited" / "independently verified" / "reviewed by security experts"

No external audit or cryptographic review has taken place. [VERIFY-IT-YOURSELF.md](VERIFY-IT-YOURSELF.md) §Layer 4
lists what one would require. Do not imply one until there is a report to link to.

### 10. "Nobody can intercept your calls"

See QUALIFIED #1. Call setup is relayed by the server and has no verifiable binding to Hey identity keys.

### 11. "Messages are deleted from our servers once delivered"

They are not. The encrypted envelope stays until a user deletes it, a disappearing timer fires, the emergency
wipe runs, or the account is deleted (`app/lifecycle.py` `sweep_once`). Do not copy this line from anybody.

### 12. "We never store ID images"

Say "we do not keep them" with the exception attached (QUALIFIED-style): a check that goes to human review keeps
the front and back, encrypted, for at most seven days. Unqualified, it is false.

### 13. "Open source"

See QUALIFIED #12 — no licence file exists. Fix the licence first, then make the claim.

### 14. "HIPAA / GDPR / DPDP compliant"

Compliance is an operator obligation, not a product feature, and the operator's own practices are part of it.
Legal agent's call entirely; nothing in the code establishes it.

---

## Claims competitors make that Hey should not copy

The temptation at launch is to match the competition line for line. Each of these is either false for Hey, or so
hollow it damages the one thing Hey actually has.

| Common competitor claim | Why Hey must not copy it |
|---|---|
| **"Military-grade / bank-grade encryption"** | Means nothing. Hey can name its actual primitives, which is strictly better and checkable. Using the cliché puts Hey in the same bucket as apps with nothing to show. |
| **"We can't read your messages"** *(full stop)* | WhatsApp says this truthfully and it is still not enough — the user has no way to confirm it. This sentence is the *premise* of Hey's pitch, not the pitch. Hey's sentence is "and you don't have to take our word for it." Leading with the competitor's line throws away the differentiator. |
| **"Your messages are backed up securely"** | WhatsApp's cloud backups were for years the hole underneath its own encryption claim. Hey has no backups. That is a stronger position, and it must be stated with its cost (you lose history with your phone) rather than smoothed over. |
| **"The most secure messenger in the world"** | Unfalsifiable, so it signals nothing except that no one checked. Signal has arguably the strongest story in the category and still does not say this. |
| **"Zero-knowledge architecture"** | Borrowed from password managers, where it is usually also wrong. Precise term, imprecise usage, easy to fact-check against. |
| **"Anonymous messaging"** | Hey needs a phone number. Telegram's and WhatsApp's versions of this claim are already thin; Hey's would simply be false. |
| **"We don't collect any data"** | Signal gets close to this with sealed sender and a long public record of handing over almost nothing when subpoenaed. Hey has neither yet. Copying the slogan without the engineering behind it is the fastest way to be written up as a fraud. |
| **"End-to-end encrypted" as the headline feature** | True of every major messenger in 2026, so it differentiates nothing and invites "so, like WhatsApp?" Hey's headline is verification. |
| **"Secret chats" / optional encryption** *(Telegram)* | Hey has no unencrypted mode for message content, which is the better story. Never introduce a tier that implies the default is weaker. |
| **"Self-destructing messages mean no trace"** | Disappearing messages delete the server's copy and the recipient's copy. They cannot stop a screenshot or a second camera. Hey already says this honestly about view-once photos; keep the same tone. |
| **"Private by design"** | Pure atmosphere. Replace with something falsifiable: *"Compare one code with your friend and nobody can be in the middle. Here is how to check."* |
| **"Trusted by millions"** | Hey has not launched. Obviously. Listed because launch copy templates contain it. |

---

## What to do with this register

- **Store listing agent:** every ✅ claim is safe verbatim. Every ⚠️ claim needs its qualifier in the same
  sentence or the adjacent one — not in a footnote, not on another page. Nothing from ⛔ at all. Note especially
  ⛔ #3 (no Android push) for the Play listing and the Data safety form.
- **Legal agent:** ⛔ #1 and ⛔ #2 are blockers because the privacy policy and the store privacy answers will be
  read against the code. ⚠️ #12 (no licence file) is a decision that has to be made before anything says "open
  source". The privacy policy as written is already notably honest, including about calls — it is the shorter
  marketing copy that is at risk of drifting from it, not the policy.
- **Everyone:** if you want to make a claim that is not in this list, add it here with a code reference first.
  That is the whole discipline. A claim with a file and a line number behind it is an asset. A claim without one
  is a liability that has not been invoiced yet.
