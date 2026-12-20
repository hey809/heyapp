# Building Hey for iPhone in the cloud

You have two cloud build routes in this repo. Neither needs a Mac.

| | GitHub Actions (`.github/workflows/ios.yml`) | Codemagic (`codemagic.yaml`) |
|---|---|---|
| Compile check + 38 tests | yes, free on a public repo | yes |
| Unsigned `.ipa` | yes | no |
| Signed `.ipa` → TestFlight | yes, but you assemble the certificates yourself | yes, and it handles signing for you |
| Setup effort for TestFlight | fiddly (7 secrets) | easy (connect an API key, tick a box) |

**Use GitHub Actions for the compile check. Use Codemagic for TestFlight.** Signing on Actions is hand-rolled;
Codemagic's `xcode-project use-profiles` does the same job in one line. Both are set up — pick per task.

---

## 1. Get the code into GitHub

Claude cannot do this for you: no GitHub account is connected to it, so it can neither create the repository
nor push. Five minutes by hand:

1. On github.com, **New repository** → name it `hey-ios` → **Private** (see the cost note below) → Create.
2. Unzip `hey-ios-8.0.zip`. The repository root must be the **contents** of the `hey-ios` folder, so that
   `project.yml`, `codemagic.yaml` and `.github/` sit at the top level — not a `hey-ios/` folder inside it.
3. In that folder, in Terminal (Mac) or Git Bash / PowerShell (Windows):

   ```
   git init
   git add .
   git commit -m "Hey 8.0"
   git branch -M main
   git remote add origin https://github.com/YOUR-NAME/hey-ios.git
   git push -u origin main
   ```

The push starts the build by itself. Watch it under the repository's **Actions** tab.

### Cost note, worth reading before you choose public or private

Apple only allows iOS builds on Macs, and GitHub bills macOS runners at **10x** the Linux rate. On a free
account that is roughly **200 macOS minutes a month**, and a full run here takes 10–20 minutes — so about
ten to twenty builds a month before it stops or starts charging.

A **public** repository gets unlimited free Actions minutes. But that publishes Hey's entire source, which
for an app you intend to sell is a decision rather than a default. Codemagic's free tier gives 500 macOS
minutes a month on a private repo, which is why it is the better home for the repeated TestFlight builds.

---

## 2. What you get without an Apple Developer account

Everything in the first two jobs, free:

- **Compile + tests** — the app compiled by a real Xcode against the real iOS SDK, and all 38 unit tests run
  on a simulator. **This has never been done.** The Linux harness only type-checks; it has no UIKit, no
  SwiftUI renderer, no Core ML compiler. Expect this first run to fail on a handful of real errors, most
  likely missing imports and Core ML or asset-catalog problems. That is the point of running it.
- **Unsigned `.ipa`** — downloadable from the run's **Artifacts** section.

### The unsigned .ipa will not install on your iPhone

Be clear-eyed about this one. An unsigned `.ipa` is a build artifact, not something you can open on a phone.
Tools like Sideloadly or AltStore re-sign an `.ipa` with a free Apple ID, but that will not work for Hey as
it stands, because **a free Apple ID cannot grant the push-notification entitlement**. Hey's
`Hey.entitlements` asks for `aps-environment`, and it uses PushKit for VoIP calls, so a free-ID re-sign
either refuses to install or installs an app whose calls and notifications are dead. Free-ID apps also
expire after 7 days.

So the unsigned `.ipa` is good for two things: proving the build works end to end, and handing to someone
who does have a developer account. For an app on your own phone, the $99/year Apple Developer Program is the
real gate — and you need it to ship to the App Store anyway, so it is not a detour.

---

## 3. When you have the Apple Developer account

Run the TestFlight job manually: **Actions ▸ iOS ▸ Run workflow**, tick *testflight*, Run.

It needs these repository secrets (**Settings ▸ Secrets and variables ▸ Actions ▸ New repository secret**).
The job checks them first and tells you which are missing rather than failing halfway through a build.

| Secret | What it is |
|---|---|
| `HEY_SERVER_URL` | Your permanent `https://` server address. **Required.** A build without it opens on the "Server address" screen, which an App Review reviewer cannot fill in — a certain rejection. |
| `APPLE_TEAM_ID` | The 10-character Team ID from developer.apple.com ▸ Membership. |
| `APPLE_CERT_P12_BASE64` | Your Apple Distribution certificate, exported as `.p12`, base64-encoded. |
| `APPLE_CERT_P12_PASSWORD` | The password you set when exporting that `.p12`. |
| `APPLE_PROFILE_BASE64` | The App Store provisioning profile for `co.peacehaven.hey`, base64-encoded. |
| `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_P8_BASE64` | App Store Connect API key, for the TestFlight upload. Omit all three to build the signed `.ipa` without uploading. |

### The Apple side, in order (OWNER)

1. Enrol in the Apple Developer Program (organisation: D-U-N-S number first). `APPLE_TEAM_ID` is on
   developer.apple.com ▸ Membership details.
2. developer.apple.com ▸ Identifiers ▸ **+** ▸ App IDs ▸ `co.peacehaven.hey`, with **Push Notifications** ticked.
3. Keys ▸ **+** ▸ "Hey push", APNs ticked ▸ download the `.p8` (once only) → onto the server
   (`deploy/secrets/README.md`). This is the server's key, not a CI secret.
4. App Store Connect ▸ Apps ▸ **+** ▸ New App, bundle id `co.peacehaven.hey`, SKU anything.
5. App Store Connect ▸ Users and Access ▸ Integrations ▸ **App Store Connect API** ▸ Team Keys ▸ **+**, role
   **App Manager** ▸ download `AuthKey_<KEYID>.p8` (once only). `ASC_KEY_ID` is the key's ID, `ASC_ISSUER_ID` is
   shown above the list, `ASC_KEY_P8_BASE64` is the file base64-encoded (below).
6. The distribution certificate and the App Store profile (next heading) → the three `APPLE_*` secrets.
7. Run the TestFlight job. When the build appears in TestFlight, answer the export-compliance question
   (`APPSTORE.md` §6) and install it on your own iPhone through the TestFlight app.

### Producing the certificate and profile

You need a Mac once for the certificate, or you can create the signing request on Windows with OpenSSL.
On a Mac it is: Xcode ▸ Settings ▸ Accounts ▸ Manage Certificates ▸ **+** ▸ Apple Distribution, then
Keychain Access ▸ export it as `.p12`. The profile comes from developer.apple.com ▸ Profiles ▸ **+** ▸
App Store ▸ pick the `co.peacehaven.hey` App ID.

To base64-encode a file:

- macOS/Linux: `base64 -i cert.p12 | pbcopy`
- Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("cert.p12")) | Set-Clipboard`

Paste the result as the secret's value — one long line, no newlines.

**If this feels like a lot: it is, and Codemagic exists to avoid it.** In Codemagic you add one App Store
Connect API key under Integrations, name it `Hey ASC key`, and `codemagic.yaml` does the rest.

---

## 4. Before the first TestFlight build

From `APPSTORE.md`, the things no build system can do for you:

1. Apple Developer Program membership, an App ID with the Push Notifications capability, and an APNs `.p8`
   key uploaded to the server.
2. **Untick the China mainland storefront.** CallKit is not permitted there, and Hey uses it for calls.
3. A permanent `https://` server address. A Cloudflare quick tunnel changes address every restart; a build
   pinned to one is dead as soon as you restart the server.
4. Create both reviewer accounts on the live server, and check `READY-CHECK.bat` passes — in particular that
   demo sign-in codes are **off**. With them on, Hey prints any number's code on screen, which is an
   authentication bypass sitting in the reviewer's screenshot.

---

## 5. When a build fails

Open the failed run. The red step's **summary** lists the `error:` lines directly, and the full `build.log`
and `test.log` are under **Artifacts** — they are kept even when the build fails, which is the point. Send
those error lines over and they can be fixed.

The failures to expect first, in rough order of likelihood:

- **Missing imports.** This has already bitten this project three times on Android. The Linux harness
  resolves types differently from Xcode, so `Foundation`, `SwiftUI` or `Combine` imports that the harness
  tolerated may be required here.
- **`Resources/PhoneDetector.mlpackage`.** It is listed in `project.yml` as a *source* so Xcode compiles it
  into `PhoneDetector.mlmodelc`. Nothing on Linux has ever run Apple's Core ML compiler over it.
- ~~Asset catalog~~ — **checked, and clean.** All nine `AppIcon` PNGs match the sizes `Contents.json`
  declares (40, 60, 58, 87, 80, 120, 120, 180, 1024 px) and the 1024 marketing icon is RGB with no alpha
  channel, which the App Store rejects. So this one should not bite.
- **Swift package resolution.** `swift-sodium` 0.11.0 and `stasel/WebRTC` 157.0.0 are pinned to exact
  versions. If either tag has moved or been withdrawn, the resolve step fails first and says so plainly —
  that is why it is a separate step and not folded into the compile.
