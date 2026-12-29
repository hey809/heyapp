# Deploy Hey on a VPS — from a fresh Ubuntu to `https://hey.<domain>`

PostgreSQL 16 + the Hey server + Caddy (automatic Let's Encrypt HTTPS), in Docker. About 30 minutes, most of it
waiting for downloads. Every command is copy-paste; replace `hey.example.com` and `you@example.com` with yours.

**You need:** a VPS with Ubuntu 24.04, **2 vCPU / 4 GB RAM / 40 GB disk** recommended (2 GB works with the swap
file in step 4; the face models take ~1 GB when a check runs). The server needs ~1.2 GB plus ~60 KB per phone online,
so its default `HEY_MEM_LIMIT=1500m` holds ~4 000 phones online at once; `.env.example` "Memory" has the sizing, and
an upgrade briefly runs two copies side by side; a domain; the Twilio Verify keys; your company name,
address, contact email and jurisdiction for the legal pages.

---

## Go from zero to live

**1. DNS.** At your DNS provider create an **A record** `hey` → the VPS's IPv4 address (and an **AAAA** record if
the VPS has IPv6). On Cloudflare set it to **DNS only** (grey cloud). Check from your laptop:
```bash
dig +short hey.example.com        # must print the VPS address before step 9
```

**2. Log in and update.** (As root, or prefix with `sudo`.)
```bash
ssh root@<vps-ip>
apt update && apt -y full-upgrade && apt -y install git rsync ufw unattended-upgrades
dpkg-reconfigure -f noninteractive unattended-upgrades       # security updates install themselves
```

**3. Firewall.** Only SSH, HTTP and HTTPS. (Docker publishes ports past ufw, which is why only Caddy has a
`ports:` line in `docker-compose.yml`: never add one to `db` or `hey`.)
```bash
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw --force enable
```

**4. Swap** (only on a 2 GB VPS):
```bash
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

**5. Docker** (Docker's own apt repository):
```bash
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
apt update && apt -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
docker compose version
```

**6. The code.**
```bash
git clone https://github.com/hey809/heyapp.git /opt/hey && cd /opt/hey/deploy
```

**7. Settings.** Generates every secret on the server itself and lists what is still blank:
```bash
python3 make_env.py --domain hey.example.com --email you@example.com
nano .env      # fill TWILIO_*, LEGAL_COMPANY, LEGAL_ADDRESS, CONTACT_EMAIL, LEGAL_JURISDICTION
```
Then copy `.env` to your password manager or another safe place **off this server**. It holds `VERIFY_KEY`: lose it
and every verified person has to verify again; change `SECRET_KEY` and everyone is signed out.

**8. Push keys (optional, any time later).** Copy the APNs `.p8` / Firebase JSON into `deploy/secrets/` and add the
lines from `deploy/secrets/README.md` to `.env`.

**9. Start.** The first build downloads ~500 MB of Python packages and takes a few minutes.
```bash
docker compose run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker compose up -d --build
docker compose ps                 # all three "running"; hey becomes "healthy" within a minute
```
The first line checks the Caddyfile before anything starts (it was written without a Caddy binary to test it on).
If it complains about the `log default` block, delete that block and tell whoever maintains this kit: the
rest of the file does not depend on it, but without it Caddy's error lines can contain sign-in tokens.

**10. Check it from outside.** On your phone, on mobile data, open `https://hey.example.com/api/health` — it must
show `"status":"ok"`, `"db":"ok"`, `"sms":"twilio"`, `"verify":true`. Then on the server:
```bash
docker compose exec hey python -m app.tools.ready
```
It must end with **READY**. Fix every `FAIL` it lists (each comes with the fix), `docker compose up -d`, run it again.

**11. Backups** — nightly at 03:30, kept `BACKUP_DAYS` days, in `/var/backups/hey`:
```bash
install -m 644 /opt/hey/deploy/hey-backup.cron /etc/cron.d/hey-backup
install -m 644 /opt/hey/deploy/logrotate-hey-backup /etc/logrotate.d/hey-backup
/opt/hey/deploy/backup.sh                                       # the first one, now
/opt/hey/deploy/restore.sh --drill "$(ls -t /var/backups/hey/db/*.dump | head -1)"   # prove it restores
```
Then copy the backups **off the VPS** every day, **encrypted**: on your laptop `age-keygen -o hey-backup.key` (keep
that file off the server, in your password manager), put its `age1…` public key in `.env` as `BACKUP_AGE_RECIPIENT`,
`apt -y install age`, and from then on ship only `/var/backups/hey/offsite/` (e.g. `rsync -a` from another machine,
or `rclone`/`restic`). It holds the dump and the attachments, encrypted to that key; the rest of `/var/backups/hey`
is plaintext and must not leave the VPS. A backup on the same disk as the database is not a backup. Repeat the
restore drill once a month (decrypt off-site with `age -d -i hey-backup.key hey-….dump.age > hey.dump`).

**12. Reviewer accounts.** In the app (built with the address below), sign in once with `REVIEW_PHONE` +
`REVIEW_CODE` and once with `REVIEW_PHONE_2`: give them fictional names and photos, connect them to each other.

**13. Point the apps at it.** GitHub → repository → Settings → Secrets and variables → Actions → New secret
`HEY_SERVER_URL` = `https://hey.example.com` (and the same in Codemagic if you use it). Then follow
`docs/RELEASE.md`.

**14. Monitoring and alerts** (strongly recommended before real users; docs/RUNBOOK.md "Monitoring"):
```bash
sudo /opt/hey/deploy/monitoring/setup.sh --webhook 'https://hooks.slack.com/services/…'
echo 'COMPOSE_PROFILES=monitoring' >> .env && docker compose up -d
```
Prometheus, Alertmanager and Grafana listen on 127.0.0.1 only; reach them with
`ssh -L 3000:127.0.0.1:3000 root@<vps>` and open <http://127.0.0.1:3000>.

**The review site** (`/admin`) answers 404 to everyone until `.env` has `ADMIN_ALLOW_IPS=<your address>/32`
(then `docker compose up -d caddy`).

You are live. `docs/DEPLOY.md` "Go-live checklist" is the full list to tick off before real users; keep
`docs/RUNBOOK.md` at hand for incidents.

---

## Day to day

| What | Command (in `/opt/hey/deploy`) |
|---|---|
| Status | `docker compose ps` |
| Server log (last hour) | `docker compose logs --since 1h hey` |
| Readiness | `docker compose exec hey python -m app.tools.ready` |
| Reports to act on (daily) | `docker compose exec hey python -m app.tools.reports list` |
| ID checks waiting | `https://hey.example.com/admin` |
| Delete an account on request | `docker compose exec hey python -m app.tools.account find <phone>` |
| Change a setting | edit `.env`, then `docker compose up -d` (recreates only what changed) |
| Database shell | `docker compose exec db psql -U hey hey` |
| Check deploy/ after editing it | `./check-config.sh` (compose for every profile, shellcheck, monitoring files) |
| Incidents | `docs/RUNBOOK.md` — server down, database full, certificate, SMS outage, spam, key compromise |

Logs rotate by themselves (5 × 10 MB per container). The server runs with no access log on purpose: it would hold
every user's IP address. Caddy keeps no access log either.

## Upgrade

```bash
cd /opt/hey && git pull && deploy/upgrade.sh
```
It backs up first, builds an image tagged with the commit, starts it **next to** the running one, waits for its
health check, and only then stops the old one gracefully — no downtime, and a release that never gets healthy is
removed while the old one keeps serving. It prints the rollback command. `--recreate` does a plain stop-then-start
instead (a short outage). The first upgrade to the night-3 kit asks for one `docker compose down && up` (the
network gained IPv6, so IPv6 phones keep their own address for rate limits); the script prints the exact commands. Database changes are additive (new tables, nullable columns and indexes, made at start-up), so the
previous image still runs on the upgraded database. Sign-ins survive an upgrade: nobody is signed out.

Checked on 21 Dec 2026 against PostgreSQL 16: a database made by the server as it was before night 2 (ad04a05)
upgraded in place: `messages.client_id`, `group_messages.client_id` and their two unique indexes appeared, user
rows were untouched, a token issued by the old server still worked, and a second start changed nothing.

## Signed upgrades

`upgrade.sh` builds the image as root and starts it with every secret in `.env`, so whoever can push to the
repository could otherwise run code on the server. To build only what you signed:

1. Sign your commits or release tags (GitHub: Settings, SSH and GPG keys, "New signing key"; then
   `git config commit.gpgsign true` and `git config gpg.format ssh` on the machine you commit from).
2. On the server, name the key in `deploy/.env`:
   ```
   RELEASE_SIGNING_KEYS=ssh-ed25519 AAAAC3...
   ```
   An SSH public key exactly as GitHub shows it (type and key, no comment), or the 40-character fingerprint of an
   OpenPGP key whose public half is in root's keyring. Several keys: separate them with commas.
3. Upgrade with
   ```bash
   cd /opt/hey && sudo deploy/upgrade.sh --pull
   ```
   It fetches, checks the newest commit's signature with the scripts already on the server, and only then
   fast-forwards and upgrades. A commit that is not signed by a listed key is refused and nothing new is put on disk.

Without `RELEASE_SIGNING_KEYS` nothing is checked and `upgrade.sh` says so on every run; `upgrade.sh --pull` refuses
to work at all. A plain `git pull && deploy/upgrade.sh` still runs the check, but it is then the pulled code checking
itself, so use `--pull` once the key is set. `deploy/verify-release.sh --ref <tag>` checks any commit or tag without
checking it out.

## Roll back

```bash
docker image ls hey-server                 # the tags you have, newest first
/opt/hey/deploy/upgrade.sh --rollback <tag>
```
Rolling back keeps whatever the newer version added to the database — e.g. the `client_id` columns and indexes
from the night-2 release. That is harmless: the older server never reads them, and it ran normally against them in
the same check above (health 200, old sign-ins valid, new sign-ups work). It does take you back to the older
server's behaviour, security fixes included, so roll forward again as soon as the fix is out.

Disaster recovery (database lost or corrupted): `deploy/restore.sh --live /var/backups/hey/db/<dump>` — replaces
the live database and files with that night's copy; everything after it is lost. It asks you to type the domain.

## A TURN server for calls (recommended)

Without one, calls fail on many mobile networks (readiness warns "Calls: TURN server"). Either use a hosted TURN
service, or run coturn on this VPS: `apt -y install coturn`, set `use-auth-secret` or a user in `/etc/turnserver.conf`
with `realm=hey.example.com`, `ufw allow 3478 && ufw allow 49160:49200/udp`, `min-port=49160`, `max-port=49200`,
then in `.env`: `ICE_SERVERS=[{"urls":["turn:hey.example.com:3478"],"username":"<user>","credential":"<password>"}]`
and `docker compose up -d`.

## Pinning images

`server/Dockerfile` pins Python 3.12 on Debian bookworm, compose pins PostgreSQL 16 and Caddy 2; patch releases
float so a rebuild picks up security fixes. To freeze them byte-for-byte, look up the digests and use them:
```bash
docker buildx imagetools inspect python:3.12-slim-bookworm | grep -m1 Digest
# then: docker compose build --build-arg PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:<digest> hey
# and in docker-compose.yml: image: postgres:16-bookworm@sha256:<digest>  (same for caddy)
```
Never change PostgreSQL's major version (16) in place: the data directory needs `pg_upgrade` or a dump/restore.

## Troubleshooting

- **No certificate / browser warning.** `docker compose logs caddy | grep -i -E "error|challenge"`. Almost always:
  DNS does not point here yet (step 1), port 80 is blocked (step 3), or Cloudflare's proxy is on. Let's Encrypt
  allows only a few failed tries per hour — fix the cause, then `docker compose restart caddy`.
- **502 from Caddy.** The server is not up: `docker compose logs --tail 80 hey`. "Hey will not start" means
  `DEMO_OTP=true` with `HEY_ENV=production` — set `DEMO_OTP=false`.
- **`password authentication failed` in the server log.** `POSTGRES_PASSWORD` was changed in `.env` after the
  database was created. Set it back, or change it inside PostgreSQL too:
  `docker compose exec db psql -U hey -c "ALTER USER hey PASSWORD '<the value in .env>'"`.
- **Uploads fail with "Permission denied".** The `hey-data` volume must belong to uid 10001:
  `chown -R 10001:10001 "$(docker volume inspect -f '{{ .Mountpoint }}' hey_hey-data)"`.
- **A big file is refused.** `MAX_UPLOAD_MB` (server) and `CADDY_MAX_BODY` (Caddy) in `.env`; keep Caddy's higher.
- **Push says "no file at that path".** In `.env` use the container path `/run/hey-secrets/<file>`, not the host
  path, and `chown 10001:10001` the file.
