# Hey — status, 21 December 2026

## Night 2 (20→21 Dec) — finalising, bug hunt, deployment prep

A ten-person agent team (server QA, security, Android core, Android UI, iOS core, iOS UI, test automation,
release/devops, store/legal/trust, plus the lead) worked through the night. ~40 commits; every one went through CI.

**What CI now proves on every push, on both platforms**, against a real throwaway server and two scripted
people (`server/tools/e2e_peer.py`, which seals and opens messages with the real protocol in Python):
sign-up → PIN → accept a connection request and send one → an end-to-end encrypted chat in both directions →
**a group chat** with both people, replies included → profile → App lock: lock and unlock with the PIN →
sign out. Each step is screenshotted into the log. Both apps seal the new chat context (`to` / `g`) and a
separate implementation opens it — real interoperability, not just self-consistency.

| | Tests now |
|---|---|
| Server | 1047, green on SQLite and PostgreSQL 16 |
| Android | 181 JVM unit tests + 18 crypto checks on an emulator + the full walk |
| iPhone | 115 unit tests + the full simulator walk |

**Security (docs/SECURITY-AUDIT.md, "Night 2")** — a fresh audit found 3 High, 5 Medium, 7 Low; a verification
pass then checked every fix. Fixed tonight, among others:
- An old SMS sign-in token can no longer take over an account; re-registering kills old tokens and sockets.
- iPhone: a `hey://link` web link could pair an attacker's browser in one tap — links can no longer link devices,
  and invites ask first. Only an in-person QR scan marks a contact as verified (both apps).
- Messages now carry which chat they belong to (sealed), so a malicious server can't move them between chats;
  group messages go only to the listed members; caches are keyed by the sealed file hash.
- The lock screen now covers sheets and alerts on iPhone (it didn't); the PIN wait escalates to 1 h and survives
  restarts and clock changes on both apps; Recents thumbnails hidden.
- Tokens no longer travel in URLs (socket token as a subprotocol) and are redacted from every server log.
- Photo uploads must be real images; group photos for members only; CI workflows read-only, actions pinned.

**Bugs fixed (a selection)**: sign-out on iPhone never ended the server session; requests in flight after
sign-out leaked the old account's data; a failed message was lost (now back in the composer, and sends are
idempotent with one safe retry); "Answer" on an Android call notification did nothing; read receipts were sent
behind the lock screen; a large video could crash Android; the keyboard covered the PIN keypad and sign-up
fields on iPhone; Change PIN on Android didn't ask for the current PIN; Delete account was one tap on Android;
inputs that crashed PostgreSQL (NUL bytes, huge numbers) now get clean errors; ringing/connected calls left by a
crash are cleaned up; an intermittent iPhone freeze when a message arrived in an open chat (the main thread
waited on a Keychain write in another thread — moved to a background queue; the chat's scroll-follow logic was
also made loop-proof; first walk after the fix was clean); dozens of TalkBack/VoiceOver, large-text and small-screen fixes on both apps.

**Store blockers closed**: Android now has **Report** (Google Play requires it for chat apps); Privacy/Terms
reachable in-app; delete account asks for DELETE + PIN on both apps; Data safety, privacy labels, listings and
every trust/marketing claim checked line by line against the code (`docs/trust/CLAIMS-CHECK.md`); legal pages
v2026-12-20 corrected (Firebase wording, group-membership limit, suspension wording).

**Deployment is now a checklist**: `deploy/` — Docker + PostgreSQL 16 + Caddy (automatic HTTPS), backups with a
restore drill, upgrade and rollback; `deploy/README.md` goes from a fresh Ubuntu VPS to `https://hey.<domain>` in
13 steps. Upgrading from yesterday's database was tested in place (and rolling back). `python -m app.tools.ready`
refuses to call a server ready while anything is unsafe (demo codes, SQLite, http, weak keys, short admin
password…). Release order and who does what: `docs/RELEASE.md` §0.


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
7. **Deploy the server** with `deploy/README.md` once you have a VPS and a domain, run the ready check, and
   publish legal version 2026-12-20 before the first store upload. Set the `HEY_SERVER_URL` secret (and the four
   optional `HEY_FIREBASE_*` secrets if you want push) so CI builds the store bundle.
8. **Decide** whether the Android store build ships with Firebase push (the privacy policy now covers both).

## Still open in code

- The web app (`server/web`) displays a server-supplied "pair alias", which contradicts the protocol. Its
  source is not in this repository, so it cannot be fixed here.
- Calls have no safety number; forward secrecy is bounded at about two weeks (no double ratchet).
- Nothing has run on a physical phone yet (both apps now run on an emulator / simulator against a real server).
- Group membership is not signed: a modified server could still add a recipient by listing them as a member
  (documented honestly in the trust pages). Fixing it fully is a protocol change.
- Calls don't survive leaving the app on Android (no foreground service — a deliberate Play-policy choice).
- No dark theme; Android keeps the PIN hash in app-private storage until a forgot-PIN reset flow exists.
- The web app (not in this repo) must move to the new socket token handshake and stop using `?token=`.
