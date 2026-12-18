# End-to-end encryption on the phone

The contract is **`hey-server/PROTOCOL.md`** (Hey Protocol v1). It is the law; this file only says where it lives in
the app. The server, this app and the web app follow it byte for byte; `hey-server/PROTOCOL-vectors.json` pins it.

## Prove interop first

The assertions live once, in `app/src/sharedTest/java/co/peacehaven/hey/ProtocolVectorChecks.kt`, and reproduce
every value in `app/src/sharedTest/resources/PROTOCOL-vectors.json` (byte-identical to the server's file and to
the iPhone app's copy): keys from seeds, prekey signature, certificates (phone and linked browser), bundle checks,
fingerprints, pair alias, QR texts, dh1/dh2/dh3, message key, associated data, ciphertext, envelope, receiver
decryption, file blob + hash, and the §2.1 plaintext JSON.

**Two runners drive them, and they differ in one thing — which libsodium:**

| Run this | Source | libsodium it checks | Catches |
|---|---|---|---|
| `./gradlew test` (Android Studio: Gradle ▸ app ▸ Tasks ▸ verification ▸ test) | `src/test/.../HeyProtocolTest.kt` | **lazysodium-java**, on the computer | a mistake in Hey's own protocol code |
| `./gradlew connectedAndroidTest` (or the green arrow next to the class) | `src/androidTest/.../HeyProtocolAndroidTest.kt` | **the `libsodium.so` that ships in the APK**, on a device or emulator | a lazysodium-android or JNA version that loads but computes differently, or will not load at all |

Run the second one after **any** change to `lazysodium-android` or `jna` in `gradle/libs.versions.toml`. The JVM
test cannot see a broken native library: it would stay green while every message on a phone failed to open.
Debug builds also do one seal/open round-trip at startup and log loudly (`HeyCrypto` tag) if it fails.

Neither runner may hold assertions of its own — each asserts that it drives every shared check, so a new check
cannot be added to one leg only. If the web regenerates the vectors, copy the new file over
`app/src/sharedTest/resources/PROTOCOL-vectors.json` **and** the server's and the iPhone app's copies; all three
must stay byte-identical or the interop claim is empty.

## Where keys live on the phone
| What | Where |
|---|---|
| Identity key `sign` (Ed25519; it IS the account identity, §1.2) | `EncryptedSharedPreferences` file `hey.keys` (AES-256-GCM values, master key in the Android Keystore) — `crypto/KeyStore.kt` |
| `idx` (X25519) | derived from `sign` on demand, never stored |
| Signed prekey: current + previous (kept 14 days), rotation date | same file (`spk_*`, `prev_spk_*`) |
| TOFU table: each contact's identity key, verified flag, first seen / verified at, earlier keys | same file (`tofu:<user id>`) |
| Bundles from the server | memory only, 5-minute cache (`BundleCache`), dropped on "Missing a device", `devices_changed`, `contacts_changed` |
| Decrypted messages | memory only (`HeyViewModel.opened`) |
| Decrypted photos / files / voice notes | app-private cache `cacheDir/files` (view-once: memory only, never written) |

Nothing is backed up (`allowBackup="false"`). Signing out keeps the keys (same account → same identity, no "re-issued"
alert); signing in with another account on this phone makes new keys and forgets the old table.
The phone's device id is the user id (server rule), so it certifies itself with `"HeyDevice/v1" || user_id || sign_pk`.

## Code map
| File | What |
|---|---|
| `crypto/HeyCrypto.kt` | §0–§3 maths over lazysodium: keys, certs, fingerprint, pair alias, envelopes, files, base64url/base32. Pure, no Android |
| `crypto/KeyStore.kt` | the table above |
| `crypto/E2ee.kt` | checks bundles (cert + prekey signature; my own devices against MY key), TOFU alerts, seals for many devices, opens envelopes |
| `HeyViewModel.kt` | registration on start (§4.1, token replaced), prekey rotation (§4.3), link approve → certify (§4.2), every send path (text, photo, video, file, voice, view-once, groups, self chat) with one retry on "Missing a device", decrypt-on-receive, media download → hash check → decrypt |
| `ui/screens/Line.kt` | the line page (alias, verify QR, scan, devices, server record) and Settings ▸ Privacy & encryption |
| `ui/screens/Chat.kt`, `Groups.kt` | lock lines, re-issued pill, "What the server sees" (long-press) |
| `ui/screens/MyCode.kt` | invite QR `hey://invite/<alias>/<pk>`, scanner modes alias / link / verify |
| `ui/screens/Profile.kt` | pair alias in Connection, Linked devices with fingerprints, Active / Needs confirming |
