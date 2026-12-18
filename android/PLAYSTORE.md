# Hey on Google Play — everything the Console asks for

Android **8.0** (`versionCode 18`, `versionName "8.0"`), package `co.peacehaven.hey`, minSdk 26, targetSdk 36.
Written against what this app and `hey-server` actually do, in December 2026. Where an answer is a judgement call it
says so and recommends one; where something is still missing it is in **[Blockers](#blockers)**, not buried.

Companion documents: `hey-ios/APPSTORE.md` (the same product for the App Store), `prod/VERIFY-CONTRACT.md` §8.0
(what 8.0 had to add), `hey-server/app/routers/legal.py` (the privacy policy and terms the listing links to).

---

## Blockers

Four things stop a submission today. The first one is a hard rejection and cannot be fixed from here.

### 1. 16 KB page size — the four native libraries were raised; confirm them in the Console

Since **1 November 2025** Google Play requires every new app and every update **that targets Android 15 or later
and contains native code** to support 16 KB memory pages. Hey targets 36 and ships four native dependencies, so
this applies — it applied at targetSdk 35 too.
([Play 16 KB announcement](https://android-developers.googleblog.com/2025/05/prepare-play-apps-for-devices-with-16kb-page-size.html?hl=en),
[page-size guide](https://developer.android.com/guide/practices/page-sizes?hl=de).)

8.0 raises all four. **The alignment claims below come from upstream release notes and from other projects'
reports, not from a measurement — Maven Central is not reachable from the machine these changes were made on, so
nobody has read the ELF headers of these exact artifacts.** Treat the table as the reason for each bump, and the
Console as the proof.

| Dependency | Was | Now | Evidence, and what it is for |
|---|---|---|---|
| `net.java.dev.jna:jna` (aar) | 5.13.0 | **5.19.1** | Strongest of the four: 5.13.0 — this app's exact pin — is reported to ship `x86_64/libjnidispatch.so` with 4 KB LOAD alignment. JNA fixed Android alignment in **5.17.0**. Another project cross-checked that cryptographic output is byte-identical between 5.13.0 and 5.19.1, and verified 5.19.1 on a Pixel 6 Pro with `pageSizeCompat=0` and no warning dialog. This is how lazysodium reaches libsodium |
| `com.goterl:lazysodium-android` | 5.1.0 | **5.2.0** | 5.1.0's `libsodium.so` is reported 4 KB-aligned; 5.2.0 bundles libsodium 1.0.20 with 16 KB-aligned binaries. **All** end-to-end encryption |
| `io.getstream:stream-webrtc-android` | 1.3.8 | **1.3.10** | Newest on Maven Central (Sept 2025); another project moved to it specifically for 16 KB alignment. A patch move inside 1.3.x, so API breakage is unlikely. Voice and video calls |
| `com.microsoft.onnxruntime:onnxruntime-android` | 1.18.0 | **1.22.0** | **The weakest evidence, and the one most likely still to fail.** 1.18.0 is reported to emit the alignment warning. Reports conflict above that: one project verified 16384 LOAD alignment on arm64-v8a and x86_64 at 1.22.0, another reported `libonnxruntime4j_jni.so` still unaligned as late as 1.22.2. If the Console flags exactly this library, that is why. The view-once camera check |

`app/build.gradle.kts` also pins `packaging { jniLibs { useLegacyPackaging = false } }`. That is already the AGP 8
default for a release bundle, but it is load-bearing: with it `true`, the `.so` files are packed compressed and
unaligned and the Console's check fails no matter what the libraries do.

**Confirm it, in this order.** The first two need a device; the last needs only an upload.

1. **`./gradlew connectedAndroidTest`** — `HeyProtocolAndroidTest` asserts all 17 protocol-vector checks against
   the `libsodium.so` this build actually ships (see [the crypto safety net](#the-crypto-safety-net)). If
   lazysodium-android 5.2.0 or JNA 5.19.1 computes anything differently, this fails and nothing else needs doing
   until it passes. `./gradlew test` **cannot** tell you this — it runs against the desktop libsodium.
2. On two phones with two accounts: send and open a message, send and open a photo, make a voice call and a video
   call (that is WebRTC), and run a face **and** ID verification (that is ONNX Runtime — the only thing that
   exercises it). A debug build also does one seal/open round-trip at startup and logs loudly under the
   `HeyCrypto` tag if the native library is broken.
3. `./gradlew bundleRelease`, then Play Console → **App bundle explorer** → upload to an internal testing track.
   It reports 16 KB compliance **per native library** and names what still needs updating. Only publish once it
   is clean.

If the Console still flags a library, raise that one alone and repeat steps 1–3. Do not raise several at once: if
something then breaks, you will not know which one did it.

### The crypto safety net

8.0 raises the two libraries that **all** end-to-end encryption depends on. The test that justifies doing that at
all is new, and it is one button:

- **`./gradlew connectedAndroidTest`** (Android Studio: the green arrow next to `HeyProtocolAndroidTest`) runs the
  protocol's fixed test vectors against the `libsodium.so` that lazysodium-android packs into the APK, on a real
  device or emulator. No server, no account, no network — pure maths over fixed inputs.
- The 17 checks are not a copy of the JVM test: both runners drive the same
  `app/src/sharedTest/.../ProtocolVectorChecks.kt`, and each asserts that it drives **every** check, so the two
  legs cannot drift apart or quietly lose coverage.
- `PROTOCOL-vectors.json` is byte-identical in `hey-app3`, `hey-server` and `hey-ios`, and all three assert it. So
  a pass is evidence that a message sealed by this build can still be opened by the web app and the iPhone app —
  interop, not just internal consistency.
- Independently of all that, every value in the vectors file was re-derived from libsodium directly (through
  PyNaCl, no Kotlin and no lazysodium in the path) while 8.0 was being prepared: 37 values reproduced
  byte-for-byte. That says the expected bytes are right for a modern libsodium, which is the question the
  lazysodium 5.1.0 → 5.2.0 move (libsodium 1.0.18 → 1.0.20) raises. It does **not** say the shipped `.so` works —
  only a device can say that, which is what the instrumented test is for.

`./gradlew test` (60 fast JVM tests) stays exactly as useful as it was, and exactly as blind to the native library.

### 2. The reviewer cannot use the app without a server

Hey asks for a server address on its first screen. A Play reviewer with no address sees a dead end and the app is
rejected as broken. You must give them one, under **App content → App access → All functionality is restricted**:

```
Hey connects to a Hey server that you run. For review, use:

  Server address:  https://review.<your-domain>            (keep this running through review)
  Phone number:    +91 90000 00001
  Code:            <the fixed code from REVIEW_ACCOUNTS in the server's .env>
  A second account, to test chatting: +91 90000 00002, same code.

Both accounts are already connected to each other and already verified, so the reviewer can open a chat straight
away. Face and ID verification can be skipped with "Verify later" on both steps.
```

The server already supports exactly this (`settings.review_accounts()` in `hey-server/app/config.py`: a phone
number with a fixed code, no SMS). The review server must stay up for the whole review and every update review —
a `trycloudflare.com` tunnel changes address when it restarts, so use a stable hostname.

### 3. The three legal pages must be reachable and finished

The listing links to them and the Data safety form is checked against them:

| What Play asks for | URL | State |
|---|---|---|
| Privacy policy (required) | `https://<server>/legal/privacy` | Written, but shows `[Company legal name]`, `[Address]`, `[Contact email]`, `[Jurisdiction]` as highlighted placeholders until `.env` is filled in |
| Account deletion (required) | `https://<server>/legal/delete-account` | Being added by the server engineer for 8.0 — confirm it is live before you submit |
| Terms of use | `https://<server>/legal/terms` | Same placeholders |

Fill `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL`, `LEGAL_JURISDICTION` and `LEGAL_UPDATED` in the server's
`.env`, then load all three pages and confirm no brass-highlighted `[placeholder]` is left. A policy with visible
placeholders is a rejection, and these are on purpose impossible to miss.

### 4. Test the Android 16 target on a device

`targetSdk` and `compileSdk` are now 36 and AGP is 8.9.1. Install **Android 16 (API 36)** in Android Studio's SDK
Manager, then `./gradlew clean assembleDebug`. What was audited and what you still have to look at is in
[Android 16 audit](#android-16-audit) — three items need a device.

---

## The lazysodium Java 21 bytecode problem

`lazysodium-android` 5.2.0 is compiled to **Java 21 bytecode** (class major 65; 5.1.0 was 52). Three places could
have been hurt, and only one needed anything:

- **The app's own build — fine.** `compileSdk 36` / AGP 8.9.1 use a D8 that reads class 65, and the owner's Gradle
  JDK is JBR 21 (`org.gradle.java.home` in `gradle.properties`). `sourceCompatibility` / `targetCompatibility` /
  `jvmTarget` stay at **17**: those govern Hey's own source, not what a library was compiled with, and raising
  them would change the app's own bytecode for no reason. **If you ever point Gradle at a JDK older than 21, this
  breaks** — that is the one thing to remember.
- **The JVM unit tests — already handled, now load-bearing.** `app/build.gradle.kts` has always excluded
  `lazysodium-android` from every `*UnitTest` configuration, because lazysodium-java and lazysodium-android
  declare the same classes and only one may be on a classpath. That exclusion is what keeps class-65 bytecode off
  the unit-test classpath entirely, so `./gradlew test` neither knows nor cares what the Android artifact was
  compiled to. The comment there now says so, and warns against loosening the match from `"UnitTest"` to
  `"Test"` — which would strip lazysodium-android out of `androidTest` too and silently gut the one test that
  checks the shipped binary.
- **The instrumented tests — must keep it.** `androidTest` configurations contain "AndroidTest", not "UnitTest",
  so the exclusion leaves them alone and `HeyProtocolAndroidTest` gets the real library. Intentional.

`lazysodium-java` stays at **5.1.4** for the JVM leg: it is the newest desktop artifact, and a version skew
between the two legs does not change expected bytes — the vectors were independently re-derived from a modern
libsodium (see [the crypto safety net](#the-crypto-safety-net)) and libsodium did not change these primitives'
output between 1.0.18 and 1.0.20.

## Android 16 audit

Every behaviour change that applies to apps targeting API 36, checked against this app's code. Source:
[developer.android.com behaviour changes for apps targeting Android 16](https://developer.android.com/about/versions/16/behavior-changes-16?hl=de),
read in full rather than recalled.

| Change | Hey | Action |
|---|---|---|
| **Edge-to-edge enforced**, `windowOptOutEdgeToEdgeEnforcement` ignored | Already edge-to-edge: `enableEdgeToEdge()` in `MainActivity`, and every screen pads with `statusBarsPadding()` / `navigationBarsPadding()`. The opt-out attribute is not used anywhere | **Verified by reading. Check on a device** — walk every screen and look for content under the status bar or the gesture pill |
| **Predictive back**: `onBackPressed()` is no longer called and `KEYCODE_BACK` is no longer delivered | Hey never overrode `onBackPressed()` and never reads `KEYCODE_BACK`; all back handling is Compose `BackHandler`, which goes through `OnBackPressedDispatcher`. `android:enableOnBackInvokedCallback="true"` is now declared so the opt-in is explicit rather than implied by the target level | **Verified by reading. Check on a device** — the back gesture on a chat, the view-once viewer (must close the photo) and the lock screen (must NOT leave Hey) |
| **Orientation / resizability / aspect ratio ignored at sw600dp and up** | `MainActivity` is `screenOrientation="portrait"` and no screen was ever laid out for landscape. A tablet or unfolded foldable would have rotated it | **Fixed**: the documented per-activity opt-out `android.window.PROPERTY_COMPAT_ALLOW_RESTRICTED_RESIZABILITY` is now in the manifest. It is **temporary — it stops working at API 37**, so before the next target bump either lay the screens out for landscape or do not list for large screens |
| **Elegant text height removed** (`elegantTextHeight` ignored) | Not used. Affects Arabic, Thai, Lao, Burmese and several Indic scripts; Hey's UI is English with its own fonts | No action |
| **`scheduleAtFixedRate` catch-up limited to one missed run** | No `Timer` and no `ScheduledExecutorService` anywhere. Hey's one-second sweep is a coroutine `while (true) { … delay(1000) }` in `startTicker()`, which is unaffected | No action |
| **Safer Intents** (`android:intentMatchingFlags="enforceIntentFilter"`) | Opt-in, and **must stay off.** Hey's notification intents are explicit, component-targeted and carry **no action** — and the rule is that an intent with no action cannot match a filter. Turning this on would block every notification tap | **Do not add this flag.** Noted here because it looks like a free security win and is not |
| **Health permissions replace `BODY_SENSORS`** | Not used | No action |
| **Bluetooth bond-loss / encryption-change intents** | Bluetooth not used | No action |
| **`MediaStore#getVersion()` is per-app and opaque** | Hey only uses `MediaStore.EXTRA_OUTPUT` (a camera-capture extra, `Profile.kt`), never `getVersion()` | No action |
| **Owned photos preselected in the photo picker** | Only affects limited-media grants. Hey holds no `READ_MEDIA_*` permission at all and uses the picker for a single image | No action |
| **Local network protection** (opt-in in 16, enforced later) | Relevant later: reaching a Hey server on the same Wi-Fi is local network access. The https-only release build no longer allows a plain-http LAN server, but an `https://192.168.x.x` one is still local. When Google enforces this, Hey will need the new local-network permission or `NEARBY_WIFI_DEVICES` | **Watch.** Nothing to do for this release |

Two things that are commonly mistaken for Android 16 changes and are **not** on that page: foreground-service
restrictions (Hey has no foreground service — see [Declarations](#declarations-play-demands)) and the 16 KB page
size requirement, which is a **Play submission** rule, not an OS behaviour change, and is
[blocker 1](#1-16-kb-page-size--the-native-libraries-almost-certainly-need-updating).

Also note: `res/values/themes.xml` still sets `android:statusBarColor` and `android:navigationBarColor`. Those are
no-ops at API 35+ and lint will say so — they stay deliberately, because minSdk is 26 and Android 8 to 14 still
honour them. Do not "clean them up"; it would regress every device below Android 15.

---

## Store listing

### Identity

| Field | Value |
|---|---|
| App name (30 max) | `Hey: Private Messenger` (22) |
| Short description (80 max) | `End-to-end encrypted chat with verified people. No ads, no tracking, no data.` (77) |
| Category | Communication |
| Tags | Messaging, Privacy |
| Contact email | the same address as `CONTACT_EMAIL` on the server |
| Website | `https://<server>/legal/support` |
| Privacy policy | `https://<server>/legal/privacy` |

### Full description (4000 max)

> **Hey is a messenger built for people who want to know who they are talking to.**
>
> Every message, photo, file, voice note and video is end-to-end encrypted on your phone before it leaves it. The
> Hey server stores them as sealed envelopes it cannot open. Not us, not your network, not anyone who takes the
> server — only the people in the chat.
>
> **Verified people.** Hey can check that an account belongs to a real person whose name matches their ID. The
> check is optional and runs on your own Hey server — your face and your ID are never sent to another company.
>
> **You decide what reaches you.** Per-person permissions: let someone message you but not call you, send photos
> but not files. Change it and it applies instantly. Turn off read receipts. Hide from search. Block and report.
>
> **Things that disappear.** Disappearing messages from five minutes to seven days. View-once photos that your
> phone's own camera protects: it checks that a person is looking and that no camera is pointed at the screen, and
> if one is, the photo is destroyed and the sender is told. Send a message later. Clear a chat on this phone only.
>
> **Private by default, not by setting.** Notifications say "New message" and never the text. Voice notes and calls
> can go out through a voice mask. Lock a chat to a place, so it only opens where you chose. Lock Hey itself behind
> a PIN or your fingerprint. Turn your phone face down to hide it.
>
> **Your server, your rules.** Hey runs on a server you control. There are no ads, no trackers, no analytics, no
> advertising ID, and nothing is sold or shared. Hey never reads your phone's contact list — you connect by sharing
> a code or a QR.
>
> You must be 13 or older to use Hey.
>
> Encryption: X25519 + Ed25519 + XChaCha20-Poly1305 (libsodium), one sealed envelope per device, with a safety
> code you can compare in person.

Do not write "military-grade", "unbreakable" or "nobody can ever read it". Play's Misrepresentation policy covers
security claims, and an overstated one on a messenger listing is a removal risk.

### Graphics

| Asset | Spec | Note |
|---|---|---|
| App icon | 512 × 512 PNG, 32-bit, no alpha | from `res/mipmap-xxxhdpi/ic_launcher.png` — must have **no transparency** |
| Feature graphic | 1024 × 500 PNG/JPG, no alpha | Ink background, the cipher field, the Hey mark and "Private by design." |
| Phone screenshots | 2–8, 16:9 or 9:16, ≥ 1080 px on the short side | see below |
| 7-inch tablet | optional | skip unless you list as tablet-compatible |
| Promo video | optional | skip |

### Screenshots (take these eight, in this order)

Shoot on a 1080 × 2400 device, in light mode, with the two review accounts and a seeded chat. Add a one-line
caption to each in the Console's editor.

1. **Chats list** — four conversations, one unread badge, one pinned, one with "Photo · view once". Caption:
   "Everything end-to-end encrypted."
2. **A chat** — ink bubbles, the lock line under the composer, a sealed-line pair alias at the top. Caption:
   "Only the two of you can open it."
3. **View-once photo** — the viewer with the countdown and "View once · gone when you close it". Caption:
   "Your camera checks the room before it opens."
4. **Per-person permissions** — the Permissions screen with some switches off. Caption:
   "Decide what each person can send you."
5. **Verification** — Settings → Verification showing the face and ID steps. Caption:
   "Verified people, checked on your own server."
6. **Privacy settings** — disappearing messages, voice mask, private notifications. Caption:
   "Private by default, not by setting."
7. **Sealed line** — the Line page with the safety code and both devices. Caption:
   "Compare codes. Seal the line."
8. **Sign-in** — the server address, Log in / Create account, and the Terms checkbox. Caption:
   "Your server. Your rules."

Do not screenshot real people, real phone numbers or a real ID document. Use the review accounts, and for the
verification shots use the "Verify later" state rather than a real face.

---

## Data safety

Play's definition of **collected** is "transmitted off the user's device", and **shared** is "transferred to a
third party". Both are used strictly below. Everything here was checked against `hey-server/app/models.py` and
`hey-server/app/routers/legal.py` — if the server changes, change this with it.

### Overview answers

| Question | Answer | Why |
|---|---|---|
| Does your app collect or share any of the required user data types? | **Yes** | |
| Is all of the user data collected by your app encrypted in transit? | **Yes** | the release build permits no cleartext at all — see below |
| Do you provide a way for users to request that their data be deleted? | **Yes** | in-app (Settings → Delete account, deletes immediately and permanently) and at `https://<server>/legal/delete-account` |
| Does your app have a data-deletion URL? | **Yes** | `https://<server>/legal/delete-account` (Play requires a WEB page, not only an in-app button) |

**Encrypted in transit — Yes, and it is true of the transport, not only of the messages.** The release build's
`app/src/main/res/xml/network_security_config.xml` sets `cleartextTrafficPermitted="false"`, so a store build can
only ever open an https connection, and only against the system trust store (a certificate authority installed on
the phone cannot intercept it). Messages, photos, files and voice notes are additionally end-to-end encrypted
before they reach the transport at all, so the server itself cannot read them either.

What this costs, and how to get it back:

- A plain `http://` address — in practice a Hey server on a laptop on the same Wi-Fi — **cannot be used by a
  release build**. Hey says so in words before it tries ("This build of Hey only connects over https. Use the
  https:// address shown on the laptop.") rather than letting it fail as an unexplained timeout.
- Every `trycloudflare.com` tunnel address is already https, so normal use and normal testing are unaffected.
- **Debug builds still allow plain http**, through `app/src/debug/res/xml/network_security_config.xml`, so LAN
  testing from Android Studio works exactly as before.
- **If you ever need a release build to reach a plain-http server** (a demo on a laptop with no tunnel): change
  the one attribute in `app/src/main/res/xml/network_security_config.xml` from `"false"` to `"true"`, rebuild,
  and change it back before you upload. While it is `"true"` the honest Data safety answer is **No**, so do not
  upload a build in that state.

### Data types

**Personal info**

| Type | Collected | Shared | Optional | Purposes |
|---|---|---|---|---|
| Name | Yes | No | Required | App functionality, Account management |
| Phone number | Yes | No | Required | Account management (sign-in code); never shown to other users and not searchable |
| User IDs | Yes | No | Required | App functionality (account id, @username, invite code) |
| Other info | Yes | No | Partly optional | Date of birth (required, 13+ check and the ID comparison — never shown to anyone else); headline, bio, company, job title, location text, website (all optional free text you type); the encrypted face template and ID check result (optional, consent-gated — see below) |
| Email address | No | | | the app has no email field |
| Address, Race/ethnicity, Political or religious beliefs, Sexual orientation | No | | | |

**Financial info** — none. **Health and fitness** — none. **Calendar** — none.

**Contacts — NO.** This is worth stating on the form and in the listing: Hey never reads the phone's contact list
and holds no `READ_CONTACTS` permission. You connect by sharing a code or scanning a QR.

**Messages**

| Type | Collected | Shared | Optional | Purposes |
|---|---|---|---|---|
| Other in-app messages | Yes | No | Required | App functionality — stored only as sealed envelopes the server cannot open; the `text` column is always NULL |
| Emails, SMS or MMS | No | | | |

**Photos and videos**

| Type | Collected | Shared | Optional | Purposes |
|---|---|---|---|---|
| Photos | Yes | No | Required | App functionality. Two different things: chat photos are encrypted blobs the server cannot open; your **profile photo and group photo are stored unencrypted** so other users can see them (you control who with Settings → Privacy → Profile photo) |
| Videos | Yes | No | Required | App functionality — encrypted blobs only |

**Audio**

| Type | Collected | Shared | Optional | Purposes |
|---|---|---|---|---|
| Voice or sound recordings | Yes | No | Required | App functionality — voice notes, as encrypted blobs. **Calls are never recorded**; audio and video go directly between the two devices |
| Music files, other audio files | No | | | |

**Files and docs** — Yes, collected, not shared, App functionality; encrypted blobs with no real filename, type or
length on the server (the name travels inside the sealed message).

**App activity**

| Type | Collected | Shared | Optional | Purposes |
|---|---|---|---|---|
| Other user-generated content | Yes | No | Required | group names and descriptions, "joined"/"left" notices — these are **not** end-to-end encrypted |
| Other actions | Yes | No | Required | who messaged whom and when, message type and size, read/opened/pinned/scheduled/deleted, the call log, connections and requests, group membership, blocks, last seen, and reports you file |
| App interactions, in-app search history, installed apps | No | | | the decoy-app picker reads the launcher list **on the phone only** and sends nothing |

**Location — NOT collected.** The app reads your location for one feature (locking a chat to a place) and the
coordinates are written to an encrypted file on the phone and **never transmitted**
(`security/LocationLock.kt` — `PlaceLocks` uses `EncryptedSharedPreferences`; nothing posts a position). Play's
form is about data that leaves the device, so both Approximate and Precise location are **No**.
One caveat to be aware of and honest about: `GET /api/geo` lets the server guess your **country from your IP
address** to pre-select the dial code. That is the server seeing an IP, like any web server, not the app sending a
location.

**Device or other IDs — No.** No advertising ID, no device identifier. The "device" rows on the server are
app-generated ids and public keys for one install, created by Hey, not read from the phone.

**App info and performance — No.** There is no crash-reporting, analytics or attribution SDK in the app. Verify
before each release with `./gradlew :app:dependencies` — if Firebase, Crashlytics or an analytics library ever
appears, this answer changes.

### Face and ID verification — say this in the form's description fields

Optional, and nothing happens until the person taps "I agree" on the consent screen (consent version `2026-11`,
recorded with the acceptance). What the server keeps: the face template **encrypted** with a key kept apart from
the database, the name on the ID, document type, issuing country, expiry, the scores, at most the last four
characters of the document number, a keyed HMAC fingerprint of the document number (so one ID can verify one
account; it cannot be turned back into the number), and whether the ID's date of birth agreed with the profile.
What it never keeps: camera frames, ID photos (except encrypted for at most 7 days while a human review is
pending), the full document number, or the date of birth read from the ID. Purpose: **Fraud prevention, security
and compliance** — never advertising, profiling or model training. Deleted with the account.

Some regions treat a face template as sensitive biometric data with its own rules (BIPA in Illinois, the GDPR's
Article 9, India's DPDP Act). Play does not ask about it directly, but the launch countries do. Have a lawyer read
`/legal/privacy` for the countries you list in.

---

## Content rating (IARC questionnaire)

Category: **Social networking / communication**. Answers for Hey:

| Question | Answer |
|---|---|
| Violence — realistic, cartoon, or any depiction | No |
| Sexuality or nudity | No |
| Profanity or crude humour | No |
| Controlled substances — drugs, alcohol, tobacco | No |
| Gambling, simulated gambling, or real-money contests | No |
| Horror or fear themes | No |
| Does the app allow users to interact or communicate with each other? | **Yes** — one-to-one and group chat, voice and video calls |
| Can users exchange user-generated content (text, photos, video, files)? | **Yes** |
| Is that content moderated? | **Partly** — the server cannot read end-to-end encrypted content. Users can block and report; a report discloses only the messages the reporter chooses, and the operator can suspend an account (`python -m app.tools.reports`). Say exactly this in the free-text box — do not claim pre-moderation you do not have |
| Can users share their current location with other users? | **No** — location never leaves the phone |
| Does the app let users purchase digital goods? | No |
| Does the app share the user's personal information with third parties? | No |
| Does the app contain or link to any content that is unsuitable for children? | No |
| Is the app a "news" app? | No |
| Minimum age stated in your terms | 13 |

Expected outcome: **ESRB Teen / PEGI 12 / USK 12 / IARC 12+** with the "Users Interact" interactive element,
because of unmoderated user-to-user content. That is normal for a messenger and matches WhatsApp and Signal.

Under **App content → Target audience and content**, choose **13 and over**. Do NOT opt into the Designed for
Families programme: Hey's terms set 13 as the minimum and the server refuses a date of birth under 13.

---

## Declarations Play demands

### Foreground services — none

Answer the **Foreground service permissions** declaration with **"My app does not use foreground services"**, and
do not add one to the manifest to tick a box.

This is a product limitation you should know about and not advertise around: **Hey's calls do not survive the app
going to the background.** There is no foreground service and no call-style notification backing one, so when the
person leaves Hey during a call, Android is free to freeze the process and the call dies. Video calls get a stay
of execution through picture-in-picture (`MainActivity.enterPipIfVideoCall`). Accordingly:

- Do not write "background calling", "calls keep running" or anything like it in the listing.
- If you add one later you will need `FOREGROUND_SERVICE` plus `FOREGROUND_SERVICE_MICROPHONE` (and
  `FOREGROUND_SERVICE_CAMERA` for video), a `<service android:foregroundServiceType="microphone|camera">`, a
  `CallStyle` notification, and the Console declaration. Start the service from the foreground, when the call is
  answered — starting a microphone-type service from the background throws
  `ForegroundServiceStartNotAllowedException`, which is a crash, not a warning.

### Full-screen intent — declared

`USE_FULL_SCREEN_INTENT` is in the manifest (8.0 added it; without it the ringing notification silently became an
ordinary banner). The Console asks what it is for:

> Hey is a calling app. The only full-screen intent it posts is the ringing notification for an **incoming voice
> or video call**, so the person can answer from a locked screen. It is cancelled the moment the call is answered,
> declined or ends. It is never used for promotions, reminders or anything else.

On Android 14+ this permission is granted to calling and alarm apps on install; Play reviews that the use matches.

### Camera, microphone and location rationale

Answer these in the Console where asked, and keep the same words in the listing's permission section:

| Permission | When it is asked | What for | Where |
|---|---|---|---|
| `CAMERA` | the first time you open a view-once photo, start the face check, photograph your ID, or scan a QR | Front camera: the view-once room check (**on the phone only — frames are never uploaded**) and the face check (frames go to your own Hey server for the check and are deleted as soon as it answers). Back camera: the photo of your ID, and QR codes. Nothing is saved on the phone | `ui/screens/ViewOnce.kt`, `verify/`, `ui/screens/MyCode.kt` |
| `RECORD_AUDIO` | the first time you hold the mic button, or start a call | Voice notes and voice/video calls. Nothing is recorded except a voice note you send | `ui/screens/Chat.kt`, `calls/CallManager.kt` |
| `ACCESS_FINE_LOCATION` / `ACCESS_COARSE_LOCATION` | only when you tap "Lock to where I am now" on a chat | Compares where the phone is with the place you chose, so a chat opens only there. The coordinates are kept in an encrypted file on this phone and are never sent anywhere. There is no background location permission and no location sharing | `security/LocationLock.kt`, `ui/screens/Slash.kt` |
| `POST_NOTIFICATIONS` | once, after sign-in | Message and call notifications. The body is always "New message" — never the text | `notify/HeyNotifications.kt` |
| `USE_BIOMETRIC` | when you turn on fingerprint unlock | Unlocking Hey with the phone's own fingerprint or face. Hey never sees the fingerprint | `security/AppLock.kt` |

**No media permissions.** Hey has no `READ_MEDIA_IMAGES`, `READ_MEDIA_VIDEO` or `READ_EXTERNAL_STORAGE`: photos
and videos come through the Android photo picker and files through the document picker, so there is no Photo and
Video Permissions declaration to fill in. Keep it that way.

**No `QUERY_ALL_PACKAGES`.** The decoy-app picker uses a `<queries>` element scoped to launcher activities, which
needs no declaration. Do not replace it with `QUERY_ALL_PACKAGES` — that one needs a declaration and is usually
refused.

### Other App content answers

| Section | Answer |
|---|---|
| Ads | No ads |
| News app | No |
| COVID-19 contact tracing or status | No |
| Data safety | filled in above |
| Government app | No |
| Financial features | None |
| Health apps | No |
| Advertising ID | **Not used** — do not declare one; there is no ads SDK and no `AD_ID` permission |

---

## Push notifications — not in this build

Android ships **without push**. Notifications appear only while Hey is running with its WebSocket connected: close
the app and messages wait silently until you open it again. The server's push support was APNs-only (iOS); the
server engineer is adding FCM now.

Consequences for the store, today:

- Do not promise notifications in the listing. The copy above does not.
- `google-services.json` is **not needed to build** and the app does not have one. There is no
  `com.google.gms.google-services` plugin in `build.gradle.kts` and no Firebase dependency anywhere — verified
  for 8.0. Keep it that way until push is actually wired up, and keep the file out of git (`.gitignore` now lists
  it).
- When you do wire FCM up, note what the server engineer flagged: **FCM registration tokens are mixed-case
  `[A-Za-z0-9_:-]` strings of up to about 4096 characters, not hex.** Send the token to
  `POST /api/push/register {"platform":"android","token":"<exactly as Firebase gave it>"}` with no lowercasing, no
  trimming and no truncation. (The server's current schema still says `platform: Literal["ios"]` with a hex
  pattern; it is being widened.) Call pushes arrive as high-priority data messages
  `{type:"call",call_id,from,name,kind}` and `{type:"call_end",call_id}`; message pushes carry no content.
- Adding the `google-services` plugin makes `google-services.json` **mandatory at build time**. Before you add it,
  decide whether the owner's build should depend on a Firebase project existing.

---

## Release checklist

Work down this list. Do not skip the device tests: everything below the line was checked by reading the code and
compiling what could be compiled without an Android SDK, never by running the app.

**Build**

- [ ] Android 16 (API 36) installed in the SDK Manager, then `./gradlew clean assembleDebug` passes.
      `targetSdk`, `compileSdk` and AGP are already at 36 / 36 / 8.9.1 — this is the download and the first build
- [ ] `./gradlew connectedAndroidTest` passes on a device — the protocol vectors against the shipped
      `libsodium.so`. Do this FIRST after any native-library change; it is the only test that can see one
- [ ] 16 KB page size reported clean, per library, in Play Console's app bundle explorer
      ([blocker 1](#1-16-kb-page-size--the-four-native-libraries-were-raised-confirm-them-in-the-console))
- [ ] `versionCode = 18`, `versionName = "8.0"` — already set, confirm nothing has reverted them
- [ ] `keystore.properties` exists next to `settings.gradle.kts` with your upload key, and is **not** in git
- [ ] `./gradlew bundleRelease` → `app/build/outputs/bundle/release/app-release.aab` and
      `jarsigner -verify -verbose -certs` names **your** key, not `androiddebugkey`. (8.0 removed the debug-key
      signing config. Without `keystore.properties` the bundle comes out unsigned — that is on purpose.)
- [ ] Play App Signing enrolled, and the upload key backed up somewhere you will still have in five years. Lose
      it and you cannot update this app, ever.
- [ ] Uninstall any debug build from the test phone first — same package name, different signing key, so the
      install will otherwise fail with `INSTALL_FAILED_UPDATE_INCOMPATIBLE`
- [ ] Optional: turn R8 on (`isMinifyEnabled` / `isShrinkResources` in `app/build.gradle.kts`), rebuild, and
      re-run every test below. `proguard-rules.pro` is complete and ready, but this app reaches libsodium through
      JNA by reflection, so an R8 mistake shows up at run time. Not required by Play — leave it off if you are
      short of time

**Server, before you submit**

- [ ] **`DEMO_OTP` is OFF** in the server's `.env`. With it on, the server hands the sign-in code back to the app
      and Hey prints it on the code screen with a "Skip for now" button — for *any* phone number. That is a
      complete sign-in bypass for anyone who can reach the server, and it is on the screenshot a reviewer takes
- [ ] `REVIEW_ACCOUNTS` holds exactly the two numbers you put in App access, and nothing else
- [ ] SMS (Twilio) is configured and a real code arrives on a real number, or the listing must not claim sign-in
      works for the public
- [ ] `/legal/privacy`, `/legal/terms`, `/legal/delete-account` and `/legal/support` all load over **https**
- [ ] `GET /api/legal/version` answers, and the version it declares matches the date on the pages — the Android
      app records exactly that string against the account when the box is ticked

**Console**

- [ ] Data safety form filled in from [above](#data-safety) — "encrypted in transit" is **Yes**, which is only
      true while `network_security_config.xml` says `cleartextTrafficPermitted="false"`
- [ ] Content rating questionnaire answered and the certificate issued
- [ ] Target audience: 13 and over; not in Designed for Families
- [ ] App access: the review server and both review accounts ([blocker 2](#2-the-reviewer-cannot-use-the-app-without-a-server))
- [ ] Privacy policy URL and account-deletion URL both load, with no `[placeholder]` left
      ([blocker 3](#3-the-three-legal-pages-must-be-reachable-and-finished))
- [ ] Full-screen intent declaration answered
- [ ] Foreground services: "does not use"
- [ ] Ads: none. Advertising ID: not used
- [ ] Listing text, 512 icon (no alpha), feature graphic, 8 screenshots
- [ ] Countries chosen — and `/legal/privacy` read by a lawyer for each of them, because of the face template

**On a real phone, release build, before you promote it**

- [ ] Fresh install → set a PIN → server address → Create account → **Continue is dead until the Terms box is
      ticked**, and the box is empty when you get there
- [ ] Tap "Terms" and "Privacy Policy" in that row: both open the server's pages in a browser
- [ ] Sign in, sign out, sign in **as the other account**: no chats, pins, mutes, cleared chats, avatars or
      contact names from the first account anywhere (8.0 fixed exactly this)
- [ ] Send and open: a text, a photo, a view-once photo, a file, a voice note. Then a group message
- [ ] A voice call and a video call between the two accounts, both directions (this is the WebRTC bump)
- [ ] A face check AND an ID check run to a result — the only thing that exercises ONNX Runtime, the library
      whose 16 KB alignment is least certain
- [ ] A debug build's log is free of `HeyCrypto` errors at startup (the seal/open self-check)
- [ ] Lock the phone during an incoming call: the call notification takes over the screen, and **Answer** and
      **Decline** on it do what they say (8.0 fixed these: they used to do nothing)
- [ ] Tap a message notification: it opens that chat, not the chat list
- [ ] Airplane mode mid-chat: the error says something useful, nothing crashes, and the message you typed comes
      back to the composer instead of vanishing
- [ ] In the **release** build, type a plain `http://192.168.x.x:8000` address: Hey refuses it in words ("only
      connects over https") instead of timing out. Then your real https tunnel address still signs in
- [ ] On a tablet or an unfolded foldable: Hey stays portrait (the API 36 resizability opt-out is doing its job)
- [ ] Settings → Delete account: the account goes, the app returns to the sign-in screen, and signing in again
      starts a new account
- [ ] Developer options → "Don't keep activities" on, then walk the app: sign-in, a chat, the view-once viewer,
      a call. Nothing should crash or lose the person's place
- [ ] TalkBack on: walk the sign-in screen, the chat list and a chat. The consent row announces as a checkbox,
      toasts are read out, badges say "3 unread messages"

**After submission**

- [ ] Read the pre-launch report. There should be no cleartext-traffic advisory now that the release build
      forbids it — if one appears, a debug resource has leaked into the release bundle (check APK Analyzer →
      `res/xml/network_security_config.xml`)
- [ ] Keep the review server up until the review has finished — and for every update review after that

---

## Known limitations to keep out of the listing

Honest list, so nobody writes a claim the app cannot keep:

1. **No push.** Notifications only while the app is running (see above).
2. **Calls do not survive backgrounding.** No foreground service (see above).
3. **Screenshots of a view-once photo** are blocked on Android with `FLAG_SECURE`, so Android never has to report
   one. An iPhone viewer can screenshot, and then Hey destroys the photo and tells the sender — which is why
   Android understands and displays the `screenshot` flag even though it never sends one.
4. **The room check needs the front camera.** A view-once photo cannot be opened on a phone whose camera is
   refused or broken. It stays unopened rather than opening unchecked, by design.
5. **One server at a time.** No account switching, no multiple servers.
6. **English only.** No translations and no `localeConfig`. Fine to ship; list only countries where that is
   acceptable, or translate first.
7. **Phone-shaped.** `screenOrientation="portrait"`, single-column layouts, and the API 36 resizability opt-out
   holding the portrait lock on large screens. That opt-out dies at API 37. Do not opt into Chromebooks, tablets
   or Play for large screens until the screens have been laid out and tested in landscape.
8. **A release build needs an https server.** Plain http is refused (that is what makes "encrypted in transit"
   true). A laptop server on a LAN therefore needs a tunnel, or a debug build.
