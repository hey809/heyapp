# Hey on Google Play — everything the Console asks for

Android **8.0** (`versionCode 18`, `versionName "8.0"`), package `co.peacehaven.hey`, minSdk 26, targetSdk 36.
Written against what this app and the `server/` codebase actually do, in December 2026. Where an answer is a judgement call it
says so and recommends one; where something is still missing it is in **[Blockers](#blockers)**, not buried.

Companion documents: `ios/APPSTORE.md` (the same product for the App Store), `docs/VERIFY-CONTRACT.md` §8.0
(what 8.0 had to add), `server/app/routers/legal.py` (the privacy policy and terms the listing links to).

> **The listing itself now lives in [`docs/store/`](../docs/store/README.md).** The copy, the screenshot plan, the
> Data safety answers, the content rating and the reviewer notes were rewritten there, counted against each field's
> limit and checked line by line against the code. This file keeps what it is for: the blockers, the Android 16
> audit, the Console declarations, and the Android-specific release checklist. Where a section below was superseded
> it says so and links across, rather than keeping a second copy that will drift.
>
> Three things in this file were found to be wrong while that was done, and are corrected in place below: the 512
> icon's alpha channel, the claim that Play Console has a screenshot caption editor, and the review-account phone
> numbers. The reasoning for each is in [`docs/store/CONFLICTS.md`](../docs/store/CONFLICTS.md).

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
- `PROTOCOL-vectors.json` is byte-identical in all three codebases — `android/app/src/sharedTest/resources/`,
  `server/` and `ios/HeyTests/Resources/` — and all three assert it. So
  a pass is evidence that a message sealed by this build can still be opened by the web app and the iPhone app —
  interop, not just internal consistency.
- Independently of all that, every value in the vectors file was re-derived from libsodium directly (through
  PyNaCl, no Kotlin and no lazysodium in the path) while 8.0 was being prepared: 37 values reproduced
  byte-for-byte. That says the expected bytes are right for a modern libsodium, which is the question the
  lazysodium 5.1.0 → 5.2.0 move (libsodium 1.0.18 → 1.0.20) raises. It does **not** say the shipped `.so` works —
  only a device can say that, which is what the instrumented test is for.

`./gradlew test` (60 fast JVM tests) stays exactly as useful as it was, and exactly as blind to the native library.

### 2. Build the store bundle with the server address built in

**8.1:** set `hey.serverUrl=https://your-server` in `local.properties` (or the `HEY_SERVER_URL` secret for CI, which
refuses to build a release without it). With it set, nobody — user or reviewer — sees a "Server address" box; a debug
build still shows one, for pointing at a laptop. Without it, the first screen is a server address box, a Play
reviewer with no address sees a dead end, and the app is rejected as broken. You must give them one, under **App content → App access → All functionality is restricted**:

**The text to paste is in [`docs/store/REVIEW-NOTES.md`](../docs/store/REVIEW-NOTES.md) §1**, written out in full with
the sign-in steps, where Report / Block / Delete account are, and the two behaviours a reviewer would otherwise file as
bugs (no push, and calls that end on backgrounding).

Do **not** use the `+91 90000 0000X` numbers this file used to print here. They are inside a live Indian mobile range,
and `server/app/config.py` says in as many words to "use numbers that can't belong to a real person, e.g.
`+10000000001`". `ios/APPSTORE.md` §8 drafted a different pair again. Use one pair in both stores —
`REVIEW-NOTES.md` §0 settles it on `+1 000 000 0001` / `+1 000 000 0002`, which `normalise_phone()` in
`server/app/security.py` accepts (8–15 digits).

The server already supports exactly this (`settings.review_accounts()` in `server/app/config.py`: a phone number with
a fixed code, no SMS, even with `DEMO_OTP=false`). The review server must stay up for the whole review and every
update review — a `trycloudflare.com` tunnel changes address when it restarts, so use a stable hostname.

### 3. The three legal pages must be reachable and finished

The listing links to them and the Data safety form is checked against them:

| What Play asks for | URL | State |
|---|---|---|
| Privacy policy (required) | `https://<server>/legal/privacy` | Written, but shows `[Company legal name]`, `[Address]`, `[Contact email]`, `[Jurisdiction]` as highlighted placeholders until `.env` is filled in |
| Account deletion (required) | `https://<server>/legal/delete-account` | **The route now exists** — `@router.get("/delete-account")` in `server/app/routers/legal.py`, with a page body and a nav link. Existing in the code is not the same as reachable on the production host: load it over https before you submit |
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
[blocker 1](#1-16-kb-page-size--the-four-native-libraries-were-raised-confirm-them-in-the-console).

Also note: `res/values/themes.xml` still sets `android:statusBarColor` and `android:navigationBarColor`. Those are
no-ops at API 35+ and lint will say so — they stay deliberately, because minSdk is 26 and Android 8 to 14 still
honour them. Do not "clean them up"; it would regress every device below Android 15.

---

## Store listing

**Superseded by [`docs/store/LISTING-COPY.md`](../docs/store/LISTING-COPY.md) and
[`docs/store/SCREENSHOTS.md`](../docs/store/SCREENSHOTS.md).** Every field is written out there, final, with its limit
and the measured character count beside it, plus a table of every claim in the copy and the file it was checked
against. The drafts that used to sit here have been removed rather than left to drift out of step with it.

What has changed from the draft, and why, in short:

- The lead is now "Most messengers ask you to trust them. Hey lets you check." The old copy led with encryption,
  which every messenger listing leads with.
- The description now says, in the listing, that **this build has no push**, that **calls end when you leave Hey**,
  that **there are no backups**, and that **the server address is typed in by hand**. All four are true of the
  bundle being uploaded, and all four arrive as one-star reviews in week one if the listing does not say them.
- "Notifications say New message and never the text" gained the clause it needed: *and not the sender either unless
  you switch that on*. There is a `notifyMode` setting with a `.sender` mode, so the unqualified sentence was false
  for anyone who turns it on.
- The **first release note** is a first-release note, not an 8.0 changelog. This app has never shipped, so no user
  has ever had 7.x.

The warning that was here stands and is repeated there: **do not write "military-grade", "unbreakable" or "nobody can
ever read it".** Play's Misrepresentation policy covers security claims, and an overstated one on a messenger listing
is a removal risk. Nor "perfect forward secrecy" — Hey does not have it, and the app's own Line page says so.

### Graphics

| Asset | Spec | Note |
|---|---|---|
| App icon | 512 x 512 PNG, **32-bit with alpha**, max 1,024 KB | from `res/mipmap-xxxhdpi/ic_launcher.png`. **Corrected:** this file used to say "no alpha / must have no transparency". Google's spec is "32-bit PNG with alpha" — the alpha channel is part of the format. What is true is the design advice: the artwork must **fill the square**, because Play applies its own shaping and transparent padding comes out as a visibly small icon. ("No alpha" is the feature graphic's rule, below.) |
| Feature graphic | 1024 x 500 PNG/JPG, **no alpha** | Ink background, the cipher field, the Hey mark and a one-line claim |
| Phone screenshots | 2-8; PNG/JPEG, <= 8 MB; each side 320-3,840 px; 9:16 or 16:9; longer side at most 2.3x the shorter | **4 or more at 1080 px minimum, true 9:16 (1080 x 1920)** to stay eligible for Play's recommendation formats. A raw 1080 x 2400 capture is 9:20 and does not qualify - compose onto a 1080 x 1920 canvas. See `docs/store/SCREENSHOTS.md` |
| 7-inch / 10-inch tablet | skip | and do not list for tablets, Chromebooks or large screens at all - see Known limitations 7 |
| Promo video | optional | skip |

### Screenshots

**Superseded by [`docs/store/SCREENSHOTS.md`](../docs/store/SCREENSHOTS.md)**, which gives the eight screens in order,
what each one has to communicate, the caption for each, and the exact canvas to compose them on.

One correction worth carrying here, because it changes the work: this file used to say "add a one-line caption to each
in the Console's editor". **Play Console has no screenshot caption field**, and neither does App Store Connect.
Captions have to be composited into the images before upload. Shooting eight clean captures and planning to caption
them in the Console means doing all eight again.

Still true, and still the most important line in this section: **do not screenshot real people, real phone numbers or a
real ID document.** Use the review accounts, and for the verification shots use the "Verify later" state rather than a
real face. And shoot against a server with `DEMO_OTP` **off**, or the sign-in screenshot will show the code and a
"Skip for now" button.
---

## Data safety and content rating

**Both forms are answered, question by question, in
[`docs/store/DATA-SAFETY.md`](../docs/store/DATA-SAFETY.md) and
[`docs/store/CONTENT-RATING.md`](../docs/store/CONTENT-RATING.md)** - Play's Data safety form and Apple's privacy
label side by side, each answer with the reason and the file that proves it, and the IARC questionnaire with the
free-text box for the moderation question written out. The answers that used to be in this file are all there, plus
the ones Apple asks for, so that the two stores can be kept in step from one place. A false Data safety answer gets an
app removed, not warned, which is reason enough not to maintain two copies of it.

The conclusions are unchanged from what was here: **collect yes, share nothing, encrypted in transit yes, deletion
both in-app and on the web, contacts no, location no, advertising ID no, analytics no.** Two things were added:
Apple's label needs **Audio Data = Yes** (voice notes; this file's Play answer already said yes and the iOS document's
said no), and the policy's location sentence contradicts the app -
[`docs/store/CONFLICTS.md`](../docs/store/CONFLICTS.md) #1 and #3.

Under **App content -> Target audience and content**, choose **13 and over**, and do NOT opt into the Designed for
Families programme: Hey's terms set 13 as the minimum and the server refuses a date of birth under 13.

### What "encrypted in transit = Yes" rests on, and how to break it

This part is Android build behaviour, so it stays here.

The release build's `app/src/main/res/xml/network_security_config.xml` sets `cleartextTrafficPermitted="false"` with
`<certificates src="system" />`, so a store build can only ever open an https connection, and only against the system
trust store - a certificate authority installed on the phone cannot intercept it. Messages, photos, files and voice
notes are additionally end-to-end encrypted before they reach the transport at all, so the server itself cannot read
them either.

What this costs, and how to get it back:

- A plain `http://` address - in practice a Hey server on a laptop on the same Wi-Fi - **cannot be used by a release
  build**. Hey says so in words before it tries ("This build of Hey only connects over https. Use the https:// address
  shown on the laptop.") rather than letting it fail as an unexplained timeout.
- Every `trycloudflare.com` tunnel address is already https, so normal use and normal testing are unaffected.
- **Debug builds still allow plain http**, through `app/src/debug/res/xml/network_security_config.xml`, so LAN testing
  from Android Studio works exactly as before.
- **If you ever need a release build to reach a plain-http server** (a demo on a laptop with no tunnel): change the one
  attribute in `app/src/main/res/xml/network_security_config.xml` from `"false"` to `"true"`, rebuild, and change it
  back before you upload. While it is `"true"` the honest Data safety answer is **No**, so do not upload a build in
  that state.

### The one legal item Play does not ask about

Some regions treat a face template as sensitive biometric data with its own rules (BIPA in Illinois, the GDPR's
Article 9, India's DPDP Act). Play does not ask about it directly, but the launch countries do. Have a lawyer read
`/legal/privacy` **and the in-app biometric consent text** for the countries you list in - `docs/VERIFICATION.md` §6
is the brief to hand them, and it flags that the consent text (version `2026-11`) was never updated when 7.1 added
cross-account face comparison as a new purpose.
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

## Push notifications (Firebase)

**The app half is now built (8.0 wave 3) and is OFF until you give the build four values.** Without them the build is
exactly as before and Hey behaves as before: notifications only while it is open. Nothing crashes, nothing is
logged, and no Firebase code runs (Firebase's own start-up provider is removed from the manifest).

There is still **no `google-services.json` and no google-services Gradle plugin** — on purpose, so the build never
depends on a Firebase project existing. The app reads four values and starts Firebase itself (`notify/HeyPush.kt`).

### Turning it on — about 15 minutes

1. **Create the project.** <https://console.firebase.google.com> → Add project (Google Analytics: not needed, turn it
   off). Note the **Project ID**.
2. **Add the Android app.** Project settings → General → Add app → Android. Package name **`co.peacehaven.hey`**
   (it must be exactly this). Skip "Download google-services.json" — Hey does not use the file — but you may
   download it once just to copy the values out of it.
3. **Copy four values** from Project settings → General (or from that JSON):

   | Put this in the build | Where Firebase shows it | In google-services.json |
   |---|---|---|
   | `hey.firebase.projectId` | Project ID | `project_info.project_id` |
   | `hey.firebase.appId` | the Android app's **App ID**, `1:<number>:android:<hex>` | `client[].client_info.mobilesdk_app_id` |
   | `hey.firebase.apiKey` | Web API key | `client[].api_key[].current_key` |
   | `hey.firebase.senderId` | Cloud Messaging → **Sender ID** (the project number) | `project_info.project_number` |

4. **Put them in `android/local.properties`** (git-ignored — never in `android/gradle.properties`, which is tracked,
   and this repository is public):

   ```properties
   hey.firebase.projectId=your-project-id
   hey.firebase.appId=1:123456789012:android:0123456789abcdef
   hey.firebase.apiKey=your-web-api-key
   hey.firebase.senderId=123456789012
   ```

   For CI (Codemagic) pass them on the command line instead, from secret environment variables:
   `./gradlew bundleRelease -Phey.firebase.projectId=$FIREBASE_PROJECT_ID -Phey.firebase.appId=$FIREBASE_APP_ID
   -Phey.firebase.apiKey=$FIREBASE_API_KEY -Phey.firebase.senderId=$FIREBASE_SENDER_ID`.
   Your user-level `~/.gradle/gradle.properties` also works.

   The app checks them at start-up. A partial or wrong set (an iOS app id, a sender id that is not the number inside
   the app id) leaves push off and writes **one** Logcat line, tag `HeyPush`, naming the value to fix.

5. **Give the server a service account.** Firebase console → Project settings → **Service accounts** → Generate new
   private key. This file is a **private key**: keep it on the server machine only, **outside this repository**,
   e.g. `~/hey-secrets/fcm-credentials.json`. Do not leave it in the repo folder under the name Firebase gives it
   (`<project>-firebase-adminsdk-….json`): that name is not covered by `.gitignore`, and this repository is public.
   Then in `server/.env`:

   ```
   FCM_CREDENTIALS_PATH=/home/you/hey-secrets/fcm-credentials.json
   FCM_PROJECT_ID=your-project-id
   ```

   Restart the server. Either value empty and the server silently skips Android pushes (`server/app/fcm.py`).
6. **Check it.** Install, sign in, allow notifications when Hey asks (the in-app explanation comes first, then
   Android's own dialog — never on launch). Swipe Hey away, send it a message from another account: "Hey · New
   message" should appear. Call it: it should ring full-screen with Answer / Decline.

### What it does, and does not, show

- A message push carries **no content, no sender and no user id** — only an opaque per-chat id. The notification is
  always **"Hey · New message"**, whatever the server puts in the push (`notify/Push.kt` never reads its `title` or
  `body`). Tapping it opens Hey on the chat list.
- A call push carries the caller's name and rings like a call arriving over the WebSocket does.
- A phone that is signed out shows nothing, even if the server still has its token; signing out also unregisters it.
- The token is sent exactly as Firebase gave it (mixed-case, up to ~4096 characters): no lowercasing or trimming.

### Before you change the store listing

The listing (`docs/store/LISTING-COPY.md`, `docs/store/REVIEW-NOTES.md`) still says this build has **no push** — and
for a bundle built without the four values that is still true. **Change that copy only for a bundle built with
them**, after step 6 works on a real phone.

**Not verified here:** no build has been run with Firebase — there is no network to Google's Maven or to FCM in the
environment this was written in. The BoM version (35.3.0, `gradle/libs.versions.toml`) was checked against Firebase's
release notes; the code was type-checked against stubs and its behaviour exercised with and without values. The first
real check is your build, then step 6.

---

## Upload key and Play App Signing

Do this once. **OWNER**, on any computer with a JDK (Android Studio ships one: `keytool` is in its `jbr/bin`).

1. Make the upload key. Pick a long password and write it in your password manager *before* you press Enter:
   ```
   keytool -genkeypair -v -keystore hey-upload.jks -alias hey-upload -keyalg RSA -keysize 4096 -validity 10000
   ```
   It asks for a name and organisation: use the legal entity's.
2. Back up `hey-upload.jks` and its password in two places you will still have in five years. With Play App
   Signing, Google can reset a lost *upload* key after identity checks, but that takes days and blocks every update.
   Never commit it (`*.jks` is gitignored) and never email it.
3. Turn it into the four GitHub secrets (Settings ▸ Secrets and variables ▸ Actions):

   | Secret | Value |
   |---|---|
   | `ANDROID_KEYSTORE_BASE64` | Linux/macOS: `base64 -w0 hey-upload.jks` (macOS: `base64 -i hey-upload.jks`). Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("hey-upload.jks"))` |
   | `ANDROID_KEYSTORE_PASSWORD` | the keystore password |
   | `ANDROID_KEY_ALIAS` | `hey-upload` |
   | `ANDROID_KEY_PASSWORD` | the key password (the same as the keystore password unless you chose another) |

4. Actions ▸ **Android** ▸ Run workflow ▸ tick "Also build a signed release .aab". The job refuses to start without
   the secrets or without `HEY_SERVER_URL`, and checks the bundle came out signed.
5. Play Console ▸ create the app ▸ upload that `.aab` to **Internal testing**. New apps are enrolled in **Play App
   Signing** automatically: Google holds the app-signing key and your `hey-upload.jks` only proves uploads are
   yours. Accept it; do not opt out.
6. Each later release: raise `versionCode` in `app/build.gradle.kts` (it is **not** automatic on Android) and
   repeat step 4. `docs/RELEASE.md` §2 has the rule.

**Push in the store build — known gap.** The signed-release job does not pass the four `hey.firebase.*` values, so a
CI-built `.aab` is a *Firebase-off* build (no notifications while Hey is closed) even after you set up Firebase. Until
the workflow passes them (requested of the CI owner), either accept a Firebase-off first release — and use the
Firebase-off wording in the Data safety form and the review notes — or build the bundle locally with
`local.properties` holding the four values. Whichever you ship, the Data safety "Device or other IDs" answer must match
it (`docs/store/DATA-SAFETY.md`).

---

## Release checklist

Work down this list. Do not skip the device tests: everything below the line was checked by reading the code and
compiling what could be compiled without an Android SDK, never by running the app.

> For the order to do this in **alongside** the server work, the legal pages, the App Store side and the listing
> itself, see [`docs/store/PRE-SUBMIT.md`](../docs/store/PRE-SUBMIT.md). It sequences both stores and flags what must
> be true before Submit; this list stays the Android-specific detail inside it.

**Build**

- [ ] Android 16 (API 36) installed in the SDK Manager, then `./gradlew clean assembleDebug` passes.
      `targetSdk`, `compileSdk` and AGP are already at 36 / 36 / 8.9.1 — this is the download and the first build
- [ ] `./gradlew connectedAndroidTest` passes on a device — the protocol vectors against the shipped
      `libsodium.so`. Do this FIRST after any native-library change; it is the only test that can see one
- [ ] 16 KB page size reported clean, per library, in Play Console's app bundle explorer
      ([blocker 1](#1-16-kb-page-size--the-four-native-libraries-were-raised-confirm-them-in-the-console))
- [ ] `versionCode = 18`, `versionName = "8.0"` — already set, confirm nothing has reverted them
- [ ] Upload key made and backed up, and the four `ANDROID_*` secrets set ([Upload key and Play App Signing](#upload-key-and-play-app-signing));
      for a local build, `keystore.properties` exists next to `settings.gradle.kts` instead, and is **not** in git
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
- [ ] `REVIEW_PHONE` / `REVIEW_PHONE_2` (and their codes) hold exactly the two accounts you put in App access
- [ ] The server's readiness check says **READY** (`docker compose exec hey python -m app.tools.ready`, or READY-CHECK.bat)
- [ ] SMS (Twilio) is configured and a real code arrives on a real number, or the listing must not claim sign-in
      works for the public
- [ ] `/legal/privacy`, `/legal/terms`, `/legal/delete-account` and `/legal/support` all load over **https**
- [ ] `GET /api/legal/version` answers, and the version it declares matches the date on the pages — the Android
      app records exactly that string against the account when the box is ticked

**Console**

- [ ] Data safety form filled in from [`docs/store/DATA-SAFETY.md`](../docs/store/DATA-SAFETY.md) Part 1 —
      "encrypted in transit" is **Yes**, which is only true while `network_security_config.xml` says
      `cleartextTrafficPermitted="false"`
- [ ] Content rating questionnaire answered from
      [`docs/store/CONTENT-RATING.md`](../docs/store/CONTENT-RATING.md) Part 1, and the certificate issued
- [ ] Target audience: 13 and over; not in Designed for Families
- [ ] App access: the review server and both review accounts
      ([blocker 2](#2-the-reviewer-cannot-use-the-app-without-a-server), and the text to paste is in
      [`docs/store/REVIEW-NOTES.md`](../docs/store/REVIEW-NOTES.md) §1)
- [ ] Privacy policy URL and account-deletion URL both load, with no `[placeholder]` left
      ([blocker 3](#3-the-three-legal-pages-must-be-reachable-and-finished))
- [ ] Full-screen intent declaration answered
- [ ] Foreground services: "does not use"
- [ ] Ads: none. Advertising ID: not used
- [ ] Listing text from [`docs/store/LISTING-COPY.md`](../docs/store/LISTING-COPY.md); 512 icon (32-bit PNG **with**
      alpha, artwork filling the square); feature graphic (no alpha); 4–8 screenshots composed at 1080 × 1920 with
      their captions baked in
- [ ] Countries chosen — and `/legal/privacy` **and the in-app biometric consent text** read by a lawyer for each of
      them, because of the face template

**On a real phone, release build, before you promote it**

- [ ] Fresh install → Create account → **Continue is dead until the Terms box is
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

## Known limitations

Honest list, so nobody writes a claim the app cannot keep.

**Some of these are now stated in the listing itself** rather than merely kept out of it — items 1, 2, 6 and 9 below,
plus the fact that on Android the person types the server address by hand. A user who discovers any of them after
installing leaves a one-star review, and saying them out loud is on-brand for a privacy app. See
`docs/store/LISTING-COPY.md`, "GOOD TO KNOW BEFORE YOU INSTALL". The rest stay out of the listing because they are
implementation detail rather than expectation-setting.

1. **No push unless the build has the Firebase values.** Without them, notifications only while the app is running (see "Push notifications (Firebase)").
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
9. **No backups, and no forward secrecy yet.** Two things the app states plainly on its own Line page, and the
   listing must therefore never contradict. *No backups:* "Your keys never leave this phone. If you uninstall Hey or
   lose the phone, old messages can't be opened again, and a newly linked browser only sees messages from the moment
   it was linked." *No double ratchet:* "Each message uses a fresh key, and the keys that receive messages change
   every week. Someone who stole this phone's current keys could open up to the last two weeks of messages sent to
   it. Hey doesn't use a double ratchet yet." Never write "perfect forward secrecy" or anything like it in a listing,
   a press line or an investor deck while that sentence is in the app.
