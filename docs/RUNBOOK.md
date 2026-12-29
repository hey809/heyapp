# Hey — operations runbook

For whoever is on call. Every command runs **on the server, in `/opt/hey/deploy`, as root** unless it says
otherwise. Each alert (deploy/monitoring/alerts.yml) links to one numbered section here.

**First five minutes of any incident**

```bash
cd /opt/hey/deploy
docker compose ps                                   # what runs, what is (un)healthy
curl -s https://$(sed -n 's/^HEY_DOMAIN=//p' .env)/api/health; echo   # what a phone sees
docker compose logs --since 15m hey | tail -100     # the server's last words (no access log: no IPs, no paths)
df -h / && free -m                                  # disk and memory
```
Write down the time you started and what you changed — the post-incident note needs it (template at the end).

Contents: [Monitoring](#monitoring) · [1. Server down](#1-server-down) · [2. Database down or full](#2-database-down-or-full) ·
[3. Certificate](#3-certificate-expired-or-not-renewing) · [4. SMS outage](#4-sms-twilio-outage) ·
[5. Spam wave](#5-spam-wave-or-sms-pumping) · [6. Key compromise](#6-key-compromise) ·
[7. Backups](#7-backup-failed-or-too-old) · [8. Restore](#8-restore-from-a-backup) · [9. Upgrades](#9-upgrade-stuck-or-failed) ·
[Scaling](#scaling) · [What /metrics may contain](#what-metrics-may-contain)

---

## Monitoring

**Endpoints on the server** (app/metrics.py; the 3-line hook in app/main.py turns them on):

| Path | What it answers | Who calls it |
|---|---|---|
| `/api/health` | 200 when the server and its database work, 503 otherwise. Public; the apps use it to check a server address. | Docker health check, upgrade.sh, blackbox probe |
| `/api/live` | 200 while the process runs. Never touches the database. | a liveness probe (restart only if this fails) |
| `/api/ready` | 200 = may take traffic (database answers in `READY_DB_TIMEOUT`, default 2 s, and not draining); else 503. | load balancers |
| `/metrics` | Prometheus text. 404 unless `METRICS_TOKEN_FILE`/`METRICS_TOKEN` is set **and** the request carries `Authorization: Bearer <token>`. Caddy answers 404 for it from the internet anyway. | Prometheus, on the private network |

**Turn on the monitoring stack** (Prometheus, Alertmanager, Grafana, node-exporter, blackbox-exporter):
```bash
sudo monitoring/setup.sh --webhook 'https://hooks.slack.com/services/…'   # token, Grafana password, probe target
echo 'COMPOSE_PROFILES=monitoring' >> .env                                # so every `docker compose` includes it
docker compose up -d                                                       # server picks up the token; stack starts
```
From your laptop: `ssh -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 -L 9093:127.0.0.1:9093 root@<server>`, then
- Grafana <http://127.0.0.1:3000> (user `admin`, password `GRAFANA_ADMIN_PASSWORD` in `.env`) → folder Hey →
  **Hey — production**;
- Prometheus <http://127.0.0.1:9090/targets> — every target UP; <http://127.0.0.1:9090/alerts>;
- Alertmanager <http://127.0.0.1:9093> — silence an alert during planned work.

Check the scrape by hand (prints counters, never secrets):
```bash
docker compose exec hey python -c "import urllib.request as u; t=open('/run/hey-secrets/metrics-token').read().strip(); print(u.urlopen(u.Request('http://127.0.0.1:8000/metrics', headers={'Authorization': 'Bearer '+t})).read().decode()[:1500])"
```
`/metrics` is off and readiness says "token file can't be read": the file must be readable by uid 10001 —
`chown 0:10001 secrets/metrics-token && chmod 440 secrets/metrics-token && docker compose up -d hey`.
After editing anything in `deploy/monitoring/`: `docker compose kill -s HUP prometheus alertmanager`.

**Alerts** go to the one webhook in `deploy/secrets/alert-webhook-url` (Slack format; Mattermost and Rocket.Chat take
it as is, Discord with `/slack` appended). To change it: `sudo monitoring/setup.sh --webhook <url> && docker compose
restart alertmanager`. For e-mail, replace the receiver in `monitoring/alertmanager.yml` with an `email_configs`
block (`to`, `from`, `smarthost`, `auth_username`, `auth_password_file: /etc/alertmanager/webhook-url` holding the SMTP
password instead) and restart Alertmanager.

**Without the stack**, the cheapest outside check is an uptime service polling `https://<domain>/api/health` every
minute and alerting on anything but 200.

**JSON logs** for a log shipper: `LOG_FORMAT=json` in `.env`, `docker compose up -d hey`. Each line is
`{"ts","level","logger","msg"[,"exc"]}`, after the same token redaction as plain logs.

---

## 1. Server down

*Alerts: HeyDown, HeyPublicProbeFailing, HeyHigh5xxRate, HeySweeperStalled, HeyMemoryHigh.*

```bash
docker compose ps
docker compose logs --tail 200 hey
```
| You see | Do |
|---|---|
| `hey` restarting, log says **"Hey will not start"** | a safety refusal: `DEMO_OTP=true` with `HEY_ENV=production`, or similar. Fix `.env`, `docker compose up -d hey`. |
| `hey` **unhealthy**, log has `database not answering` | go to [2](#2-database-down-or-full). |
| `hey` exited with code **137** / `docker inspect --format '{{.State.OOMKilled}}' $(docker compose ps -aq hey)` is `true` | out of memory (the face models take ~1 GB). Raise `HEY_MEM_LIMIT=2g` in `.env` if the VPS has it, `docker compose up -d hey`; add swap (deploy/README.md step 4). |
| `hey` healthy, but phones fail | Caddy: `docker compose logs --tail 100 caddy`. Certificate → [3](#3-certificate-expired-or-not-renewing). DNS: `dig +short <domain>` must be this VPS. |
| everything "Up", 5xx rising | `docker compose logs --since 10m hey \| grep -E "ERROR\|unexpected error"` — each 500 logs a `request_id` that the phone also shows. A bad release → [9](#9-upgrade-stuck-or-failed) rollback. |
| sweeper stalled | the log line `sweeper pass failed` says why; usually the database. `docker compose restart hey` restarts it. |

Restart only the server (Caddy keeps answering, phones reconnect by themselves):
```bash
docker compose restart hey && sleep 20 && docker compose ps hey
```
Whole VPS rebooted: everything has `restart: unless-stopped`; `docker compose ps` within two minutes. If Docker
itself is down: `systemctl status docker`, `journalctl -u docker --since -10m`.

## 2. Database down or full

*Alerts: HeyDatabaseDown, HeyDiskAlmostFull, HeyDiskFillsIn24h, HeyDbPoolExhausted, HeyHighLatency.*

```bash
docker compose ps db && docker compose logs --tail 100 db
docker compose exec db pg_isready -U hey -d hey
df -h /; docker system df
```
**Disk full** (PostgreSQL stops accepting writes; `could not extend file` / `No space left on device` in its log).
Free space without touching data, in this order:
```bash
docker image prune -f                                    # old images except the tagged ones
docker image ls hey-server                               # keep the running tag and ONE previous for rollback:
docker image rm hey-server:<older tag> …
docker builder prune -f
journalctl --vacuum-size=200M
ls -lh /var/backups/hey/db | tail                        # are backups piling up? backup.sh keeps BACKUP_DAYS
du -sh "$(docker volume inspect -f '{{ .Mountpoint }}' hey_hey-data)"/*   # attachments vs verify/
```
Never delete files inside `pg-data` by hand. Then `docker compose restart db hey`. If that is not enough, grow the
VPS disk (provider console), then `growpart /dev/sda 1 && resize2fs /dev/sda1` (device names vary: `lsblk`).

**Database up but slow / pool exhausted** (every connection busy):
```bash
docker compose exec db psql -U hey hey -c "SELECT state, wait_event_type, count(*) FROM pg_stat_activity GROUP BY 1,2 ORDER BY 3 DESC;"
docker compose exec db psql -U hey hey -c "SELECT pid, now()-query_start AS age, left(query,80) FROM pg_stat_activity WHERE state <> 'idle' ORDER BY age DESC LIMIT 10;"
docker compose exec db psql -U hey hey -c "SELECT pg_cancel_backend(<pid>);"      # one runaway query
```
**Database won't start** after a crash: its log names the problem. `could not write lock file` / permissions → the
volume was touched; `invalid checkpoint record` → restore from backup ([8](#8-restore-from-a-backup)).

**Wrong password** after editing `.env`: deploy/README.md Troubleshooting.

## 3. Certificate expired or not renewing

*Alerts: HeyCertificateExpiresSoon (14 days), HeyCertificateExpiresVerySoon (3 days).* Caddy renews 30 days ahead,
so either alert means renewal has been failing for two weeks.

```bash
echo | openssl s_client -connect "$(sed -n 's/^HEY_DOMAIN=//p' .env)":443 -servername "$(sed -n 's/^HEY_DOMAIN=//p' .env)" 2>/dev/null | openssl x509 -noout -dates -issuer
docker compose logs --since 48h caddy | grep -iE "error|challenge|renew|acme" | tail -30
```
Usual causes: port 80 closed (`ufw status` must allow 80/tcp — the HTTP challenge needs it); DNS no longer points
here (`dig +short <domain>`); Cloudflare proxy turned on (grey cloud only); Let's Encrypt rate limit (`too many
certificates` — wait the hour the error names, don't restart in a loop). Once fixed:
```bash
docker compose restart caddy && sleep 30 && docker compose logs --since 1m caddy | grep -i certificate
```
Never delete the `caddy-data` volume: it holds the certificates and the ACME account, and a fresh one counts
against the rate limits. **Already expired:** phones refuse to connect until the new certificate is in — nothing to
do in the apps; fix and restart Caddy as above, then post a status note.

## 4. SMS (Twilio) outage

*Alert: HeySmsFailing.* People already signed in are not affected; new sign-ins and re-sign-ins get no code.

```bash
docker compose exec hey python -m app.tools.check_sms          # what Twilio answers, in plain words
curl -s https://$(sed -n 's/^HEY_DOMAIN=//p' .env)/api/health | python3 -m json.tool | grep -A4 sms_error
```
Then <https://status.twilio.com>. If Twilio is down: nothing to fix here — post a status note ("new sign-ins are
delayed; existing chats work"). If it says **authentication** (`20003`): the token was rotated — put the new
`TWILIO_AUTH_TOKEN` in `.env`, `docker compose up -d hey`. **Balance / suspended**: top up in the Twilio console.
**Never** switch on demo codes (`DEMO_OTP=true`) to get around it: that lets anyone sign in as anyone, and the
server refuses to start with it in production anyway.

## 5. Spam wave or SMS pumping

*Alerts: HeySignInSurge, HeySignInRateLimited.* SMS pumping = bots asking for codes to premium numbers so someone
earns from your Twilio bill; a spam wave = new accounts messaging strangers.

1. **Look** (Grafana: "Sign-in requests per minute"; Twilio console → Monitor → Logs → Verify: which countries?).
2. **Stop the bleeding at Twilio first** (no deploy needed): Console → Verify → your service → **Geo permissions**:
   untick every country you don't serve; turn on **Fraud Guard** (Verify → Settings). Set a usage trigger/alert on
   spend.
   **The SMS bill.** Since night 5 the server itself also bounds it (`server/app/smsguard.py`), whatever the
   attacker rotates. Settings in `.env`, defaults in brackets, `0` switches one off:

   | What is counted | Setting | Default |
   |---|---|---|
   | countries that get a code at all | `SMS_COUNTRIES`, `SMS_BLOCKED_PREFIXES` | every country |
   | one address (an IPv6 client is its /64) | `SMS_MAX_PER_IP_HOUR`, `SMS_MAX_PER_IP_DAY` | 20, 60 |
   | one IPv6 /48 (a free tunnel is 65,536 /64s) | `SMS_MAX_PER_NET_HOUR` | 40 |
   | one number | 5 an hour (fixed), `SMS_MAX_PER_NUMBER_DAY` | 5, 10 |
   | one block of 1,000 consecutive numbers | `SMS_MAX_PER_PREFIX_HOUR` | 10 |
   | one country | `SMS_MAX_PER_COUNTRY_HOUR`, `SMS_MAX_PER_COUNTRY_DAY` | 100, 500 |
   | the whole server | `SMS_MAX_PER_MINUTE`, `SMS_MAX_PER_HOUR`, `SMS_MAX_PER_DAY` | 20, 200, 1,000 |

   Worst day at the defaults: 1,000 SMS, about 11,000 rupees at Indian prices. Before night 5 one address could ask
   for 240 an hour and a botnet had no limit at all. **Set `SMS_COUNTRIES` to the countries you serve**: pumping
   fraud lives on expensive foreign number ranges, and this one line removes them.

   When a server-wide or country budget is full the log says `SMS budget reached: ...` (once every five minutes)
   and people asking for a code read "Hey is sending a lot of sign-in codes right now. Try again in a few minutes."
   A fifth of each server-wide budget is kept for numbers that already have an account, so existing users can
   still sign in while strangers are refused. Real growth: raise the limit and restart. Not growth: leave it, do
   step 2 at Twilio, and the budget frees by itself as the minute, hour or day passes. The budgets are counted in
   the database, so a restart does not hand out a fresh allowance.
3. **Accounts sending spam** — reports arrive in the app:
   ```bash
   docker compose exec hey python -m app.tools.reports list
   docker compose exec hey python -m app.tools.reports show <report id>
   docker compose exec hey python -m app.tools.reports resolve <report id> --ban    # suspends that account
   docker compose exec hey python -m app.tools.reports unban <user id>              # mistake
   ```
4. **One address hammering** (rare: limits are per IP and per phone number already). Caddy can drop it outright —
   add to the site block in `Caddyfile`, above `handle {`:
   `@blocked remote_ip 198.51.100.7/32` / `respond @blocked 403`, then reload without dropping sockets:
   `docker compose exec -T caddy caddy reload --config /dev/stdin --adapter caddyfile < Caddyfile`.
   Remove it again after the wave; never block whole mobile carriers' ranges.

## 6. Key compromise

Do the steps for the key that leaked; each says what users notice. Then rotate anything that was stored next to it
(a leaked `.env` = every row below).

| Leaked | Do | Users notice |
|---|---|---|
| `SECRET_KEY` (signs sign-in tokens) | new value: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` → `.env`, `docker compose up -d hey` | everyone is signed out once and signs in again with SMS; pending identity recoveries, open `/admin` sessions and push thread ids end too. Messages stay end-to-end encrypted on the phones. |
| `VERIFY_KEY` (seals face templates and ID images) | copy the old value aside, set a new 32-byte key (`python3 -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`), `docker compose up -d hey` | stored face templates can't be opened any more: verified people re-verify their face when asked. Assess what an attacker with the DB **and** the old key could read; that is a reportable breach in most jurisdictions. |
| `ADMIN_PASSWORD` | new value (16+ chars) in `.env`, `docker compose up -d hey`; set or narrow `ADMIN_ALLOW_IPS`, `docker compose up -d caddy` | nothing |
| `POSTGRES_PASSWORD` | `docker compose exec db psql -U hey -c "ALTER USER hey PASSWORD '<new>'"`, same value in `.env`, `docker compose up -d hey` | a few seconds of 503 |
| Twilio auth token | Twilio console → API keys & tokens → rotate the auth token; new value in `.env`; `docker compose up -d hey` | nothing |
| APNs `.p8` / Firebase service account | revoke in the Apple developer portal / Google Cloud IAM, make a new one, replace the file in `secrets/`, update `.env`, `docker compose up -d hey` | pushes pause until the new key is in |
| metrics token | `rm secrets/metrics-token && sudo monitoring/setup.sh && docker compose up -d hey && docker compose restart prometheus` | nothing |
| Caddy's TLS key / ACME account (the `caddy-data` volume) | `docker compose stop caddy`; revoke the certificate with the old key (`certbot revoke --cert-path cert.pem --key-path key.pem`, or `acme.sh --revoke`, using the files from `$(docker volume inspect -f '{{ .Mountpoint }}' hey_caddy-data)/caddy/certificates/`); `docker volume rm hey_caddy-data`; `docker compose up -d caddy` issues a new certificate and account | a minute without HTTPS while Caddy re-issues |
| the server itself (root on the VPS) | assume every row above leaked, the TLS key included (revoke it as in the row above). Build a fresh VPS from deploy/README.md, restore the last backup from **before** the intrusion ([8](#8-restore-from-a-backup)), with ALL new keys except `VERIFY_KEY` (or re-verify everyone), then move DNS. Then **tell every user** (in-app notice and e-mail): open **Linked devices** in the app and remove any device they don't recognise, and **re-verify their contacts in person** (scan the QR code again) — see below. | signed out once; must check Linked devices and re-verify contacts; re-verify their face if `VERIFY_KEY` changed |

No key on the server decrypts a stored chat: message keys live only on the phones. But **a server under an
attacker's control is not harmless for the future**: it can certify a device key of its own for a user, or list an
extra device for them, and the other side's app would then encrypt new messages to that key too (SECURITY-AUDIT
"Night 3", N3-C1/C2/C5). That is why, after a server compromise, every user must check Linked devices and re-verify
their contacts in person — an in-person QR verification is the one check a hostile server can't fake. A leaked
database also exposes metadata (phone numbers, names, contacts, timestamps) — tell the owner and the legal contact the
same day; in most jurisdictions it is a reportable breach.

## 7. Backup failed or too old

*Alerts: HeyBackupTooOld (> 26 h), HeyBackupLastRunFailed, HeyBackupNeverReported.*

```bash
tail -50 /var/log/hey-backup.log
ls -lt /var/backups/hey/db | head -5
cat /var/lib/node_exporter/textfile_collector/hey_backup.prom
/opt/hey/deploy/backup.sh                                       # run it now, watch it
```
Common: disk full ([2](#2-database-down-or-full)); `db` not running; the cron file missing
(`ls /etc/cron.d/hey-backup`, deploy/README.md step 11). After a manual run, prove the dump:
`./restore.sh --drill "$(ls -t /var/backups/hey/db/*.dump | head -1)"`.

## 8. Restore from a backup

Rehearse monthly: `./restore.sh --drill <dump>` restores into a scratch database and drops it — the live one is
never touched. A real restore (database lost or corrupted; everything after the dump is lost):
```bash
./restore.sh --live /var/backups/hey/db/hey-<date>.dump        # asks you to type the domain
```
It restores into a new database while the live one keeps serving, swaps the two only once the restore is complete
(a few seconds of 502), and keeps the old one as `hey_before_restore_<time>` — it prints the command to drop it, and
how to undo the swap. It needs disk for both and the `.env` the backup was made with (`VERIFY_KEY`, `SECRET_KEY`).
Never run pg_restore by hand with its clean + create options together: they make it drop and recreate the database named inside the dump — the
live one.

From the encrypted off-site copy (new server, old disk gone): copy `offsite/` back, then on your laptop or the new
server with the private key present only for this: `age -d -i hey-backup.key hey-<stamp>.dump.age > hey.dump` and
`age -d -i hey-backup.key attachments-<stamp>.tar.age | tar -C /var/backups/hey -xf -`; then `./restore.sh --live
hey.dump`. Delete the key and the plaintext from the server afterwards.

## 9. Upgrade stuck or failed

*Alert: HeyDrainingTooLong.* `upgrade.sh` is health-gated: the new image starts next to the old one and takes
over only when healthy; if it never gets healthy it is removed and the old one keeps serving (the script says
"Nothing changed for users").

```bash
docker image ls hey-server                                 # tags, newest first
sudo ./upgrade.sh --rollback <previous tag>                # rolling too: no gap
docker compose ps hey                                      # exactly HEY_REPLICAS containers, all healthy
```
Two different versions left running (the script was interrupted): `docker compose ps hey`, then stop the one
you don't want: `docker stop -t 30 <id> && docker rm <id>`, then `docker compose up -d --no-recreate`.
"One-time step for this release: the frontend network now carries IPv6" — follow the three commands it prints
(about a minute of downtime, once).

---

## Scaling

One server process handles a launch comfortably; the face/ID checks are the heavy part. Watch "Latency" and
"Database pool" in Grafana before adding anything.

1. **Bigger VPS first** (4 vCPU / 8 GB): nothing else changes.
2. **Several replicas** — **only after the shared rate limiter and the sweeper lease have landed** in the server
   (SEC1 / DO1 confirm it in docs/SCALING.md). Until then, keep `HEY_REPLICAS=1`: each replica would keep its own
   sign-in limits (N times the allowed attempts) and run its own sweeper. Once confirmed (docs/SCALING.md — live
   events, rate limits and the sweeper are then shared through Redis):
   ```bash
   # .env: REDIS_URL=redis://:<REDIS_PASSWORD>@redis:6379/0   COMPOSE_PROFILES=monitoring,scale   HEY_REPLICAS=3
   docker compose up -d redis && sudo ./upgrade.sh             # rolling, to 3 replicas
   ```
   The server image includes the Redis client when `server/requirements-scale.txt` exists. Caddy spreads requests
   over every replica (least connections) and skips one that is starting or stopping. `upgrade.sh` refuses
   `HEY_REPLICAS > 1` without `REDIS_URL`.
3. **PostgreSQL connections**: each replica opens up to `DB_POOL_SIZE + DB_MAX_OVERFLOW` (30 + 10 by default — DO5
   measured +23% throughput and a 4× lower median latency than 5 + 10 under load). `PG_MAX_CONNECTIONS` must be at
   least `2 × HEY_REPLICAS × 40 + 10` (old and new replicas overlap during a rolling upgrade): 100 for one replica,
   170 for two, 250 for three; `upgrade.sh` warns when it is too low. Changing it restarts PostgreSQL
   (`docker compose up -d db`: do it in a quiet minute). Beyond ~3 replicas put PgBouncer in front instead: add
   `pgbouncer` to `COMPOSE_PROFILES`, `DB_HOST=pgbouncer` and `DB_PORT=6432` in `.env`, `docker compose up -d`; the
   replicas' pools then count against PgBouncer, which holds `PGBOUNCER_POOL_SIZE` (20) real connections, so
   `PG_MAX_CONNECTIONS` can stay 100. PgBouncer runs in transaction mode with `max_prepared_statements` for asyncpg;
   try it on a staging copy first (it was validated only as configuration here).
4. **Limits** per container are in `.env`: `HEY_MEM_LIMIT` (1500m), `HEY_CPUS` (0 = none), `DB_MEM_LIMIT` (1g).
   Memory per replica ≈ 1.2 GB + 60 KB per phone online (DO5; WebSocket compression is off in the image, which
   saves ~180 KB per phone). 1500m ≈ 4 000 phones online per replica, 2g ≈ 12 000. Watch "Open sockets" and
   "Memory per replica" in Grafana; the HeyMemoryHigh alert fires at 1.3 GB. A rolling upgrade needs room for
   2 × `HEY_MEM_LIMIT` for about a minute.

## What /metrics may contain

Counts, durations and sizes only. Labels come from fixed sets: HTTP method, **route template**
(`/api/messages/{message_id}/opened`, never the real path), status code, message kind (direct/group), sign-in step
and outcome. Never a user id, phone number, device id, username, IP address, token, group or message id — the test
`server/tests/test_ops_n3_metrics.py` signs two people up, sends messages and fails if any of theirs appears.
A new metric must follow the same rule; review it like a privacy change.

## Hardening backlog

Deliberately not changed without a test run on real images: `cap_drop` on Caddy (it binds 80/443 and writes its
certificate store as root), a read-only root filesystem for the server image (opencv/onnxruntime may write to
`/tmp` and `$HOME`). Try both on a staging VPS: `cap_drop: [ALL]` + `cap_add: [NET_BIND_SERVICE]` for Caddy;
`read_only: true` + `tmpfs: [/tmp, /home/hey]` for `hey`.

## After an incident

Within two days, in the team's notes: what users saw and for how long (from the alert/resolve times), the cause,
what fixed it, what would have caught it sooner, and the one change that stops a repeat. No blame, and no user
data in the note.
