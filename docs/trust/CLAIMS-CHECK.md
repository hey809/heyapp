# Claims check — every public sentence about Hey, against the code

**Date:** 20 December 2026 (night 2). **Code:** the working tree at `/home/claude/heyapp` that night (Android
`versionName 8.0`/`versionCode 18`, iOS `8.0`/`19`, server `8.0.0`, legal pages version `2026-12-18`, biometric
consent `2026-11`). **Method:** each claim was read where it is published, then traced to the code that makes it true
or false. Line numbers are as of this audit; other owners were editing app files the same night, so a line may have
moved by a few — the symbol named beside it is the stable reference.

Verdicts: **TRUE** — say it as written. **PARTLY** — true only with the qualifier given. **FALSE** — not true of the
build. **STALE** — was true when written, the code has since changed.

Who fixes what: files under `docs/store/`, `docs/legal/`, `docs/trust/`, `docs/marketing/`, `docs/ACCESSIBILITY.md` and
`README.md` were fixed in this pass (marked *fixed*). Everything else is a **request** to its owner (server-qa for
`server/app` incl. the legal pages; android-ui for `android/.../ui` and strings; ios-ui for `ios/Hey/UI`), collected in
§9 with exact file, line and wording.

[CLAIMS.md](CLAIMS.md) stays the short register of what may be said; this file is the evidence behind it.

---

## 0. Pass 2 — 21 December 2026: what the night's fixes resolved

Re-checked against the working tree on 21 Dec (owners' changes, some not yet committed when read). §1–§9 below are
the 20 Dec audit, kept as written; this table is the current status of each finding.

| §1 # | Finding | Status 21 Dec | Evidence |
|---|---|---|---|
| 1 | Android had no Report | **Fixed** | `android/.../ui/ReportActions.kt` (`ReportSheet`, "Report and block", disclosure line as iOS) → `HeyViewModel.report` → `Api.report` `POST /api/reports` (`net/Api.kt:369`); entries `Chat.kt:365` (⋮), `:862` (long-press a message), `Profile.kt:390,468`, `Groups.kt:1213` |
| 2 | Policy/support said Android doesn't use Google push | **Fixed** | legal version `2026-12-20`: `legal.py:434-438` "on an Android phone where Hey's notifications are set up… Google (Firebase Cloud Messaging)… plus the identifier and app version"; support `:738-739` |
| 3, 4, 7, 9, 12, 13 | Docs findings | **Fixed** (pass 1) | — |
| 5 | iOS "Nobody else ever sees it" / "nobody can open a Hey account pretending to be you" | **Fixed** | `ios/Hey/UI/Onboarding/OnboardingView.swift:751,753` now carry the requested wording |
| 6 | "Your ID number is never kept / Nothing else off the card" | **Fixed** | Android `Verification.kt:1107`; iOS `Media/IdCaptureView.swift:456` ("Your full ID number…") |
| 8 | Terms promised a suspension reason | **Fixed** | terms 2026-12-20 `legal.py:567` "tell you that it has been suspended" |
| 10 | Delete flow / "Hey 6.1" | **Fixed** | Android `DeleteAccountDialog` (DELETE + PIN); `BuildConfig.VERSION_NAME`; delete page `legal.py:633,639` mentions the PIN |
| 11 | `START-SERVER.bat` logged every request | **Fixed** | `server/START-SERVER.bat:19` `--log-level warning` |
| 14 | "safety numbers" vs "pair alias" | **Fixed** | `legal.py:222-223,498` |
| §2 | iOS PIN wording; Android "Reveal real destination" | **Fixed** | `LockViews.swift:103`; `Line.kt:233` |

**New in pass 2 — the night-2 security audit (`docs/SECURITY-AUDIT.md`, "Night 2") against the trust claims:**

| Finding | What it means for claims | Status in code | Docs |
|---|---|---|---|
| **N2-H3** — a line could be "sealed" from an opened link or a typed code, not only an in-person scan | "a seal means you compared codes in person" was not guaranteed | **Fixed in the working tree**, both apps: iOS `KeyStore.markVerified` refuses `.openedLink`, `verifyScanned` only compares for links (`AppModel.swift:2020-2036`); Android `markVerified(…, proof: SealProof)` + `SealRule.decide` seals only `SCANNED_IN_PERSON` (`crypto/SealProof.kt:25-28`) | `HOW-IT-WORKS.md`, `VERIFY-IT-YOURSELF.md`, `FAQ.md`, `CLAIMS.md` QUALIFIED #16 say it, as fixed from 21 Dec builds |
| **N2-H2** — iPhone `hey://link/…` could link an attacker's browser in one tap | "only devices you approved get your messages" was weaker on iPhone | **Fixed in the working tree**: `RootView.handle` ignores link URLs (`DeepLink`) | `CLAIMS.md` QUALIFIED #16 |
| **N2-M5** — group membership not signed; apps encrypt to whatever the server's keys response lists | "only the people in the chat can read it" is not checkable for **groups**; comparing pair aliases does not catch a hidden group recipient (1:1 chats are protected: every device must be certified by the identity key) | **Open** (protocol item) | added to `README.md`, `HOW-IT-WORKS.md` ("What comparing codes does not cover yet"), `WHAT-WE-CANNOT-SEE.md` (groups), `VERIFY-IT-YOURSELF.md`, `FAQ.md`, `landing.html` ("Not signed group membership"), `POSITIONING.md`, `CLAIMS.md` QUALIFIED #14 |
| **N2-M3** — nothing sealed names the conversation | the README claimed "the server cannot relabel or replay a message" — overstated: a hostile server can move a message to another chat with the same sender (it still cannot read or alter it) | **Open** | `README.md` corrected; `HOW-IT-WORKS.md`, `FAQ.md`, `landing.html`, `CLAIMS.md` QUALIFIED #15 |

**Still open from this audit:** the privacy policy (`legal.py:196`, "only the people in the chat can open them")
does not mention the group-membership limit — request 17 below. In-app "Encrypted · only you and the N members can
read this" (Android `Groups.kt`, iOS group header) is the same claim for groups — request 18 (low). Android's
in-person **invite**-QR scan no longer seals (`MyCode.kt:282` calls `joinWithAlias(code)` with the default
`scannedInPerson = false`), while iPhone's does (`LineAndCode.swift:337`, `.scannedInPerson`) — request 19.

**Store blockers after pass 2** (`docs/store/PRE-SUBMIT.md`): #10 and #11 are fixed in the tree; what remains is
the owner's list — Apple Developer account, permanent HTTPS host, legal `.env` values and lawyer review, Twilio,
the placeholders (#12), and a device test (#6). Publish legal version 2026-12-20 on the live server before the first
upload.

## 1. The findings that matter, in order

| # | Finding | Severity | Fix owner | Status |
|---|---|---|---|---|
| 1 | **The Android app has no Report.** Block exists; there is no Report screen and no call to `POST /api/reports` anywhere in `android/`. The Terms ("Every chat and profile has Report and Block", `server/app/routers/legal.py:559-560`), the support page (`:727-729`) and the Play listing ("Block or report anyone") all promise it. Google Play requires "an in-app system for reporting and blocking objectionable UGC and users" ([Play UGC policy](https://support.google.com/googleplay/android-developer/answer/9876937)). | **Blocker (Play)** + false claim in the Terms | android-ui | Open |
| 2 | **The privacy policy says the Android app does not use Google's push service** (`legal.py:433-436`: "the current Android app does not use it yet… When the Android app starts using it, we will update this policy first"); the support page says Android only notifies while Hey runs (`:735-736`). The Android app now contains `firebase-messaging` (`android/app/build.gradle.kts:193-194`, `notify/HeyPush.kt`, `notify/HeyMessagingService.kt`) and uses it whenever the build has the four `hey.firebase.*` values. | **Blocker for a Firebase-on bundle** (policy vs app, and a broken promise in the policy itself) | server-qa (pages); owner (build decision) | Open — wording in `docs/store/CONFLICTS.md` #9 |
| 3 | **"No third-party SDKs" / "no Firebase"** was stated as verified in `docs/trust/CLAIMS.md`, `docs/store/DATA-SAFETY.md` and `LISTING-COPY.md`. False for Android since FCM was added. ("No ads, no analytics, no tracking, no crash reporting" stays true.) | High (journalist-checkable; Data safety) | docs | *Fixed* |
| 4 | **Play Data safety "Device or other IDs = No"** is wrong for a Firebase-on bundle: the FCM token goes to the Hey server and Google, and Firebase Installations sends Google a per-install ID ([Firebase's disclosure page](https://firebase.google.com/docs/android/play-data-disclosure)). | High (Play removes for false forms) | docs | *Fixed* — two versions of the answer |
| 5 | **iOS ID-check intro: "Nobody else ever sees it"** (`ios/Hey/UI/Onboarding/OnboardingView.swift:753`). False when a check goes to manual review — a person at Hey sees the ID photos (≤ 7 days, `server/app/verify/store.py:25`), as the policy says. Same screen, `:751`: "nobody can open a Hey account pretending to be you" — anyone can open an unverified account under any name. | High (false privacy claim in onboarding) | ios-ui | Open |
| 6 | **Android ID-check promise: "Your ID number is never kept… Nothing else off the card"** (`android/.../ui/screens/Verification.kt:1105`). The server also keeps the last four characters (`VerifyState.id_number_masked`, `server/app/models.py:419`) and a keyed fingerprint (`doc_fingerprint`, `:431`). iOS `Media/IdCaptureView.swift:456` "Your ID number is never stored" has the same gap ("full" missing). | Medium | android-ui, ios-ui | Open |
| 7 | **"The face template cannot be turned back into a face / photograph"** in `DATA-SAFETY.md` (Play free-text box) and `REVIEW-NOTES.md` (Apple note) — contradicts the policy, which says a rough likeness can sometimes be rebuilt (`legal.py:228-232`). And "a keyed fingerprint … cannot be turned back into the number" (5 docs) omits "without the key" — the policy says the key is the protection. | Medium | docs | *Fixed* |
| 8 | **Terms: "If we suspend your account we will tell you the reason"** (`legal.py:564`). The server only ever says `"This account has been suspended."` (`server/app/security.py:19`) and stores no reason. | Medium | server-qa | Open |
| 9 | **Play listing: "you type its [server] address when you first open the app"** — stale: store builds have it built in (`HeyViewModel.kt:275` → `BuildConfig.SERVER_URL`; `SignIn.kt:572` hides the row). REVIEW-NOTES also told the Play reviewer to expect a server screen. | Medium (reviewer confusion) | docs | *Fixed* |
| 10 | **Delete-account page says "type DELETE"; Android did not ask for it**, and Android's Settings showed "Hey 6.1". | Medium / low | android-ui | **Resolved in the working tree** by android-ui on 20 Dec (`Profile.kt` `DeleteAccountDialog`; `BuildConfig.VERSION_NAME`) |
| 11 | **Privacy policy: "Set up the way we recommend, it does not keep a line for every request"** (`legal.py:307-310`) vs `server/START-SERVER.bat:19`, which starts uvicorn at the default log level (one line per request, with IP and path). `docs/DEPLOY.md` does recommend `--log-level warning`; the starter the README points at does not use it. | Medium | server-qa | Open |
| 12 | **`/admin` "reviews reports"** (`CONTENT-RATING.md`, `PRE-SUBMIT.md`). `server/app/routers/admin.py` has no report view; reports are reviewed only with `python -m app.tools.reports`. Nothing alerts the operator when a report arrives, while the Terms and the Apple note promise review "within 24 hours". | Medium (Apple 1.2 "timely responses") | docs; owner (process) | Docs *fixed*; the 24-hour promise is an operating commitment |
| 13 | Landing page meta description: "ties accounts to a real identity document" — implies verification is required; it is optional. Landing/FAQ "if it matches, nobody is in the middle" had no "chats, not calls" qualifier; README likewise. Test counts everywhere were 18 Dec's (750/60/38). | Low–medium | docs | *Fixed* |
| 14 | Legal pages say "safety numbers"; the apps say "pair alias" / "code". | Low | server-qa | Open (next dated version) |

---

## 2. In-app copy

### Android (owner: android-ui)

| Claim | Where | Verdict | Evidence | Fix |
|---|---|---|---|---|
| "Your ID number is never kept" / "Hey keeps the name, the type of ID, its country and expiry, and the result. Nothing else off the card." | `ui/screens/Verification.kt:1105` | **FALSE** (second sentence), PARTLY (first) | last 4 kept: `server/app/models.py:419` `id_number_masked`, set at `server/app/routers/verify.py:537`; keyed fingerprint `models.py:431` | "Your full ID number is never kept" / "Hey keeps the name, the type of ID, its country and expiry, the result, the last four characters of the number, and a keyed code that lets it spot the same ID on a second account." |
| "The photo is deleted as soon as the check is done. If someone at Hey has to look at it, it is kept encrypted for up to 7 days, then deleted." | `Verification.kt:1104` | TRUE | `verify/store.py:25` `REVIEW_DAYS = 7`; sweeper `routers/verify.py` `purge` | — |
| "All of it is deleted when you delete your account (Settings → Delete account)." | `Verification.kt:1708` | TRUE | `server/app/account.py` calls `verify.forget_user` | — |
| "Encrypted · only you and $first can read this" / group variant | `Chat.kt:481`, `Groups.kt:1086` | TRUE | `server/app/schemas.py:265` `MessageIn` and `:561` `GroupMessageIn` carry no text; `models.py:353-354` group `text` only for server-made system notices | — |
| "Your keys never leave this phone. If you uninstall Hey or lose the phone, old messages can't be opened again" | `Line.kt:263` | TRUE | `crypto/KeyStore.kt` (`EncryptedSharedPreferences`); `allowBackup=false` + `data_extraction_rules.xml` (19 `exclude` rules) | — |
| "Profiles stay visible so people can find you. The server can't read what you send." | `Line.kt:248` | TRUE | as above | — |
| "“Reveal real destination” asks your own Hey server to follow the link; nobody else sees it." | `Line.kt:233` | PARTLY | `server/app/links.py` follows the link from the server; the destination site (and every redirect hop) sees a request — from the server's address, not yours | "…follow the link, so the sites it passes through see your server, not you." |
| "They can't message, call or find you, and the pair alias is deleted." (block) | `Profile.kt` block dialog, `Chat.kt` | PARTLY | Block deletes the server `Connection` (whose `alias` is the server's opaque id); the pair alias the user sees is recomputed from the two identity keys (`HeyCrypto.pairAlias`) and will be the same if they reconnect with the same keys | "…and your connection is removed." (low) |
| Notification text "Who it's from, never what it says" (the preview setting) and the content-free default | `Profile.kt:466-471`; `notify/HeyNotifications.kt`; `HeyMessagingService.kt:41` | TRUE | default `NOTIFY_HIDDEN` (`HeyViewModel.kt:2939`); FCM pushes always shown as "Hey · New message" | — |
| "Applies to voice notes and calls. Recordings are changed on this phone before they're encrypted." | `Safety.kt:428,490` | TRUE | `voice/MaskedRecorder.kt`, `voice/CallVoiceMask.kt` | — |
| "Type / at the start of a message. Commands run on this phone and are never sent." | `Safety.kt:509` | TRUE | `ui/screens/Slash.kt` is local | — |
| Place lock: "The place is stored only on this phone and never sent" | `Safety.kt:227` | TRUE | `security/LocationLock.kt` (EncryptedSharedPreferences); no coordinate field in `server/app/schemas.py` | — |
| "Delete your account?" body (profile, connections, messages, face template, ID details deleted from the server; this phone erased) | `Profile.kt` `DeleteAccountDialog` | TRUE | `server/app/account.py` | — |
| Settings footer version | `Profile.kt:773` | TRUE now | was "Hey 6.1"; android-ui changed it to `BuildConfig.VERSION_NAME` on 20 Dec | — |
| *(absence)* Report a person or messages | — | **MISSING** | iOS `ChatTools.swift:576`; server `routers/reports.py:47`; nothing in `android/` | Add Report (chat ⋮ menu, profile, long-press a message), same body as iOS `AppModel+Screens.swift:36-90`, with "Report and block" |

### iPhone (owner: ios-ui)

| Claim | Where | Verdict | Evidence | Fix |
|---|---|---|---|---|
| "This is what the seal means. A document said this name is yours, so nobody can open a Hey account pretending to be you." | `UI/Onboarding/OnboardingView.swift:751` | **FALSE** (overclaim) | verification is optional; any unverified account can use any name (`server/app/routers/auth.py` profile accepts any `name`) | "This is what the seal means: a document showed this name is yours. Nobody else can get a seal with your document." |
| "Nobody else ever sees it. Other people see the seal beside your name and nothing else — not the photo, not the number, not your date of birth." | `OnboardingView.swift:753` | **FALSE** | manual review: a person at Hey sees the ID photos, kept encrypted ≤ 7 days (`verify/store.py:25`; policy `legal.py:377-380`) | "Other people never see it — only the seal beside your name. If the automatic check is unsure, a person at Hey looks at the photos, which are kept encrypted for at most 7 days." |
| "Your ID number is never stored. The photos are deleted after the check — or, if a person needs to look at your ID, kept encrypted for at most 7 days." | `Media/IdCaptureView.swift:456` | PARTLY | last four characters kept (`models.py:419`) | "Your full ID number is never stored. …" |
| "Hey keeps only a one-way hash of your PIN, so nobody can read it back — not Hey, not your server, not anyone who takes this phone." | `UI/Lock/LockViews.swift:101` | PARTLY | `Core/Security/AppLock.swift:84-85`: salted SHA-256 × 5000 of a 4–6 digit PIN, in the Keychain. Not readable without the phone; but anyone who extracts it can try all 10⁶ PINs in seconds | "Hey keeps only a scrambled form of your PIN, on this phone, so it can't be shown or sent to you — not by Hey, not by your server." (low) |
| "A Hey notification never carries what was written. At most it names who it is from, and only if you choose that in Settings ▸ Privacy ▸ Notification previews" | `UI/...` (Privacy screen) | TRUE (messages) | `server/app/push.py:53` `MESSAGE_ALERT`; `notifyMode` default `.hidden` | Calls do carry the caller's name — the policy says so; fine on a Privacy screen about messages |
| "Who sent something to whom, when, how big it is and which device sent it. Profiles stay visible… The server can't read what you send." | Privacy & encryption screen | TRUE | `models.py` `Message`, `Envelope` | — |
| "Your phone will send the reported messages to the server operator, decrypted. Nobody else's messages are sent." | `Chat/ChatTools.swift` `ReportSheet` | TRUE | `routers/reports.py` docstring | — |
| "Nothing has changed about your chats — they stay end-to-end encrypted. Please read the updated Terms…" (re-consent) | AppModel / onboarding | TRUE | — | — |
| Settings version | `Common/ScreenKit.swift:524` | TRUE | reads `CFBundleShortVersionString` (8.0); the `"5.1"` fallback is unreachable in a real build | optional: fallback `"?"` |
| Delete account sheet (type DELETE + PIN; bullets) | `Settings/SettingsScreens.swift:178-250` | TRUE | `DELETE /api/me` | Optional: add "your face template and ID details" to the bullet list, as Android says |

---

## 3. Server legal pages (`server/app/routers/legal.py`, version 2026-12-18 — owner: server-qa)

Most of the policy is careful and true; the numbers it prints are pinned to the code by `server/tests/test_legal_pages.py`.
Only the sentences that are not fully true, plus the load-bearing ones, are listed.

| Claim | Where | Verdict | Evidence | Fix |
|---|---|---|---|---|
| Messages, photos, files, voice notes, videos end-to-end encrypted; server holds sealed envelopes | privacy, intro + "What Hey cannot see" | TRUE | `schemas.py:265`, `:561` (no text field, `extra="forbid"`); `routers/attachments.py` stores `application/octet-stream` | — |
| Server knows "the name and duration given with an upload" | privacy, "Encrypted messages" | TRUE (over-cautious) | the server *would* store them (`attachments.py:107`), but both apps send `"blob"` and `0` (`HeyViewModel.kt:1415`, `:2382`; iOS `Core/E2ee.swift:327,335`, `Core/Net/Api.swift` multipart name `"blob"`) | none needed; could say "the apps send a placeholder name" |
| Calls: audio/video never pass through the server, never recorded; set-up relayed, no safety number for calls | privacy | TRUE | `routers/calls.py:177` relay; `:86` default STUN `stun.l.google.com` | — |
| "Android today: … the current Android app does not use it yet" | privacy, "Who else receives data" `:433-436` | **STALE / FALSE for a Firebase-on build** | `android/app/build.gradle.kts:193-194`; `notify/HeyPush.kt` | New dated version — text in `docs/store/CONFLICTS.md` #9; add the Firebase installation ID + app version Google's SDK sends |
| "On Android, this version of Hey can only notify you while the app is running" | support `:735-736` | **STALE / FALSE for a Firebase-on build** | same | "…reach you when Hey is closed only if this Hey service has notifications set up; otherwise open Hey to catch up." |
| "Every chat and profile has Report and Block" | terms `:559-560`; support `:727-729` | **FALSE on Android** | no Report in `android/` | Fix the app (finding 1); no text change needed once it ships |
| "If we suspend your account we will tell you the reason when you try to sign in" | terms `:564` | **FALSE** | `security.py:19` fixed text; `User.banned_at` only | Store + return a reason, or (next terms version) "we will tell you it has been suspended; write to us to ask why" |
| "We review reports within 24 hours" | terms `:562`; support `:729` | PARTLY (operating promise) | no alert, no queue on `/admin`; `python -m app.tools.reports list` by hand | Keep only if the operator checks daily; optional: email/log alert on new report |
| "Set up the way we recommend, it does not keep a line for every request" | privacy `:307-310` | PARTLY | `docs/DEPLOY.md:149,190` use `--log-level warning`; `server/START-SERVER.bat:19` does not | Add `--log-level warning` to `START-SERVER.bat` |
| Delete page: "Settings → Delete account → type DELETE → confirm" | delete-account `:629-637` | TRUE now (both apps ask for DELETE since 20 Dec) | Android `DeleteAccountDialog`; iOS `SettingsScreens.swift:178` | Optional: "(and your app lock PIN, if you set one)" |
| Deletion removes account, profile, photos, template, ID result, connections, requests, blocks, 1:1 and own group messages, call log, devices, push tokens; groups continue; reports kept | privacy `:465-470`; delete-account | TRUE | `server/app/account.py` (lines 7-15 docstring; deletes at 59-169) | — |
| "You can set your profile photo to 'nobody', and then the server will not hand it to another person's app at all… nor to anyone who asks for the image directly" | privacy `:317-319` | TRUE (fixed 20 Dec) | `routers/auth.py:367-380` `get_avatar` checks `profile_photo_visibility` | — |
| Location never leaves the phone; asked only for place locks | privacy `:237-246` | TRUE | `security/LocationLock.kt`; iOS `PlaceLockStore` (Keychain); no field in `schemas.py`; `routers/geo.py` uses `CF-IPCountry`, stores nothing | — |
| Message notification = "Hey — New message", scrambled chat code, unread count; call push carries caller name + id | privacy `:281-290` | TRUE | `push.py:53,275,297`; `fcm.py:176-190` (data-only) | — |
| Face template: 128 numbers, encrypted with a key out of the DB and backups; rough likeness *can* sometimes be rebuilt | privacy `:226-232` | TRUE | `verify/store.py` (XChaCha20-Poly1305 under `VERIFY_KEY`); `TEMPLATE_NUMBERS` pinned by test | — |
| Retention: ID photos ≤ 7 days; verification data ≤ 3 years after last use; recovery offer 15 min; sweeper every 30 s | privacy | TRUE | `verify/store.py:25`; `routers/verify.py:64,692-694` (`coalesce(last_seen, created_at)`); `verify/recover.py:34`; `lifecycle.py:24` | — |
| Disappearing 5 min – 7 days after delivery | privacy `:456` | TRUE | `lifecycle.py:25`; `routers/messages.py:168` (`expires_at = delivered_at + seconds`) | — |
| Minimum age 13 | privacy, terms | TRUE | `routers/auth.py:274` | — |
| "Every connection uses HTTPS" | privacy `:495` | TRUE for release builds | Android `network_security_config.xml` `cleartextTrafficPermitted="false"`; iOS ATS default | — |
| "compare safety numbers" | privacy `:222-223, 496` | PARTLY (terminology) | apps call it the pair alias / code (`Line.kt`, `LineAndCode.swift`) | Next version: "the code on the chat's Line page (the pair alias)" |
| "Hey can be self-hosted" | privacy `:205` | TRUE | the repo | — |

---

## 4. Store documents (`docs/store/` — fixed in this pass)

| Claim | Where | Verdict | Fix made |
|---|---|---|---|
| Play: "you type its address when you first open the app" | `LISTING-COPY.md` Play description | STALE | removed; count re-measured 2,839 |
| Play: "Notifications arrive while Hey is open… Close Hey and messages wait" | same | PARTLY (true of a Firebase-off build only) | both variants given, with the rule |
| Both: "your ID number is never stored" | both descriptions | PARTLY | → "your **full** ID number"; iOS count 3,032 |
| Play: "Block or report anyone" | Play description | **FALSE today** (no Android Report) | flagged; the app must change (blocker #11), not the copy |
| §4 table: "no Firebase" in the dependency list; "Android: you type the server address"; "Android: notifications only while open" | `LISTING-COPY.md` §4 | STALE | rows corrected |
| iOS vs Android differences table (server address, push, Report) | `LISTING-COPY.md` §2 | STALE | rewritten |
| Data safety: "Device or other IDs — No"; "No Firebase"; Apple: "There are no third-party SDKs" | `DATA-SAFETY.md` | STALE | Firebase-on / -off answers; iOS statement narrowed to the iOS packages |
| Data safety free text: face template "cannot be turned back into one"; fingerprint "cannot be recovered" | `DATA-SAFETY.md` | PARTLY (contradicts the policy) | qualified; added the cross-account face comparison purpose the policy lists |
| Apple label "Audio Data — needs a manifest row" | `DATA-SAFETY.md` | STALE (row now exists) | updated |
| Location conflict with the policy | `DATA-SAFETY.md`, `CONFLICTS.md` #1, `PRE-SUBMIT.md` | STALE (policy fixed) | marked resolved |
| Content rating: "every profile, chat, group and message can be reported"; "or the review site at /admin"; "told why" | `CONTENT-RATING.md` | FALSE on Android / FALSE / PARTLY | corrected; Apple age-rating deadline and guideline 1.2 quoted |
| Review notes (Play): "The Play reviewer sees the server-address screen first"; "no push service"; Report path; "told why"; template/fingerprint irreversibility | `REVIEW-NOTES.md` | STALE / PARTLY | corrected; build-dependent lines flagged |
| Pre-submit blockers: "16 KB unmeasured", "never compiled", location, Audio Data | `PRE-SUBMIT.md` | STALE | table rebuilt; new #10 (push policy), #11 (Android Report), #12 (placeholders) |
| "No push on Android" as a listing rule | `docs/store/README.md` | PARTLY | build-dependent |

### Data safety ⇄ Apple label ⇄ privacy policy ⇄ code (re-checked)

| Data | Play (Firebase off / on) | Apple label | Policy | Code | Consistent? |
|---|---|---|---|---|---|
| Phone number | Collected, not shared | Phone Number | yes | `User.phone` | ✅ |
| Name, profile text | Name / Other info | Name / Other User Content | yes | `User.*` | ✅ |
| Date of birth | Other info | Other Data | yes, private | `User.dob`, only in `MeOut` | ✅ |
| Messages (ciphertext + metadata) | Other in-app messages | Emails or Text Messages | yes | `Message`, `Envelope` | ✅ |
| Photos/videos (chat E2EE; avatar/group photo readable) | Photos, Videos | Photos or Videos | yes | `Attachment.purpose` | ✅ |
| Voice notes | Voice or sound recordings | Audio Data | yes | `kind = audio` | ✅ (manifest row present) |
| Biometric template, ID result | Other info (+ free text) | Sensitive Info + Other Data | yes | `VerifyState` | ✅ |
| Push token / device ids | **No / Yes** | Device ID | iOS yes; **Android: says not used** | `Device.push_token`; FCM in Android | ⚠️ only with Firebase off — policy must change for Firebase on |
| Location | No (on-device only) | No | on-device only | `LocationLock.kt`, `PlaceLockStore` | ✅ |
| Contacts | No | No | never uploaded | no permission | ✅ |
| Diagnostics / analytics | No | No | none | no SDK (FCM is push only) | ✅ |
| Tracking | — | No (`NSPrivacyTracking` false) | none | — | ✅ |

---

## 5. Trust, marketing, README (fixed in this pass)

| Claim | Where | Verdict | Fix made |
|---|---|---|---|
| "No ads, no tracking, no analytics, no crash reporting, **no third-party SDKs**" | `trust/CLAIMS.md` | PARTLY → false for Android | "no third-party SDKs" removed with the reason |
| ⛔ "You control who sees your profile photo" | `trust/CLAIMS.md`, `trust/WHAT-WE-CANNOT-SEE.md` | STALE (fixed in code) | marked resolved; qualifier "not E2EE" kept |
| ⛔ "Push notifications work on Android" | `trust/CLAIMS.md` | STALE | now: true of a Firebase-on build only |
| "Android/iOS vector assertions have not been run" | `trust/CLAIMS.md` QUALIFIED #3 | STALE | Android emulator 18/18; iOS CI runs the scheme's tests |
| Keyed fingerprint "cannot be turned back into the number" | `WHAT-WE-CANNOT-SEE.md:268`, `FAQ.md:79`, `landing.html:493` | PARTLY | "without the key" added |
| "ties accounts to a real identity document" | `landing.html` meta description | PARTLY (implies mandatory) | "where you can tie your account…" |
| "The server never produces it… if it matches, nobody is in the middle" | `landing.html:566-568`, `FAQ.md:203` | PARTLY (web app shows a server alias, CLAIMS ⛔#1; calls have no code) | "the phone apps never ask the server for it… of your chat"; added a "Not checkable on calls" item to the landing page |
| "750 server tests, 60 Android, 38 iPhone" | `landing.html`, `FAQ.md`, `POSITIONING.md`, `marketing/CLAIMS.md`, `README.md` | STALE | 901 server (CI, `docs/STATUS.md`); 136 Android `@Test`, 104 iOS `func test` counted in source → "over 130 / over 100" |
| "The Android app asks the user to type in a server address"; "Neither app has ever been compiled" | `POSITIONING.md`, `LAUNCH-PLAN.md` | STALE | corrected |
| r/degoogle: "no Google Play Services dependency for the core" | `LAUNCH-PLAN.md` | PARTLY (Firebase-on builds use GMS for push) | exact framing given |
| Google FCM "not today" | `legal/DATA-MAP.md`, `legal/REVIEW-NOTES.md` | STALE | updated; add Google to the DPA list |
| README: "confirm nobody is sitting in the middle" (no calls qualifier); no licence statement; stale counts; "store-packaged" | `README.md` | PARTLY / STALE | qualified; licence section; links to store/trust/legal; status points at PRE-SUBMIT |
| "Open source", "audited", "zero-knowledge", "military-grade", "anonymous" | all owned docs | not used as claims (only in do-not-say lists) | — |

---

## 6. What is and is not end-to-end encrypted (the scope table a journalist will ask for)

| Thing | E2EE? | Server can read | Evidence |
|---|---|---|---|
| 1:1 message text | **Yes** | no | `MessageIn` has no text (`schemas.py:265`); `Message.text` NULL |
| Group message text | **Yes** | no | `GroupMessageIn` (`schemas.py:561`); `GroupMessage.text` only for server-made "joined/left" (`models.py:354`) |
| Photos, files, voice notes, videos in chats | **Yes** | no (opaque blob; real name, MIME, key, hash inside the sealed message) | `routers/attachments.py`; apps upload as `"blob"` |
| View-once photo | **Yes** | no; blob deleted on open | `mark_opened` → `delete_blob` |
| Call audio/video | Encrypted in transit (WebRTC), device to device or via TURN; **not bound to Hey identity keys** | no media; the server relays set-up | `routers/calls.py:177` |
| Profile photo, group photo | **No** | yes | `routers/auth.py` `_store_photo`; policy says so |
| Group names, descriptions, membership | **No** | yes | policy says so |
| Profile fields, @username | **No** (visible by design) | yes | `User` |
| Metadata: who→whom, when, kind, ciphertext size, read/opened/pinned/deleted, call log | **No** | yes | `Message`, `Call`; no sealed sender, no padding (policy says so) |
| Reports | **No** — the reporter's device sends the chosen messages decrypted | yes | `routers/reports.py` |
| Push notifications | content-free; the call push carries caller name + id | Apple/Google see that | `push.py`, `fcm.py` |
| Face template, ID-review photos | encrypted at rest under `VERIFY_KEY` (not E2EE — the server decrypts to compare) | the operator, via the server | `verify/store.py` |
| Local data on the phone | Android: EncryptedSharedPreferences + no backup/transfer; iOS: Keychain `ThisDeviceOnly`, decrypted media in Caches (excluded from backup) | — | `KeyStore.kt`, `data_extraction_rules.xml`; `LocalStores.swift:150-200` |
| Backups | none of chats or keys. (iOS: non-secret settings in `UserDefaults` — pinned/muted chat ids, decoy URL — are part of a normal device backup) | — | `LocalStores.swift:27-46` |

**Third-party code in the apps:** Android — AndroidX/Compose/CameraX, OkHttp, kotlinx-serialization, zxing,
stream-webrtc, onnxruntime, lazysodium/JNA, security-crypto, **firebase-messaging** (push; started only with build
values). iOS — swift-sodium, WebRTC. No analytics, ads, attribution or crash-reporting SDK on either. Server-side
recipients: Twilio (phone number), Apple APNs / Google FCM (tokens, content-free payloads, caller name for calls),
Google public STUN (IP, unless `ICE_SERVERS` is set), Cloudflare (TLS termination: IP, paths, phone number at sign-in).

---

## 7. Store compliance

### Account deletion — both stores

| Requirement | Hey | Where |
|---|---|---|
| Apple 5.1.1(v): "If your app supports account creation, you must also offer account deletion within the app" ([guidelines](https://developer.apple.com/app-store/review/guidelines/)) | ✅ ••• → Settings → Delete account → type DELETE + PIN | `ios/Hey/UI/Screens/Settings/SettingsScreens.swift:65,178-250` |
| Play: "an in-app path to delete their app accounts and associated data" ([Play account deletion](https://support.google.com/googleplay/android-developer/answer/13327111)) | ✅ ⋮ → Settings → Delete account → type DELETE (+ PIN if set) | `android/.../ui/screens/Profile.kt:767`, `DeleteAccountDialog` |
| Play: "a web link resource where users can request app account deletion"; must name the app; retained data disclosed | ✅ `/legal/delete-account`, no sign-in, names Hey, lists what is kept (reports, audit trail, ≤ BACKUP_DAYS backups) and an email route with a 30-day promise | `server/app/routers/legal.py:623-710, 813-818` — **must be live on the permanent HTTPS host and pasted into Play Console** |
| Server side | ✅ `DELETE /api/me` with `{"confirm":"DELETE"}` | `server/app/account.py` |

### User-generated content — report / block / moderation

| Requirement | Server | iPhone | Android |
|---|---|---|---|
| Terms that define and prohibit objectionable content, accepted before use (Play UGC; Apple 1.2) | ✅ terms "Acceptable use" + "Zero tolerance"; unticked checkbox, version recorded | ✅ | ✅ |
| In-app reporting (Play UGC; Apple 1.2) | ✅ `POST /api/reports` (`routers/reports.py:47`), 10/hour limit, server-side check of each disclosed message id | ✅ `ReportSheet`, "Report and block" | ❌ **missing** |
| In-app blocking (Play: required for 1:1 messaging) | ✅ `POST /api/users/{id}/block` (`routers/people.py:213`) | ✅ | ✅ `Chat.kt:359`, `Profile.kt:389,463` |
| Acting on reports / "timely responses" | ⚠️ `python -m app.tools.reports list/show/resolve --ban`; suspended accounts refused at sign-in and on every request (`security.py:100`, `ws.py:97`). No alert to the operator | — | — |
| Apple 1.2 "a method for filtering objectionable material" | ⚠️ message content cannot be filtered (E2EE). Server-visible text (names, usernames, bios, group names/descriptions) is **not** filtered | — | — |
| Published contact information | ⚠️ `/legal/support` — `CONTACT_EMAIL` still unset (renders a TODO banner) | — | — |

### Permissions and their justifications

| Permission | Used for | Justified in |
|---|---|---|
| `CAMERA` | face check, ID photo, QR, view-once room check, photos/video | manifest comment; `android/PLAYSTORE.md`; iOS `NSCameraUsageDescription` (`ios/project.yml:118`) |
| `RECORD_AUDIO`, `MODIFY_AUDIO_SETTINGS` | voice notes, calls | `PLAYSTORE.md` (RECORD_AUDIO); `NSMicrophoneUsageDescription` (`:119`). `MODIFY_AUDIO_SETTINGS` is a normal permission (no declaration) |
| `ACCESS_FINE/COARSE_LOCATION` (foreground only) | place locks, on-device | `PLAYSTORE.md`; `NSLocationWhenInUseUsageDescription` (`:121`). No background location → no Play location declaration |
| `POST_NOTIFICATIONS` | notifications | asked after sign-up (`docs/STATUS.md`) |
| `USE_FULL_SCREEN_INTENT` | ringing incoming call | Play declaration needed (calling app) — `PLAYSTORE.md` "Declarations" |
| `USE_BIOMETRIC`, `VIBRATE`, `INTERNET`, `ACCESS_NETWORK_STATE` | lock, haptics, network | normal permissions |
| From `firebase-messaging` (merged manifest): `WAKE_LOCK`, `com.google.android.c2dm.permission.RECEIVE` | FCM delivery | normal; **check the merged manifest has no `com.google.android.gms.permission.AD_ID`** — Play's advertising-ID declaration says "not used" (`PLAYSTORE.md:351`) |
| `<queries>` for launcher apps (not `QUERY_ALL_PACKAGES`) | decoy picker, on-device | `DATA-SAFETY.md` |
| iOS `NSPhotoLibraryAddUsageDescription`, `NSFaceIDUsageDescription` | save media, Face ID unlock | `ios/project.yml:120,122` |

### Age rating

Answers in `docs/store/CONTENT-RATING.md` are consistent with the code (min age 13, `routers/auth.py:274`; no ads, no
purchases, no in-app browser). Apple's new questionnaire (4+/9+/13+/16+/18+, answers required since 31 Jan 2026 —
[Age Rating Updates](https://developer.apple.com/support/upcoming-requirements/requirement-20260131a)) is answered
there; recommendation 16+ on Apple, target audience 13+ on Play, unchanged. **The IARC moderation answer for Android
must wait for Android Report.**

### Screenshots and feature graphic

`docs/store/SCREENSHOTS.md` now explains how to use the CI screenshot artifacts (`android-screenshots`,
`ios-screenshots`, the walk's `walk.xcresult` export) to plan the shoot, and why none can be uploaded as-is (debug
builds with `DEMO_OTP` on and the server row visible, wrong sizes, missing key frames).

---

## 8. Consistency, and placeholders the owner must fill

| Item | Value everywhere it appears | Consistent? |
|---|---|---|
| App version | Android `8.0` (18), iOS `8.0` (19), server `8.0.0` (`server/app/main.py:77`), store docs "8.0" | ✅ (Android Settings footer fixed by android-ui) |
| Legal version | `2026-12-18` privacy + terms (`legal.py:42-45`); store docs say "read it off `GET /api/legal/version`" | ✅ |
| Biometric consent version | `2026-11` (`legal.py:55`, `routers/verify.py`), `DATA-SAFETY.md` | ✅ |
| App name | "Hey: Private Messenger" (both stores); app label "Hey" | ✅ |
| Bundle / application id | `co.peacehaven.hey` (both) | ✅ |
| Minimum age | 13 (server, pages, store docs) | ✅ |
| Company legal name | `LEGAL_COMPANY` unset → TODO banner on all four pages; `[Company legal name]` in `LISTING-COPY.md` copyright and `marketing/LAUNCH-PLAN.md` | ⚠️ owner |
| Support email | `CONTACT_EMAIL` unset; Play listing says "the same address as `CONTACT_EMAIL`" | ⚠️ owner |
| Address, jurisdiction | `LEGAL_ADDRESS`, `LEGAL_JURISDICTION` unset | ⚠️ owner |
| Backups | `BACKUP_DAYS` default 14 (≤ 30, so the page is publishable) | ✅ if the real backup job matches |
| Domain | `hey.your-domain.com` in `LISTING-COPY.md` (lines 10, 26, 27, 266, 267), `DATA-SAFETY.md`, `REVIEW-NOTES.md`, `PRE-SUBMIT.md`; `hey.serverUrl` / `HEY_SERVER_URL` for the builds | ⚠️ owner |
| Review accounts | `<phone 1/2>`, `<code 1/2>` in `REVIEW-NOTES.md` → `REVIEW_PHONE(_2)` / `REVIEW_CODE(_2)` | ⚠️ owner |
| Review contact | `<contact name>`, `<contact phone>`, `<contact email>`, `<hours, time zone>` in `REVIEW-NOTES.md` | ⚠️ owner |
| Firebase (if push on Android) | four `hey.firebase.*` values in `local.properties` / CI secrets | ⚠️ owner decision |
| Licence | none | ⚠️ owner decision |

No `lorem`, no `example.com` in any owned doc (the only "lorem" is "not lorem" in `SCREENSHOTS.md`). The `TODO`s in
`PRE-SUBMIT.md` refer to the legal pages' own TODO banner; the ones in `marketing/LAUNCH-PLAN.md` are owner tasks.

---

## 9. Requests for other owners (exact changes)

**server-qa — `server/app/routers/legal.py`** (wording changes need a new date in `LEGAL_VERSIONS` and the new digest in
`PUBLISHED`, `server/tests/test_store_80.py`; do them together, before launch):

1. `:433-436` (privacy) — replace the "Android today…" sentences with the Google/FCM paragraph in
   `docs/store/CONFLICTS.md` #9. **Required before any Firebase-on Android bundle ships.** Note that
   `server/tests/test_legal_pages.py:297-302` (`test_the_page_does_not_claim_android_push_goes_through_google_today`)
   currently pins the stale sentence ("the current Android app does not use it yet"); it must be rewritten to pin the
   new one (e.g. assert "Firebase Cloud Messaging" and "Google is a company in the United States" appear).
2. `:735-736` (support) — "On Android, notifications reach you when Hey is closed only if this Hey service has
   notifications set up; otherwise open Hey to catch up."
3. `:564-565` (terms) — either store a reason on ban and return it, or: "If we suspend your account we will tell you
   that it has been suspended when you try to sign in; write to {email} to ask why, or if you think we got it wrong."
4. `:222-223`, `:496` (privacy) — "safety numbers" → "the code on the chat's Line page (the pair alias)".
5. `:629-637` (delete-account, no version needed) — "type **DELETE** (and your app lock PIN, if you set one)".

**server-qa — other server files:**

6. `server/START-SERVER.bat:19` — append `--log-level warning` (the privacy policy's "set up the way we recommend").
7. Optional, Apple 1.2 "filtering": a small server-side word filter on `name`, `username`, `headline`, `bio`, group
   `name`/`description` (the only user text the server can see).
8. Optional: log a warning (or email the operator) when a report is filed, so "reviewed within 24 hours" is
   keepable.

**android-ui:**

9. Add **Report** (blocker): chat ⋮ menu and profile ("Report…"), long-press a message to include it; reasons
   spam / harassment / illegal / other, optional note, ≤ 20 disclosed messages, "Report" and "Report and block";
   `POST /api/reports` with the body iOS sends (`ios/Hey/UI/Screens/AppModel+Screens.swift:36-90`). Disclosure line
   as iOS: "Your phone will send the reported messages to the server operator, decrypted."
10. `ui/screens/Verification.kt:1105` — "Your full ID number is never kept" / "Hey keeps the name, the type of ID,
    its country and expiry, the result, the last four characters of the number, and a keyed code that lets it spot
    the same ID on a second account."
11. `ui/screens/Line.kt:233` (low) — "…asks your own Hey server to follow the link, so the sites it passes through see
    your server, not you."
12. Before release: confirm the merged manifest of the release bundle has no `com.google.android.gms.permission.AD_ID`
    (Play's advertising-ID declaration is "not used").

**ios-ui:**

13. `UI/Onboarding/OnboardingView.swift:751` — "This is what the seal means: a document showed this name is yours.
    Nobody else can get a seal with your document."
14. `UI/Onboarding/OnboardingView.swift:753` — "Other people never see it — only the seal beside your name. If the
    automatic check is unsure, a person at Hey looks at the photos, which are kept encrypted for at most 7 days."
15. `Media/IdCaptureView.swift:456` — "Your full ID number is never stored. …"
16. `UI/Lock/LockViews.swift:101` (low) — "Hey keeps only a scrambled form of your PIN, on this phone, so it can't be
    shown or sent to you — not by Hey, not by your server."

---

**Added in pass 2 (21 Dec):**

17. **server-qa, `server/app/routers/legal.py` privacy "What Hey cannot see"** — while 2026-12-20 is unpublished
    (no extra re-consent), add after the calls bullet: *"<strong>Who is in a group.</strong> Group messages are
    end-to-end encrypted to the group's members, but the member list itself comes from the server and is not yet
    signed, so a Hey server that had been changed to attack it could add a hidden recipient to a group. Comparing
    codes protects one-to-one chats, not group membership."* (SECURITY-AUDIT N2-M5.) Update the page digest pin.
18. **android-ui / ios-ui (low)** — group header "Encrypted · only you and the N members can read this": consider
    "Encrypted for the N members" until N2-M5 is fixed.
19. **android-ui (parity)** — `ui/screens/MyCode.kt:282`: an invite QR read by the camera should pass
    `scannedInPerson = true` to `joinWithAlias`, as iPhone does (`LineAndCode.swift:337`); today an in-person
    invite scan connects but no longer seals on Android.

## 10. Sources consulted (20 Dec 2026)

- Google Play — [User Generated Content policy](https://support.google.com/googleplay/android-developer/answer/9876937):
  terms accepted before UGC; "an in-app system for reporting and blocking objectionable UGC and users"; apps with
  direct messaging "must provide in-app blocking of users".
- Google Play — [Understanding Google Play's app-account deletion requirements](https://support.google.com/googleplay/android-developer/answer/13327111):
  in-app path, a web link resource that names the app, retention disclosed.
- Firebase — [Prepare for Google Play's data disclosure requirements](https://firebase.google.com/docs/android/play-data-disclosure):
  Cloud Messaging collects the app version and a Firebase user agent; Installations generates and collects a FID;
  BigQuery delivery metrics only if enabled.
- Apple — [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) 1.2 (filtering, reporting
  with timely responses, blocking, published contact) and 5.1.1(v) (in-app account deletion).
- Apple — [Age Rating Updates](https://developer.apple.com/support/upcoming-requirements/requirement-20260131a):
  answers to the updated questions required by 31 January 2026.
