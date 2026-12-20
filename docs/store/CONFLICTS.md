# Where the code, the policy and the store docs disagree

Found while writing this pack. Each item says what the three sources say, which one is wrong, who owns the fix, and
what happens if it ships unfixed. **Nothing here was fixed by guessing**, and nothing outside
`android/PLAYSTORE.md`, `ios/APPSTORE.md` and `docs/store/` was touched.

Ordered by what it costs if it ships.

## Status on 20 December 2026 (night-2 re-check against the code) — updated 21 Dec, pass 2

| # | Item | Status now |
|---|---|---|
| 1 | Policy said "no location feature" | **Resolved** — `/legal/privacy` 2026-12-18 describes place locks correctly (`server/app/routers/legal.py:237-246`) |
| 2 | Two review-account pairs | **Resolved** — `PLAYSTORE.md` and `APPSTORE.md` both point at `REVIEW-NOTES.md` §0 (`+1 000 000 0001/2`) |
| 3 | Audio Data missing from the privacy manifest | **Resolved** — `NSPrivacyCollectedDataTypeAudioData` is in `ios/Hey/Resources/PrivacyInfo.xcprivacy` |
| 4 | Screenshot sizes | Stands as written (documentation fix, done) |
| 5 | "Android has no push client" | **Changed** — the Android FCM client now exists (Firebase-on builds only). New conflict: #9 |
| 6–8 | | Stand as written |
| 9 | Policy and support page said Android does not use Google push | **Fixed in the working tree (21 Dec)** — legal version 2026-12-20, `legal.py:433-437`, `:739` |
| 10 | Android had no Report | **Fixed in the working tree (21 Dec)** — `android/.../ui/ReportActions.kt`; entries in `Chat.kt:365,862`, `Profile.kt:390,468`, `Groups.kt:1213` |
| 11 | Delete-account page says "type DELETE"; Android did not ask for it | **Resolved in the working tree on 20 Dec** by android-ui (`Profile.kt` `DeleteAccountDialog`: type DELETE + app PIN, like iPhone). One small page edit still suggested |
| 12 | Android Settings showed "Hey 6.1" | **Resolved in the working tree on 20 Dec** by android-ui (`Profile.kt:773` → `BuildConfig.VERSION_NAME`) |
| 13 | In-app ID-check copy overclaimed (both apps) | **Fixed in the tree (21 Dec)** — `OnboardingView.swift:751,753`, `IdCaptureView.swift:456`, `Verification.kt:1107` now use the requested wording |
| 14 | Terms promised a suspension reason | **Fixed in the working tree** — terms 2026-12-20 `legal.py:567` "tell you that it has been suspended" |
| 15 | `START-SERVER.bat` logged every request | **Fixed in the working tree** — `--log-level warning` (`START-SERVER.bat:19`) |
| 16 | "Safety numbers" vs "pair alias" | **Fixed in the working tree** — `legal.py:222-223,498` now say "the code on the chat's Line page (the pair alias)" |

The new items are written out at the end of this file (§9–§16). The full claim-by-claim audit is
[`../trust/CLAIMS-CHECK.md`](../trust/CLAIMS-CHECK.md).

---

## 1. The privacy policy says Hey has no location feature. It has one. — **report, do not fix here**

| Source | What it says |
|---|---|
| `server/app/routers/legal.py`, `/legal/privacy`, "What Hey cannot see" | "**Where you are.** Hey has no location feature and the server stores no location." |
| `android/app/src/main/AndroidManifest.xml` | declares `ACCESS_FINE_LOCATION` and `ACCESS_COARSE_LOCATION`, plus three `android.hardware.location*` features |
| `ios/project.yml` | `NSLocationWhenInUseUsageDescription: Hey checks where you are only to open chats you locked to a place. Your location never leaves this phone.` |
| `android/.../security/LocationLock.kt`, `ios/.../Core/Security/LocalStores.swift` | the place-lock feature: coordinates in `EncryptedSharedPreferences` / the Keychain, never transmitted |

**The second half of the policy sentence is right; the first half is wrong.** The server really stores no location.
But "Hey has no location feature" is a statement about the app, and the app has one, declares two permissions for it,
and asks the user for it by name.

**Why it matters more than it looks.** A Play reviewer comparing the declared permissions with the linked privacy
policy finds the app asking for precise location and the policy saying the feature does not exist. That is the exact
shape of a Data safety / policy mismatch, and the fact that the real answer is more privacy-protective than the policy
claims will not stop the flag.

**It does not change the Data safety answer.** Location stays **No** on Play and **No** on Apple's label: nothing is
transmitted, which is the test both forms apply. See `DATA-SAFETY.md`.

**Owner of the fix:** whoever owns `server/app/routers/legal.py`. Suggested replacement, which keeps the sentence's
promise and makes it true:

> **Where you are.** The Hey server stores no location, ever. Hey can lock a chat to a place, which means your phone
> compares where it is with the place you chose — that comparison happens on your phone and the coordinates are kept
> in encrypted storage there and never sent to us. The only other thing close to it is the *country* guessed from
> your connection, used to pre-fill the dialling code on the sign-in screen, which is not stored, and the "Location"
> text you may type on your own profile.

**The cost of fixing it is normally not zero.** Changing the wording of a legal page requires a **new dated version**
in `LEGAL_VERSIONS` and a matching entry in `PUBLISHED` in `server/tests/test_store_80.py` — `page_digest()` hashes
the page body and that test pins every published version to the wording it was published with. A new version makes
`GET /api/me` report `terms_current: false` for every existing account, which puts the "We've updated our Terms"
screen in front of everyone.

**Right now that cost is zero, and it will not be again.** While this pack was being written, `LEGAL_VERSIONS` moved
from `2026-12-16` to `2026-12-18` — someone is publishing a new dated version of both pages tonight. **The location
sentence should go into that same version.** Doing it now costs one edited paragraph; doing it next month costs
another version bump and a re-consent prompt for every user who has signed up by then. The sentence above is still
wrong in `server/app/routers/legal.py` as of this writing (line ~237), so it has not been picked up yet.

**Whoever is editing `server/app/routers/legal.py` tonight: this is for you, and it is one paragraph.**

---

## 2. The two review-account pairs contradict each other, and one of them could ring a real person

| Source | Numbers | Code |
|---|---|---|
| `android/PLAYSTORE.md` blocker 2 | `+91 90000 00001`, `+91 90000 00002` | "the fixed code from `REVIEW_ACCOUNTS`" |
| `ios/APPSTORE.md` §8 | `+1 000 000 0001`, `+1 000 000 0002` | `246810` |
| `server/app/config.py` | — | comment: "Use numbers that **can't belong to a real person**, e.g. `+10000000001`" |

Both sets are placeholders and both files say so, so this is not a live bug — but on launch day, under time pressure,
two different "demo account" numbers in two open documents is how a reviewer ends up with credentials that were never
created on the server. That is a straight rejection with a week's round trip.

Worse, `+91 90000 0000X` is inside a **live Indian mobile range**. If the owner types it into `REVIEW_PHONE` thinking
it is reserved, no SMS is sent (review accounts never trigger one), but the number in the Play listing is a real
person's number, and the server has an account keyed to it.

**Resolution:** use one pair, `+1 000 000 0001` / `+1 000 000 0002`, in both stores, as `server/app/config.py` itself
suggests. `normalise_phone()` in `server/app/security.py` accepts any 8–15 digits, so it validates.
`REVIEW-NOTES.md` §0 is written that way and both `PLAYSTORE.md` and `APPSTORE.md` now point at it.

---

## 3. Apple's label and the privacy manifest both say Audio Data is not collected. Voice notes say otherwise.

| Source | What it says |
|---|---|
| `ios/APPSTORE.md` §4 | "User Content → Audio Data — **No** — Voice notes and calls are end-to-end encrypted; calls are never recorded." |
| `ios/Hey/Resources/PrivacyInfo.xcprivacy` | no `NSPrivacyCollectedDataTypeAudioData` row |
| `android/PLAYSTORE.md`, Data safety | "Voice or sound recordings — **Yes** — voice notes, as encrypted blobs. Calls are never recorded" |
| `server/app/models.py` | `Attachment` with `duration_ms`; `Message.kind` includes `audio` |

The claim about calls is correct on both sides — calls go device to device and are never recorded. The claim about
**voice notes** is not: a voice note is a recording the user made, it leaves the device, and the server holds it (as
ciphertext) for the life of the chat. That is the same test under which `APPSTORE.md` §4 itself, quite correctly,
answers **Yes** to Emails or Text Messages and to Photos or Videos despite both being end-to-end encrypted. The
Android form already answers Yes. The iOS answer is the odd one out.

**Resolution:** answer **Yes** on the App Privacy label, purpose App Functionality, linked, no tracking, and say in
the purpose text that calls are never recorded. `DATA-SAFETY.md` is written that way.

**This needs one more change that is not in this role's files:** a `NSPrivacyCollectedDataTypeAudioData` dict must be
added to `ios/Hey/Resources/PrivacyInfo.xcprivacy`, or the manifest in the binary and the label in App Store Connect
will disagree — which `APPSTORE.md` §4 itself calls "the most common privacy rejection". **For the iOS build owner.**

---

## 4. `APPSTORE.md` §3's screenshot requirement is out of date, and it is the kind that stops a submission

`ios/APPSTORE.md` §3 says: "iPhone only → the 6.9" set (1320 × 2868) is required; App Store Connect scales it for
smaller iPhones."

Apple's current
[screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications)
say the required iPhone set is **"At least one screenshot for iPhone with Dynamic Island (medium display)"** —
1206 × 2622 or 1179 × 2556. 1320 × 2868 belongs to the *large* Dynamic Island class, which the page lists with no
requirement of its own; providing it is only what removes the conditional requirement for the Face ID (large) set.

Upload 1320 × 2868 alone and App Store Connect reports a missing required size, at the moment the owner thought they
were finished. `SCREENSHOTS.md` §1 gives the two sets to produce. **Fixed by pointing `APPSTORE.md` §3 at it.**

---

## 5. Status items in `PLAYSTORE.md` that have moved on

Not contradictions — things that were in flight when that file was written and are no longer. The blockers themselves
all stand.

| `PLAYSTORE.md` says | Actually, now |
|---|---|
| Blocker 3: the account-deletion page is "being added by the server engineer for 8.0 — confirm it is live before you submit" | The route exists: `@router.get("/delete-account")` in `server/app/routers/legal.py`, with a page body and a nav link. **The "confirm it is live" half still stands** — the code existing is not the page being reachable on the production host over https |
| "Push notifications — not in this build… The server's push support was APNs-only (iOS); the server engineer is adding FCM now" | The **server half is done**: `server/app/fcm.py` exists (FCM HTTP v1, data-only, mirrors the APNs payloads), and `POST /api/push/register` now accepts `platform: Literal["ios", "android"]` in `server/app/schemas.py`. The **app half is not**: there is no Firebase dependency in `android/app/build.gradle.kts`, no `google-services.json`, and nothing anywhere in `android/` calls `push/register`. So the conclusion is unchanged — **Android still has no push, and the listing must not promise it** — but the remaining work is now one client, not a client and a server |

Both are reflected in `PRE-SUBMIT.md`.

---

## 6. Two small things in `PLAYSTORE.md`'s Graphics table

| It says | Google's page says | Effect |
|---|---|---|
| App icon: "512 × 512 PNG, 32-bit, no alpha … must have **no transparency**" | "App icon: 512 x 512 px, **32-bit PNG with alpha**, max 1024 KB" | The alpha channel is part of the required format. The *design* advice underneath it is right — the artwork should fill the square, because Play applies its own shaping and transparent padding comes out as a visibly small icon. Corrected in `SCREENSHOTS.md` §1. ("No alpha" is the **feature graphic's** rule, and that one is stated correctly) |
| Screenshots: "Add a one-line caption to each in the Console's editor" | — | **There is no screenshot caption field in Play Console**, and none in App Store Connect either. Captions have to be composited into the images before upload. If the owner shoots eight clean captures expecting to add captions in the Console, they will have to go back and redo all eight. Corrected in `SCREENSHOTS.md` |

---

## 7. An overclaim in `APPSTORE.md` §3's draft description

The draft says: "Notifications that never show who wrote or what they said."

The second half is always true. The first half is true **by default** and false if the person changes it:
`ios/Hey/App/AppModel.swift` has `notifyMode` defaulting to `.hidden`, with a `.sender` mode that shows the sender's
first name; `android/.../net/Prefs.kt` has the same `notifyMode` key. The remote push payload never carries a sender
(`server/app/push.py` `MESSAGE_ALERT`, `server/app/fcm.py`) — the name appears in locally-raised notifications and
toasts when the person has asked for it.

An incoming **call** notification does carry the caller's display name, because the phone's call screen has to show
who is calling. `/legal/privacy` states this correctly.

**Resolution:** the copy in `LISTING-COPY.md` reads "never the text, and not the sender either unless you switch that
on", on both stores. One clause, and the sentence becomes true.

---

## 8. Not a conflict: three places where the two stores legitimately differ

Listed so nobody "fixes" one to match the other.

| | Why they differ |
|---|---|
| Play Location = No, Apple Location = No, but Apple **Device ID = Yes** while Play **Device or other IDs = No** | Different type definitions. Apple's "Device ID" covers the push token; Play's "Device or other IDs" covers identifiers read *from* the device (advertising ID, Android ID, IMEI, MAC). Hey's `Device.id` is app-generated. Both answers are right |
| Play expects an IARC rating around 12+ / Teen; Apple is answered **16+** | Two unrelated rating systems. IARC computes a rating from the answers; Apple's is chosen. `CONTENT-RATING.md` explains the one consequence worth deciding consciously |
| The iOS description claims things the Android one does not (calls that ring when the app is closed, CallKit, Face ID) and vice versa (typing a server address, the voice mask on calls) | Real build differences, all four verified in `LISTING-COPY.md` §4. The **Fun Room** is a fifth: it exists on the server and on iOS (`ios/Hey/Core/Net/Api.swift`, `server/app/world.py`) and **not on Android** — so it must never appear in the Play listing. This pack leaves it out of both, as a feature too odd to explain in four seconds, not because it is absent |
</content>
</invoke>

---

# New on 20 December 2026

## 9. The privacy policy and the support page say Android does not use Google's push service. The app now can.

| Source | What it says |
|---|---|
| `server/app/routers/legal.py:433-436` (`/legal/privacy`, "Who else receives data") | "**Android today:** the Hey server can send notifications through Google's equivalent (Firebase Cloud Messaging), but the current Android app does not use it yet, so an Android phone's details are not sent to Google for notifications. When the Android app starts using it, we will update this policy first" |
| `server/app/routers/legal.py:735-736` (`/legal/support`) | "On Android, this version of Hey can only notify you while the app is running" |
| `android/app/build.gradle.kts:193-194`; `notify/HeyPush.kt`; `notify/HeyMessagingService.kt`; manifest service `HeyMessagingService` | `firebase-messaging` is linked in; with the four `hey.firebase.*` values Firebase starts at process start, gets a token and the app registers it (`POST /api/push/register`, `net/Api.kt:180`) |

**Which is wrong depends on the build.** A Firebase-off bundle makes the policy true. A Firebase-on bundle makes both
sentences false, and the policy itself promises to change *first*. Google would then also receive the Firebase
installation ID and app version (Firebase's own disclosure page), which the policy does not mention.

**Owner of the fix:** server-qa (`server/app/routers/legal.py`). Proposed text for the next dated version — written to
be true of both builds, so it never has to change again when Firebase is switched on:

> **Google's push service** — on an Android phone where Hey's notifications are set up, your push token and the
> notifications described above go through Google (Firebase Cloud Messaging), to wake your phone. Google sees the
> token, the words "New message", the scrambled chat code and the unread count — and, for a call, the caller's display
> name and account id — plus the identifier and app version that Google's own Firebase software on your phone sends to
> make delivery work. Google is a company in the United States.

and on `/legal/support`: "On Android, notifications reach you when Hey is closed only if this Hey service has
notifications set up; otherwise open Hey to catch up." Bump `LEGAL_VERSIONS["privacy"]` (and support has no version)
and add the new digest to `PUBLISHED` in `server/tests/test_store_80.py`. Doing it before launch costs nobody a
re-consent screen.

## 10. The Terms, the support page and the listing promise Report on every chat and profile. The Android app has none.

| Source | What it says |
|---|---|
| `/legal/terms` (`legal.py:559-561`) | "Every chat and profile has **Report** and **Block**" |
| `/legal/support` (`legal.py:727-729`) | "Open the chat or the person's profile and choose Report or Block" |
| `LISTING-COPY.md` Play description | "Block or report anyone" |
| `android/` | Block in `ui/screens/Chat.kt:359`, `Profile.kt:389,463` (block menu items); **no Report UI and no `/api/reports` call anywhere** |
| `ios/` | Report in `UI/Screens/Chat/ChatTools.swift:576` (`ReportSheet`), `Bubbles.swift:315`, `ProfileScreens.swift:215,252` |
| Server | `POST /api/reports` (`server/app/routers/reports.py:47`) |

**The app is wrong, not the copy.** Google Play requires "an in-app system for reporting and blocking objectionable
UGC and users" ([Play UGC policy](https://support.google.com/googleplay/android-developer/answer/9876937)). **Owner:**
android-ui — a Report entry in the chat ⋮ menu and on the profile (and long-press on a message to include it), with
the same body iOS sends (`ios/Hey/UI/Screens/AppModel+Screens.swift:36-90`): reason `spam|harassment|illegal|other`,
optional note, up to 20 disclosed messages, and a "Report and block" button. Until it ships, the Android build is not
submittable.

## 11. The delete-account page tells everyone to type DELETE. Only the iPhone asks for it.

| Source | What it says |
|---|---|
| `/legal/delete-account` (`legal.py:629-637`) | "Settings → **Delete account** → type **DELETE** → confirm" and "3. Type DELETE to confirm" |
| `/legal/support` (`legal.py:746`) | "open Settings → Delete account and confirm" (correct for both) |
| Android `ui/screens/Profile.kt:740-770` (as first audited) | Settings → Delete account → a confirm dialog with a "Delete account" button. No typing (the app sends `confirm: "DELETE"` itself, `net/Verify.kt:136`). **Later on 20 Dec android-ui replaced it with `DeleteAccountDialog` (`Profile.kt:~803`): type DELETE, plus the app PIN if one is set** |
| iOS `UI/Screens/Settings/SettingsScreens.swift:178-250` | Settings → Delete account → type DELETE **and the app PIN** |

Google Play's page for the deletion URL must reference the app and make the path easy to follow
([Play account deletion requirements](https://support.google.com/googleplay/android-developer/answer/13327111)). A
step that does not exist on Android reads as a broken path. **Now that both apps ask for DELETE**, the page is right
except that it does not mention the PIN. **Owner:** server-qa, optional: "type **DELETE** (and your app lock PIN, if
you set one) → confirm". Settings is reached from the ⋮ / ••• menu on the main screen in both apps. The
delete-account page carries no consent version, so this edit needs no re-consent.

## 12. The Android Settings screen says "Hey 6.1"

*Resolved in the working tree by android-ui later on 20 Dec (`Profile.kt:773` now prints `BuildConfig.VERSION_NAME`);
kept for the record.* `android/app/src/main/java/co/peacehaven/hey/ui/screens/Profile.kt:745` printed the literal `"Hey 6.1"`.
`android/app/build.gradle.kts:57-58` is `versionCode 18`, `versionName "8.0"`; the iPhone reads
`CFBundleShortVersionString` (8.0). A reviewer or a support email quoting "6.1" is a mismatch with the store listing.
**Owner:** android-ui — `"Hey ${BuildConfig.VERSION_NAME}"`.

## 13. In-app ID-check copy says more than the server does

| Where | Says | Code |
|---|---|---|
| iOS `UI/Onboarding/OnboardingView.swift:753` | "**Nobody else ever sees it.** Other people see the seal…" | When the automatic check is unsure, a person at Hey sees the ID photos (kept ≤ 7 days, `verify/store.py:25`) — the policy says so |
| iOS `OnboardingView.swift:751` | "…so **nobody can open a Hey account pretending to be you**" | Anyone can open an *unverified* account with any name; verification is optional. What is true: nobody else can get the seal with *your* document |
| Android `ui/screens/Verification.kt:1105` | "Your ID number is never kept" / "Hey keeps the name, the type of ID, its country and expiry, and the result. **Nothing else off the card.**" | Also kept: the last four characters (`VerifyState.id_number_masked`) and a keyed fingerprint of the number (`doc_fingerprint`) — the policy lists both |
| iOS `Media/IdCaptureView.swift:456` | "Your ID number is never stored." | Same — "full" is missing |

**Owners:** ios-ui and android-ui. Wording in `../trust/CLAIMS-CHECK.md` §2.

## 14. The Terms promise to tell a suspended user the reason. The server only says "suspended".

`/legal/terms` (`legal.py:564-565`): "If we suspend your account **we will tell you the reason** when you try to sign
in". The server answers every request of a banned account with the fixed text `"This account has been suspended."`
(`server/app/security.py:19`) and stores no reason (`User.banned_at` only). **Owner:** server-qa — either store and
return a reason, or (simpler, with the next terms version) say "we will tell you that it has been suspended; write to
us to ask why".

## 15. "Set up the way we recommend, the server keeps no per-request log" vs `START-SERVER.bat`

`/legal/privacy` (`legal.py:307-310`) says the recommended set-up keeps no line per request. `docs/DEPLOY.md:149,190,304`
does recommend `--log-level warning`. But `server/START-SERVER.bat:19` — the starter the README tells a first-time
operator to run — starts uvicorn at its default level, which logs every request with its IP address and path. The
policy is honest about the operator's choice, but the default path contradicts "the way we recommend". **Owner:**
server-qa — add `--log-level warning` (or `--no-access-log`) to `START-SERVER.bat`.

## 16. One feature, three names

The legal pages say "**safety numbers**" (`legal.py:222-223, 496`); the apps say "**pair alias**" and "code"
(`Line.kt`, `LineAndCode.swift`); the listings say "a code both phones work out" and "safety code". A journalist
comparing the policy with the app will ask what a safety number is in Hey. **Owner:** server-qa, at the next dated
version — use "the code on the chat's Line page (the pair alias)". Low.
