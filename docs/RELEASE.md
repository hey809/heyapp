# Cutting a Hey release

The ordered steps for shipping a version of Hey to the Play Store and the App Store, and for getting back
out again if something is wrong.

Read it top to bottom the first time. After that, the checklist at the end is enough.

Everything here assumes you are on your Windows laptop and that CI does the building. You do not need a Mac.

---

## 0. First release: the whole order, and who does each step

**OWNER** = needs your accounts, money or judgement. **DONE** = already in the repository, nothing to do.
**CI** = a button in GitHub Actions. Each line links to the detail; this list is only the order.

**A. Accounts — start today, they take days** (`docs/store/PRE-SUBMIT.md` Phase 0 has the reasons)

1. OWNER — Apple Developer Program, as an organisation (needs a D-U-N-S number: days to weeks). The longest pole.
2. OWNER — Google Play Console developer account. A *personal* account created after Nov 2023 must run a closed
   test with at least 12 testers for 14 days before it may publish to production; an organisation account does
   not. Check the Console's current wording when you sign up — this is Google's rule, not ours.
3. OWNER — Twilio account, a Verify service, and an approved compliance profile (SMS to most countries needs it).
4. OWNER — a domain and a VPS (Ubuntu 24.04, 4 GB recommended).

**B. Server — about 30 minutes** (DONE: `deploy/` — Dockerfile, compose, Caddy, backups, upgrade/rollback; night 3:
rolling upgrades, monitoring, alerts, `docs/RUNBOOK.md`)

5. OWNER — `deploy/README.md` steps 1–13. You finish with `https://hey.<domain>`, the readiness check saying
   **READY**, a tested restore, and both reviewer accounts signed in once and connected to each other.

**C. Secrets in GitHub** (Settings ▸ Secrets and variables ▸ Actions)

6. OWNER — `HEY_SERVER_URL` = `https://hey.<domain>`. Both store builds refuse to build without it (DONE: CI checks).
7. OWNER — Android upload key → `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`,
   `ANDROID_KEY_PASSWORD` (`android/PLAYSTORE.md` "Upload key and Play App Signing" has the exact commands).
8. OWNER — Apple: `APPLE_TEAM_ID`, `APPLE_CERT_P12_BASE64`, `APPLE_CERT_P12_PASSWORD`, `APPLE_PROFILE_BASE64`,
   `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_P8_BASE64` (`ios/README-CI.md` §3). Or Codemagic instead — never both
   (section 2).

**D. Store records** (the answers are all written; you paste them)

9. OWNER — Play Console: create the app (`co.peacehaven.hey`), keep **Play App Signing** on (the default), fill
   App content from `docs/store/DATA-SAFETY.md` Part 1 and `CONTENT-RATING.md`, App access from
   `docs/store/REVIEW-NOTES.md` §1 with the two reviewer accounts, listing from `LISTING-COPY.md`. Account-deletion
   URL: `https://hey.<domain>/legal/delete-account`.
10. OWNER — App Store Connect: new app with bundle id `co.peacehaven.hey`; App Privacy from `DATA-SAFETY.md` Part 2;
    export compliance from `ios/APPSTORE.md` §6 (Yes / standard algorithms / not exempt; France); age rating §5;
    review notes from `REVIEW-NOTES.md` §2; untick the China mainland storefront (CallKit).

**E. Build, test, ship** — sections 1–3 below, then submit Android first (section 3, step 6).

DONE already, nothing to do: targetSdk/compileSdk 36 (Play's 2026 target-level requirement), 16 KB page alignment
for the four native libraries (confirm it in the Console's bundle explorer — `android/PLAYSTORE.md` blocker 1),
`ITSAppUsesNonExemptEncryption`, `PrivacyInfo.xcprivacy`, release builds that refuse plain http, the
`/legal/delete-account` page, the build-number offset in `ios.yml`.

### Reviewer accounts — how a reviewer signs in without an SMS

Both stores reject an app their reviewer cannot sign in to, and Hey signs in only by SMS code. The mechanism is
already in the server and needs no code:

- `REVIEW_PHONE` / `REVIEW_CODE` and `REVIEW_PHONE_2` / `REVIEW_CODE_2` in the server's settings. Those two numbers
  accept their fixed code and **never** trigger an SMS, with `DEMO_OTP=false` and Twilio on. Every other number
  works exactly as for the public. `deploy/make_env.py` sets `+10000000001` / `+10000000002` (no real phone has a
  `+1 000` number, so they can never be a stranger's) with one random 6-digit code.
- Why it is safe: it opens two fictional accounts and nothing else — unlike `DEMO_OTP`, which opens every account
  and which the server refuses to run with in production. Wrong codes count against the number (10 per 15
  minutes), so a random 6-digit code cannot be ground out. The readiness check warns about `123456`-style codes.
- Before each submission: both accounts signed in once, fictional names and photos, connected to each other; the
  verification screens skipped with "Verify later" (a reviewer should never be asked for a real ID).
- After approval: change `REVIEW_CODE` if you like (`.env`, `docker compose up -d`) — and put the new code in both
  stores' notes before the next update goes to review.

---

## 1. Before you change any version number

All of this must be true first. None of it needs a Mac or a phone.

| Check | How |
|---|---|
| Server tests green | In `server`: double-click nothing — open a terminal and run `.venv\Scripts\python.exe -m pytest -q tests`. Must be 750 or more passing. |
| The server is safe to show a real person | In `server`: double-click `READY-CHECK.bat`. It must end with "Everything that must be true is true." |
| The protocol vectors agree | `./tools/check-vectors.sh` (Git Bash). Must say "All three copies identical". |
| CI is green on `main` | GitHub ▸ Actions. All three workflows — Server, Android, iOS — green on the latest commit. |

If the Android workflow's **Crypto on a real Android** job is red, stop. That job is the only thing that
checks the encryption library shipped inside the APK produces the right bytes. The 60 JVM unit tests use a
different copy of libsodium and stay green even when the shipped one is broken. A red tick there means
messages might not decrypt on a real phone, and no amount of store polish matters next to that.

---

## 2. The version numbers, and where they live

Hey keeps the same **version name** in three places and you must change all three by hand. Nothing checks
that they agree, so this is the step most likely to be forgotten.

| Platform | File | What to change |
|---|---|---|
| Android | `android/app/build.gradle.kts` | `versionName = "8.0"` and `versionCode = 18` |
| iPhone | `ios/project.yml` | `MARKETING_VERSION: "8.0"` and `CURRENT_PROJECT_VERSION: "19"` |
| Server | `server/app/main.py` | `FastAPI(title="Hey API", version="8.0.0", ...)` |

As of this release those read 8.0 / 18, 8.0 / 19, and 8.0.0.

**The version name** (`8.0`) is what a person sees in the store and in Settings. Change it when the release
has something in it worth a person noticing.

**The build number** (`versionCode` on Android, `CURRENT_PROJECT_VERSION` on iPhone) is plumbing. Nobody
sees it. It exists only so the stores can tell two uploads apart.

### The build-number rule — the one that will bite you

> **Both stores refuse a build number that is not higher than the last one you uploaded.**
>
> On the App Store this is absolute. Once App Store Connect has seen build 20 for version 8.0, it will
> never again accept build 20 for version 8.0 — not after you delete the build, not after the build is
> rejected, not after you cancel the submission. The number is burnt. Your only way forward is 21.
>
> Play Console is the same for `versionCode`: an .aab whose `versionCode` is not higher than the highest
> one ever uploaded to that track is rejected at upload.

So: **the build number only ever goes up, and it goes up even for a build that failed.** If you upload build
20, Apple rejects it, and you fix the problem — the fix is build 21, not build 20 again.

On iPhone, CI works the build number out for you: it is the GitHub run number plus an offset of 19, set in
`.github/workflows/ios.yml`. That is why the offset must never be lowered. If you ever reset or move the
repository and the run numbers start again at 1, raise the offset to above the last build you uploaded,
otherwise CI will compute a number Apple has already seen.

> ⚠️ **Do not upload from both GitHub Actions and Codemagic.**
> `codemagic.yaml` and `.github/workflows/ios.yml` both build TestFlight uploads, and both compute the
> build number from their own counter plus the same offset of 19. Both counters start at 1, so Codemagic
> build 1 and Actions run 1 both come out as build 20 — and whichever you upload second is rejected as a
> duplicate. Pick one and stay on it. Codemagic is the easier of the two because it handles signing for
> you; GitHub Actions is free on a public repository. Either is fine. Both is not.

### If you changed the Terms or the Privacy policy

`server/app/routers/legal.py` has `LEGAL_VERSIONS`, two dates. If you edited the wording of either page,
bump that page's date in the same commit. Every app then asks the person to agree again, once.
`server/tests/test_store_80.py` fails if you change a page's wording without changing its version, so you
will be told — but only if you run the tests.

---

## 3. Cutting the release, in order

### Step 1 — bump the numbers

Edit the three files in section 2. Raise the build number on both apps. Commit.

### Step 2 — push and let CI build

Push to `main`. Wait for all three workflows to go green. This takes 10-25 minutes, most of it the iPhone
build on GitHub's Macs.

If something is red, open the run and read the **Summary** at the top of the page before you open any log.
Every job in these workflows writes what went wrong and what to do about it into that summary.

### Step 3 — Android: build the signed bundle

Actions ▸ **Android** ▸ Run workflow ▸ tick **"Also build a signed release .aab"** ▸ Run.

This needs four repository secrets to be set already — `ANDROID_KEYSTORE_BASE64`,
`ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`. `android/PLAYSTORE.md` "Upload key and
Play App Signing" has how to produce them. The job checks they are present before it does anything else, and checks afterwards that the
bundle really came out signed — a release built without the key looks shippable and is rejected by Play.

Download `Hey-release-aab` from the run's **Artifacts**.

### Step 4 — iPhone: build and upload to TestFlight

Either:

- **Codemagic** (easier): start the **TestFlight** workflow from codemagic.io. It signs, builds and uploads.
- **GitHub Actions**: Actions ▸ iOS ▸ Run workflow ▸ tick **"testflight"**. Needs the Apple certificate and
  profile as secrets — `ios/README-CI.md` has the steps.

Whichever you pick, stay on it (see the warning in section 2).

Apple takes 5 to 30 minutes to process the build before it shows up in TestFlight. If it never appears, check
the email on your Apple ID — a build rejected at processing is reported there and nowhere else.

### Step 5 — check it on a real phone, both platforms

This is not optional and CI cannot do it for you. Install the .aab through Play internal testing and the
build through TestFlight, then on each phone:

1. Sign up as a brand new user, with verification. The first five minutes are what decide whether anyone
   stays — walk them as if you had never seen the app.
2. Send a message to the other platform's phone and get a reply. This is the one test that proves the
   encryption agrees across platforms on real hardware.
3. Send a photo. Open a view-once photo.
4. Make a call.
5. Force-close and reopen. You should still be signed in.

If you have changed anything about the Android native libraries or turned R8 on, do all five again carefully.
R8 is off on purpose (`android/app/build.gradle.kts` says why) and a mistake there fails at run time, not
build time — so a green build tells you nothing.

### Step 6 — submit

**Order matters: Android first.**

1. **Play Console** — promote the internal-testing build to production. Play reviews in hours to a couple of
   days, and a rejection usually comes with a specific policy reference you can act on.
2. **App Store Connect** — only once Play has accepted. Submit the TestFlight build for review. Apple takes
   longer and asks more questions; a reviewer who cannot sign in rejects the build, so make sure
   `HEY_SERVER_URL` was set when the build was made. Both CI paths refuse to build a TestFlight upload
   without it, because a build with no server address opens on a screen asking the reviewer to type one,
   and that is a certain rejection.

Doing Android first means that if something is wrong with the release itself, you find out on the store that
tells you faster and is easier to fix.

### Step 7 — after both are live

Watch the first day. Play Console ▸ Quality ▸ Crashes, and App Store Connect ▸ Analytics. A crash rate that
climbs on one platform only is almost always something native: the encryption library, WebRTC, or the model
the verification uses.

---

## 4. Rolling back

What you can and cannot undo, honestly:

**You cannot un-ship a release.** Neither store lets you recall a version from people who already installed
it. Everything below is about stopping it reaching *more* people, and getting a fix out.

### Android

Play has a real halt button. Play Console ▸ Production ▸ **Halt rollout**. New installs and updates stop
within minutes. People who already updated keep the broken version until you ship a fix.

If you use a staged rollout — and you should, 20% is a sensible first day — halting affects only that 20%.

### iPhone

There is no halt button once a version is live. What you have:

- **Before it goes live**: if the release is still "Pending Developer Release", just do not release it. If it
  is "Waiting for Review", you can remove it from review.
- **After it is live**: App Store Connect ▸ your version ▸ **Phased Release** ▸ Pause. This only works if you
  turned phased release on when you submitted. Turn it on. Always.
- **If it is live and not phased**: your only route is a new build through review, as an expedited review
  request if it is bad enough. Apple grants those for genuine breakage.

### The server

The server is the one piece you control completely, and the fastest lever you have. On the Docker setup:
`deploy/upgrade.sh --rollback <tag>` puts the previous server image back in about a minute (`deploy/README.md`), and
since night 3 it is rolling like an upgrade: the old image starts next to the running one and takes over only once
healthy, so phones see no gap (docs/RUNBOOK.md §9).
The database is not rolled back with it: columns a release added stay (night 2 added the nullable
`client_id` columns and two indexes) and the older server ignores them — checked, not assumed. People stay signed in
across both the upgrade and the rollback. What a rollback does undo is that release's fixes, so treat it as a bridge.

Most "the app is broken" problems after a release are actually the server, and the server can be fixed in
minutes without anybody's review. Before you go anywhere near the stores, check `READY-CHECK.bat` and the
server log. If the apps are failing against a working server, that is when it is a real app problem.

### Writing the fix release

The fix is a **new build number**, always — see section 2. On Android raise `versionCode`; on iPhone the CI
run number does it for you. If the fix is small, keep the same version name and let the build number carry
it; people do not need to see 8.0.1 for a crash fix they never hit.

---

## 5. The short checklist

Once you have done this a few times:

```
[ ] server: pytest 750+ green
[ ] server: READY-CHECK.bat (Docker: docker compose exec hey python -m app.tools.ready) says READY
[ ] deploy/check-config.sh passes (compose profiles, shellcheck, monitoring files)
[ ] server: deploy/upgrade.sh ended "healthy on <commit>"; Grafana shows no 5xx bump in the 15 minutes after
[ ] ./tools/check-vectors.sh identical
[ ] CI green on main, all three workflows
[ ] Crypto on a real Android: green  (do not skip this one)
[ ] version name bumped in all THREE files (section 2)
[ ] build number raised on both apps — higher than anything ever uploaded
[ ] legal page dates bumped if the wording changed
[ ] signed .aab downloaded and installed from Play internal testing
[ ] TestFlight build installed on a real iPhone
[ ] new sign-up walked on both phones
[ ] message sent Android ↔ iPhone and replied to
[ ] photo, view-once photo, call
[ ] phased release ON for the App Store submission
[ ] staged rollout ON for Play
[ ] Play submitted and accepted
[ ] App Store submitted
```
