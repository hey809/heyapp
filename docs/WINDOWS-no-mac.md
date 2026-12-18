# Building Hey for iPhone from a Windows PC

Apple's tools only run on macOS, so the app is built on Codemagic's cloud Macs (500 free Mac build minutes a month on
a personal account; one build takes roughly 10–20 minutes). `codemagic.yaml` in this folder holds the setup.

## A. Compile check (free, no Apple account)
1. Create a free GitHub account. Install **GitHub Desktop** (desktop.github.com).
2. GitHub Desktop ▸ File ▸ New repository ▸ name `hey-ios`, tick **Private** ▸ Create. Copy everything inside the
   unzipped `hey-ios` folder (so `codemagic.yaml` and `project.yml` sit at the top) into the repository folder it made.
   Commit to main ▸ Publish repository (keep it private).
3. Sign up at codemagic.io with GitHub ▸ Add application ▸ pick `hey-ios` ▸ project type **iOS App** (it reads
   `codemagic.yaml`).
4. Start new build ▸ workflow **Compile check**.
5. If it fails: open the build ▸ "Compile (Simulator, no signing)" step ▸ copy the `error:` lines (or download
   `build.log` from Artifacts) and send them. Fixes come back as changed files: copy them in, Commit, Push, build again.

## B. TestFlight (needs the Apple Developer Program, $99/year)
1. developer.apple.com ▸ Identifiers ▸ register App ID `co.peacehaven.hey` with **Push Notifications** enabled.
2. App Store Connect ▸ Apps ▸ **+** New app (bundle id `co.peacehaven.hey`).
3. App Store Connect ▸ Users and Access ▸ Integrations ▸ App Store Connect API ▸ generate a key with **App Manager**
   access. Download the .p8 (only once!) and note the Issuer ID and Key ID.
4. Codemagic ▸ Personal account settings ▸ Integrations ▸ Developer Portal ▸ Connect ▸ name it **Hey ASC key**, paste
   Issuer ID + Key ID, upload the .p8.
5. In `project.yml` set `HEY_SERVER_URL` to the permanent server address (DEPLOY.md). Commit + push.
6. Codemagic ▸ Start new build ▸ workflow **TestFlight**. When done, the build appears in App Store Connect ▸
   TestFlight after Apple's processing (~15–30 min).
7. On the iPhone install **TestFlight** from the App Store, add yourself as an internal tester in App Store Connect,
   and install Hey from there.

The APNs push key (.p8 for the server) is a separate key: Certificates, IDs & Profiles ▸ Keys ▸ + ▸ Apple Push
Notifications service — see APPSTORE.md.
