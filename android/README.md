# Hey — Android app 7.3 (LinkedIn + WhatsApp, private by default)

Native Kotlin + Jetpack Compose, built the same way as Sprout, so it opens and runs straight
from Android Studio. Everything is real: accounts, profiles, connections, messages and calls
go through the Hey server on your laptop (PostgreSQL).

## 1. Start the server (laptop)
Use the `hey-server` folder (see its README): run `SETUP.bat` once, then `START-SERVER.bat`.
The "Hey - public address" window shows an address like `https://quiet-lake-1234.trycloudflare.com`.

## 2. Install the app on both phones
1. Unzip to `D:\hey-app3` (any short path).
2. Android Studio → **File → Open** → choose the `hey-app3` folder → **Trust Project**.
3. Wait for Gradle sync (it downloads a few new libraries: WebRTC, ONNX Runtime, ZXing, Biometric).
4. Plug in phone 1 (USB debugging on), pick it at the top, press **▶ Run**. Then the same for phone 2.

Same local Gradle zip (`D:\gradle-8.14.3-bin.zip`), JDK and Android SDK path (`local.properties`) as before.

## 3. What happens on each phone
1. **PIN** — choose a 4–6 digit PIN. From then on Hey asks for it (or your fingerprint / face) when you open it.
2. **Log in or Create account** (7.3) — the server address, then two buttons. **Log in** goes number → code →
   straight into the app; **Create account** goes number → code → profile → face → ID.
3. **Sign in** — phone number → code (shown on screen; *Skip for now* also works).
4. **Name + username + date of birth** — the name must be the one on your ID (the ID check compares them).
5. **Face check** — a consent page first (*I agree* / *Not now*), then the front camera in an oval and the server's
   prompts in order: *Look straight*, *Turn your head left / right*, *Nod your head* (the server picks the
   steps and their order; the app shows whatever it sends). *Verify later* allowed.
6. **ID** — pick the type (Aadhaar, Passport, National ID card, Driving licence, Other / not sure — no PAN, 7.3),
   fit the card in the frame; the photo is taken by itself when it is sharp (or press *Take photo*). Front, then back
   where there is one.
7. **Result** — *Verified ✓* (with the name read from the ID), *Under review*, or *Try again* with the reason.
   Face + ID verified = **the seal next to your name** everywhere. No seal until then.

## Verification (6.0)
The checks are real and they run **on the Hey server** (`hey-server`, models hosted by you, no outside service). The app
only collects consent and photos; it can no longer mark anyone verified by itself. Contract: `prod/VERIFY-CONTRACT.md`.

- **The face challenge is led by the server (6.0.1)**: while a prompt is on screen the app sends about 3–4 tiny frames a
  second (≤ 320 px) to `/api/verify/face/pose`; the ring moves and the step changes only when the server confirms the
  pose, and the hint under the prompt ("Turn a little more", "Nod down, then up"…) is the server's. Nothing advances
  on a timer; a step that isn't done in 30 s ends with *Let's try that again* and a new session.
- **The ID photo is cropped to the card frame (6.0.2)**: what is previewed and uploaded is exactly the window shown on
  screen plus a 6 % margin, cut from the full-size still (longest side ≤ 2000 px). Sharpness for the automatic shot is
  measured inside the window only. A photo chosen from the gallery (no camera) is uploaded as it is.
- **What is sent**: the frames the server accepted, up to 4 per prompt (≤ 720 px, upright, not mirrored) for the face; one or two JPEGs (≤ 2000 px) of the ID. They are
  held in memory only, never written to the phone's storage.
- **What the server keeps**: an encrypted face template (numbers, not a photo), the name on the ID, ID type, country,
  expiry, the result. Never the ID number. Photos are deleted right after the check (an ID under review: encrypted,
  at most 7 days).
- **Settings → Verification**: status, *Check again* / *Try again*, tries left today (5 face + 5 ID a day), what is stored.
- **Deleting it**: **Settings → Delete account** removes the account and all verification data. (A "Delete my
  verification data" button appears only if the server says it offers that.)
- **Changing your name** after the ID is verified is checked again by the server; if it no longer matches, the seal goes
  away until you verify again (or change the name back).
- **"Verify face each time"** (a contact's permission) is now a live check against your stored face, done by the server.
- *Too many attempts. Try again later.* = the daily limit; *Only your phone can do this.* = it was tried from a browser.

### After a server reset (6.0 starts with an empty database)
A phone that was signed in before will be told *"Your session ended. Sign in again."* and lands on the phone-number
page. Sign in again: the account is new, and the phone registers its encryption keys again by itself. If anything looks
stuck, **Sign out** in Settings, or uninstall and install again (old chats can't be read after a reset either way).

## 4. Try it with two phones
- **People** → search the other person's name or `@username` → open the profile → **Connect**.
  The other phone gets the request live → **Accept**. A private **pair alias** (`PAIR-…`) is created
  for the two of you and shown in the chat header and on the profile.
- Or **Me → My invite code & QR**: the other phone taps **Scan QR** (People tab) → request sent.
  **New code** makes the old code and QR stop working immediately.
- **Chat**: text, photos, view-once photos, files, voice notes, videos; typing, read ticks, online,
  delete for everyone (long-press a message).
- **⋮ menu in a chat → Permissions**: per person, allow messages / photos / files / voice notes /
  videos / voice calls / video calls, and **Verify face each time** (they must pass a face check
  every time they open your chat).
- **Calls**: phone and camera icons at the top of a chat. Calls go phone to phone (WebRTC). If the
  two phones are on strict mobile networks and the call doesn't connect, add a TURN server in the
  server's `.env` (`ICE_SERVERS`).
- **View-once photo** (7.3): the front camera runs your trained YOLO model (`assets/phone_detector.onnx`) and
  the photo shows only while the room is lit, your face is in the frame and no camera is pointed at the screen.
  This cannot be switched off by the person receiving the photo, and a phone that can't run the check can't open
  the photo (it stays unopened, for a phone that can).
- **Block** (⋮ menu or profile): they can't message, call or find you. Unblock in **⋮ → Blocked people**.
- **⋮ menu (top right of every tab)**: My profile, My invite code & QR, Linked devices, Settings (Verification, Sign out and Delete account are in Settings).
- **Settings → Private account**: hidden from People search; people can still reach you by invite code / QR.
- **Linked devices**: the web app shows a QR → ⋮ → Linked devices → Link a device → scan. Remove a device to sign it out. (API notes for the web team: `hey-server/WEB-API.md`.)
- **Groups tab**: groups with your connections; communities that hold several groups (announcement chat for admins, members can join the groups inside). Text, photos, files, voice notes, videos, delete for everyone, admins, add/remove/leave.
- **View-once + camera**: when the model sees a phone pointed at the screen, the photo is destroyed immediately (server file deleted), the viewer leaves the screen at once, and the sender gets a red **Camera detected — your photo was closed** row in the chat.

## Code map
| File | What |
|---|---|
| `net/Api.kt`, `net/Models.kt` | Every server call and JSON shape (matches `hey-server/app/schemas.py`) |
| `HeyViewModel.kt` | App state: lock, sign-in steps, profile, alias, people, chat, permissions, calls, live events |
| `security/AppLock.kt` | PIN (salted hash) + lock timing |
| `detect/PhoneDetector.kt` | Runs the YOLO model (ONNX Runtime) on camera frames: the phone score, the face score and the face's box |
| `verify/ViewOnceGate.kt` | 7.3 §A: the three view-once checks and their debounce, in pure Kotlin (unit-tested) |
| `calls/CallManager.kt` | WebRTC: local media, offer/answer/ICE through the server's WebSocket |
| `ui/screens/Lock.kt` | Set PIN, unlock (PIN / fingerprint / face), lock settings |
| `ui/screens/SignIn.kt` | Log in / Create account, phone, code, name + username + date of birth |
| `ui/screens/DobField.kt` | The date of birth field + Material date picker (profile step, Edit profile, before the ID check) |
| `ui/screens/Verification.kt` | Consent, live face challenge, ID capture, results, Settings → Verification, the face gate |
| `verify/` | Camera-frame helpers: brightness, sharpness (variance of Laplacian), frame picking, JPEG size limits |
| `net/Verify.kt` | The verification JSON shapes (`/api/verify/*`), the date of birth rules (`Dob`) and the buttons for a failed ID result (`idActions`) |
| `ui/screens/People.kt`, `Profile.kt` | Search with verified badges, LinkedIn-style profiles, Me tab, edit profile, blocked list |
| `ui/screens/MyCode.kt` | My invite code + QR, rotate, pause, type/scan someone's code |
| `ui/screens/Chat.kt`, `Chats.kt` | Conversations; chat with menu, attachments, voice notes |
| `ui/screens/Permissions.kt` | Per-contact permissions |
| `ui/screens/Calls.kt` | Call history and the call screen |
| `ui/screens/ViewOnce.kt` | View-once viewer: the strict three-check gate, the photo drawn only while all three pass |

End-to-end encrypted since v5 (see `ENCRYPTION.md`; run `./gradlew test` to check the app against the protocol's test vectors).

## 6.1 changes
- **Profile photo crop**: photos are centre-cropped to square (512x512 JPEG 85) before uploading, with the system crop intent when available.
- **Avatar circle fix**: `AvatarImage` now uses `ContentScale.Crop` with `aspectRatio(1f)` so the circle is always round.
- **Online dot fix**: replaced the Canvas-drawn dot with a `Box`-based green dot + white ring at `Alignment.BottomEnd`, never clipped.
- **Avatar cache-busting**: `contacts_changed` clears the avatar cache so updated profile photos are re-fetched.
- **Privacy visibility settings**: "Profile photo", "Last seen & online", "About" with Everyone / My connections / Nobody options in Settings. The UI sends the values via PATCH /api/me; enforcement is server-side (see `prod/requests/server.md`).
- **Video call mirror fix**: the front camera is mirrored in the local preview; the back camera is not. The sent video is never mirrored (WebRTC handles this).
- **Local notifications**: Android notification channels (messages, calls, groups) with appropriate sounds and priorities. When a message arrives and the app is in the background, a system notification is shown. Incoming calls show a full-screen notification. FCM push (for when the app is killed) is a separate future task.
- **Picture-in-Picture**: during a video call, pressing Home or the new "Minimise" button enters PiP mode showing only the remote video. Requires API 26+.

## 7.0 changes
- **Country auto-detection**: after the server address is validated, `GET /api/geo` pre-selects the user's country. Falls back to India (+91).
- **Country picker from server**: the hardcoded country list is replaced by `GET /api/countries` (cached for the session). Searchable dialog with flag emojis, name, and dial code.
- **Phone number format**: the dial code is a non-editable prefix (tappable to change country). The user types only the local number. `dial_code + local_number` (no spaces) is sent to the server.
- **Twilio support**: `/api/auth/start` may return without a `code` field (Twilio sends the SMS). Demo mode (server returns `code` or `demo_code`) still works for testing.
- **POST_NOTIFICATIONS permission**: added to the manifest. Runtime prompt on Android 13+ after sign-in, before the chat list.
- **Error messages**: "Enter a valid phone number" (too short), "Check your internet connection" (network), "Wrong code" (incorrect OTP), "Too many attempts. Try again later." (429).
- **Loading states**: "Sending code..." on the Continue button, "Verifying..." on the Verify button.

## 7.1 changes (needs server 7.1; `prod/VERIFY-CONTRACT.md` §7.1)
- **Date of birth**: required on the profile step (Material date picker, years back to 1900, opens 18 years ago, shown as "15 Jun 2005", hint "Must match your ID"). 13 or older; sent as `dob: "YYYY-MM-DD"` with `PATCH /api/me`. Private: only you see it.
- **Edit profile**: the same field. Changing it on an ID-verified account removes the seal until the ID is verified again (the field says so).
- **Accounts made before 7.1**: the ID check asks for the date of birth first (`dob_set: false` in `/api/verify/status`). If the server answers 409 "Add your date of birth first", the app goes straight to the field and sends the photos again once it is saved.
- **ID result**: the server's reason is shown verbatim and decides the buttons: date of birth mismatch → "Edit date of birth" + "Retake"; ID already linked to another account → "Use a different ID" only; name mismatch → "Edit name" + "Retake"; expired → "Retake".
- **Tests**: the rules are pure Kotlin in `net/Verify.kt` and covered by `app/src/test/.../VerifyRulesTest.kt` (`./gradlew test`).

## 7.3 changes (needs server 7.3; `prod/VERIFY-CONTRACT.md` §7.3)

### A. Strict view-once — three checks a frame, cheapest first
`verify/ViewOnceGate.kt` is the whole rule set, in plain Kotlin with no Android types, so every line of it is
unit-tested. On each analysis frame, stopping at the first failure:

| # | Check | Cost | Debounce |
|---|---|---|---|
| 1 | **Dark room** — mean of the Y plane below `DARK_LUMA` (55/255). *"Move somewhere brighter to view this"* | ~0.005 ms (measured, JVM): no bitmap, no model — a dark frame returns before any inference | 2 bad frames in a row |
| 2 | **Face ≥ 80 % visible** — the detector's own face box: found, at most 20 % of its area cut off by any edge, height at least 18 % of the frame. *"Show your face to view this"* | free: it reads the box out of the run below | 2 bad frames in a row |
| 3 | **Camera pointed at the screen** | free: same run | **none — it closes on the FIRST frame** |

- The photo is drawn **only** while all three pass. One bad frame hides it; two destroy it.
- On a failure the photo is destroyed here, this screen is left **at once**, and the server is told afterwards in
  the background — closing never waits on the network.
- Checks 2 and 3 come out of **one** run of the existing model (`assets/phone_detector.onnx`, 1×3×320×320 in,
  1×6×2100 out: rows 0–3 the box, row 4 phone, row 5 face). There is no second model, and the face box costs
  nothing extra — `PhoneDetector` keeps the index of the best face while it is already scanning that row.
- The analyser asks for **320×240** (a quarter of the pixels of CameraX's old 640×480 default for the same model
  input), `STRATEGY_KEEP_ONLY_LATEST` on one background thread, so exactly one frame is ever in flight. Rotating
  upright and scaling to the model's square now happen in **one** bitmap operation instead of two.
- **Frame budget** (measured on a 2-core Xeon 2.1 GHz here; phones differ): inference 16.5 ms median at 320×320
  with 2 threads, ARGB→NCHW 0.34 ms, Y-plane mean 0.005 ms, the gate's own decisions ~0.00003 ms. Allowing 2–3×
  for a mid-range phone and ~3 ms for the YUV→RGB bitmap, a frame that reaches the model costs **~35–55 ms
  (18–28 fps)** and one that fails on darkness costs **under a millisecond**. The contract asks for ≥ 10 fps.
- A camera is answered **before** the face inside that single run: both come from the same inference, so neither is
  cheaper, and the check with no debounce must not be held back by the one that has it. This is the one place the
  code reads the contract's order by cost rather than literally — see the comment in `modelFrame`.
- A camera detection still carries **no penalty for the viewer**: the sender is told, nothing else happens.
- **There is no way to turn the checks off.** The 7.2 **Settings → Room check for view-once** switch has been
  removed and its stored value is deleted on first run: it belonged to the person *receiving* a photo, so it let
  them switch off the protection the *sender* had chosen — which is the whole point of view-once. Settings now
  states the check as a fact ("Always on"), not an option. The old *"Open without the check"* escape and the
  *"Simulate a phone in view"* demo button are gone too. `ViewOnceChecks.mayShow()` is the single rule for whether
  the photo is on screen, and it takes no "skip" argument of any kind.
- **A phone that cannot run the checks cannot open the photo** — no camera permission, a camera that won't start,
  or the model failing to load (`ViewOnceBlock`). In all three the viewer is told plainly why and that the photo is
  still in the chat, the photo is **not fetched** (or is dropped if it already was), the message is left
  **unopened**, and **the sender is told nothing** — it is not a camera detection. So breaking or refusing a camera
  neither opens a photo unchecked nor denies delivery: the same photo opens normally on a phone that works.

### B. The sender is told in red
`POST /api/messages/{id}/flag` now carries `reason` (`"camera"` | `"screenshot"`). When the event comes back the
sender's chat gets a red system row — **"Camera detected — your photo was closed"** — in Hey's danger red, which
stays in the chat to be read, not only a toast that can be missed. The message itself still turns into the red
*Camera detected* card.

### C. Only IDs that carry a date of birth
- **PAN** is not in the picker and not in `DocType` (it never was on Android; 7.3 pins it with a test).
- A **422 "This ID isn't accepted"** now offers *Use a different ID* instead of a *Try again* that can only fail
  again (`needsDifferentId`).
- A date of birth that **couldn't be read** is a **retake**, not an "Edit date of birth": the profile's date isn't
  in question, the photo is. (7.2 treated an unread date as verified; 7.3 reverses that, because identity
  recovery depends on the date.)

### D. Identity recovery — same person, new number
When `/api/verify/id` answers `status: "recover"` with a `recover` payload, the app shows a confirmation screen:
the old account's masked number, the day it was made, a red list of everything it loses, a typed **DELETE**
confirmation and a Cancel that leaves both accounts untouched. Confirming posts
`/api/verify/recover {"token":…,"confirm":"DELETE"}`, which deletes the old account completely and verifies this
one. An incomplete offer (no token, wrong status) never opens that screen.

### F. Log in / Create account
- The first screen is the server address and two big buttons. The choice goes with every `/api/auth/start` as
  `intent` (`"login"` | `"signup"`); absent means the pre-7.3 behaviour.
- **404** while logging in → *"No Hey account on this number. Create one instead."* with a **Create account**
  button that carries the number over. **409** while signing up → *"This number already has a Hey account. Log in
  instead."* with a **Log in** button. The error is only ever returned for the intent the caller stated, so the
  reply still never leaks `is_new` (SEC-011).
- A wrong server address also answers 404, so the "no account here" offer is made **only** when the server's own
  `detail` really says so. Any other 404 — no detail, "Not Found", or Hey's own "that isn't a Hey server" — keeps
  the wrong-server wording, because telling someone to create an account on an address that isn't Hey sends them
  nowhere.

### Tests
`app/src/test/.../ViewOnce73Test.kt` (`./gradlew test`) covers the gate's three checks and their debounce, the
box geometry, the flag reason, the ID rules, the recovery payload and the typed DELETE, and the intent mapping.

Not yet: FCM push notifications (messages and calls while the app is killed).

## Play Store notes (Data safety form + camera permission)
- **Data collected → Personal info**: name, phone number, user ID, date of birth (7.1; required, never shown to other
  people; also the 13+ age check). **Photos**: profile photo; face photos and ID photos
  (sent for verification, not stored after the check). **Biometric data / face template**: collected, encrypted at rest.
  **Government ID details**: name on ID, ID type, country, expiry (never the full ID number; at most its last four characters, and 7.1 keeps a keyed
  fingerprint of it so one ID can't verify two accounts).
- **Purpose**: account management and fraud prevention / identity verification only. Not used for advertising, not
  shared with or sold to third parties; processed on Hey's own server.
- **Optional**: yes. Verification can be skipped ("Verify later"); the app works without it, only the seal is missing.
- **Consent**: an explicit biometric-consent page is shown before the first face photo is taken (version `2026-11`).
- **Encryption in transit**: yes (HTTPS). **Deletion**: in the app, Settings → Delete account deletes the account, the
  face template and the ID details; face / ID photos are deleted right after each check (review: at most 7 days).
- **Camera permission rationale**: "Hey uses the camera to check that you are a real person (face check), to photograph
  your ID, to scan QR codes, and to protect view-once photos. Face and ID photos are sent to Hey's server only for the
  check and are deleted afterwards."
- The privacy policy linked in the listing must have the biometric section (the server's policy page has it in 6.0).
- **Content rating (IARC questionnaire)**: the server accepts anyone **13 or older**, and the Terms and Privacy pages
  say 13, so answer honestly: the app itself has no violence, sexual content, profanity, drugs or gambling; users can
  **interact with each other**, **share their location** (location-locked chats), and **share personal information**
  (profile, photos). That combination normally lands on **Teen**. The listing, the Terms and the server must always
  agree; if you want an adults-only listing, raise the minimum age on the server first (`age < 13` in
  `app/routers/auth.py` and the two pages in `app/routers/legal.py`).
