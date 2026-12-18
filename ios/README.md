# Hey for iPhone

Native SwiftUI app (iOS 16+, Swift 5.9+ / Xcode 15 or 16). A full Hey account like the Android app: sign in with
phone number + code, its own device keys, the same server, and end-to-end encryption that is byte-for-byte compatible
with Android and the web (`hey-server/PROTOCOL.md`, pinned by `HeyTests/ProtocolVectorTests.swift`).

The Xcode project is generated from `project.yml` with XcodeGen — `Hey.xcodeproj` is not checked in.

## Release to the App Store (v6.0.3, build 14)

Order matters; each step is detailed in `APPSTORE.md` and `hey-server/DEPLOY.md`.

1. **Permanent server address** — set up the named Cloudflare tunnel (`DEPLOY.md`), e.g. `https://hey.yourdomain.com`.
   Quick-tunnel `trycloudflare.com` addresses change on every restart and must not ship.
2. **Server `.env`** — `APNS_KEY_PATH`, `APNS_KEY_ID`, `APNS_TEAM_ID`, `APNS_BUNDLE_ID`, `REVIEW_PHONE`/`REVIEW_CODE`,
   `REVIEW_PHONE_2`/`REVIEW_CODE_2`, `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL`. Restart; `GET /api/health`
   should say `"push": true`.
3. **project.yml** — set `HEY_SERVER_URL` to the permanent address (the app then skips the address screen) and
   `DEVELOPMENT_TEAM`; run `xcodegen`.
4. **Build on a real iPhone first** (⌘R). Calls and push don't work in the Simulator. Send any compile errors back.
5. **Archive** — Product ▸ Archive ▸ Distribute App ▸ App Store Connect ▸ Upload. TestFlight internal → external →
   Submit for review with the notes template in `APPSTORE.md`.

## 6.0: face + ID verification (server-checked)

Contract: `prod/VERIFY-CONTRACT.md` (server: `hey-server/app/routers/verify.py`). Needs a 6.0 server with `VERIFY_KEY`
in its `.env`; the server's database is reset for 6.0, so every phone signs in again (see "After a server reset").

- **Onboarding**: phone → code → **profile (name)** → **face** → **ID** → **result** → app lock. Face and ID are
  optional ("Verify later" — App Store 5.1.1); skipping is remembered on the phone and Settings → Verification offers
  the checks again. The app never marks anything verified itself: `face_verified` / `id_verified` / the badge come
  only from the server.
- **Face** (`Hey/Media/FaceVerifyView.swift`): a consent sheet first (what is collected, photos deleted after the check,
  encrypted face template kept to re-check you, deleted with the account; "I agree" → `POST /api/verify/consent`,
  "Not now"). Then `POST /api/verify/face/start` and the **guided challenge (6.0.1)**: the app never moves a step on by itself.
  About 3–4 times a second (one request in flight) it sends a small frame (≤ 320 px, ≤ 60 KB) with the step it shows to
  `POST /api/verify/face/pose`; the server answers whether that frame satisfies the step (`ok` → the app keeps the
  full ≤ 720 px JPEG made from the same camera frame), `progress` (the only thing the ring shows), a `hint` shown under
  the prompt, `next` when it moved on (haptic tick) and `done`. 409 → the app jumps to the server's step. A step that
  takes over 30 s → "Let's try that again" (a new `/face/start`). The kept frames (≤ 4 per step, 16 max, upright and
  **unmirrored in the pixels**, `meta.mirrored = false`) then go to `POST /api/verify/face` → passed / try again (the
  server's reason) / didn't pass. On-device Vision only gives the "face in the oval" hint before Start.
- **ID** (`Hey/Media/IdCaptureView.swift`): type (Aadhaar, Passport, National ID card, Driving licence, Other / not
  sure = `auto`) → back camera with a card-shaped frame (passport page proportions for passports). The preview shows
  the whole camera frame (aspect-fit in a 3:4 box), so the on-screen frame maps 1:1 onto the photo. The still comes
  from `AVCapturePhotoOutput` (full sensor resolution), is turned upright in its pixels, **cropped to exactly the
  on-screen frame + 6 % margin**, and only then scaled to ≤ 2000 px (≤ 3 MB) — the same for auto-capture and the
  shutter, front and back. It is taken by itself once Vision finds the document (`VNDetectRectanglesRequest`), it is
  held still and as sharp as the scene allows (Laplacian variance **inside the frame only**). Front, then the back
  where there is one ("No back side") → review shows the cropped card → `POST /api/verify/id`. "Choose from library"
  photos are uploaded uncropped. Answers: Verified (name on the ID), Under review, or the server's reason with Retake;
  "Name doesn't match your profile" also offers **Edit name** (saves the profile name and checks the same photos
  again); "This ID has expired" offers Retake / Use a different ID only.
- **Settings → Verification** (`Hey/UI/Screens/Settings/VerificationScreen.swift`): status from `GET /api/verify/status`,
  do / redo each check, tries left today, what is stored, in plain words. Also reachable from My profile.
- **Face gate** (someone asks for a face check before each chat): a verified face is re-checked on the server
  (the same guided challenge, then `POST /api/verify/face/check`); an account without a verified face still gets the on-device presence scan.
- 429 → "Too many attempts. Try again later." (+ when, from `Retry-After`); 403 from a browser token → "Only your phone
  can do this."
- Photos are only ever held in memory and dropped when the screen closes; nothing is written to disk.

### After a server reset
A saved session gets **401** on its first request (`GET /api/devices/current` while setting up the keys, or
`GET /api/me` when it stopped mid sign-up): the app signs out to the phone step with "Your session ended. Sign in
again." — from any stage, onboarding included. The keys stay on the phone; the first sign-in registers them again
(`POST /api/keys/device`, new keys if the account id changed). Contacts see the line as re-issued.

## Checking the code without a Mac (Linux)

`tools/linux-harness/run.sh` type-checks 41 of the app's files — everything the 6.0 work touches and what it reaches
(Core, AppModel, Kit, onboarding, settings, profile, root, lock, the verification media files) — with Swift 6.0.3 in
Swift 5 mode against hand-written stand-ins of SwiftUI, UIKit, AVFoundation, Vision, CoreImage… (`stubs/`) and the
real libsodium header. `tools/linux-harness/test.sh` builds and runs the platform-independent `CoreTests` (12 tests,
incl. the 6.0 JSON shapes and the E2EE round trips with real libsodium). The stand-ins follow Apple's signatures but
are not Apple's SDK: Xcode remains the judge. Ubuntu: the `swiftlang` + `libswiftlang` 6.0.3 debs from
Ubuntu's archive (`pool/universe/s/swiftlang/`, unpacked with `dpkg-deb -x`; `SWIFTC=` points at them) or the swift.org
toolchain; `apt install libsodium-dev`.

## Build and run on the Mac

1. Install the tools (once):
   ```sh
   xcode-select --install          # if Xcode's command line tools aren't set up yet
   brew install xcodegen
   ```
2. Generate the project (again whenever files are added or `project.yml` changes):
   ```sh
   cd hey-ios
   xcodegen
   ```
3. Open it:
   ```sh
   open Hey.xcodeproj
   ```
   Xcode resolves the Swift package `swift-sodium` 0.11.0 on first open (File ▸ Packages ▸ Resolve Package Versions
   if it doesn't).
4. Signing: select the **Hey** target ▸ *Signing & Capabilities* ▸ tick *Automatically manage signing* and pick your
   **Team**. Do the same for **HeyTests**. (To keep it across `xcodegen` runs, put your team id into
   `DEVELOPMENT_TEAM` in `project.yml`.) If `co.peacehaven.hey` is taken in your team, change
   `PRODUCT_BUNDLE_IDENTIFIER` in `project.yml` and run `xcodegen` again.
5. Run on a device: plug in the iPhone (Developer Mode on: Settings ▸ Privacy & Security ▸ Developer Mode), choose it
   as the run destination, press ⌘R. First launch on a device may need Settings ▸ General ▸ VPN & Device Management ▸
   trust your developer certificate.
6. In the app, enter the server address shown on the laptop (`https://…trycloudflare.com`). iPhones only talk to the
   server over **https** (App Transport Security default); a plain `http://192.168…` address is refused.

## Tests

The tests run in the simulator (or on a device) and need no server:

```sh
xcodebuild test \
  -project Hey.xcodeproj \
  -scheme Hey \
  -destination 'platform=iOS Simulator,name=iPhone 15'
```
(Use any installed simulator: `xcrun simctl list devices available`.) In Xcode: ⌘U.

- `ProtocolVectorTests` reproduces every value in `HeyTests/Resources/PROTOCOL-vectors.json` (a copy of
  `hey-server/PROTOCOL-vectors.json`, generated by the web app with libsodium.js): keys from seeds, prekey signature,
  certificates, bundle checks, fingerprints, pair alias, QR texts, dh1/dh2/dh3, message key, AD, ciphertext, envelope,
  receiver decryption, file blob + hash, §2.1 plaintext JSON (incl. 5.1 `voice` / `silent`). If the web regenerates
  the vectors, copy the new file over the one in `HeyTests/Resources`.
- `LinkAnalyserTests` runs the same cases as Android's `LinkAnalyserTest` (and Punycode).
- `CoreTests`: JSON models (5.1 fields, older-server tolerance, 6.0 verification answers + request shapes, Retry-After),
  ISO dates, request bodies, live events, server
  address cleaning, PIN hash, and an offline two-phone seal/open + TOFU "re-issued" + prekey rotation through the real
  `E2ee` / `KeyStore` code (in-memory key store).

If `HeyTests` fails to compile with "Missing required module 'Clibsodium'", add the `Clibsodium` product of the
`Sodium` package to the HeyTests target in `project.yml` (`dependencies: - package: Sodium, product: Clibsodium`)
and run `xcodegen` again. (The app imports it `@_implementationOnly`, so normally the tests don't need it.)

## Dependencies

| Package | Version | Why |
|---|---|---|
| [jedisct1/swift-sodium](https://github.com/jedisct1/swift-sodium) | **exactly 0.11.0** (2026-04-09) | libsodium as a prebuilt `Clibsodium.xcframework` (device + arm64/x86_64 simulator). Hey calls the libsodium C API directly (`crypto_sign_*`, `crypto_sign_ed25519_*_to_curve25519`, `crypto_box_seed_keypair`, `crypto_scalarmult`, `crypto_generichash`, `crypto_aead_xchacha20poly1305_ietf_*`) — the same C code lazysodium runs on Android and libsodium.js on the web. 0.11.0 is the newest tag; 0.9.1 (2020) predates current Xcode slices. |
| [stasel/WebRTC](https://github.com/stasel/WebRTC) | **exactly 157.0.0** (M157, 2026-11-05) | Calls. Google's unmodified WebRTC as a prebuilt xcframework (iOS 15+). The binary's SHA-256 was checked against the `checksum` in its Package.swift. |
| ~~microsoft/onnxruntime-swift-package-manager~~ | **removed in 6.0.3, never coming back** | Was for the view-once room check. Xcode could not fetch it on the owner's Mac ("credentials were rejected") and that blocked the whole build. 7.3 A replaced it with frameworks already inside iOS — Vision for faces, Core ML for the phone detector — so the room check needs **no package at all**. See "The view-once room check" below. |

## Where things are

See `INTERFACES.md` for the public API and folder ownership. In short:

| Folder | What |
|---|---|
| `Hey/Core/Crypto` | `HeyCrypto` (PROTOCOL §0–§3), `LibSodium` (C wrapper), `KeyStore` (Keychain: device keys, prekeys, TOFU) |
| `Hey/Core/E2ee.swift` | device registration, bundles, seal/open, files, linking |
| `Hey/Core/Net` | `Models`, `Api` (REST), `Live` (WebSocket), `HeyTime`, `JSONValue` |
| `Hey/Core/Links` | `LinkAnalyser` (+ Punycode) |
| `Hey/Core/Security` | app lock (PIN + Face ID), session/places/media stores, flip detector |
| `Hey/App` | `AppModel` (all app state), `RootView`, `HeyApp` |
| `Hey/UI` | `Theme`, `Kit` components, onboarding + lock screens; `Screens/**` (placeholders, UI builder) |
| `Hey/Media`, `Hey/Calls` | media builder |

## Security notes (iPhone specifics)

- Keys, the session token, the PIN hash and place locks live in the Keychain with
  `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` (never synced, never restored to another phone). Keychain items
  survive deleting an app on iOS, so Hey erases its Keychain items on the first launch after an install.
- Decrypted media is in `Caches/files` with file protection; view-once photos stay in memory only.
- iOS can't block screenshots (no `FLAG_SECURE`): Hey covers itself in the app switcher and while the screen is
  recorded or mirrored.
- Export compliance: `ITSAppUsesNonExemptEncryption = YES` (end-to-end encryption with libsodium); see APPSTORE.md
  "Export compliance" — the owner makes the final call.

## The view-once room check (7.3 A)

All three rules run on frameworks built into iOS. **Nothing is downloaded for this, at build time or ever** — that is
deliberate: the ONNX Runtime package could not be fetched on the owner's Mac and blocked the build, so no Swift
package may be added for it again.

| rule | runs on | needs a model file? |
|---|---|---|
| room bright enough (`DARK_LUMA = 55/255`) | the mean luma of the camera's pixel buffer | no — and no model is run at all, so a dark room costs microseconds |
| the viewer's face ≥ 80 % visible | Vision, `VNDetectFaceRectanglesRequest` | no |
| no other camera pointed at the screen | Core ML, `Hey/Resources/PhoneDetector.mlpackage` via `VNCoreMLRequest` | yes, and it ships inside the app |

`PhoneDetector.mlpackage` was converted from `Hey/Resources/phone_detector.onnx` — the same trained file Android and
the web load — see `tools/coreml/README.md` for the conversion, the measurements, and the one check that has to be
run on a Mac (`tools/coreml/verify_on_mac.py`). Xcode compiles the package into `PhoneDetector.mlmodelc` in the
bundle; the `.onnx` itself is kept in the repo as the conversion source but is **excluded from the app** (12.9 MB
nothing on iPhone reads).

If the compiled model is ever missing from the bundle, a view-once photo **does not open on that phone** and stays
unopened, so it can still be opened somewhere that can check it. The room check is never silently skipped, and the
recipient has no setting that turns it off: it protects the person who sent the photo.

## Push and calls on a device

- Push and VoIP need a real iPhone (the simulator gets no APNs token) and the Push Notifications capability
  (`Hey.entitlements` is generated by XcodeGen). Debug builds register with `"sandbox": true`.
- Incoming calls ring through CallKit even when Hey is closed (PushKit VoIP). Calls are not added to Recents.
