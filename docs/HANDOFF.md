# Overnight handoff — read this if you are a fresh session continuing the Hey launch push

The owner (asleep, India time) asked for continuous overnight work on Hey and granted permission to proceed
without asking. You are one of several scheduled sessions carrying that on. Nobody is available to answer
questions: decide, act, record.

## Where things are

- Repository: `/home/claude/heyapp` (git, branch `main`, remote github.com/hey809/heyapp — **public**).
  If that folder is missing, look for `/mnt/user-data/outputs/heyapp-snapshot.zip` and unzip it to
  `/home/claude/heyapp`. If neither exists, write a short note to the owner saying so and stop.
- Shared rules for all work: `docs/TEAM-BRIEF.md`. Read it. Its constraints bind you (public repo, no
  secrets, cannot compile the apps, be surgical, keep harnesses green).
- **Pushing is impossible** (Claude has no GitHub access to this repo: HTTP 403). Commit locally only.
- Python venv with pytest: `/home/claude/venv/bin/python`. Android harness: `/home/claude/kc/*.sh` —
  these now compile `/home/claude/heyapp/android` (until 23:50 they silently compiled an old copy at
  `/home/claude/hey-app3`; if a script mentions that path again, repoint it). `run-unit.sh` has a fixed
  file list: add new test files to it explicitly.
  iOS harness: `ios/tools/linux-harness/run.sh` and `test.sh`.

## What to do, in order

1. `git status` and `git log --oneline | head -20` to see the state. If there are uncommitted changes, run
   the checks in step 2; if they pass, commit them with a clear message; if they fail, fix the failure
   (or `git stash` the offending files with a note in this document) so the tree is green.
2. Run every check and get them green before anything else:
   - `cd server && /home/claude/venv/bin/python -m pytest -q tests -p no:cacheprovider` (≥750 passing)
   - `/home/claude/kc/run-pure.sh`, `run-unit.sh`, `run-consent.sh`, `run-ui73.sh`, `run-ui.sh`, `run-crypto.sh`
   - `ios/tools/linux-harness/run.sh` and `test.sh`
   - `./tools/check-vectors.sh`
3. Read the reports in `docs/`: `SECURITY-AUDIT.md`, `ACCESSIBILITY.md`, `legal/REVIEW-NOTES.md`,
   `trust/CLAIMS.md`, `RELEASE.md`, and the **Work log** below. Pick the highest-severity item that is
   still open and can be fixed *verifiably* (server-side with a test first; app-side only if it is small,
   surgical, and covered by a harness). Fix it. Repeat.
4. Priority order when choosing: security blockers → places where code and privacy policy disagree →
   accessibility blockers → server robustness → UX copy and empty/error states → documentation.
5. After each fix: run the relevant checks, commit locally, append one line to the Work log below.
6. Before you finish: all checks green, everything committed, then refresh the snapshot:
   `cd /home/claude && rm -f /mnt/user-data/outputs/heyapp-snapshot.zip && zip -qr /mnt/user-data/outputs/heyapp-snapshot.zip heyapp -x "heyapp/.git/*" "*/__pycache__/*" "*/build/*"`
   and end with a short plain-English summary for the owner: what you fixed, what remains.

## Do not

- Do not bump dependency versions, restructure directories, or rewrite screens wholesale.
- Do not write any credential into any file. Do not create `server/.env`.
- Do not spawn more than three subagents at a time, and give each a disjoint set of files.
- Do not claim something works if you did not run it.

## Work log (append; newest last)

- 18 Dec 23:00 IST — monorepo created, secrets scrubbed, CI workflows written, two machine-local Gradle
  paths fixed (wrapper URL, org.gradle.java.home). Ten-role team launched; their reports land in `docs/`.
- 18 Dec 23:30 IST — audits landed: SECURITY-AUDIT (B1 view-once relabel, H1, H2, M2), ACCESSIBILITY,
  trust/, store/, marketing/ (landing page also created as a private claude.ai artifact), RELEASE.md, CI fixes.
- 18 Dec 23:55 IST — legal pages v2026-12-18 made true of the code; B1 fixed on both apps (sealed kind wins);
  server H1/H2/M2, group cap, two races, indexes (846 tests, both DBs); iOS a11y + onboarding (50 tests);
  Android harness repointed to the repo (66 unit tests). Second wave started: server's open list
  (per-phone OTP limit, upload quota, health DB check, human error messages, last_seen, chat-list N+1),
  iOS view-once image guard + local opened record + tamper notice, Android UI lead still finishing.
  Still open for later sessions: Android local opened-record for view-once; M1 ordering by sealed sent_at;
  web client (server/web, built output only) shows server pair_alias — needs the web source, which is
  not in the repo; no LICENSE file (owner's decision); Android has no FCM client (needs owner's Firebase
  project + google-services.json).
- 19 Dec 12:00–13:00 IST — overnight scheduled runs did nothing (they start in a separate workspace without
  this repo). Push access now works. First real CI: server green; iOS compiled + tests + unsigned .ipa;
  Android compiled + tests + debug APK + 16 KB alignment verified + all 18 crypto checks on an emulator.
  Fixed on the way: Core ML codegen collision, two @MainActor errors, Intent? null-safety, setTermsAccepted
  JVM clash, sdkmanager licence step, emulator script exit status, two server races, PostgreSQL test fixture.
  See docs/STATUS.md.
- 20–21 Dec (night 2, release/DevOps) — production deployment is a checklist now: `deploy/` (Docker compose with
  PostgreSQL 16 + server + Caddy/Let's Encrypt, `make_env.py` generating every secret on the VPS, nightly
  `backup.sh` with retention = BACKUP_DAYS, `restore.sh --drill/--live`, `upgrade.sh` with rollback), `server/Dockerfile`
  (non-root uid 10001, healthcheck, no access log, proxy headers from Caddy only). The readiness check now also fails
  on SQLite in production, a non-https/non-public PUBLIC_URL, weak/placeholder/test SECRET_KEY, the test VERIFY_KEY,
  a short ADMIN_PASSWORD, BACKUP_DAYS > 30, missing face models, an unwritable DATA_DIR and unparseable ICE_SERVERS
  (`tests/test_readiness_n2.py`). `docs/RELEASE.md` §0 is the first-release order with who does each step.
