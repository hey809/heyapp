# Hey — status, 19 December 2026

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
- Message order uses the server's clock rather than the sealed send time.
- Nothing has run on a physical phone yet.
