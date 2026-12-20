# Hey

A messaging app built privacy-first: end-to-end encrypted conversations, verified real identities, and
cryptography the user can actually inspect rather than take on trust.

Three pieces, one repository.

| Folder | What it is | Built with |
|---|---|---|
| [`android/`](android/) | Android app | Kotlin, Jetpack Compose |
| [`ios/`](ios/) | iPhone app | Swift, SwiftUI, XcodeGen |
| [`server/`](server/) | API server, and it serves the web app | FastAPI, PostgreSQL |
| [`docs/`](docs/) | Protocol, deployment, verification, API reference | |
| [`tools/`](tools/) | Repository-wide checks | |

---

## Start here

**Run the server first.** Both apps talk to it, and nothing works without it.

**Trying it on a laptop (Windows):**

```
cd server
SETUP.bat          # installs Python dependencies and, if there is no .env yet, writes one with development values
START-SERVER.bat   # starts it
```

`SETUP.bat` (via `tools/make_env.py`) writes a development `.env` — `HEY_ENV=development`, `DEMO_OTP=true`, fresh
random keys — and keeps any `.env` that already exists. That is for local testing only.

**A real server:** start from the production-safe template instead —

```
cd server
copy .env.example .env      # Windows   (cp on Mac/Linux) — HEY_ENV=production, DEMO_OTP=false
```

— fill in `.env` (every field is explained in the file), then run `SETUP.bat`, `START-SERVER.bat` and
`READY-CHECK.bat`. For a permanent HTTPS host see [`deploy/README.md`](deploy/README.md) and
[`docs/DEPLOY.md`](docs/DEPLOY.md). If you ever use the template on a laptop, set `HEY_ENV=development` and
`DEMO_OTP=true` yourself — for local testing only.

`READY-CHECK.bat` is the one to remember. It checks every setting that must be right before anyone
real uses the server and names each problem with what to do about it.

> **`DEMO_OTP=true` is an authentication bypass.** With it on, the server hands out the sign-in code for
> *any* phone number, so anyone who can reach it can sign in as anyone. It exists so you can test without
> paying for SMS. Turn it off before a real user or a store reviewer sees the server — `READY-CHECK.bat`
> will refuse to pass while it is on.

### Android

Open `android/` in Android Studio and press Run. For an APK: **Build ▸ Build Bundle(s)/APK(s) ▸ Build APK(s)**.

### iPhone

You do not need a Mac. See [`docs/WINDOWS-no-mac.md`](docs/WINDOWS-no-mac.md) and
[`ios/README-CI.md`](ios/README-CI.md) — pushing to this repository builds it on GitHub's Macs. With a Mac:

```
cd ios
brew install xcodegen && xcodegen    # generates Hey.xcodeproj — never edit that by hand
open Hey.xcodeproj
```

---

## Automated builds

Push, and these run themselves. Results under the **Actions** tab.

| Workflow | What it does | Needs an Apple/Play account? |
|---|---|---|
| [`server.yml`](.github/workflows/server.yml) | The full server suite (901 tests on 20 Dec) on SQLite **and** PostgreSQL, plus the protocol-vector check | no |
| [`android.yml`](.github/workflows/android.yml) | Unit tests, lint, debug APK, 16 KB alignment check, **the crypto test on an emulator**, and a sign-up walk with screenshots | no |
| [`ios.yml`](.github/workflows/ios.yml) | Compiles with real Xcode, runs the unit tests, builds an unsigned `.ipa`, and a simulator sign-up walk (`HeyUITests/SignUpWalkTests.swift`) with screenshots | no |
| `ios.yml` / `android.yml`, manual | Signed `.ipa` to TestFlight · signed `.aab` | yes |

Each workflow only runs when its own folder changes, because **GitHub bills macOS runners at 10× the Linux
rate** — so an Android commit never spends iOS minutes.

### The one test that matters most

`android.yml`'s *Crypto on a real Android* job runs `HeyProtocolAndroidTest` on an emulator. It is the only
check that the `libsodium.so` actually packaged in the APK produces the protocol's exact bytes. The JVM
unit tests use *desktop* libsodium, so they would stay green even with the shipped native library broken.
All three platforms assert a byte-identical `PROTOCOL-vectors.json`, so when it passes, it is also evidence
that Android, iPhone and server agree with each other.

`tools/check-vectors.sh` guards that: three copies of the vectors that quietly drift apart would each pass
their own suite and fail in the real world.

---

## Security

**This repository is public. Never commit a secret.** `.gitignore` covers `.env`, signing keystores, Apple
`.p8`/`.p12` keys and service-account JSON, but it is a safety net, not a policy.

- Server configuration goes in `server/.env`, which is ignored. `server/.env.example` is the template.
- Signing keys and certificates belong in **GitHub Secrets**, never in a file in the repository.
- `server/data/` holds uploaded media and verification images — real user data. Ignored, and must stay so.

If a secret does get committed, rotating it is the only fix. Deleting the file does not help: it stays in
the git history, and automated scanners find published credentials within minutes.

### How the encryption works

[`docs/PROTOCOL.md`](docs/PROTOCOL.md) is the specification. In short: Ed25519 identity keys converted to
X25519, weekly-rotated signed prekeys, a fresh ephemeral key per message, XChaCha20-Poly1305 for the
payload, BLAKE2b throughout. Every conversation has a pair alias — `PAIR-XXXX-XXXX-XXXX-XXXX` — that both
sides can read aloud to confirm nobody is sitting in the middle of the chat (calls have no such code yet: their
set-up is relayed by the server). The server stores ciphertext it cannot read. The message's kind, send time and file
details are sealed *inside* the encrypted payload, so the server cannot relabel a photo as view-once or reorder a
chat. Two limits found by the night-2 security audit (`docs/SECURITY-AUDIT.md`) and still open: nothing sealed says
*which conversation* a message belongs to, so a malicious server could move a message between chats with the same
sender (N2-M3); and group membership is not signed, so a malicious server could add a hidden recipient to a group
(N2-M5). Forward secrecy is
bounded at about two weeks — there is no double ratchet in version 1.

What the server *can* see (metadata, profiles, group names, profile photos) is listed in
[`docs/trust/WHAT-WE-CANNOT-SEE.md`](docs/trust/WHAT-WE-CANNOT-SEE.md). Every public claim about Hey is checked
against the code in [`docs/trust/CLAIMS-CHECK.md`](docs/trust/CLAIMS-CHECK.md).

### Licence

There is **no `LICENSE` file**. The source is public to read, but no rights to use, modify or redistribute it have
been granted, so Hey is *source-available*, not open source. Choosing a licence is the owner's decision.

---

## Documentation

| | |
|---|---|
| [`docs/PROTOCOL.md`](docs/PROTOCOL.md) | The encryption specification |
| [`docs/DEPLOY.md`](docs/DEPLOY.md) | Running the server for real |
| [`docs/VERIFICATION.md`](docs/VERIFICATION.md) | Face and ID verification: models, thresholds, privacy |
| [`docs/WEB-API.md`](docs/WEB-API.md) | HTTP and WebSocket reference |
| [`docs/VERIFY-CONTRACT.md`](docs/VERIFY-CONTRACT.md) | The shared contract all three platforms build against |
| [`android/PLAYSTORE.md`](android/PLAYSTORE.md) | Play Store submission: data safety, rating, blockers |
| [`ios/APPSTORE.md`](ios/APPSTORE.md) | App Store submission: privacy labels, export compliance |
| [`android/ENCRYPTION.md`](android/ENCRYPTION.md) | How the Android app uses the protocol |
| [`ios/README-CI.md`](ios/README-CI.md) | Building the iPhone app without a Mac |
| [`docs/store/`](docs/store/) | Paste-ready store listings, Data safety / privacy label answers, review notes, checklist |
| [`docs/trust/`](docs/trust/) | How the encryption works, what the server cannot see, how to check it, every claim checked |
| [`docs/legal/`](docs/legal/) | Data map and the list to hand a lawyer (the pages themselves are served by the server at `/legal/*`) |

---

## Status

Version 8.0 (Android `versionName 8.0` / `versionCode 18`, iOS `8.0` / build 19). Server and both apps build and
pass their tests in CI, and both apps walk sign-up → first message on an emulator / simulator; nothing has run on a
physical phone yet. Current state: [`docs/STATUS.md`](docs/STATUS.md). Store submission pack and its blockers:
[`docs/store/PRE-SUBMIT.md`](docs/store/PRE-SUBMIT.md) — the significant ones are an Apple Developer account, a
permanent HTTPS domain, Twilio SMS compliance approval, and legal review of the consent and privacy pages.
