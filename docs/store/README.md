# `docs/store/` — launch-day paste pack

Everything the owner pastes into **Play Console** and **App Store Connect**, written out and counted, so that step
is an hour's work instead of a weekend's.

Written for Hey **8.0** — Android `versionCode 18` / `versionName "8.0"`, iOS `MARKETING_VERSION 8.0` /
`CURRENT_PROJECT_VERSION 19` (both read from `android/app/build.gradle.kts` and `ios/project.yml`), against server
8.0, with the biometric consent version **2026-11** (`CONSENT_VERSION` in `server/app/routers/verify.py`).

**One build decision changes several answers: is the Android bundle built with Firebase (push) or without?** The
Android app now contains Firebase Cloud Messaging, started only when the build has the four `hey.firebase.*`
values. `DATA-SAFETY.md`, `LISTING-COPY.md` and `REVIEW-NOTES.md` give both versions; a Firebase-on bundle also needs a
new privacy-policy version first (`CONFLICTS.md` #9).

**Read the legal page version off the server, not off this pack.** `LEGAL_VERSIONS` in
`server/app/routers/legal.py` is a pair of **dates**, and it was being changed while this was written (it read
`2026-12-16` and moved to `2026-12-18`). Whatever `GET /api/legal/version` answers on the day is the string the app
records and the string to quote; the only fixed rule is that it is a date and never a release letter like "8.0 A".

## What is where

| File | What it is | Where it gets pasted |
|---|---|---|
| [`LISTING-COPY.md`](LISTING-COPY.md) | Every text field, final, with the limit and the character count beside it | Play Console → Main store listing; ASC → App Information + Version |
| [`SCREENSHOTS.md`](SCREENSHOTS.md) | Which screens, in what order, with the caption for each, at the exact pixel sizes each store demands | Play Console → Graphics; ASC → Previews and Screenshots |
| [`DATA-SAFETY.md`](DATA-SAFETY.md) | Play's Data safety form and Apple's privacy label, question by question, with the reason and the file that proves it | Play Console → App content → Data safety; ASC → App Privacy |
| [`CONTENT-RATING.md`](CONTENT-RATING.md) | The IARC questionnaire and Apple's age-rating questionnaire, answered | Play Console → Content rating; ASC → Age Rating |
| [`REVIEW-NOTES.md`](REVIEW-NOTES.md) | What the human reviewer reads, both stores | Play Console → App access + Notes; ASC → App Review Information |
| [`PRE-SUBMIT.md`](PRE-SUBMIT.md) | The ordered checklist to work down before pressing Submit | — |
| [`CONFLICTS.md`](CONFLICTS.md) | Places where the code, the privacy policy and the store docs disagree, and which one is wrong | — read this before filling in Data safety |
| [`../trust/CLAIMS-CHECK.md`](../trust/CLAIMS-CHECK.md) | Every public claim (store, legal pages, in-app copy, trust, marketing) checked against the code on 20 Dec 2026, with file:line evidence and the fix | — the audit behind this pack |

## What stays where it already is

These two files are the engineering truth and are **not** duplicated here. The listing pack points at them:

- **`android/PLAYSTORE.md`** — the Play blockers (16 KB page size, the review server, the legal pages, the
  Android 16 device test), the Android 16 audit, the Console declarations (foreground services, full-screen intent,
  permission rationales), the release checklist and the known limitations.
- **`ios/APPSTORE.md`** — the Apple Developer account and identifiers, export compliance, the China-mainland and
  CallKit rule, the privacy-manifest/label/policy three-way match, the submission sequence, and §11 "what the owner
  must still do by hand".

Where this pack replaces a draft in those files, the file now says so and links here. Nothing in this pack
contradicts them; where a store rule has moved since they were written, [`CONFLICTS.md`](CONFLICTS.md) says so
explicitly rather than quietly disagreeing.

## The rules this copy was written under

1. **No claim the app cannot keep.** Every feature sentence in `LISTING-COPY.md` has a file behind it; the ones that
   needed a qualifier carry it. See "Claims and where they were checked" at the end of that file.
2. **No "military-grade", no "unhackable", no "nobody can ever read it".** Play's Misrepresentation policy and
   App Store guideline 2.3 both cover security claims, and on a privacy app an overstated one read by one
   journalist is the whole brand.
3. **No forward-secrecy claim.** Hey does not use a double ratchet yet; the app says so on its own Line page. The
   listing must not say or imply otherwise.
4. **The limitations are in the listing, not hidden from it.** No push on a Firebase-off Android build, no backups,
   Android calls that end when you leave the app, English only. A one-star review that says "notifications don't work" costs more than the
   installs the omission would have won.
5. **Nothing that names a competitor.** No "WhatsApp" or "Signal" in any field — Apple rejects trademark use in
   metadata and Play's Misrepresentation policy covers it too.
</content>
</invoke>
