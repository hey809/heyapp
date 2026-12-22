# Going live: a permanent address, HTTPS, backups and settings (Hey server 7.3)

The quick tunnel from `START-SERVER.bat` (`https://…trycloudflare.com`) gets a **new address every start**. That is fine
for testing, but an App Store app needs one address that never changes, always over HTTPS. Choose one:

- **A. Keep the server on your Windows PC** and publish it through a *named* Cloudflare Tunnel on your own domain
  (`https://hey.<your-domain>`). Free; the PC must stay on.
- **B. Rent a small cloud VM** (Linux, 1–2 GB RAM) and run the server there behind Caddy (automatic HTTPS).
- **C. (Recommended for a VPS) Docker on a cloud VM: [`deploy/README.md`](../deploy/README.md).** PostgreSQL 16, the
  server and Caddy in one `docker compose up`, secrets generated on the server, nightly backups with a restore drill,
  log rotation, one-command upgrade and rollback. Thirteen numbered steps from a fresh Ubuntu 24.04 to
  `https://hey.<your-domain>`. Option B below is the same thing by hand, without containers.
  Night 3 added operations: health-gated **rolling upgrades** (no downtime; a release that never gets healthy is
  removed and the old one keeps serving), `/metrics` + `/api/live` + `/api/ready`, an optional Prometheus / Grafana /
  Alertmanager stack with alerts for down, 5xx, latency, disk, backup age and certificate expiry, per-route request
  size limits in Caddy, and replicas behind Redis. Incidents, with exact commands: [`docs/RUNBOOK.md`](RUNBOOK.md).

> **Hey for web, until it is rebuilt:** the web client in `server/web` (built output only) still sends its sign-in
> token in the WebSocket URL (`?token=`) and polls the device link with `GET /api/devices/link/<code>`, so both the
> token and the link code appear in request URLs. The server never logs them (`--log-level warning`, and its log
> filter redacts both), but anything in front of it that logs requests would. Prefer the Caddy setup (B, or C in
> Docker), which keeps no request log and strips the request from its error entries. Behind a Cloudflare tunnel
> (A), Cloudflare sees full URLs — do not offer Hey for web through it until the web app is rebuilt.

Either way: **HTTPS only**. Never open port 8000 to the internet, and never use an `http://` address in the app
(iOS refuses it anyway). The app must have the permanent address built in for the App Store build — reviewers can't
type a server address.

---

## Before you start: the production `.env`

Edit `.env` in the server folder (all settings are listed at the end of this file). For a public server at least:

```
DEMO_OTP=false                 # REQUIRED: in demo mode the sign-in code is sent back to the app — anyone could sign in as anyone
HEY_ENV=production             # REQUIRED: 'production' never shows codes in responses
TWILIO_ACCOUNT_SID=AC...       # real SMS through Twilio Verify (app/sms.py)
TWILIO_AUTH_TOKEN=...
TWILIO_VERIFY_SID=VA...
SECRET_KEY=<long random, never change it>
REVIEW_PHONE=+10000000001      # App Store review accounts (see "Review accounts" below)
REVIEW_CODE=246810
REVIEW_PHONE_2=+10000000002
APNS_KEY_PATH=C:\hey-secrets\AuthKey_ABCDE12345.p8
APNS_KEY_ID=ABCDE12345
APNS_TEAM_ID=XXXXXXXXXX
LEGAL_COMPANY=Your Company Ltd
LEGAL_ADDRESS=1 Example Street, City, Country
CONTACT_EMAIL=support@your-domain.com
LEGAL_JURISDICTION=India
ADMIN_PASSWORD=<long random>       # v7.2: switches on the operator review site at /admin (leave it out and /admin is 404)
```

Restart the server after every change. Check `https://<address>/api/health`: `"version":"8.0.0"`,
`"sms":"twilio"`, `"push":true`.

### The APNs key (push notifications)
1. <https://developer.apple.com/account> → **Certificates, Identifiers & Profiles** → **Keys** → **+**.
2. Name it "Hey push", tick **Apple Push Notifications service (APNs)**, Continue → Register → **Download**. You get
   `AuthKey_<KEYID>.p8`. It can be downloaded **only once** — keep a copy somewhere safe.
3. The **Key ID** is shown on the key's page (10 characters); the **Team ID** is under **Membership details**.
4. Put the file *outside* the server folder (e.g. `C:\hey-secrets\`), readable only by you / the service account, and
   set `APNS_KEY_PATH`, `APNS_KEY_ID`, `APNS_TEAM_ID`. `APNS_BUNDLE_ID` defaults to `co.peacehaven.hey`; change it if
   the app's bundle id is different.
5. One key works for every app of your team, for both the sandbox and production. `APNS_ENV=production` (default) is
   right for TestFlight and App Store builds; builds run from Xcode register with `"sandbox": true` and automatically
   use the sandbox. Revoking the key in the portal stops all pushes immediately.

### Review accounts
`REVIEW_PHONE` + `REVIEW_CODE` (and `REVIEW_PHONE_2`, which uses `REVIEW_CODE_2` or else the same code) always sign in
with that fixed code: no SMS is sent, even with `DEMO_OTP=false` and Twilio set up. Use numbers that can't belong to a
real person (`+10000000001` / `+10000000002`, the pair `docs/store/REVIEW-NOTES.md` uses for both stores), a
**random** 6–8 digit code (`python -c "import secrets; print(f'{secrets.randbelow(10**6):06d}')"`; the readiness check
warns about `123456`-style codes), and put them in both stores' review notes. Wrong codes count against the number's
limit (10 tries per 15 minutes), so a random 6-digit code cannot be ground out. They are
real accounts on your server: set up their profiles (name, username, photo) once, connect them to each other, and keep
them clean. Anyone who learns the code can use these two accounts, so change the code after review if you like (and
update the review notes before the next submission).

---

## A. Permanent address with a Cloudflare named tunnel (Windows)

You need a domain (any registrar) whose DNS is managed by Cloudflare: in the Cloudflare dashboard **Add a site** →
choose the **Free** plan → at your registrar replace the nameservers with the two Cloudflare gives you → wait until the
site shows **Active** (minutes to a few hours). Then, on the PC that runs the server:

### 1. Install cloudflared as a program
1. Create the folder `C:\Cloudflared\bin`.
2. Download `cloudflared-windows-amd64.exe` from
   <https://github.com/cloudflare/cloudflared/releases/latest>, put it in that folder and rename it `cloudflared.exe`.
   (The `cloudflared.exe` that `SETUP.bat` put in the server folder works too; copy it.)
3. Open **Command Prompt as administrator** (Start → type `cmd` → right-click → *Run as administrator*):
   ```
   cd C:\Cloudflared\bin
   cloudflared.exe --version
   ```

### 2. Log in and create the tunnel
```
cloudflared.exe tunnel login
```
A browser opens: pick your domain → **Authorize**. This saves `C:\Users\<you>\.cloudflared\cert.pem`.
```
cloudflared.exe tunnel create hey
```
It prints the tunnel's **ID** (a UUID) and saves `C:\Users\<you>\.cloudflared\<ID>.json` (the tunnel's credentials —
keep it private).

### 3. Point `hey.<your-domain>` at the tunnel
```
cloudflared.exe tunnel route dns hey hey.your-domain.com
```
This creates the DNS record in Cloudflare. In the Cloudflare dashboard → your site → **SSL/TLS → Edge Certificates**,
turn on **Always Use HTTPS**. WebSockets are on by default (the app needs them).

### 4. The configuration file
The Windows service runs as the system account, so its files live in the system profile. Create the folder and copy
the two files there:
```
mkdir C:\Windows\System32\config\systemprofile\.cloudflared
copy %USERPROFILE%\.cloudflared\cert.pem C:\Windows\System32\config\systemprofile\.cloudflared\
copy %USERPROFILE%\.cloudflared\<ID>.json C:\Windows\System32\config\systemprofile\.cloudflared\
notepad C:\Windows\System32\config\systemprofile\.cloudflared\config.yml
```
Paste (replace `<ID>` twice and the hostname), save:
```yaml
tunnel: <ID>
credentials-file: C:\Windows\System32\config\systemprofile\.cloudflared\<ID>.json
logfile: C:\Cloudflared\cloudflared.log

ingress:
  - hostname: hey.your-domain.com
    service: http://localhost:8000
  - service: http_status:404
```
Check it and try it once in the foreground (start the Hey server first, see step 6):
```
cloudflared.exe tunnel --config C:\Windows\System32\config\systemprofile\.cloudflared\config.yml ingress validate
cloudflared.exe tunnel --config C:\Windows\System32\config\systemprofile\.cloudflared\config.yml run
```
Open `https://hey.your-domain.com/api/health` on your phone (mobile data, not Wi-Fi). Then Ctrl+C.

### 5. Run the tunnel as a Windows service (starts with Windows, no window needed)
```
cloudflared.exe service install
```
Open **regedit** → `HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\Cloudflared` → double-click **ImagePath** and
set it to exactly:
```
C:\Cloudflared\bin\cloudflared.exe --config=C:\Windows\System32\config\systemprofile\.cloudflared\config.yml tunnel run
```
Then:
```
sc stop cloudflared
sc start cloudflared
```
Check **services.msc** → *Cloudflared* is **Running** and *Startup type* is **Automatic**. Logs:
`C:\Cloudflared\cloudflared.log`. After editing `config.yml`, run `sc stop cloudflared` and `sc start cloudflared`.

### 6. Run the Hey server at startup
`START-SERVER.bat` also starts the quick tunnel, which you no longer need. Create `RUN-SERVER.bat` in the server folder:
```bat
@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level warning --ws-max-size 1048576 --ws-per-message-deflate false
```
`127.0.0.1` means only the tunnel on this PC can reach the server: the only way in is HTTPS through Cloudflare.
(cloudflared connects from this PC, so uvicorn trusts its `X-Forwarded-For` header and the sign-in rate limit still sees
each user's real IP.)

**Task Scheduler** → *Create Task…*: General: name "Hey server", **Run whether user is logged on or not**, **Run with
highest privileges**. Triggers: **At startup**. Actions: Start a program → `D:\hey-server\RUN-SERVER.bat`, *Start in*
`D:\hey-server`. Settings: untick "Stop the task if it runs longer than…", tick "If the task fails, restart every 1
minute". PostgreSQL already runs as a service.

### 7. Keep the PC awake and up to date
Settings → System → Power: **Sleep: Never** (plugged in). Turn on automatic restarts outside your active hours only.
The server, the tunnel and PostgreSQL all come back by themselves after a reboot.

---

## B. Alternative: a small cloud VM

Any provider (Hetzner, DigitalOcean, AWS Lightsail, …), Ubuntu 24.04, 1–2 GB RAM, 20+ GB disk, in a region near your
users. Point an **A record** `hey.your-domain.com` at its IP.

```bash
sudo apt update && sudo apt install -y python3-venv postgresql caddy ufw libgl1 libglib2.0-0   # libgl1: needed by OpenCV (v6.0)
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable      # 8000 stays closed
sudo -u postgres psql -c "ALTER USER postgres PASSWORD 'choose-a-strong-one';"
sudo adduser --system --group --home /opt/hey hey
# copy the server folder to /opt/hey/server (without .venv), then:
cd /opt/hey/server && sudo -u hey python3 -m venv .venv
sudo -u hey .venv/bin/pip install --only-binary=:all: -r requirements.txt
sudo -u hey nano .env        # DATABASE_URL=postgresql+asyncpg://postgres:<pw>@localhost:5432/hey + the production settings
```
`/etc/systemd/system/hey.service`:
```ini
[Unit]
Description=Hey server
After=network.target postgresql.service

[Service]
User=hey
WorkingDirectory=/opt/hey/server
ExecStart=/opt/hey/server/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level warning --ws-max-size 1048576 --ws-per-message-deflate false
Restart=always

[Install]
WantedBy=multi-user.target
```
`/etc/caddy/Caddyfile` (Caddy gets and renews the HTTPS certificate by itself, redirects http → https, passes WebSockets):
```
hey.your-domain.com {
    reverse_proxy 127.0.0.1:8000
}
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now hey && sudo systemctl reload caddy
curl https://hey.your-domain.com/api/health
```
Run one server process only (live events and the Fun Room are kept in memory). Turn on unattended security updates.

---

## The operator review site (`/admin`, v7.2)

The ID checks the server cannot decide are reviewed in a browser (`https://<address>/admin`, see README.md). It is the
only part of this server where a person can look at somebody's identity document, so treat it as the back door and
close it properly.

**Switching it on and off.** One setting: `ADMIN_PASSWORD` in `.env`. Set → the site answers; absent or empty → every
`/admin` address answers 404 and nothing is served. Restart after changing it (it is hashed at start-up: the plain
password is not kept in memory, and nothing about it is ever written to the database). Changing it signs out every
open session and breaks every image link that is still in a browser's history.

**Rules it already follows.** Session cookie: HttpOnly, SameSite=Lax, path `/admin`, 8 hours, and marked `Secure`
by default since 8.0 (SECURITY-AUDIT.md M2) — **the site only works over HTTPS**, which is what you want. Only a
plain-http request to `localhost` is exempt, so a laptop setup still works; `ADMIN_INSECURE_COOKIE=true` turns
`Secure` off everywhere and must never be set on a public server (the readiness check warns about it).
Eight wrong passwords per five minutes per IP address, then 429. A CSRF token on every form, including the sign-in
form. `Cache-Control: no-store` and a `Content-Security-Policy` of `default-src 'none'` on every page: no scripts, no
fonts, no images from anywhere but this server. ID photos are unsealed into memory for one request, served under a
signed URL that expires after five minutes, and never written to disk (unlike `verify show --images`, which does
write them — the website replaces that).

**What you should add on top.**
- Behind a Cloudflare named tunnel (A): protect the path with **Cloudflare Access** (Zero Trust → Access →
  Applications → Self-hosted, domain `hey.your-domain.com`, path `admin`, policy: your email only). Then even a
  stolen password is not enough.
- Behind Caddy (B): restrict it to the addresses you review from, as a second lock —
  ```
  hey.your-domain.com {
      @admin path /admin*
      @not_me not remote_ip 203.0.113.4 198.51.100.0/24
      respond @admin 404 { close }   # only with @not_me: see the Caddy docs for combining matchers
      reverse_proxy 127.0.0.1:8000
  }
  ```
  or put a `basic_auth` in front of `/admin*` as well. Keep returning 404, not 403: there is nothing to find.
- Review on a device you trust, not a shared computer, and sign out when you are done (the button is in the header).
- The rate limit lives in the server process. If you ever run more than one process (don't — see "a small cloud VM"),
  each gets its own count.

**The record.** Every sign-in, failed sign-in, approval, rejection and deletion is a row in the `admin_audit` table
(who, when, which account, the reason you typed), readable at `/admin/audit`. The rows stay when the verification data
they are about is deleted, and they are in the database backups: that is the proof that a person decided, and part of
what a data-protection authority will ask for. Nothing in that table identifies a document: no name from an ID, no
number, no image.

---

## Backups (PostgreSQL + files)

What's in them: message **content is end-to-end encrypted** — the database holds sealed envelopes nobody can open
without the users' devices. But a backup also holds phone numbers, profiles, connections, group names, call logs, push
tokens, reports (with the plaintext a reporter disclosed) and metadata, and the `data\attachments` folder holds profile
photos and group photos unencrypted. Since 6.0 the database also holds everyone's **face template** (encrypted with
`VERIFY_KEY`) and the name on their ID, and `data\verify` holds ID photos that wait for review (encrypted with the same
key, at most 7 days). Treat backups as sensitive: keep them on an encrypted disk or encrypt them, never in a public
cloud folder. **Keep `.env` (it holds `VERIFY_KEY`) apart from the database backups**: a backup without the key can't
reveal face data; a backup together with the key can. But do keep a copy of `.env` somewhere safe — without
`VERIFY_KEY` a restored database can't open the templates and everyone has to verify their face again.

Deleted accounts and wiped chats disappear from backups only when old backups are overwritten: keep at most
`BACKUP_DAYS` days (14 by default — the privacy policy states this number).

**Windows** — `D:\hey-server\BACKUP.bat` (adjust the PostgreSQL version and paths):
```bat
@echo off
set PGPASSWORD=your-postgres-password
set OUT=E:\hey-backups
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set DAY=%%d
"C:\Program Files\PostgreSQL\16\bin\pg_dump.exe" -U postgres -h localhost -F c -f "%OUT%\hey-%DAY%.dump" hey
robocopy "D:\hey-server\data\attachments" "%OUT%\attachments" /MIR /NFL /NDL /NJH /NJS
forfiles /p "%OUT%" /m hey-*.dump /d -14 /c "cmd /c del @path"
```
Schedule it daily in Task Scheduler (e.g. 03:30). `robocopy /MIR` keeps the attachment copy in step with the server,
so deleted files disappear from it at the next run.

**Linux** — `/etc/cron.d/hey-backup`:
```
30 3 * * * postgres pg_dump -F c -f /var/backups/hey/hey-$(date +\%F).dump hey && find /var/backups/hey -name 'hey-*.dump' -mtime +14 -delete
45 3 * * * root rsync -a --delete /opt/hey/server/data/attachments/ /var/backups/hey/attachments/
```
Copy the backups off the machine (another disk / encrypted storage). **Test a restore** once, into a scratch
database created first (never with `--clean --create`: those make pg_restore drop and re-create the database named
INSIDE the dump — the live `hey` — and restore over it; N3-I2):
`createdb -U postgres hey_restore && pg_restore -U postgres -d hey_restore --no-owner --exit-on-error hey-YYYY-MM-DD.dump`,
point a test server's `DATABASE_URL` at `hey_restore`, copy the attachments into the test server's `data\attachments`,
then `dropdb -U postgres hey_restore`. On the Docker deploy, `deploy/restore.sh --drill <dump>` does exactly this.

Also back up, separately and once: `.env` (the `SECRET_KEY`), the APNs `.p8` key and the tunnel's `<ID>.json`.

---

## Running it day to day
- **ID checks waiting for a person**: open `https://<address>/admin` daily (v7.2). Anything nobody decides is deleted
  after 7 days and that person is asked to try again, so a day's delay costs them a retake.
- **Reports** (Apple expects action within 24 hours): `.venv\Scripts\python.exe -m app.tools.reports list` daily;
  `… show <id>`; `… resolve <id>` (no action) or `… resolve <id> --ban` (suspends the account: 403 everywhere, can't
  sign in, hidden from search; open sockets closed within 30 s); `… unban <user id>`.
- **Updates**: stop the server, replace the files (keep `.env` and `data`), `pip install --only-binary=:all: -r
  requirements.txt`, start. The database upgrades itself (additive only).
- **Logs**: run uvicorn with `--log-level warning` in production; access logs contain IP addresses and request paths.

---

## `.env` reference (every setting)

| Setting | Default | What it does |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/hey` | Database. The `hey` database is created on first start. |
| `SECRET_KEY` | random per start (warning) | Signs sign-in tokens and makes the push `thread-id`s. **Set it once and never change it** (changing it signs everyone out). |
| `DEMO_OTP` | `false` | `true` returns the sign-in code to the app (testing only). **`false` in production.** |
| `HEY_ENV` | `development` | `production` never shows codes in responses, even with `DEMO_OTP=true`. |
| `TWILIO_ACCOUNT_SID` | empty | Twilio Account SID for SMS verification (`app/sms.py`). |
| `TWILIO_AUTH_TOKEN` | empty | Twilio Auth Token. **Reset this before going live.** |
| `TWILIO_VERIFY_SID` | empty | Twilio Verify Service SID. |
| `DATA_DIR` | `<server>/data` | Where files are stored (`attachments` inside). |
| `MAX_UPLOAD_MB` | `60` | Largest chat file. (Cloudflare's free plan caps requests at 100 MB.) |
| `ICE_SERVERS` | Google STUN | JSON list of STUN/TURN servers for calls, e.g. `[{"urls":["turn:turn.example.com:3478"],"username":"u","credential":"p"}]`. A TURN server makes calls work behind strict mobile networks. |
| `TOKEN_DAYS` | `30` | How long a sign-in lasts. |
| `CORS_ORIGINS` | `*` | Browser origins allowed to call the API (comma-separated). |
| `APNS_KEY_PATH` | empty (push off) | Path of the `.p8` APNs key. |
| `APNS_KEY_ID` | empty | The key's 10-character Key ID. |
| `APNS_TEAM_ID` | empty | Your Apple Team ID. |
| `APNS_BUNDLE_ID` | `co.peacehaven.hey` | The app's bundle id (push topic; VoIP topic = `<bundle id>.voip`). |
| `APNS_ENV` | `production` | `production` or `sandbox`. Devices that register with `"sandbox": true` always use the sandbox. |
| `FCM_CREDENTIALS_PATH` | empty (Android push off) | v8.0: the service-account JSON from the Firebase console (Project settings → Service accounts → Generate new private key). It holds a PRIVATE KEY — keep it off any machine that doesn't run the server. |
| `FCM_PROJECT_ID` | empty (Android push off) | v8.0: the Firebase project id. Without both of these, Android notifications are a complete no-op. |
| `REVIEW_PHONE`, `REVIEW_CODE` | empty | App Store review account: this number always accepts this code, never gets an SMS. |
| `REVIEW_PHONE_2`, `REVIEW_CODE_2` | empty, `REVIEW_CODE` | Second review account (to test chats and calls between two people). |
| `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL` | empty → `TODO: [placeholder]` | Fill the operator details on `/legal/privacy`, `/legal/terms`, `/legal/delete-account`, `/legal/support`. Anything unset renders as a highlighted TODO marker and the page carries a banner naming the missing keys (8.0 B). |
| `LEGAL_JURISDICTION` | empty → `TODO: [Jurisdiction]` | Governing law named in the terms (e.g. `India`, `England and Wales`). |
| `LEGAL_UPDATED` | `28 November 2026` | **No longer used.** Since 8.0 `/legal/privacy` and `/legal/terms` print the version they declare in `app/routers/legal.py` (`LEGAL_VERSIONS`), which is also what `GET /api/legal/version` serves and what the apps record. Kept only so old `.env` files don't break. |
| `BACKUP_DAYS` | `14` | Backup retention stated in the privacy policy (keep it true). |
| `VERIFY_KEY` | made by `SETUP.bat` | v6.0: 32 random bytes (base64url) that encrypt face templates and ID photos awaiting review. Never change it. Without it verification answers 503. |
| `AADHAAR_CERT_PATH` | — | v6.0: UIDAI's public certificate (`.cer`/`.pem`, from UIDAI's official website) for the Aadhaar Secure QR signature. Without it Aadhaar checks go to manual review. |
| `MODELS_DIR` | `<server>/models` | v6.0: where the model files are. |
| `ADMIN_PASSWORD` | empty (site off) | v7.2: the one password for the operator review site at `/admin`. Empty or absent → `/admin` answers 404. Hashed at start-up with `SECRET_KEY` as the salt; changing either signs every session out. Whoever has it can see the ID photos under review. |
| `ADMIN_INSECURE_COOKIE` | `false` | `true` drops `Secure` from the `/admin` cookie on every request. Only for a local setup reached over plain http from another machine; never on a public server. |
| `PUBLIC_URL` | empty | The `https://` address the apps are built with (`HEY_SERVER_URL`). Not used by the server; the readiness check uses it to confirm the address is https, permanent and public. Docker sets it from `HEY_DOMAIN`. |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Read by uvicorn: the proxy addresses whose `X-Forwarded-For` / `-Proto` are believed. Must be the reverse proxy's address, or every user shares one rate-limit bucket (the proxy's) and `/admin` thinks requests are plain http. Docker sets it to Caddy's fixed address. |
| `TEST_DATABASE_URL` | — | Tests only: run them against PostgreSQL instead of SQLite. |

## Go-live checklist
- [ ] **`READY-CHECK.bat` (or `python -m app.tools.ready`) says READY.** Run it last, and run it again after any
      `.env` change. It is the one command that answers "is this safe to show a stranger?". In particular it fails
      while `DEMO_OTP=true` — with that on, anyone who can reach the server can ask for **any** phone number's
      sign-in code and sign in as that person. The server now refuses to start if `DEMO_OTP=true` and `HEY_ENV` is
      anything but `development`, and shouts on stderr on every start while demo codes are on at all.
- [ ] `SECRET_KEY`, `VERIFY_KEY` and `ADMIN_PASSWORD` are your own, not the ones the project shipped with.
- [ ] Permanent `https://` address works on mobile data; `/api/health` shows `8.0.0`, `sms:"twilio"`, `push:true`, `verify:true`.
- [ ] Port 8000 not reachable from outside (server bound to `127.0.0.1`, or in Docker: only Caddy publishes ports).
      From another machine: `nc -vz <vps-ip> 8000` and `nc -vz <vps-ip> 5432` must both fail.
- [ ] `PUBLIC_URL` set to the same `https://` address as the `HEY_SERVER_URL` CI secret (readiness checks it).
- [ ] A TURN server in `ICE_SERVERS`, or accept that calls fail on many mobile networks (readiness warns).
- [ ] `/legal/privacy`, `/legal/terms`, `/legal/delete-account`, `/legal/support` show your company, address, email
      and jurisdiction — **no `TODO:` markers and no banner at the top of the page**. Have a lawyer read them for your
      country.
- [ ] 8.0: `GET /api/legal/version` answers `{"terms":"…","privacy":"…"}` and the dates match what the pages print.
      Google Play's "account deletion URL" is `https://<address>/legal/delete-account` (it must open without
      signing in).
- [ ] Review accounts set, profiles filled, connected to each other.
- [ ] Nightly backups running, copied off the machine, and one restore tested (Docker: `deploy/restore.sh --drill`);
      `.env`, `.p8` and tunnel credentials stored safely, apart from the backups.
- [ ] Someone checks `app.tools.reports list` every day.
- [ ] 8.0: you can honour a deletion request from someone who lost their phone —
      `python -m app.tools.account find <phone>`, then `delete <phone> --yes --reason "..."`. `/legal/delete-account`
      promises this within 30 days. Confirm the number with them (send a one-time code) before deleting: no undo.
- [ ] v6.0: `VERIFY_KEY` set and a copy of `.env` kept safe (apart from the database backups); someone checks the
      waiting ID checks every day; the privacy page's face / ID section read by a lawyer; `VERIFICATION.md`
      "Before real users" done (thresholds re-measured on consented data).
- [ ] v7.2: `ADMIN_PASSWORD` is long and private, `/admin` opens over HTTPS and signs you in, `HEY_ENV=production` is
      set (the session cookie is then `Secure`), and `/admin` is 404 on a server where you did not set the password.
      Cloudflare Access (or an IP allowlist) in front of `/admin` if you can manage it. Docker: since night 3 the
      allowlist fails closed — `/admin` is 404 for everyone until `ADMIN_ALLOW_IPS` in `deploy/.env` names your
      address(es).
- [ ] Night 3 operations (docs/RUNBOOK.md): an outside check on `https://<address>/api/health` (the monitoring
      profile's blackbox probe, or any uptime service), alerts reaching a person, `/metrics` answering 404 from the
      internet, and the on-call person has read the runbook once.
