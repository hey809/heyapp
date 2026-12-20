# Hey server

**Putting it on a real server?** `../deploy/README.md` — Docker, HTTPS, backups and upgrades in thirteen
numbered steps from a fresh Ubuntu VPS. This file is about running it on your own laptop.

## The sign-in code is not arriving?

Double-click **`CHECK-SMS.bat`** in this folder. It checks the settings, reaches Twilio and says in plain words
what is wrong. To also send a real code, run it from a command window with your number:

    .venv\Scripts\python.exe -m app.tools.check_sms +919876543210

The most common cause is a **trial Twilio account**, which can only text numbers added as Verified Caller IDs.
`/api/health` also shows the last failure under `sms_error`.
 v7 (runs on your laptop) — phone app + Hey for web

**v8.0 (store readiness)** — the apps now show a real, unticked **"I agree to the Terms and Privacy Policy"**
checkbox, and the server writes the acceptance down: `POST /api/auth/verify` takes `terms_version`,
`GET /api/me` answers `terms_current` (false → the app asks again), and `GET /api/legal/version` serves the version
each page declares. New public page **`/legal/delete-account`** — **Google Play requires this URL** for any app with
accounts, so put `https://<your address>/legal/delete-account` in the Play Console. `/legal/privacy` and
`/legal/terms` were rewritten to describe what this server actually stores and what it cannot see. Two columns are
added to `users` automatically on start. **Fill in `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL` and
`LEGAL_JURISDICTION` in `.env`**: anything missing now shows as a loud `TODO:` marker with a banner on the page.

**v7.0** — SMS through **Twilio Verify** (replaces MSG91). Twilio generates, sends and stores the sign-in code;
the server never sees it. New: **phone number validation** (country code checked), **country auto-detection** from
Cloudflare headers (`GET /api/geo`), a **full country list** (`GET /api/countries`), and fixes for Indian driving
licence "Valid From" dates being wrongly treated as expiry. The health endpoint no longer exposes `demo_otp`.
Install the `twilio` package (`pip install -r requirements.txt`); no database change.

**v6.0.2** — the ID check reads licences and ID cards much better: the name is found by comparing every line of the
card with the profile name, a father's / husband's line is never taken for the holder, and a card only counts as
expired from a date printed as its validity. No database change.

**v6.0.1** — the face check is now guided live by the server (the app only moves to the next prompt when the server
saw the movement), with gentler movements; fixes "Follow the prompts" on real phones. No database change needed
(one column is added automatically on start).

**v6.0 (real verification)** — the verified badge is now earned by two checks that run **on this server**, with models
that ship in the `models` folder (no outside service sees a face or an ID): a live **face check** (follow the prompts:
look ahead, turn left / right, nod) and an **ID check** (Aadhaar, any passport, national ID cards and driving
licences) that compares the name on the ID with the profile name and the photo on the ID with the face. Apps can no
longer give themselves a badge. How it works, what was measured, and what it can't do: **`VERIFICATION.md`**.
6.0 is a **fresh start**: see "Starting over" below. Install the 6.0 apps together with this server.

### Set up verification (once)
1. Double-click **`SETUP.bat`** again after unzipping 6.0. It installs the new packages (about 110 MB of downloads) and
   adds a line `VERIFY_KEY=…` to your `.env`. That key locks everyone's stored face data. **Never change or lose it**:
   keep a copy of `.env` somewhere safe. (If it is lost, people simply have to verify their face again.)
2. Optional, for Aadhaar: download UIDAI's public certificate for the Aadhaar Secure QR code **from UIDAI's official
   website**, save it for example as `C:\hey-secrets\uidai-certificate.cer`, and add this line to `.env`:
   `AADHAAR_CERT_PATH=C:\hey-secrets\uidai-certificate.cer`. Without it an Aadhaar is never approved automatically:
   it waits for you (next point). UIDAI changes its certificate from time to time; cards signed with another one show
   as "signature could not be verified" and also wait for you.
3. Check `https://…/api/health`: it should say `"verify":true`.
4. **Look at the waiting checks every day.** When the server isn't sure (name matches only partly, face score in
   between, nothing on the card that can be checked, the same face on another account) the check waits for a person.
   Since 7.2 you do that in a browser: see **Operator review site** below. The command-line tool still works and does
   exactly the same things:
   ```
   .venv\Scripts\python.exe -m app.tools.verify list
   .venv\Scripts\python.exe -m app.tools.verify show <user> --images C:\hey-review
   .venv\Scripts\python.exe -m app.tools.verify approve <user>
   .venv\Scripts\python.exe -m app.tools.verify reject <user> --reason "Photo doesn't match"
   ```
   `--images` unlocks the ID photos into that folder so you can look at them — **delete the folder afterwards**
   (the website never writes them to disk at all). Photos nobody decided on are deleted after 7 days and the person is
   asked to try again. `… verify forget <user>` deletes all of someone's verification data when they ask for it.
5. Fill in `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL` in `.env` if you haven't: the privacy page
   (`/legal/privacy`) now has a section on face and ID data that names you as responsible. **Have a lawyer read that
   page before launch** — face data is specially protected by law in India, the EU and parts of the US
   (`VERIFICATION.md`, "Privacy and law").

The first face or ID check after starting the server takes a few seconds longer (the models are loaded once).
The server needs about 1 GB of free memory for them.

## Operator review site (v7.2)

Review the ID checks the server could not decide, in a browser, on your phone or laptop: big photos, the name on the
card next to the name on the profile, why it ended up waiting, and two large buttons.

**Switch it on.** Add one line to `.env` (the file next to `SETUP.bat`) and restart the server:

    ADMIN_PASSWORD=choose-a-long-password-nobody-can-guess

`SETUP.bat` already writes that line for you, commented out, with a strong password suggested — open `.env`, delete
the `#` in front of it (or type your own) and save. Then open **`https://…/admin`** and type the password.
Nothing else to install.

Without `ADMIN_PASSWORD` the site does not exist: `/admin` answers "not found". That is the switch-off.

**What you can do there**
- **Waiting** — everything that needs a person, newest first: a thumbnail of the ID, the profile name, the name read
  off the card, the face score, whether the birth dates agreed, one line saying why it is waiting, and how long is
  left of the 7 days before the photos are deleted automatically.
- **A case** — the ID photos large (front and back, plus their profile photo to compare the portrait with), every
  field read off the document next to the profile's own, each marked match / partial / mismatch, and the score
  breakdown that decided it. Then **Approve** (gives the verified badge, deletes the photos at once) or **Reject**
  with a reason the person is shown — type one, or tap one of "Photo too blurry", "Card partly cut off",
  "Name does not match", "Not a valid ID". There is also **Delete this person's verification data**, for when
  somebody writes in and withdraws their consent.
- **Everyone** — the same list for everyone who ever started verification, decided or not.
- **What I did** — every sign-in and every decision with the time, the account and the reason. These rows are kept
  even after the verification data itself is deleted: they are your record that a person, not a machine, decided.

**Worth knowing**
- One password, no user name. You stay signed in for 8 hours; changing `ADMIN_PASSWORD` signs you out everywhere.
- Eight wrong tries in five minutes and it stops answering for a while. Every try is written down.
- The ID photos are unlocked for one page view at a time, never written to the disk, never cached by the browser, and
  the links to them stop working after five minutes.
- Anyone with that password can see other people's ID photos. Treat it like the key to a filing cabinet: long,
  private, not in a chat message — and **put the server behind HTTPS before you use it** (`DEPLOY.md`).
- It works with JavaScript switched off, needs nothing from the internet, and shows nothing it does not need: never a
  date of birth, never a document number.

### Starting over (the 6.0 fresh start)
`RESET-DATABASE.bat` deletes **everything**: every account, chat, group, file and verification. Your `.env` stays.
There is no undo and no backup is made.
1. Close the server window first (click it, press Ctrl+C). The reset doesn't stop the server for you and refuses to
   run while it is still connected to the database.
2. Double-click **`RESET-DATABASE.bat`**, type `DELETE EVERYTHING`, press Enter.
3. Start the server again with `START-SERVER.bat`.
4. **Everyone must then sign out and sign in again, or uninstall and reinstall the Hey app** (and log out of Hey for
   web). The sign-in saved on their phone belongs to an account that no longer exists: until they do this the app only
   shows "Your session has ended".
(Same thing by hand: `.venv\Scripts\python.exe -m app.tools.reset_db --yes-delete-everything`.)

**v5.2 (App Store launch)** adds Apple push notifications for the iPhone app (content-free "New message" alerts and
CallKit call pushes), **Delete account** (`DELETE /api/me`), **Report** (`POST /api/reports`) with an operator tool
and account suspension, fixed-code **App Store review accounts**, and public **/legal/privacy**, **/legal/terms** and
**/legal/support** pages (8.0 adds **/legal/delete-account**). New packages (`cryptography`, `h2`) are installed by `SETUP.bat`; the database is upgraded in
place on start. Going live with a permanent address, HTTPS, backups and every `.env` setting: **`DEPLOY.md`**.

**v5 is end-to-end encrypted.** Messages, photos, files and voice notes are locked on the sending device and only
the people in the chat can open them; the server stores sealed envelopes it cannot read (details in `PROTOCOL.md`).
On the first start of v5 the server **removes all messages and chat files from earlier versions** once (accounts,
connections, groups and profiles stay). **Install the new Android app and the new web app together with this
server** — older apps can still sign in but can't send messages ("Update Hey to keep messaging").

**v5.1** adds disappearing messages (5 min – 7 days, per chat; the server deletes expired messages and their files),
pinned messages, scheduled messages (sent up to 7 days later, invisible to the recipient until then), an optional
emergency wipe (SOS: after 1–30 days without sending, the server deletes your chats everywhere and signs every device
out — account, profile and connections stay) and "Reveal real destination" for links (your server follows the
redirects for you, refusing anything on a private network). A background task does the timed work every 30 seconds.
Existing databases are upgraded in place on start; the new `httpx` requirement is installed by `SETUP.bat` /
`pip install -r requirements.txt`. Details: `FEATURES-5.1.md`, `WEB-API.md`.

FastAPI + PostgreSQL. A free Cloudflare tunnel gives it a public `https://…` address, so both
phones can reach it on any network (Wi-Fi or mobile data).

## One-time setup (Windows)
1. **Install PostgreSQL** from postgresql.org → Download → Windows → installer.
   Keep the defaults (port 5432). **Remember the password you set** for the `postgres` user.
2. **Install Python 3.12** from python.org if you don't have it (tick "Add python.exe to PATH").
3. Unzip this folder to `D:\hey-server`. (If you already had the earlier version there, just
   replace the folder; your `.env` and database keep working, the new tables and columns are added
   automatically.)
4. Double-click **`SETUP.bat`**. Type your PostgreSQL password when asked.

## Every time you test
1. Double-click **`START-SERVER.bat`**. Two windows open; keep both open.
2. The "Hey - public address" window shows something like
   `https://quiet-lake-1234.trycloudflare.com`. That's your **server address**
   (also saved in `SERVER-ADDRESS.txt`). It changes each time you start the server.
3. In the Hey app on each phone, enter that address on the sign-in screen.

Check it works: open `https://…trycloudflare.com/api/health` in a phone browser —
you should see `{"ok":true,...,"version":"8.0.0","e2ee":true,...,"push":false,"verify":true}`. API docs: `…/docs`.

## Hey for web (same server, same database)
Open the **same address** (`https://…trycloudflare.com`) in Chrome/Edge on a computer. It shows a QR
code. On your phone: Hey → **⋮ → Linked devices → Link a device** → scan it. Your chats, groups,
people and calls load in the browser, like WhatsApp Web. No password, no separate login.
Log out from the browser's Settings, or remove it on the phone (Linked devices).
The web app is already built into the `web` folder; nothing else to install.

## What it does
- **Accounts**: **Log in** or **Create account** (v7.3: the apps say which, and the server answers 404 / 409 only for
  the one the caller asked about), phone number + code (sent by Twilio Verify; shown in the app in demo mode). Then
  name + username + **date of birth** (v7.3: a profile is not complete without it — people who signed up earlier
  land back on the profile step), a live face check and an ID check on the server (v6.0). Face + ID = verified
  badge. Both checks can be skipped; no badge then.
- **Changed phone number?** (v7.3) Showing the same ID on a new number offers to move: if the face, name and date of
  birth all match the old account, the app shows its number with the digits hidden and deletes it completely once
  the person types DELETE. 15 minutes, once, audited. `VERIFICATION.md` §0f.
- **Only IDs with a date of birth** (v7.3): Aadhaar, passport, national ID, driving licence. PAN is no longer
  accepted, and a card whose date of birth cannot be read asks for a sharper photo instead of verifying.
- **Profiles** (LinkedIn-style): photo, headline, bio, company, title, location, website.
  Phone numbers are never shown or searchable.
- **People search** by name, @username, role or company. Only completed profiles appear.
- **Connection requests**: by person (from search) or by **invite alias** (`HEY-XXXX-XXXX-XXXX`,
  shown as a QR). Rotating the alias kills the old one at once; it can also be paused.
  Accepting creates a private **pair alias** (`PAIR-…`) that exists only while connected.
- **Per-contact permissions**: messages, photos, files, voice notes, videos, voice calls,
  video calls, and "verify face each time". Enforced on the server for every send / call.
- **Chats** only between connections: text, photos, view-once photos (file deleted once opened; v7.3: the phone
  closes the viewer the moment the room goes dark, the face leaves the frame or a camera appears, and a camera or a
  screenshot tells the **sender** in red — nothing happens to the viewer's account),
  files, voice notes, videos; read receipts, typing, online status, delete for everyone.
- **Calls**: voice / video call setup, ring timeout, history, and WebRTC signalling relayed over
  the WebSocket. Media goes phone to phone. `ICE_SERVERS` in `.env` can add a TURN server, e.g.
  `ICE_SERVERS=[{"urls":["turn:turn.example.com:3478"],"username":"u","credential":"p"}]`
- **Block / unblock**: ends the connection and hides both people from each other.
- Data is in PostgreSQL (`hey` database, created automatically). Files are in `data\attachments`.

## Tests
```
.venv\Scripts\python.exe -m pip install pytest httpx
.venv\Scripts\python.exe -m pytest -q
```
(Set `TEST_DATABASE_URL` to a PostgreSQL URL to run them against Postgres; otherwise SQLite.)
The accuracy measurements of the verification models are separate scripts in `verifytests/` (see `VERIFICATION.md`).

## Notes
- Messages are end-to-end encrypted (since v5) and also travel over HTTPS. The server still sees who talks to
  whom, when, and how big things are; profiles stay visible so people can find each other.
- Push notifications: iPhone (APNs) and Android (FCM) — see below. The web app gets messages and calls while open.
- Reports: `python -m app.tools.reports list | show <id> | resolve <id> [--ban] | unban <user id>` (run in the server
  folder with `.venv\Scripts\python.exe -m app.tools.reports list`). Check it daily: Apple expects reports to be acted
  on within 24 hours.
- **Before real users or a store reviewer: double-click `READY-CHECK.bat`** (or `python -m app.tools.ready`). It
  checks demo sign-in codes, `HEY_ENV`, `SECRET_KEY`, the legal details, SMS, `VERIFY_KEY`, the `/admin` password,
  the database, HTTPS/CORS, the reviewer accounts and push on both platforms, and says what to do about each
  failure. **The `.env` as shipped fails six of them** — most importantly `DEMO_OTP=true`, which lets anyone sign in
  as anyone.
- Deleting an account on request (someone who lost their phone and wrote in, as `/legal/delete-account` promises):
  `python -m app.tools.account find <phone>` then `python -m app.tools.account delete <phone> --yes --reason "..."`.
  It runs the same code as the in-app delete and writes an audit row. Check the number with them first — no undo.

## Push notifications
**iPhone (APNs, done).** `app/push.py`. Set `APNS_KEY_PATH`, `APNS_KEY_ID`, `APNS_TEAM_ID` (and `APNS_BUNDLE_ID` if it
isn't `co.peacehaven.hey`) in `.env` — how to get the key: `DEPLOY.md`. Without them push is switched off and nothing
else changes. The app registers with `POST /api/push/register`. What is sent:
- a delivered message (1:1 or group, scheduled ones when delivered) → `"Hey" / "New message"`, sound, unread-chat
  badge, an opaque per-chat `thread-id`. Only to devices that aren't connected right now. **Never** content, sender
  name or ids. The server can't read messages, so it can't tell a `/silent` message apart: those notify too.
- an incoming call → a VoIP (PushKit) push `{"call_id","from","name","kind"}` so CallKit rings even when the app is
  closed; cancelled / missed / declined elsewhere before answer → `{"call_id","ended":true}`.

**Android (FCM, done in 8.0).** `app/fcm.py`, routed per device by `app/push.py`. Set `FCM_CREDENTIALS_PATH` (the
service-account JSON from the Firebase console: Project settings → Service accounts → Generate new private key) and
`FCM_PROJECT_ID` in `.env`. Without them Android push is a complete no-op, exactly as APNs is without a `.p8`. It
needs nothing new installed: the service-account sign-in uses PyJWT and httpx, which Hey already has.
- Register with `POST /api/push/register {"platform":"android","token":"<FCM registration token>"}`. An FCM token is
  mixed-case base64url and can run to thousands of characters — it is stored **exactly as sent** and is never
  lower-cased or checked against the iOS hex rule, and `devices.push_token` is TEXT with no index (a PostgreSQL
  btree entry cannot hold one). Android has no separate VoIP token.
- Every message is **data-only** — there is no `notification` block anywhere, so Google never holds even the
  wording, and the app builds the notification itself.
- a delivered message → `data {"type":"message","title":"Hey","body":"New message","thread_id":<tid>,"badge":"3"}`
  with `android.priority="high"` and `collapse_key=<tid>` — the same opaque per-chat id as the APNs `thread-id`.
  **Never** content, sender name or ids.
- an incoming call → `data {"type":"call","call_id","from","name","kind"}`, high priority, `ttl:"0s"`; cancelled /
  missed / declined elsewhere before answer → `data {"type":"call_end","call_id"}`.
- Dead tokens (`UNREGISTERED`, `INVALID_ARGUMENT`) are cleared, like an APNs 410.
- The laptop must stay on and awake while you test.
