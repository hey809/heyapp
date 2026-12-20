# Hey — status, 20 December 2026

## The headline

**Both apps compile.** For the first time, a real Xcode and a real Android build have built Hey from this
repository, on GitHub's machines, and the tests passed:

| | Result on GitHub Actions |
|---|---|
| Server | 901 tests, green on SQLite **and** PostgreSQL 16, plus the protocol-vector check |
| iPhone | Compiled by Xcode, unit tests passed, unsigned `.ipa` built (14 MB) |
| Android | Compiled, unit tests passed, debug APK built, **native libraries verified 16 KB aligned** |
| Android crypto | **All 18 protocol checks passed on a real Android emulator**, through the `libsodium.so` that ships in the APK |

That last line closes the biggest unknown from the 16 KB dependency bump: the encryption library that ships
produces the protocol's exact bytes, which are byte-identical with the server's and the iPhone's.

### Getting the builds

Open github.com/hey809/heyapp → **Actions** → the latest green run → **Artifacts**:

- **Hey-debug-apk** — installs on any Android phone with "Install unknown apps" allowed.
- **Hey-unsigned-ipa** — proves the iPhone build works end to end. It will **not** install on an iPhone as-is
  (see `ios/README-CI.md`); that needs the Apple Developer account.

## What the compiler found on its first run

Five real errors, all fixed: an iOS file-name collision with Xcode's Core ML code generation, two iOS
main-actor isolation errors, an Android null-safety error, and an Android JVM signature clash. Plus three CI
problems (SDK licence step, a script that lost its exit status, a dead `.gitignore` line).

## What the team did overnight (18–19 Dec)

**Security.** An audit found that the server could silently turn a view-once photo into an ordinary one.
Fixed on both apps: the label sealed inside the encrypted message now wins, a mismatch is flagged as
tampering and shown to the user, and each phone keeps its own record of opened view-once photos so a
server cannot reopen one. Also fixed: profile-photo privacy "nobody" was not enforced; account deletion
could leave files behind; `/admin` cookie and logout.

**Server.** Group cap, three races, rate limits per phone number, upload quotas, honest error messages,
health check covers the database, chat-list and download performance.

**Android push.** A Firebase client is built in. With no Firebase values the app builds and runs exactly as
before. Setup steps: `android/PLAYSTORE.md` → "Push notifications (Firebase)".

**Apps.** Sign-up step counter, the ID request explained before the camera opens, permission prompts that
say what still works if refused, a way out of a forgotten PIN on iPhone, and a full accessibility pass on both
apps (contrast, large text, screen readers, touch targets, no 10-second view-once timer).

**Legal pages** (version 2026-12-18) rewritten to match what the code actually does — the old policy said
Hey had no location feature, which was false. `docs/legal/REVIEW-NOTES.md` is the list to hand a lawyer.

**Documents.** `docs/store/` (paste-ready listings, data safety, review notes), `docs/trust/` (how the
encryption works, what the server cannot see, how to check it yourself), `docs/marketing/` (positioning,
launch plan, FAQ, landing page), `docs/SECURITY-AUDIT.md`, `docs/ACCESSIBILITY.md`, `docs/RELEASE.md`.

## Afternoon, 19 Dec — what the real builds and the emulator showed

CI now does more than compile. The Android job runs a real Hey server, installs the app on an emulator, and walks
sign-up screen by screen, logging both a screenshot and what TalkBack would read. The iPhone job screenshots the
simulator at normal and largest text. That turned up problems no test could:

**Fixed**
- **Android lint error**: the Calls notification channel used an invalid importance.
- **Android 12+ phone-to-phone transfer** would have copied Hey's chats and key store to a new phone
  (`allowBackup=false` doesn't stop it). Everything is now excluded.
- **Chat order (security audit M1)**: messages now sort by the sealed send time, so a server can't reorder a chat.
- **PIN screen**: the Continue button was cut off on a 640 dp screen and gone at larger text. Now always visible.
- **PIN before anything**: a new Android user's first screen was "Choose a PIN". It now comes after sign-up, as on iPhone.
- **Server address box**: a new Android user's first screen asked for a server address. Store builds now have it
  built in (`hey.serverUrl` / the `HEY_SERVER_URL` CI secret), as iPhone does.
- **Consent row**: on a small phone "Privacy Policy" was orphaned and the checkbox sat beside neither. It's now one
  sentence, and the box has its own 48 dp target, so a tap aimed at it no longer opens the Privacy Policy.
- **TalkBack read the background digits** ("1 0 0 1 1 0…") on every dark screen. Hidden.
- **The logo announced "Verified"** on the welcome screen. It now reads "Hey".
- **The required date-of-birth field was invisible to TalkBack**, so a blind user couldn't finish signing up. Fixed.
- **The notification prompt interrupted sign-up**, right after the code. It now waits until sign-up is done.
- **iPhone at the largest text size**: the headline, subtitle and helper text truncated, and the logo became "…". Fixed.
- **Android 13+ themed icon** added; the iPhone danger colour now matches Android's contrast-safe value.

## 20 Dec — both apps now sign up for real in CI

**The iPhone app is now driven like a person would.** A new UI test (`ios/HeyUITests/SignUpWalkTests.swift`)
starts a throwaway Hey server on the CI Mac and, in the simulator, creates an account (phone number, Terms tick,
demo code, profile, skip face and ID checks, PIN twice), opens every tab, and sends an end-to-end encrypted
"Message yourself". It passed on its first run. All 23 screens are screenshotted into the log, the same as
Android's walk. Both platforms now prove the whole sign-up-to-first-message path on every push.

**Fixed from what the walks showed**
- **"Wrong code" after a right code (iPhone).** After "Fill in" (and potentially after an SMS autofill), the code
  was sent a second time once the first had worked, so the profile step opened under a red "Wrong code. Check the
  SMS and try again." A code is now sent once, and both apps only verify on the code step. The walk now checks it.
- **12/24-hour time.** Message times were always 24-hour ("15:52") even on phones set to 12-hour, whose status
  bar read "3:52". Both apps now follow the phone's setting, on Android live when it changes.

## What only you can do, in order

1. **Rotate the three credentials that were in the old `.env`**: Twilio auth token, PostgreSQL password,
   admin password. They were in zips, and this repository is public.
2. **Apple Developer account** (longest lead time — apply now) and a **permanent HTTPS address** for the server.
3. **Fill the four legal fields** in `server/.env` and have a lawyer read `docs/legal/REVIEW-NOTES.md`. Two of
   its items could stop a launch: India's DPDP Act treats under-18s as children, and the biometric consent text.
4. **Twilio compliance profile** — still the blocker for real SMS.
5. **Firebase project**, if you want Android notifications while the app is closed.
6. **A licence decision.** There is no `LICENSE` file, so nobody may call Hey "open source" yet.

## Still open in code

- The web app (`server/web`) displays a server-supplied "pair alias", which contradicts the protocol. Its
  source is not in this repository, so it cannot be fixed here.
- Calls have no safety number; forward secrecy is bounded at about two weeks (no double ratchet).
- Nothing has run on a physical phone yet (both apps now run on an emulator / simulator against a real server).
