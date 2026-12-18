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
- Python venv with pytest: `/home/claude/venv/bin/python`. Android harness: `/home/claude/kc/*.sh`.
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
