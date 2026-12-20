# What a solicitor must check before Hey launches

**For the owner. Do not publish this file to users — it is the brief you hand to a lawyer.**

## Read this first

**Nobody who wrote Hey's privacy policy, terms of use or deletion page is a lawyer.** The owner is not a lawyer, no
engineer on this project is a lawyer, and the agent that drafted the current wording is not a lawyer either. What is on `/legal/privacy`, `/legal/terms` and
`/legal/delete-account` today is the most accurate description of the built product that careful non-lawyers could
write. It is a **factual description, not legal advice, and it is not a legal opinion that Hey complies with any
law.** Every sentence was checked against the code; no sentence was checked against a statute by anyone qualified
to do so.

What that drafting *did* buy you: a solicitor should not have to work out what the app does. That is the expensive
part, and it is done. Section "What the app actually does" below, plus `docs/legal/DATA-MAP.md`, maps every claim on
the pages to the file that implements it. Give your solicitor those two files, the three page URLs, and this list.

The pages describe themselves honestly and refuse to promise what the code cannot keep. They do **not** make any of
these claims, and you should not let anyone add them: that Hey complies with the GDPR, the DPDP Act, BIPA or any
other law; that face templates cannot be reversed; that calls cannot be intercepted by a modified server; that any
data is "100% secure".

### How the pages fail safe

`LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL` and `LEGAL_JURISDICTION` come from the server's `.env`. Any one of
them unset renders a loud brass `TODO:` marker and a banner naming the missing key, and the page is served
`Cache-Control: no-cache` so a fix is visible at once. **A page in that state is a store rejection**, which is the
point: it cannot be submitted by accident. `BACKUP_DAYS` longer than the 30-day deletion promise now raises the same
banner, because that combination makes the promise false.

---

## Priority 1 — stop-the-launch questions

### 1.1 Children: three different ages, and India may be the problem

| Where | Age | Source |
|---|---|---|
| The server | **13** — a date of birth under 13 is refused | `server/app/routers/auth.py` |
| Privacy policy and Terms | **13** | `server/app/routers/legal.py` (`MIN_AGE`) |
| Google Play target audience | **13 and over** | `android/PLAYSTORE.md` |
| Apple age rating | **16+** | `ios/APPSTORE.md` §5 |

**The question for counsel.** India's **DPDP Act 2023** treats everyone under **18** as a child and requires
verifiable parental consent, with a ban on tracking and on behavioural advertising directed at children. The owner
is Indian and India is the first market. A 13-plus messenger with Indian users therefore processes children's data,
and Hey has **no parental-consent mechanism at all**. Ask counsel directly: can Hey launch in India at 13, under
what conditions, and if not, does the minimum age become 18 in India or everywhere?

Also ask about the EU: **GDPR Article 8** lets each member state set the digital-consent age anywhere from 13 to 16,
so a single number cannot be right everywhere. The pages say "some countries set a higher age than 13, and a few set
it as high as 18" and leave it there, which is honest but is not a compliance answer.

**If the answer is "raise it"**, the change is four places and must move together: the `age < 13` check and its
message in `server/app/routers/auth.py`, `MIN_AGE` in `server/app/routers/legal.py` (both pages print it), the Play
Console target audience, and the App Store questionnaire.
`server/tests/test_legal_pages.py::test_the_minimum_age_on_the_page_is_the_one_the_server_enforces` fails if the
server and the pages disagree.

**Also note:** Apple's 16+ rating against terms that say 13 is a visible inconsistency a reviewer could pick up.
`ios/APPSTORE.md` §5 argues 16+ is the defensible content rating given that strangers can message each other. Counsel
should confirm that an advisory content rating of 16+ alongside a contractual minimum of 13 is acceptable, or pick
one number.

### 1.2 Biometrics: is a tap on "I agree" a valid consent, and a valid BIPA written release?

What the code does: verification is optional and nothing is captured before the person taps "I agree" on a screen
that exists only for this (`POST /api/verify/consent`, enforced by `_need_consent` on every upload endpoint). The
accepted version string and the time are stored (`verify_state.consent_version`, `consented_at`). Accepting the
Terms does **not** grant it, and the server enforces that separation — a tick in the general terms box gets you a
403.

Counsel must confirm:

- **GDPR Article 9(2)(a)** — the face template identifies a person, so it is special-category data. Is this consent
  freely given, specific, informed and unambiguous, and separable? Is consent the right basis, or should it be
  Article 9(2)(g)?
- **Article 35 DPIA** — biometric processing almost certainly requires one *before* launch. There is no DPIA.
  `docs/VERIFICATION.md` §4 has the measured accuracy figures, false-accept rates and known limits, which is most of
  the technical input a DPIA needs.
- **Illinois BIPA (740 ILCS 14)** — requires a **written release** before collection and a **publicly available
  written retention and destruction schedule**. The schedule is now on the page: 7 days for ID images under review,
  deleted on account deletion or on request, and in any case 3 years after the person was last seen. Is a tap on
  "I agree" after on-screen text a "written release"? BIPA carries a private right of action with statutory damages.
  `docs/VERIFICATION.md` §6 already says: *"if you can't guarantee the consent flow, don't offer face verification
  to Illinois residents."* Ask counsel whether to geo-restrict verification in Illinois, Texas and Washington, and
  whether the newer Colorado, Oregon and Texas biometric provisions change the answer.
- **Article 22** — the verdict is automatic. The pages offer a human review and the operator review site provides
  it. Confirm the wording is enough.

### 1.3 The in-app consent text does not match the privacy policy — known gap, not fixed

This is the most important disagreement found, and it is deliberately left for counsel rather than papered over.

`docs/VERIFICATION.md` §6 records it: comparing face templates **across accounts**, to catch one person opening
several verified accounts, is a *new purpose* added in 7.1. The privacy page describes it. The in-app consent text,
**version `2026-11`, does not mention it** — and that version string is what every account's consent record points
at. The code still enforces `CONSENT_VERSION = "2026-11"` (`server/app/routers/verify.py`).

So today a user consents to text that does not mention a comparison the server performs, and the privacy policy
describes a purpose the consent screen never named. **Ask counsel whether the consent text needs a new version and
fresh consent from everyone who already gave it.** If yes, the fix is a new `CONSENT_VERSION`, new copy in
`android/.../ui/screens/Verification.kt` and `ios/Hey/Media/FaceVerifyView.swift`, and `CONSENT_VERSION` in
`server/app/routers/legal.py` (the page prints it; a test pins the two together).

Three smaller gaps in the same consent screens, for the same decision:

- Neither consent screen says you can **withdraw** consent. The privacy policy now explains how to withdraw without
  losing your account; the screen where consent is actually given does not mention it.
- Neither screen **links to the privacy policy**. BIPA-style notice and GDPR "informed" both point at making the
  full notice reachable at the moment of consent.
- Neither screen mentions the **3-year retention limit**, nor that a document already used on another account can
  lead to **that account being deleted** (identity recovery).
- The iOS screen says "Your ID number, Aadhaar number and **full date of birth** are never stored"
  (`ios/Hey/Media/FaceVerifyView.swift`, `VerifyCopy.stored`). The date of birth **read from the ID** is indeed not
  stored, but the date of birth **you type on your profile** is (`users.dob`). As written the line is misleading.
  **This is in a file owned by the iOS engineer — reported, not changed.**

### 1.4 Cross-border transfers and processor contracts

Personal data leaves the Hey server to four kinds of third party. None of them has a contract today, as far as this
review can tell.

| Who | What they get | What is needed |
|---|---|---|
| **Twilio** (US) | Your phone number. Twilio generates, sends and holds the sign-in code | DPA + transfer mechanism (SCCs / UK addendum); India: TRAI DLT entity registration before Indian SMS works at all |
| **Apple** (APNs) / **Google** (FCM) | Push token, the content-free message alert, and for a call the **caller's display name and account id**. Google: in a Firebase-on Android build (client added 19–20 Dec), plus the Firebase installation ID and app version sent by Google's SDK | DPA, transfer mechanism, and a decision on whether a call push naming the caller is acceptable |
| **Cloudflare / hosting** | Cloudflare terminates TLS: IP addresses, request paths and timing, and the **phone number at sign-in**. Message contents stay sealed. Also supplies the country header | DPA, transfer mechanism |
| **Google public STUN** (`stun.l.google.com`) | Your **IP address**, by default, on every call | **No contract of any kind.** Either run your own TURN server (`ICE_SERVERS` in `.env`) or get counsel's view on relying on a free public service to carry users' IP addresses |

### 1.5 India: the pages name no grievance officer

The IT Rules 2021 require an intermediary to publish a grievance redressal mechanism with a **named grievance
officer and their contact details**, and set acknowledgement and resolution deadlines. The pages give only a single
contact email. Above user thresholds the Rules add a Chief Compliance Officer, a Nodal Contact Person and a
Resident Grievance Officer, all resident in India, and a **traceability duty to identify the first originator of a
message** — which end-to-end encryption makes impossible by design, and which is being litigated. Counsel should
say what is required at launch scale and what becomes required on growth.

---

## Priority 2 — clauses a lawyer should write or rewrite

1. **There is no liability cap.** The Terms say "to the extent the law allows, we are not liable for indirect or
   consequential losses" and nothing more. No cap, no exclusion of direct loss. Confirm this is a deliberate choice,
   or add a clause.
2. **There is no dispute-resolution clause** — no arbitration, no venue, only "governed by the laws of
   `LEGAL_JURISDICTION`". Note that mandatory EU and Indian consumer rules override a choice of law for consumers,
   which the Terms acknowledge in one line.
3. **No copyright notice-and-takedown route.** The Terms forbid infringing content but give no process for a rights
   holder to complain. Consider a DMCA-style procedure and a named agent.
4. **Suspension and appeal.** The Terms say a suspended user is told the reason and may write in. Counsel should
   check this against the EU Digital Services Act (statement of reasons, internal complaint handling) if Hey is
   available in the EU.
5. **"We review reports within 24 hours"** is a contractual promise on the Terms page. It is there because Apple
   Guideline 1.2 requires acting on objectionable-content reports within 24 hours. It binds a one-person operation
   every day of the year. Confirm the wording, and see Priority 3.
6. **Apple's EULA.** The Terms reference Apple's Standard License Agreement. Apple's Schedule 1 also requires
   specific acknowledgements (third-party beneficiary, maintenance, product claims). Confirm whether more is needed.
7. **Changes to the Terms.** A new dated version forces a re-consent screen. Confirm the notice period and whether
   continuing to use Hey can count as acceptance in your jurisdictions.

---

## Priority 3 — promises only a person can keep

Code cannot make these true. Each is on a published page.

| Promise | Page | Who keeps it |
|---|---|---|
| Reports reviewed **within 24 hours** | Terms, Support | The operator, daily, forever |
| Data-rights requests answered **within 30 days** | Privacy | The operator, by hand — **there is no export feature**; a copy must be assembled manually |
| A deletion request carried out **within 30 days** | Delete account | The operator, using `python -m app.tools.account` |
| Support answered **within one business day** | Support | The operator |
| An under-13 account deleted when reported | Privacy | The operator |

The deletion promise is the one that was verified end to end, and it **is** keepable — see "The deletion promise"
below. The others are commitments about human availability. Decide whether a single person can hold them before
launch, because a published promise that is missed is worse than a longer promise that is kept.

---

## The deletion promise — verified

The task was to check the 30-day promise against the code and the tooling, and change the promise if it could not be
kept. It can be kept, and the wording now says exactly how.

- **In the app**: `DELETE /api/me` with `{"confirm":"DELETE"}` runs `app/account.py::delete_account` in one
  transaction and the data is gone immediately — messages both ways with their sealed envelopes and file blobs, group
  messages the person sent, uploads, connections, per-contact permissions, requests, blocks, calls, devices with
  their push tokens, link requests, sign-in codes, Fun Room presence, and all verification data including any ID
  images awaiting review. Every device is signed out. The page says "immediately and permanently", and that is true.
- **By email, when the phone is gone**: `python -m app.tools.account delete <phone> --yes --reason "…"` runs **the
  same function**, so nothing can drift between what the app deletes and what the operator deletes, and writes one
  row to the audit trail in the same transaction. The page now tells people what will be asked of them: proof that
  the number is theirs, almost always a one-time code quoted back, because *"we cannot delete an account on the word
  of an email alone"*.
- **Backups** were the real risk. Deleting from the live database does not reach into last night's backup.
  `BACKUP_DAYS` defaults to 14, so a deleted account is out of the backups within 14 days — inside the 30-day
  promise. But an operator who set `BACKUP_DAYS=90` would have made the promise false with one line of `.env`.
  `_Operator.problems` now raises the TODO banner, names `BACKUP_DAYS`, and marks the page unpublishable whenever
  `BACKUP_DAYS` exceeds the promise.
  **For counsel:** is "deleted from the service at once, and out of backups within `BACKUP_DAYS` days" an acceptable
  reading of a deletion right, or must backups be reached into directly?
- **What survives deletion, and needs a lawful basis and a retention period from counsel:** reports other people
  filed about the deleted person; reports they filed, with their identity removed; and the operator audit trail,
  which has no foreign key so it outlives the account. The audit trail has **no retention period at all today** —
  the privacy page says so plainly — and for an identity recovery it holds **the user's own IP address**, kept
  indefinitely after their account is gone. Ask counsel for a retention period and a basis.

**One thing not verified:** `BACKUP_DAYS` is documented in `docs/DEPLOY.md` and printed on two pages, but it is
**not in `server/.env.example`**, so an operator following the template never sets it and the pages quietly print
the default of 14 whatever the backup script actually does. If the real cron job keeps backups for a different
number of days, both pages are wrong and nothing catches it. *(`server/.env.example` belongs to the backend
engineer — reported, not changed.)*

---

## What the app actually does — claims checked against code

Every number and quoted string on the pages is now pinned by `server/tests/test_legal_pages.py` to the constant the
server runs on, so the policy cannot drift away from the build. `docs/legal/DATA-MAP.md` has the full table. The
corrections made in this pass, which counsel should be aware of because they changed the meaning of the pages:

1. **Face templates are no longer claimed to be irreversible.** They are 128 numbers from SFace
   (`app/verify/face.py`). Published research recovers approximate likenesses from embeddings of this kind, so the
   page now says Hey never does it, that the template is encrypted with a key kept out of the database and the
   backups, and that a rough, blurry likeness can sometimes be rebuilt by someone with the tools and the template.
   **Counsel should know the old claim was on the page and is gone**; if a stronger claim is wanted, it needs an
   engineering change, not a wording change.
2. **The document fingerprint is one-way only while the key is secret.** It is HMAC-SHA256 over a normalised
   document number (`app/verify/store.py::fingerprint`). An Aadhaar number is twelve digits: anyone holding
   `VERIFY_KEY` can test every one of them. The page now says the key is the protection, not the maths.
3. **A call's encryption cannot be checked by the user.** Media is DTLS-SRTP between the two devices and never
   passes through the Hey server — but the server relays the WebRTC offer and answer, which carry the key
   fingerprints (`app/routers/calls.py::relay_signal`). A chat has a safety number you can compare; a call does not.
   The page says so. **Counsel should see this paragraph specifically**: it is the one place where "the operator
   cannot read it" is weaker for calls than for messages.
4. **Profile photos and group photos are not end-to-end encrypted.** `_store_photo` in `app/routers/auth.py` writes
   the bytes to disk as they arrive, because other people's apps must fetch them. Chat files are sealed. The page
   now draws the line.
5. **Forward secrecy is limited.** `docs/PROTOCOL.md` §2 instructs that the privacy page say there is no double
   ratchet in v1. It now does, in plain terms: a stolen receiving key opens roughly the last two weeks.
6. **A linked browser keeps its keys in IndexedDB**, which `docs/PROTOCOL.md` §1.1 says the privacy page must
   disclose. It now does.
7. **Twilio is named**, and the page says Twilio makes, sends and holds the code — the server stores none in the
   normal path.
8. **A call notification carries the caller's account id**, not only the display name. The page said only the name.
9. **The audit trail's IP address** is the operator's, except on an identity recovery, where it is the user's own.

### What the security audit changed in the wording

`docs/SECURITY-AUDIT.md` checked the privacy policy claim by claim against the code and found **no overclaim**,
with two qualifications. Both are now written into the pages, in wording that stays true whether or not the
engineering fixes land. Counsel and the owner should both know these exist.

- **B1 — "view once" is not protected by the encryption.** The sealed message carries its own `kind`, but both apps
  decide view-once behaviour from a cleartext column the *server* owns, and neither cross-checks the sealed value.
  Anyone who can write that column — a compromised server, a hosting administrator, a lawful-access order — can turn
  a view-once photo into an ordinary one, **while the sender is still told "Sent as view once"**. The policy now says
  view-once is something the apps do and "not something the encryption itself can force", and tells people to treat
  it as a statement of intent rather than a lock. **Ask the owner to confirm the engineering fix shipped**: if it
  does not, the in-app label "Sent as view once" is a stronger claim than the policy, and the app is then the
  overclaim.
- **H2 — a deletion could leave files on disk. Now fixed, and the page says what happens.** `delete_blobs` used to
  run after the commit in a loop with no error handling, so one `OSError` — likely on Windows, where a file being
  downloaded cannot be unlinked — stranded every remaining file with its database rows already gone, and nothing
  reconciled orphans. As of this evening every blob is attempted, failures are logged, and `purge_orphan_blobs` in
  `app/lifecycle.py` collects files with no database row on a later sweep, after a one-hour grace period for uploads
  in flight. The deletion page now says a file the server cannot remove at that moment stays on the disk "until it
  can be cleared away, which a tidying job running on the server does within the hour"; that a stranded *chat* file
  is inert, because its key only ever lived inside a message that is now deleted; and that **a profile photo is the
  exception**, because it was never encrypted. `test_legal_pages.py` fails if that sweeper pass is removed or its
  grace period grows past an hour.
- **H1 — photo visibility is now enforced.** The image endpoint used to serve a hidden profile photo to any signed-in
  caller who knew the user id. It now checks the setting and answers 404, and
  `test_legal_pages.py::test_the_photo_visibility_setting_the_page_describes_is_actually_enforced` holds it there.
  The policy's promise about "nobody" is safe to publish.

### What the trust review changed in the wording

- **Location — this was the most dangerous sentence on the page.** The policy said "Hey has no location
  feature". Both apps have one: **place locks**, which open a chat only near a chosen place. Android declares
  `ACCESS_FINE_LOCATION`; iOS asks with `NSLocationWhenInUseUsageDescription`. A store reviewer who sees a
  location permission beside a policy that denies location can pull the app. The page now says what the code does:
  location is requested only when you set a place lock, it is used and stored only on the phone, and the server
  has no field that could hold it (a test enforces the last part against `app/schemas.py`). **Ask counsel** whether
  on-device-only location still needs declaring in Play's Data safety form and Apple's privacy label — the stores'
  definitions of "collected" differ, and `android/PLAYSTORE.md` currently answers "location never leaves the
  phone".
- **Android notifications through Google — the client now exists (20 Dec).** The Android app has an FCM client,
  switched on only when the build carries Firebase values (`android/.../notify/HeyPush.kt`). The page still says the
  Android app does not use it. **Before a Firebase-on build ships, publish a new policy version** — otherwise the
  page understates who receives data, and breaks its own promise to update first. Proposed wording:
  `docs/store/CONFLICTS.md` #9. Also add Google (Firebase) to the processor list for the DPA.
- **Notification previews.** Off by default; when on, the phone adds the sender's name locally. All three pages
  that mentioned notifications now say this, instead of "never who sent it".
- **Cloudflare** terminates TLS and sees the phone number at sign-in. Disclosed, with the note that Cloudflare's
  own retention rules apply. Add Cloudflare to the processor-agreement list in 1.4 — it now sees more than
  "encrypted traffic".
- **Message length** is visible to the server (no padding in v1). Disclosed.
- **Server logs** had "kept only as long as needed", which promised a policy that does not exist. The page now says
  no code deletes them on a schedule and the operator decides. **Counsel should require a real number** here.
- **"Open source"** appears nowhere on the pages and a test keeps it out. There is no `LICENSE` file, so nobody has
  been granted any right to reuse the code. Choosing a licence is an owner decision with legal consequences —
  including for an acquirer, who will ask who owns the code and on what terms it was published.

### Still open, and a lawyer's call

- **Sealed envelopes are never deleted after delivery.** The server keeps every message until it is deleted,
  disappears, or the account goes. Confirm this is compatible with storage limitation (GDPR Art. 5(1)(e)) given that
  the server cannot read any of it.
- **Aadhaar.** Verification is offline only: the signed Secure QR or the printed text, checked against a UIDAI
  certificate the operator supplies. No UIDAI contact, no e-KYC, no authentication, no storage of the number beyond
  the last four characters and the keyed fingerprint, and the user may use another document. Counsel must confirm
  this fits the Aadhaar Act and UIDAI's offline-verification regulations, including whether a **keyed fingerprint of
  an Aadhaar number** counts as storing an Aadhaar-linked identifier, and whether Hey becomes an "offline
  verification seeking entity" with its own duties.
- **Face model training data.** SFace is Apache-2.0, trained on web-collected faces like most face models
  (`docs/VERIFICATION.md` §6). An acquirer's lawyers will ask.
- **Self-hosting.** The pages say that if you use a Hey server run by someone else, that operator is responsible for
  it. Confirm that disclaimer holds, and whether publishing the server code creates any duty to self-hosters.

---

## Documents that do not exist yet

- **DPIA** for the biometric processing (likely mandatory before launch in the EU/UK).
- **Record of processing activities** (GDPR Art. 30). `docs/legal/DATA-MAP.md` is the raw material.
- **Processor agreements** with Twilio, the hosting provider, Cloudflare, Apple and Google, plus transfer
  mechanisms.
- **An EU/UK representative** (Art. 27) if there is no establishment there, and a decision on whether a **DPO** is
  required (Art. 37 — special-category data at scale).
- **A DPDP consent notice** in the form the Act and its Rules require, and a view on Consent Manager obligations.
- **BIPA retention and destruction schedule** as a standalone published document, if counsel decides the privacy
  page is not enough on its own.
- **Breach-notification runbook** — GDPR 72 hours, DPDP as prescribed. There is no incident process today.

---

## How to keep the pages honest after this

- Change a word on `/legal/privacy` or `/legal/terms` → give the page a **new dated version** in `LEGAL_VERSIONS`
  and add the new digest to `PUBLISHED` in `server/tests/test_store_80.py`. Never re-point a version that has gone
  out: an app that recorded `2026-12-16` recorded that exact wording.
- Change a retention period, a deadline or the consent version in the code → the matching test in
  `server/tests/test_legal_pages.py` fails and names the sentence that has become untrue. **Fix the page, not the
  test.**
- Every published version forces a re-consent screen in both apps. Batch wording changes; do not drip them.
