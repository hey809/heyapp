# Hey 7.3 — face and ID verification: how it works, what was measured, what it can't do

Everything runs on this server with models we host (`models/`, licences and checksums in `models/LICENSES.md`).
No face and no ID is sent to another company. API: `WEB-API.md` ("6.0 Verification") and `VERIFY-CONTRACT.md`.

**Read this first.** The numbers below were measured in a sandbox on public research photos (LFW) and on documents
we drew ourselves. No real user, no real ID card and no phone-camera video was available. They show that the
pipeline works and where its thresholds sit; they are **not** the accuracy real users will see. Before relying on
the badge, do the steps in "Before real users".

## 0h. What changed on day 4 (owner: "don't be too strict on the face in the ID ... but make sure the name and DOB are right")

The owner tested on a real phone and asked for two things: a light face check on the ID ("most of us won't look
similar to our ID photo") with a strict name and birth date, and a nod step that works. This reverses §0d (the 0.38
face cutoff of 8 Dec 2026). The code is `app/verify/decide.py` and `app/verify/liveness.py`; the settings are in
`app/config.py` and `.env.example`.

**The ID check now decides on four gates** (the 7.2 score and its `why` breakdown are still recorded for every
answer, so the operator site and the logs still explain each case; a card that passes the gates always scores well
above `VERIFY_AT`):

| Check | Rule | Fails with (shown by the apps as is) |
|---|---|---|
| Live face | the live check (`/api/verify/face`) must have passed first | 400 "Verify your face first." |
| Face on the ID, light | a face must be found on the card (`VERIFY_ID_REQUIRE_PORTRAIT`), and its similarity to the live face must be at least `VERIFY_ID_FACE_FLOOR` (0.30). At or above the floor it passes; it is no longer weighed against the name | below the floor: "Face doesn't match your ID. The photo on the ID must be of you." No face found: retry, "We couldn't see the photo on your ID. Take the photo again with the whole card in view and no glare." (no attempt used) |
| Name, strict | the name read from the ID must be a `match` with the profile name (`names.py`, rules below). `partial` now fails too | mismatch: "Name doesn't match your profile. The name on your ID must be the same as your profile name." Partial: "Name doesn't match your profile. Use your full name exactly as it is printed on your ID." No name readable: retry, "We couldn't read the name on this ID. Take a sharper photo of the whole card." (no attempt used) |
| Birth date, strict | the date on the ID must equal the profile's date of birth: day, month and year. A card that prints only the year of birth (older Aadhaar) is compared by year, because nothing else is printed | differs: "Date of birth doesn't match your profile. The date on your ID must be the one you entered." Unreadable: retry, "We couldn't read the date of birth on this ID. Take a sharper photo of the whole card." |

Unchanged and still absolute: an expired card, a document already linked to another account, the relative's name
instead of the holder's. Still a person's decision ("review"): the same face enrolled on another account, and an
Aadhaar QR whose signature does not verify. Each reason starts with the phrase the apps choose their buttons by
("Name doesn't match", "Date of birth doesn't match"), so Edit name and Edit date of birth still appear.

**What counts as the same name** (unchanged `names.py`): case, accents, spacing and word order; honorifics (Mr, Dr,
Smt ...); extra middle names on the ID that the profile leaves out; initials next to two full names ("Anna M.
Eriksson"); a lone initial on one side ("Jerome Felixraj R" and "JEROME FELIXRAJ"); names run together
("Abdulrahman"); common transliterations (Mohammed and Muhammad, Chaudhary and Chowdhury, Sunita and Sunitha); one
OCR slip in a long name. **What does not:** a word in the profile name that is not on the ID ("Meera Lakshmi Rajan"
against "MEERA RAJAN": partial, fails), only one word agreeing, a different name.

**Why a portrait is required.** Without it a card whose photo the detector cannot find was verified on the name
alone, so a thumb over the photo of someone else's card skipped the face check. Now that is a retry. The switch
exists for the owner's lab use; leave it on in production.

**The trade-off, in plain words.** The name and birth-date checks compare the card with what the person TYPED into
their profile. They catch typos and mix-ups, but they do not stop someone using a stolen card: whoever holds the card
can type its name and date. What ties the card to the person in front of the camera is the face on it (with the live
check and the one-account-per-document rule). At the old 0.38 floor no different-person pair measured on LFW got
through; at 0.30, 20 of 3,000 (0.67 %) do, and at 0.25 roughly 3 %. In return about 99.2 % of same-person LFW pairs
pass at 0.30, and real ID portraits (older, printed, small) score lower than LFW, so the gain for genuine users is
larger than that number suggests. If impostor attempts show up, raise `VERIFY_ID_FACE_FLOOR`; it is one line in
`.env`.

**The nod.** The 6.0.1 rule wanted the head DOWN first by 0.06 from the baseline of the front step, then back to
within 0.045 of that same baseline. On real phones that failed in four ways: nodding up first never counted; a head
that settled slightly lower or higher after the two turns could never get "back"; at 3 to 4 frames a second a normal
nod rarely had a frame inside the narrow "back" window; and any frame with an aspect above 1.12 was refused as a
tilted photo, which is every real nod over about 27 degrees. Now a nod is **any there-and-back movement in pitch,
either direction first**: the pitch moves `VERIFY_NOD_MIN` (0.045, about 6 degrees) away from the lowest or highest
pitch seen in the step (the front baseline counts), then comes back by at least half that, or overshoots. Frames with
no face, a landmark glitch (a jump of more than 0.40, about 50 degrees) or the look of a tilted picture are skipped
and change nothing. "More light needed" and "Hold still" no longer block the nod step. The flat-picture test
(`not_flat_nod`) allows the up-down squeeze a real nod of that size makes (1 / cos of the implied angle) plus a margin
(0.10 live, 0.14 final, 0.20 final after a guided session), in both directions. Moving, turning or zooming a flat
picture never changes the pitch (affine invariance, §1), and a static photo still never gets past the first turn. The
final check measures the nod as the peak-to-peak pitch over the front baseline and the nod frames: at least 0.045
unguided, half of `VERIFY_NOD_MIN` after a guided session. Not validated on real video (§5): tune `VERIFY_NOD_MIN`
from real sessions.

**Settings** (`.env`; all optional, the defaults apply when unset):

| Key | Default | Range (clamped) | Meaning |
|---|---|---|---|
| `VERIFY_ID_FACE_FLOOR` | 0.30 | 0.15 to 0.60 | lowest SFace cosine between the ID portrait and the live face that passes. LFW: 0.30 passes 99.2 % same-person, 0.67 % different-person; 0.25 about 3 % different-person; 0.38 none |
| `VERIFY_ID_REQUIRE_PORTRAIT` | true | true / false | a card with no findable face is a retry (no attempt used). false brings back the 7.2 rule (no portrait can still verify) |
| `VERIFY_NOD_MIN` | 0.045 | 0.02 to 0.15 | how far the head must move in the nod step, in affine nose units (about 0.0073 per degree, so 0.045 is about 6 degrees). Either direction; back by half of it |

Tests: `tests/test_verify_d4_lenient_face_strict_name_dob_nod.py`, and the updated 7.x verify tests.

## 0c. What changed in 7.2 (almost every real ID came back "review")

**Cause.** The decision was a chain of four gates — name *match*, face *match*, a "strong source", no date
contradiction — and **every** gate had to be perfect: anything less fell through to a catch-all `review`. So a card
whose portrait scored 0.37 instead of 0.40, a card whose portrait the detector could not find at all, a name read as
`partial`, an Aadhaar card with no UIDAI certificate on the server, one misread digit in a date, or a birth date the
OCR could not read, all produced the same answer: *ask a person*. Measured on the lab set below, **44 %** of genuine
cards were decided and **52 %** waited for a human. The owner's objection was the right one: an operator who has to
look at every card is doing the model's job.

**Fix: one score over independent signals** (`app/verify/decide.py`; `VERIFY-CONTRACT.md` §7.2 A). Each signal
contributes evidence, the total decides, and the hard disqualifications stay absolute.

| Signal | Points |
|---|---|
| name | `match` 0.42 · `partial` 0.22 (a `mismatch` is a hard fail) |
| face (cosine against the enrolled template) | ≥ 0.50 **0.42** · ≥ 0.40 **0.34** · ≥ 0.30 **0.20** · no portrait found **0.10** (< 0.30 is a hard fail) |
| document integrity | MRZ check digits or Aadhaar signature 0.16 · fields read from their own labels 0.12 · unlabelled layout guess, or Aadhaar with nothing to check 0.05 |
| dates | expiry valid 0.08 · no expiry printed 0.04 (an expired *labelled* validity date is a hard fail) |
| birth date | agrees with the profile 0.10 · not readable / not yet compared 0 (disagrees: hard fail) |
| document number read | 0.04 |
| sharpness ≥ 90 (3 × `MIN_ID_SHARPNESS`) | 0.02 |
| dates that contradict each other | **−0.15** |

`verified` at **0.62** and above, `review` from **0.46** to 0.62, `failed` below 0.46 ("Couldn't match this ID to
you"). Two constraints apply on top of the score, because a number alone should not be able to buy a verification:

- **anchor** — one identity signal must be unambiguous: the name matches, *or* the face is at least 0.40. A weak
  face (0.30–0.40) **and** a partial name together are two grey signals and still go to a person.
- **unsupported document** — a card with nothing to check it against (an unlabelled layout guess, or an Aadhaar read
  from print with no certificate) needs the face at 0.40 or the birth date to agree. Otherwise the only thing tying
  the card to the person is a printed name, which anyone can print.

A `review` also still happens for the two cases that are not about evidence at all: the same face enrolled on
another account (7.1 rule 6), and an Aadhaar Secure QR whose signature does **not** verify.

**Hard fails** (never auto-verified, never `review`, whatever the score): expired with a positionally-labelled
expiry · the relative's name instead of the holder's · name mismatch · face below 0.30 · birth date differs from the
profile's · the document is already another account's. The user-facing reasons are unchanged.

**What this changes in practice** (the numbers are in §4.6):
- a weak face (0.30–0.40) on a card with the right name, dates and number is **verified**, not reviewed;
- a strong face (≥ 0.50) with a `partial` name is **verified**;
- **no portrait found** is no longer a review on its own: the card is decided on everything else, with
  `face_result="no_face"` recorded. Before that happens, the portrait is looked for a second time, harder
  (`face.portrait_retry`: local contrast (CLAHE) + a full-range stretch, then the whole card, its right-hand third
  and its left-hand third, each at its own size and at twice it, with no detector downscaling). On a drawn card with
  a 96 px portrait at 10 % contrast the plain search finds nothing and the retry finds a face whose embedding still
  matches another photo of that person at 0.59–0.74 (6 people tried). It runs **only** when nothing was found, so it
  costs nothing on a card that reads normally;
- an **Aadhaar card without the UIDAI certificate** is verified when the name, the birth date and the face agree
  (residual risk in §5);
- a **birth date the OCR could not read** is no evidence, not a veto — it neither helps nor hinders;
- **one misread digit in a date** no longer stops a card whose name and face both clearly agree.

**Every answer says why.** `res.detail["why"]` carries the per-signal states, the points each contributed, the
total, both thresholds and the deciding rule — on verified, review, failed and retry alike. It is stored with the
result (`verify_state.id_why`, JSON) for the operator's review site, printed by
`python -m app.tools.verify show <user>`, and contains **states, scores and thresholds only**: no name, no document
number, no date (`tests/test_verify_72_api.py` checks that).

## 0b. What changed in 7.1 (a real Tamil Nadu licence came back "This ID has expired")

**Cause.** The card prints its dates as a table: a row of labels (`Issue Date | Validity (NT) | Validity (TR)`) over
a row of values (`08-07-2024 | 21-03-2046 | <empty>`). The photo was tilted about 5°, so "rows" built from the OCR
boxes came out as `Validity (NT) Validity (TR)` / `IssueDate 21-03-2046` / `08-07-2024`, and reading label → value
row by row handed the issue date to the empty transport-validity cell: a "validity" in the past → expired.
The real OCR boxes of that photo (personal details replaced by made-up ones) are `tests/fixtures/dl_in_tn_tilted.json`.

**Fix: documents read by OCR are read by position** (`national_id.extract_lines`, used by the pipeline for every ID
card, licence and Aadhaar front; the old row reader `extract` is no longer used by the pipeline).
1. *Angle.* `text_angle` estimates the tilt from the boxes alone: boxes side by side on one printed row line up
   exactly at the right angle, and the left ends of boxes in one column line up too; the angle where most pairs agree
   wins (searched in 0.05° steps, bounded by the flattest box, at most ±15°). The boxes are then turned upright and
   their true height recovered (a tilted line has a taller bounding box than its text).
2. *Label / value / both.* Each box is a known label (name, surname, given names, relative — "S/D/W of", "Father's
   Name" …, date of birth, issue, expiry / validity, document number; EU field numbers `1. 2. 3. 4a. 4b. 5.`; AAMVA
   `4d DLN`, `3 DOB`, `4a ISS`, `4b EXP`), an unknown label (`Something:`), a value, or a label with its value in the
   same box. Labels tolerate missing spaces and numbering ("IssueDate", "Dateof Birth:15-06-2005", "Son/Daughter/Wifeof:").
3. *Geometry.* A value goes to the label directly above it (overlapping sideways, nearest box below, at most 2.5 line
   heights) or to the label on its left on the same row, or stays with the label in its own box. One value per
   label, one label per value, nearest first. **An empty cell stays empty** — it never borrows a neighbour's value.
4. *Dates.* Day-first or month-first is settled per card: a date that only reads one way ("06/15/2005") decides for
   all; a card that says USA is month-first; otherwise the reading that passes the sanity rules, day-first if both do.
   Month names and year-first dates are read as written. Of several validity dates (NT / TR) the latest decides.
5. *Sanity.* expiry > issue, expiry > birth, issue > birth, issue not in the future, age 13..120. A card that breaks
   one is `review` with `checks.expiry: "unknown"` — never "expired". "This ID has expired" now needs a date that is
   positionally under / beside a validity label, in the past, and consistent with the other dates.
6. *Name.* The value of the name label(s) is the holder; the value of a relative label never is (if the profile name
   is found only there → "That looks like your father's or guardian's name on the ID", as before). If the name label
   was misread, any unclaimed line may still agree with the profile name (6.0.2 behaviour), never a relative's.

**Identity rules** (router, `app/routers/verify.py`; contract "7.1"):
- **Date of birth.** The profile has a private date of birth (`PATCH /api/me`, 13+). The ID check needs it (409) and
  compares it with the ID's (MRZ birth date, Aadhaar QR, printed date; year only where only a year is printed):
  different → `failed` "Date of birth doesn't match your profile"; unreadable → `review`.
- **One ID = one account.** `store.fingerprint` = HMAC-SHA256(`VERIFY_KEY`, `doc_type|country|NUMBER`), number
  normalised to upper-case letters and digits. The number itself lives only inside one call of `pipeline.run_id`.
  The same fingerprint on another account's verified / waiting ID → `failed` "This ID is already linked to another
  account". No readable number → no fingerprint, allowed.
- **Another ID for the same person**: allowed; it must pass face, name and date of birth, and replaces the stored
  record and fingerprint. A second document that doesn't pass leaves the earlier verification standing.
- **Same face on two accounts**: at enrolment and at the ID check the template is compared with every other
  account's (cosine ≥ 0.60). A hit puts the ID check in `review` with a note for the operator; nobody is blocked.

**How it was built.** Test first: the four tests on the real boxes failed, then 14 made-up layouts were written as
box fixtures with their expected answers before the reader existed (`tests/test_id_layouts_more.py`): the same
card straight; both validity cells filled (TR lapsed, NT valid → valid); only an issue date (→ unknown, not expired);
really expired; validity before issue (→ contradiction); labels left / values right in separate boxes; old-style
"DOI / Valid Till"; every label glued to its value; PAN (label above value); EU numbered fields; US month-first;
all-ambiguous dates where only month-first is sane; month names; an empty expiry cell beside a filled issue cell.
Every fixture is also turned ±3° and ±6° and must give identical answers (56 cases).

**Measured with the real models** (`verifytests/test_tn_tilted_e2e.py`, results in
`verifytests/results/tn_tilted_71.json`; 3 Dec 2026, this sandbox): a drawn Tamil-Nadu-style licence (made-up person,
empty TR cell) carrying an LFW face photo, template enrolled from another photo of the same person, through the
actual RapidOCR model and `pipeline.run_id`:

| Photo | Turned | Outline straightened first | Angle estimated | Expiry | Result | Face score | Time |
|---|---|---|---|---|---|---|---|
| cut to the card frame (as the apps send it) | −4° | no | −3.95° | valid, 2046-03-21 | verified | 0.72 | 3.0 s |
| cut to the card frame | 0° | no | 0.0° | valid | verified | 0.72 | 3.3 s |
| cut to the card frame | +4° | no | +4.1° | valid | verified | 0.74 | 3.1 s |
| on a dark table | −4° / 0° / +4° | yes | 0.0° / 0.15° / 0.1° | valid | verified ×3 | 0.73–0.74 | 3.0–3.3 s |

Issue date 2024-07-08, birth date 2005-06-15, the licence number (→ fingerprint) and the holder's name were right in
all six; the father's name as profile name was refused in all six. The 7.0 row reader on the same six pictures:
"expired" four times, "unknown" once, right once. **This is one drawn layout, clean print, six pictures — it shows
the mechanism works end to end, not an accuracy figure.** The real card's own boxes are the unit-test fixture.

## 0a. What changed in 6.0.2 (after the first real Indian driving licence)

The licence came back "This ID has expired", name on ID "Jeromefelixraur Holder's Signatu" (profile: "Jerome
Felixraj R"); on other tries the father's name was taken. Causes and fixes (`national_id.py`, `names.py`):
1. **The name was picked by label and layout only.** OCR had lost the spaces of the name, read one letter wrong and
   glued the neighbouring print "Holder's Signature" onto the row. Now, for every OCR-read document (ID card,
   licence, Aadhaar front), **every line, every box of a line and every pair of neighbouring lines** is cleaned of
   labels and printed boilerplate and compared with the profile name; the best one is the name on the ID.
2. **Relatives' lines are never the holder**: "S/O", "D/O", "W/O", "C/O", "S/D/W of", "Son/Daughter/Wife of",
   "Father's name", "Husband", "Guardian", "Mother", पिता / पति — the value on the same line or on the next. If the
   profile name is found only there: `failed`, "That looks like your father's or guardian's name on the ID".
3. **OCR-tolerant matching**: when the word boundaries differ, names are also compared with the spaces removed,
   about one slip per 7 letters allowed, look-alike letters (i/j/l/u, a/o, c/e, rn/m) cheaper; a lone initial may be
   missing on either side. Two names with the same number of words are still compared word by word, so "Maria" /
   "Mario" or "Ravi" / "Rani" stay different people.
4. **Expiry**: an OCR-read document is "expired" only when a date *labelled* as validity / expiry is in the past,
   and of several such dates the **latest** decides (Indian licences print "Validity (NT)" and "Validity (TR)"; the
   transport one had lapsed). Birth dates, issue dates, unlabelled dates and two-digit years never count;
   an unclear day/month order that matters gives "unknown", which doesn't block. MRZ and Aadhaar QR are unchanged.
5. `name_on_id` is the cleaned holder name, title-cased, at most 60 characters ("Jerome Felixrau R" for the case
   above: the spaces are put back where the profile name has them; the misread letter stays as read).
6. The apps now upload the picture already cut to the card frame: a card filling the frame is read as it is; a
   four-sided outline is only used when it covers ≥ 25 % of the picture and has a card's proportions (so never the
   portrait).

Checked: 43 new unit cases (holder / father / boilerplate / expiry shapes, the real OCR string), one drawn
Indian-style licence through the real OCR and the whole ID check (name right, father excluded, validity "valid";
the father's profile on the son's licence → the relative message). All name cases: 100, pass.
Re-run of the synthetic document evaluation to look for new false accepts (`results/documents_602_recheck.json`,
n = 30 / 30 / 15 / 15): same person **30 of 30 verified**; different person's face **0 of 30**; wrong name
**15 of 15 failed**; expired passport 15 of 15 failed.
Not checked: any real licence other than through the owner's screenshot (the fix was built from that one result),
state-specific Indian layouts, non-Latin print. **New risk, stated plainly:** because every line is compared with
the profile name, a name that merely appears somewhere on the card (in an address, as an officer) can be taken as
the holder's when it is not labelled as a relative. The face match is what ties the card to the person.

## 0. What changed in 6.0.1 (after the first test on a real phone)

The owner's phone always got "Follow the prompts". Three causes, all fixed:
1. **The app advanced on a timer** and uploaded frames in which the head had not moved. Now the server leads:
   `POST /api/verify/face/pose` looks at a small frame 3–4 times a second and the app only moves on when the server
   saw the pose (`liveness.pose_step`). The frames the server accepted are the ones uploaded at the end.
2. **Pose was measured on the 720 px frame.** YuNet is built for faces up to ~300 px; a close face in a 720 px
   selfie is bigger and its landmarks wander. Measured on 120 photos: the same photo at 320 px and 720 px differed
   in yaw by 0.04 (median) and 0.11 (95th pct) — a whole head turn. Selfies are now always measured at 320 px
   (difference after the fix: 0.002 median, 0.007 at the 95th pct).
3. **The thresholds were uncomfortable** (25° turns, 15° nod). Now: turn ≈ 14–15°, nod ≈ 8–10° down and back,
   front within ≈ 12°. A final upload from a guided session is judged with half those limits, so a frame the
   guidance accepted isn't refused later for pose.
Because smaller movements are easier to fake by tilting a flat photo, a new check was added: a tilted photo is
*squeezed* (measured: photos that reached the turn threshold were tilted so far that the face was 0.68 as wide as
before, median; really turned heads 0.91). A turn only counts if the squeeze fits the turn.
EXIF orientation is applied; frames lying on their side without an EXIF tag are detected and turned.

**Measured for 6.0.1** (`verifytests/eval_guided.py`, real photos through the HTTP API, results in `results/guided.json`):
| Test | n | Result |
|---|---|---|
| Sessions built from different photos of one person (ahead, left, right, down, ahead) through /pose | 117 sessions, 29 people | 103 completed the guidance; the other 14 ran out of photos the server would accept |
| … their final `/api/verify/face` | 103 | **99 passed**; 3 "couldn't confirm a live face" (2 passive model, press photos); **1 "Follow the prompts"** although guidance had accepted |
| A still photo, 30 hand-jittered frames in the first turn step | 100 photos | **0 got past the first turn** |
| A flat photo tilted 10–60° both ways at every step | 60 photos | 8 got past the first turn, **0 completed the guidance** |
| `/face/pose` server time, 320 px frame, 2 cores | 2,038 frames | 6 ms median, 12 ms 95th pct (HTTP round trip in-process: 15 ms / 20 ms) |

Same caveat as everywhere here: no live phone video. These sessions are stitched from press photos; they exercise
the real code path end to end, but the pass rate of real users is still to be measured — now, at least, with the
app showing exactly what the server sees. The tilted-photo number shows the guidance alone is not a photo defence
for a single step (8 of 60); it is the combination of both turns, the nod, the squeeze check and the passive model.

The threshold table in §3 and the liveness table in §4.3 describe 6.0; the pose values there are superseded by:
`POSE_YAW` 0.12, `POSE_FRONT` 0.10, `POSE_NOD_DOWN` 0.06, `POSE_NOD_BACK` 0.045 (guidance); `YAW_TURN` 0.09,
`PITCH_NOD` 0.045, `FRONT_YAW_MAX` 0.14 (final, unguided); half of the guidance values for a guided final.

## 0d. Face cutoff raised to 0.38 (owner's decision, 8 Dec 2026). Superseded on day 4 by §0h (floor 0.30)

`REVIEW_ID` (the score an ID portrait must beat against the enrolled face) was raised from **0.30 to 0.38** so that
no different-person pair measured on LFW can be auto-verified: of 3000 such pairs, 20 scored above 0.30 and the
highest of all was 0.378. The cost is about one point of genuine acceptance (≈99.2% → ≈98.3% on the face step);
those people retake the photo or are failed with "Couldn't match this ID to you".

Measured on the decision eval after the change (`verifytests/eval_decisions.py` → `results/decisions.json`;
lab sets, see §4 for how they are built — not a field accuracy figure). **Re-measured for 7.3**, whose one rule
change (§0e: a birth date that cannot be read is a `retry`) moves a whole set out of "verified":

| set | n | 7.1 verified / review / failed / retry | 7.3 verified / review / failed / retry |
|---|---|---|---|
| genuine, pooled | 593 | 44.9 / 50.3 / 4.9 / 0 | 56.7 / **0.0** / 4.9 / **38.4** |
| genuine, pooled, **birth date readable** | 333 | 74.2 / 21.0 / 4.8 / 0 | **95.2 / 0.0 / 4.8 / 0** |
| genuine · portrait found | 260 | 95.0 / 0.0 / 5.0 / 0 | 95.0 / 0.0 / 5.0 / 0 |
| genuine · no portrait found | 13 | 0 / 100 / 0 / 0 | **100 / 0 / 0 / 0** |
| genuine · birth date unreadable | 260 | 7.3 / 87.7 / 5.0 / 0 | 7.3 / **0.0** / 5.0 / **87.7** |
| genuine · Aadhaar, no certificate | 40 | 0 / 95.0 / 5.0 / 0 | **95.0 / 0.0 / 5.0 / 0** |
| genuine · dates contradict | 20 | 0 / 95.0 / 5.0 / 0 | **95.0 / 0.0 / 5.0 / 0** |
| impostor's face | 260 | 0 / 0 / 100 / 0 | **0 / 0 / 100 / 0** |
| wrong name · expired · dob differs · duplicate document | 65 · 20 · 65 · 65 | 0 verified | **0 verified** |

(the 7.3% of the "birth date unreadable" set that still verifies are the fixtures whose date is printed somewhere
the row-dropping trick does not reach — the date did read, so there is nothing to retry.)

For the record, the **7.2** column of the same run (before §0e) read: genuine pooled **95.1 / 0.0 / 4.9**, and
"birth date unreadable" **95.0 / 0.0 / 5.0** — 7.2 verified that whole set on its other signals, which is exactly
what 7.3 stops doing. Nothing else in the table moved: the `retry` column is where those cards went, and the two
pooled rows differ only by that set.

Targets from the contract (A.6), honestly against these numbers:
- **genuine auto-verified ≥ 90%** — met at **95.2%** on cards whose birth date reads, and **not met (56.7%)** on
  the pooled set, because the pooled set contains 260 cards whose birth date is unreadable *by construction* and
  7.3 refuses to verify such a card at all (§0e). In the lab that is a permanent refusal: the fixture has no date
  to find. For a real person it is a retry — the server asks for a sharper photo of the whole card, which costs
  none of their five daily attempts, and the second photo usually reads. **How often a second photo does read is
  not measured here and is the number to watch after launch** (DEPLOY.md, "Before real users").
- **review ≤ 10%** — met, **0.0%**: no genuine lab card waits for a human under 7.3 either.
- **impostor / wrong name / expired auto-verified 0%** — met, **0.0%**.

## 0e. What changed in 7.3 (only IDs that carry a date of birth)

Identity recovery (`VERIFY-CONTRACT.md` §7.3 D: the same person on a new number deletes their old account) is
decided on the name, the face **and the date of birth**, so a verification that never read a date of birth would
leave recovery with nothing to compare. From 7.3:

- a birth date the server cannot read is a **retry**, reason *"We couldn't read the date of birth on this ID. Take
  a sharper photo of the whole card."* This **reverses** the 7.2 rule that scored an unreadable date as no evidence
  and verified the card on everything else (§0c). The score is unchanged — an unreadable date is still worth no
  points either way — and the rule sits after the hard fails and after the "too little evidence" floor, so a card
  that is expired, has the wrong name or has nothing readable on it still gets its own answer, not a retry. It also
  applies where 7.2 would have sent the card to a person: nothing can be verified without a date, so there is
  nothing for an operator to settle. It is a photo-quality retry and does **not** use up one of the five ID
  attempts a day (`ID_QUALITY_RETRIES`);
- a birth date that **disagrees** is still a hard fail, unchanged;
- **PAN is no longer an accepted document**: `doc_type` is `auto | aadhaar | passport | national_id |
  driving_licence`, and anything else answers **422 "This ID isn't accepted"** (it was a 400 with a list of the
  accepted types). The PAN *layout* fixture stays in `tests/fixtures` — it is a label-above-value layout that other
  cards use too — and a PAN card sent as `doc_type=auto` is still read as a `national_id`: 7.3 removes the picker
  value and the routing, not the ability to read such a card.

## 0f. Identity recovery — the same person on a new number (7.3 D)

Before 7.3, a person who changed phone number and showed the same ID was told *"This ID is already linked to
another account"* and had no way out but to ask the operator. Now, when `POST /api/verify/id` finds the document's
keyed fingerprint on **one** other live account, the server compares the two accounts:

- the enrolled **face** of the new account against the old account's sealed template (cosine ≥ `MATCH_ID` 0.40);
- the profile **name** (the same matcher the ID check uses) — a `match`, not a `partial`;
- the **date of birth**, equal, and known on both sides (hence §0e).

All three agree → status **`recover`**, with the old account's masked number (`+91••••1234`), the date it was
created, and a token. `POST /api/verify/recover {"token", "confirm":"DELETE"}` deletes the old account through the
*same code path as* `DELETE /api/me` (`app/account.py`: chats, messages, groups, connections, files, verification
data — everything) and then verifies the new one. Any one of the three disagreeing leaves today's answer.

What the design refuses to do, all of it tested (`tests/test_verify_73_recover.py`):

- recovery **only lifts the duplicate-document fail**. The card must be one that would have verified on its own, so
  an expired card, a wrong name, a card that only reaches `review`, or the same face on a *third* account all keep
  the old answer. It cannot be used to get around any other rule;
- a **suspended** account is never recoverable (a ban is not shaken off by deleting the banned account);
- an account that is **already verified** is not offered recovery (it would hold two documents' records);
- the token is **signed** (its own `typ`, so it is neither an authentication token nor accepted as one), **bound to
  both user ids**, **single-use** (a server-side row, spent before the deletion starts), **15 minutes**, and
  **bound to the state of both accounts** — name, number, date of birth, sealed template, document fingerprint. Any
  change on either side kills it, and the three comparisons are made again at the moment of deletion;
- **rate-limited** (5 attempts an hour per account) and **audited** (`admin_audit`, actor `recovery`, action
  `recover`, the deleted account's id and the account verified in its place);
- the pending row holds **nothing about the other account** — no number, masked or otherwise — and if nobody
  confirms within 15 minutes the sweeper turns it back into `failed`, *"This ID is already linked to another
  account"*;
- the operator cannot approve a pending recovery (it would verify the new account while the old one still holds the
  document): both `/admin` and `python -m app.tools.verify approve` refuse it.

The residual risk is in §5: this is deletion on a biometric match, and the people who pass it are the people who
hold the document.

## 0g. Recovery face bar raised to 0.55 (owner's decision, 11 Dec 2026)

Identity recovery (7.3 part D) **deletes** the other account, so the face comparison that authorises it is held to
`routers/verify.RECOVER_FACE = 0.55`, not the ordinary `face.MATCH_ID = 0.40`. Rationale: a person holding someone
else's physical document, whose face merely resembles theirs, must not be able to delete that person's account.
LFW same-person scores average 0.67 and the highest different-person score measured is 0.378, so the genuine owner
clears 0.55 with margin. The cost is that a real owner whose enrolled selfie and ID portrait are far apart (poor
lighting, a very old card photo) is refused and has to reach the operator; recovery is the one place where that
trade is worth it, because the action cannot be undone.


## 1. How it works

**Face check** (`POST /api/verify/face`, code: `app/verify/face.py`, `liveness.py`)
1. The server hands out a challenge: look ahead, turn left and right in an order it picks, nod. The app sends 1–4
   camera frames per step (≤ 16, 720 px).
2. Per frame: YuNet finds the face and 5 landmarks; quality gates on the front frames (one face, big enough, bright
   enough, sharp enough); SFace computes a 128-number embedding; MiniFASNet scores the front frames for
   "screen or print".
3. Liveness decision:
   - no two frames are the same file;
   - head pose must move the way the server asked. Pose is measured as the nose tip's *affine* coordinates relative
     to eyes and mouth. A flat photo that is tilted or turned keeps those coordinates (mathematically exact for an
     affine map, tested in `tests/test_verify_models.py`); a real head, whose nose sticks out, does not;
   - every frame shows the same person as the front frames;
   - the passive model must not call the front frames a spoof.
4. Passed → the mean embedding of the front frames is the **template**, stored encrypted. Frames are never stored.

**ID check** (`POST /api/verify/id`, code: `pipeline.py`, `ocr.py`, `mrz.py`, `aadhaar.py`, `national_id.py`, `names.py`)
1. Aadhaar Secure QR, if there is one: decoded offline, RSA signature checked against UIDAI's certificate
   (`AADHAAR_CERT_PATH`); name and photo come from the signed data.
2. Otherwise the card is cut out of the photo and read by OCR. A machine-readable zone (passports and many ID cards
   of any country) is parsed with all its check digits; else Aadhaar front text; else labels such as "Name",
   "Surname / Given names", "Nom / Prénoms", "Apellidos / Nombre", "1." / "2." on EU-style licences; else rows that
   look like a name.
3. The name on the ID is compared with the profile name → `match` / `partial` / `mismatch`.
4. The portrait on the card (or in the QR) is compared with the enrolled template.
5. The decision: since 7.2 one score over the signals above with absolute hard fails (§0c, `app/verify/decide.py`),
   not the 6.0 chain of gates. Since 7.3 a birth date that could not be read is a `retry` (§0e), and a document
   already linked to another account can be an offer to **recover** that account instead of a flat `failed`
   (§0f). What is left over → `review` (operator: `/admin` or `python -m app.tools.verify`).

## 2. Models

| Model | Job | Licence | Size |
|---|---|---|---|
| OpenCV YuNet (2026may) | face detection, 5 landmarks | MIT | 0.2 MB |
| OpenCV SFace (2021dec) | face embedding | Apache-2.0 | 36.9 MB |
| MiniFASNetV2 + V1SE (Minivision), converted to ONNX by us | passive anti-spoof | Apache-2.0 | 2 × 1.7 MB |
| PP-OCRv3 det / rec / cls via `rapidocr-onnxruntime` | OCR | Apache-2.0 | 13.7 MB (in the wheel) |
| zxing-cpp | QR | Apache-2.0 | library |

Sources, SHA-256 and the conversion check: `models/LICENSES.md`. Transliteration uses `anyascii` (ISC);
`unidecode` was dropped because it is GPL.

## 3. Thresholds (all in `app/verify/face.py`, `liveness.py`, `pipeline.py`, `decide.py`)

| Setting | Value | Why |
|---|---|---|
| `MATCH_SELFIE` (live face vs template) | cosine ≥ 0.42 | LFW: 0 of 3,000 different-person pairs reach 0.40; 97.0 % of same-person pairs reach 0.42 |
| `ID_FACE_FLOOR` (day 4, `VERIFY_ID_FACE_FLOOR`; the one face rule of an ID check) | cosine ≥ 0.30 passes, below fails | owner's call, §0h: a light check. LFW at 0.30: 99.2 % true accepts, 20 false accepts in 3,000 (0.67 %) |
| `VERIFY_ID_REQUIRE_PORTRAIT` (day 4) | on | no face found on the card is a retry, so covering the photo cannot skip the face check (§0h) |
| `MATCH_ID` / `REVIEW_ID` (no longer decide an ID check since day 4) | 0.40 / 0.38 | kept as reference points. LFW at 0.40: 0 false accepts in 3,000, 97.9 % true accepts |
| `SAME_PERSON_FRAMES` | ≥ 0.30 | turned heads score lower than frontal ones |
| `YAW_TURN` | 0.22 (≈ 25° turn) | tilted flat photos moved yaw by 0.12 (95th pct) / 0.18 (99th) |
| `VERIFY_NOD_MIN` / `POSE_NOD` (day 4, live nod) | 0.045 (about 6°) there, half of it back, either direction | §0h. Tilted flat photos are caught by the squeeze test (`not_flat_nod`), not by the amplitude. **Not validated on real nods** (§5) |
| `PITCH_NOD` (final check, unguided) | 0.045 peak to peak (guided: half of `VERIFY_NOD_MIN`) | day 4: peak to peak over the front baseline and the nod frames, so up-first and a drifted baseline count |
| `SPOOF_MIN_REAL` | 0.50 | upstream's decision point; see §4.3 for its false-alarm rate on press photos |
| `MIN_SHARPNESS` (face) | 25 | LFW 1st percentile 35; Gaussian blur σ=2 gives a median of 17 |
| `MIN_FACE_FRAC` / `MIN_FACE_PX` | 0.20 / 80 px | SFace works on 112 px crops |
| `MIN_ID_SHARPNESS` | 30 | conservative guess; rendered pages score ~300. **Not calibrated on real card photos** |
| OpenCV's own SFace threshold, for reference | 0.363 | we are stricter |
| `SAME_FACE` (7.1, `routers/verify.py`: same face on two accounts → review) | cosine ≥ 0.60 | the contract's value. LFW: the highest different-person score is 0.38, so false alarms should be rare; but the *median* same-person score is 0.67 — a good share of real duplicates will score below 0.60 and pass unnoticed (§5) |
| `ROW_BELOW` (7.1, `national_id.py`) | 2.5 line heights | how far under its label a value may sit; the real TN card: 2.0 |
| `MIN_AGE` / `MAX_AGE` (7.1) | 13 / 120 | contract; also the sanity range for a birth date read from an ID |
| `VERIFY_AT` (7.2, `decide.py`: the score a card must reach) | 0.62 | judgement, not measurement: the lowest total the cases the contract names outright (§7.2 A.3: a strong face 0.42 + a partial name 0.22 = 0.64, with nothing else) still clear. Then checked on the lab set (§4.6) |
| `REVIEW_FLOOR` (7.2) | 0.46 | the contract asks for a *narrow* review band; 0.16 wide, about a sixth of the range. Below it nothing agrees enough for a person to salvage either |
| `FACE_STRONG` (7.2) | 0.50 | above `MATCH_SELFIE` (0.42), the threshold a *live* selfie must clear: a card portrait at 0.50 is not in doubt. LFW: 91.7 % of same-person pairs, 0 of 3,000 different-person pairs |
| `P_CONTRADICTION` (7.2) | −0.15 | enough that a contradicting card needs real identity evidence, not enough to veto one whose name and face both agree (a misread digit is the common cause) |
| `SHARP_AT` (7.2) | 90 (3 × `MIN_ID_SHARPNESS`) | "comfortably sharp", not merely readable; worth only 0.02 either way |
| `RETRY_DETECT` (7.2, the second look for a portrait) | 0.5 | below `best_face_embedding`'s 0.6: the last look before "no portrait", on a card that is then contrast-stretched and enlarged |

## 4. What was measured (scripts and raw results: `verifytests/`, `verifytests/results/*.json`)

### 4.1 Face matching — LFW, standard protocol, 6,000 pairs (7,701 images, a face found in all)
| Threshold | True accept (3,000 same-person pairs) | False accept (3,000 different) |
|---|---|---|
| 0.30 | 99.2 % | 0.67 % (20) |
| 0.363 (OpenCV default) | 98.7 % | 0.03 % (1) — accuracy 99.32 %, published for SFace: 99.40 % |
| **0.40** | 97.9 % | 0 |
| **0.42** | 97.0 % | 0 |
| 0.50 | 91.7 % | 0 |

TAR at FAR 1 % = 99.3 %; at FAR 0.1 % = 98.8 %. "0 of 3,000" only bounds the false-accept rate below about 0.1 %
(95 % confidence); it is not zero. LFW is mostly adult public figures in press photos from the 2000s.

### 4.2 The whole ID check — fake passports carrying real face photos (n = 30 + 30 + 15 + 15)
Pages drawn for the specimen state "UTO", photographed "badly" (a third each clean / mild / medium), portrait = an
LFW photo, enrolled template = another LFW photo.
| Case | n | 7.2 result (7.1 in §4.6) |
|---|---|---|
| Same person, right name | 30 | **29 verified**, 1 failed (face 0.17) |
| **Different person's face** | 30 | 29 failed, **1 verified** (face 0.303 — §4.6, point 1) |
| Wrong profile name | 15 | 15 failed ("Name doesn't match your profile") |
| Expired | 15 | 15 failed ("This ID has expired") |

Face score, card portrait vs template: same person 0.41 / 0.64 / 0.81 (5th / 50th / 95th pct), different person
−0.05 / 0.11 / 0.26.

### 4.3 Liveness — proxy data, see the warning
| Test | n | Accepted |
|---|---|---|
| A. the same still in every frame | 200 | **0** (all "failed") |
| B. the same still re-photographed per frame (noise, shift, brightness, new JPEG) | 200 | **0** |
| C. a flat photo tilted 35° / 50° for each step, attacker keeps the best of 4 strategies | 100 | **0** (0 with the pose check alone, too) |
| D. real movement in the wrong left/right order (a replay) | 158 | **0** |
| E. front frames of one person, movement of another | 158 | **0** |
| Genuine proxy: different real photos of one person looking ahead / left / right | 158 sessions, 18 people | 146 passed (92 %); 9 refused by the passive model, 3 by "same person" |

Warning: there was no live video. The "genuine" sessions are stitched from separate press photos, and their nod
frames carry an inserted pitch value because press photos don't show nods (per-person pitch range: median 0.12).
So the 92 % is a logic check, not a pass rate, and **the nod threshold is unvalidated**. The passive model called
9.2 % of 1,926 LFW faces "not real" — on press photos, which it was not trained for; on phone captures the rate is
unknown. Upstream's 3 sample images classify correctly after our conversion (2 fakes, 1 real).

### 4.4 Reading documents — synthetic pages, 12 per cell (144 MRZ pages, 48 QR photos)
| | read fully right | check digits OK but a name letter wrong | MRZ not found | check digits OK but expiry wrong |
|---|---|---|---|---|
| TD3 (passport), 48 | 36 | 12 | 0 | 0 |
| TD2, 48 | 41 | 7 | 0 | 0 |
| TD1 (ID card, 3 lines), 48 | 23 | 6 | **19** | 0 |

- The name line of an MRZ has no check digit, and the OCR model was not trained on `<` fillers: one name in six
  comes back with a wrong or extra letter. This causes false *rejections* or reviews, not false acceptances: the
  matcher tolerates one slip in long names and also uses the printed name (§4.2: 28 of 30 still verified).
- **TD1 cards are read poorly** (19 of 48 not found, even clean ones): the text detector often drops the middle
  line. Those users get "Couldn't read this ID" and can use a passport instead. This is the weakest part.
- Aadhaar-format Secure QR signed with a **test key generated by the script** (not a real card, not UIDAI's key):
  36 of 36 decoded with a valid signature, 12 of 12 tampered codes rejected, at all four distortion levels.
- Name matching: 83 hand-written cases (`tests/test_verify_names.py`), 18 of them with non-ASCII characters or scripts; all pass. That is a regression test, not an accuracy figure.
- Rendered pages are far cleaner than real IDs (no hologram, glare, security print, wear). Treat every number here
  as an upper bound. **No real Aadhaar, passport, national ID or driving licence was tested.**

### 4.5 Speed (this box: 2 CPU cores, no GPU; `verifytests/bench.py`, run alone)
| | median | 95th pct | n |
|---|---|---|---|
| Face check, 8 frames of 720 px | 0.35 s | 0.41 s | 15 |
| ID check, passport page 1250 px | 1.3 s | 1.9 s | 12 |
| Loading the models (once per process) | 0.3 s | | |

Two checks run at a time in worker threads; others wait. Memory: about 1 GB.

### 4.6 The decision rules, 7.1 against 7.2 (`verifytests/eval_decisions.py` → `results/decisions.json`)

**What this set is.** The 13 card layouts in `tests/fixtures` (OCR boxes of real layouts — one of them the owner's
own tilted Tamil Nadu licence — with invented people), each put through the real `national_id` reading and the real
decision, with the card portrait's face score **drawn from the 30 scores measured on LFW card portraits in §4.2**
and the identity rules of the router applied. Both rule sets are decided from the **same** reading, so the only
difference is the rules (the 7.1 chain is replayed in the harness; on the same draws it reproduces the 7.1 server's
own answers exactly). **What this set is not**: real cards, real photographs, or any measure of the *reading* — §4.2
and §4.4 measure that. It is a lab set and the caveat at the top of this file applies in full.

| Set | n | 7.1 verified / review / failed | 7.2 verified / review / failed |
|---|---|---|---|
| **genuine, pooled** | **883** | **44.4 % / 52.3 % / 3.3 %** | **96.6 % / 0.1 % / 3.3 %** |
| genuine, portrait found | 390 | 93.3 / 3.3 / 3.3 | 96.7 / 0 / 3.3 |
| genuine, no portrait found | 13 | 0 / 100 / 0 | 100 / 0 / 0 |
| genuine, birth date unreadable | 390 | 7.2 / 89.5 / 3.3 | 96.7 / 0 / 3.3 |
| genuine, Aadhaar with no certificate | 60 | 0 / 96.7 / 3.3 | 96.7 / 0 / 3.3 |
| genuine, dates contradict | 30 | 0 / 96.7 / 3.3 | 93.3 / 3.3 / 3.3 |
| **impostor's face** | 390 | 0 / 3.3 / 96.7 | **3.3** / 0 / 96.7 |
| wrong profile name | 91 | 0 / 0 / 100 | 0 / 0 / 100 |
| expired | 30 | 0 / 0 / 100 | 0 / 0 / 100 |
| birth date differs | 91 | 0 / 0 / 100 | 0 / 0 / 100 |
| document already another account's | 91 | 0 / 0 / 100 | 0 / 0 / 100 |

The same thing with the real models, on the fake passports of §4.2 (n = 30 / 30 / 15 / 15, unchanged reading,
identical face scores, median 1.4 s per check as before):

| Case | 7.1 | 7.2 |
|---|---|---|
| Same person, right name | 28 verified, 1 review, 1 failed | **29 verified**, 1 failed |
| Different person's face | 29 failed, 1 review | 29 failed, **1 verified** |
| Wrong profile name | 15 failed | 15 failed |
| Expired | 15 failed | 15 failed |

The owner's own licence layout through the real OCR and the real face models
(`verifytests/test_tn_tilted_e2e.py`, 6 photographs: ±4° and 0°, cut to the card frame and lying on a table):
6 of 6 `verified`, face 0.72–0.74, validity `valid`, before and after. Without a portrait on the card the same six
were `review` under 7.1 and are `verified` under 7.2.

**The three numbers that did not reach the contract's target, and why.**
1. **Impostor auto-verified: 3.3 %, not 0 %** (1 of 30 LFW pairs in both sets, the same pair each time). That
   person's face scores **0.303** against the card portrait — just over `REVIEW_ID` = 0.30 — and the card carries
   the victim's exact name, exact birth date, a valid expiry and a readable number. That is, signal for signal,
   the case the contract orders to be verified (§7.2 A.3: "a weak face (0.30–0.40) with an exact name + exact dob +
   valid dates + readable number is VERIFIED"). No rule over these signals can separate the two, so this is the
   price of that rule, not a bug in it. Its size is measurable: on the full LFW set (§4.1) **0.67 %** of
   different-person pairs (20 of 3,000) score above 0.30, and the highest of all 3,000 is 0.378. Under 7.1 these
   landed on an operator. The lever, if the owner wants 0 %: raise `REVIEW_ID` from 0.30 to 0.38 — the
   different-person tail then ends below it, and the cost is about one point of true-accept rate (99.2 % → ≈ 98.3 %
   of same-person pairs), i.e. a few genuine people are failed instead of verified. The attack also needs a card
   whose printed name *and* birth date match the attacker's profile, and the attacker still has to pass the live
   face check with their own face.
2. **Genuine auto-verified: 96.6 %, and the missing 3.3 % is failed, not reviewed.** One of the 30 measured genuine
   face scores is **0.169** — below `REVIEW_ID`, so it is a hard fail ("Face doesn't match your ID"), in 7.1 exactly
   as in 7.2. That is the face model's false reject, not a decision rule; those people retake the photo.
3. **Review 0.1 %** (1 of 883: a contradicting-date card whose portrait also scored in the weak band). Below the
   10 % the contract asks for, but read it together with (1): fewer reviews and more auto-verifications is the same
   dial, and the 7.2 position of that dial accepts the grey-band face when the rest of the card agrees.

## 5. Known limits

### 5.0 What day 4 accepts on purpose (§0h)
- **A light face check on the ID.** At `VERIFY_ID_FACE_FLOOR` 0.30, about 0.67 % of different-person LFW pairs pass
  the face check (none did at 0.38). The name and birth-date checks do not make up for this against a stolen card,
  because the holder of the card can type its name and date into the profile. The face floor, the live check and the
  one-account-per-document rule are what tie a card to a person. Raise the floor if impostor attempts appear.
- **The nod is judged loosely** (any there-and-back of about 6 degrees). The two turns, the squeeze tests, the
  same-person check and the passive anti-spoof model carry most of the defence against photos and screens.

### 5a. What 7.2 accepts on purpose (the price of deciding instead of deferring)

Each of these was a `review` in 7.1 and is now decided. They are listed so that the decision is the owner's and not
an accident; each can be turned back into a review by one line in `app/verify/decide.py`.

- **A weak face (0.30–0.40) is accepted when the rest of the card agrees.** This is the one that lets impostors
  through: 0.67 % of LFW different-person pairs score above 0.30 (§4.6, point 1). The attacker needs a genuine card
  whose printed name and birth date match their own profile — in practice a same-name relative, which is also what
  the "father's or guardian's name" rule and a differing birth date usually catch — and must still pass the live
  face check with their own face. Lever: `REVIEW_ID` in `face.py`.
- **An Aadhaar card read from print, with no UIDAI certificate on the server, is verified** when the name, the birth
  date and the face agree. Nothing on such a card is checked cryptographically: a printed sheet with any name and
  the holder's own photo passes, and so does a genuine card photographed by someone whose face happens to match.
  The certificate is what removes this risk — install it (`AADHAAR_CERT_PATH`) and keep it current when UIDAI
  rotates it. Until then this is the weakest document Hey accepts, and it is the commonest one in India.
- **A card with no portrait the detector can find is verified** on its other signals. The card is then tied to the
  person only by the printed name, and by the birth date when it reads: a genuine card belonging to somebody with
  the same name and birth date would pass. The second, harder look for a portrait (§0c) makes this rarer than it
  was, and `face_result` records `no_face`, so the operator tool and the review site can show which verifications
  rest on no portrait at all.
- **A birth date that could not be read is a retry since 7.3** (§0e), so a card that prints no date, or prints it
  where the OCR cannot see it, cannot verify anybody at all. The risk moves from "verified on the other signals"
  to "a person with such a card can never finish": they retake the photo, and if the date never reads they stay
  unverified. A date that *disagrees* is still a hard fail.
- **Identity recovery deletes an account on a biometric match** (§0f): someone holding another person's physical
  document, whose face scores ≥ 0.40 against that person's enrolled template and whose profile name and date of
  birth match theirs, can delete their account. That is a high bar (the document in hand, a close face, both
  fields right) but it is *not* proof, and the deletion is irreversible. The deleted account's phones are told
  (`account_deleted`) and the audit table keeps who did it, which is detection, not prevention. If this ever
  worries the owner, the lever is `MATCH_ID` for this comparison, or making recovery wait for an operator.
- **One date contradiction no longer defers** when the name matches and the face is at least 0.40. A doctored card
  whose portrait really is the holder's and whose name is right will pass; a misread digit, which is what this
  nearly always is, no longer costs an operator's time.
- **Below 0.46 the answer is `failed`, not `review`** ("Couldn't match this ID to you"). A card photographed badly
  enough to score that low is also a card an operator could not have decided from, so the person retakes it — but
  it does cost one of the five daily attempts.
- The weights and the two thresholds are **judgement calibrated on a lab set**, not a learned model. They sit in
  one place (`app/verify/decide.py`), every decision records what it scored (`verify_state.id_why`), and §7 says to
  re-measure them on the first few hundred real cards.

- **Camera injection.** The server sees files, not a camera. A modified app (or a script with the user's token) can
  upload a pre-recorded or deepfaked video of the victim doing the moves in the asked order. Nothing server-side
  stops that. Fix later with platform attestation: **Play Integrity** (Android) and **App Attest** (iOS), verified
  on the server before a check is accepted. Until then the badge means "someone who can produce live-looking video
  of this face and a photo of this ID", not more.
- Video replay on a screen, 3-D masks, a bent (non-flat) photo: only the passive model stands in the way, and its
  real-world error rates are unmeasured.
- Random left/right order is 1 bit: a recorded session matches a new challenge half the time.
- The nod and blur thresholds are unvalidated on real captures; expect to tune them.
- **Scripts other than Latin**: the OCR model reads Latin letters and digits only. IDs printed only in Devanagari,
  Arabic, Cyrillic, Chinese etc. give "Couldn't read this ID" unless they carry an MRZ or an Aadhaar QR. Profile
  names typed in other scripts are transliterated roughly → more reviews.
- Damaged, glossy or partly covered cards; very small portraits; old photos; children; twins and look-alike
  relatives (a face model cannot tell twins apart); demographic differences in face-model accuracy (not measured —
  LFW is not balanced).
- MRZ check digits detect misreads, not forgery: anyone can compute them. National IDs and licences read by OCR
  have no integrity check at all; a well-made fake with the right name and the user's own photo passes. Only the
  Aadhaar QR signature is cryptographic.
- Without labels the name finder can pick another name on the card (a parent, an officer).
- The Aadhaar parser was written from UIDAI's published layout and tested only on our own synthetic codes. UIDAI
  rotates certificates: codes signed with a different one show `aadhaar_signature:false` and go to review.
- Day/month order: since 7.1 settled per card (§0b). A card whose dates all read both ways, all sanely, and that
  doesn't say USA is read day-first — a month-first card from elsewhere can then get a wrong birth date (→ "Date of
  birth doesn't match your profile"; the person retakes or the operator is asked) or a wrong expiry.
- **Positional reading (7.1)** knows the labels listed in `national_id._FIELD_LABELS` (English first, a few
  European ones). A card with other labels, labels only in another script, a value more than 2.5 line heights from
  its label, two labels merged into one OCR box, a name printed over two lines, or text tilted more than about 15°
  falls back to "no value": dates → `unknown` / no birth date → `review`, never a guessed value. Two-digit years are
  not read. Tested on the real boxes of ONE real card and on layouts we drew; real cards of each type you launch with
  still need trying (§7).
- **One ID = one account** depends on reading the number the same way twice. A misread character (O/0, I/1, 8/B)
  gives another fingerprint, and the same document then passes on a second account. Documents without a readable
  number have no fingerprint at all. Aadhaar by QR is fingerprinted by the QR's reference id (contract): each
  download of an e-Aadhaar has a new reference, so two downloads are two "documents"; the printed number read by
  OCR, and a PVC card's fixed QR, are stable. Two different document types of one person (passport + licence) are
  two documents: the face comparison is what links those accounts.
- **Same face on two accounts**: at 0.60 only clear duplicates are caught (see §3); twins and look-alikes can be
  flagged (hence review, not refusal). Every stored template is decrypted and compared on each enrolment and ID
  check — fine for thousands of accounts, needs an index beyond that. An account that was verified before its twin
  appeared keeps its badge; the operator sees the link from either account.
- **Date of birth** is self-declared; only its agreement with the ID is checked. The 13+ rule stops nobody who types
  another year. The privacy page's "Children" section still says Hey is not for under-18s — decide which it is.
- Changing the date of birth after verification removes the badge (the ID's date is not kept, so it can't be
  re-compared); the person verifies again.
- Names that contain a word the 6.0.2 name cleaner treats as card print ("Pin", "Valid", "Male", "Holder", "Sample" …)
  lose that word before the comparison (→ `partial` → review, or no name read). Names that merely *start* like a
  short label ("Son Heung Min", "Born …", "Rest …") are read as names since 7.1.

## 6. Privacy and law (not legal advice — have counsel confirm before launch)

- **Stored**: encrypted face template (XChaCha20-Poly1305, key `VERIFY_KEY` in `.env`, bound to the user id), name
  on the ID, document type, country, expiry, results and scores, consent version and time, last 4 characters of the
  document number. Since 7.1 also: the **date of birth the person typed on their profile** (`users.dob`; private —
  returned only in the person's own `GET /api/me`, in no object about them that others receive), a **keyed
  fingerprint of the document number** (`verify_state.doc_fingerprint`, HMAC-SHA256 with `VERIFY_KEY`; without the
  key a guessed number can't be tested against the database), whether the ID's birth date agreed (`dob_result`), and
  the ids of accounts with the same face (`dup_face_of`, operator note). Since 7.2 also: **why the server decided
  what it did** (`verify_state.id_why`, JSON — the signal *states* (`match` / `partial` / `labelled` / `valid` …),
  the points each one contributed, the total, the two thresholds and the deciding rule). It holds no name, no
  document number and no date, only what is already stored as a result or a score; it goes with the rest of the row
  when the person is forgotten. **Never**: frames, ID photos (except
  encrypted ≤ 7 days during review), full ID numbers, the Aadhaar number, the date of birth read from the ID (it is
  compared and dropped). Logs carry outcome and duration only.
- **Comparing faces across accounts (7.1)** is a new purpose for the template (duplicate accounts). The privacy page
  and the consent text must say so before it is switched on for existing users: the page is updated; the in-app
  consent text (version "2026-11") is NOT — have counsel decide whether it needs a new version and re-consent.
- **Deleted** on `DELETE /api/me`, on request (`app.tools.verify forget`), and automatically 3 years after the
  person was last seen.
- **Consent** is explicit, versioned ("2026-11") and recorded before any upload; verification is optional.
- **India, DPDP Act 2023**: consent-based processing with a clear notice, purpose limitation, erasure on withdrawal,
  breach notification duties; check the Rules in force at launch.
- **Aadhaar**: offline verification only (the printed Secure QR / card text). No UIDAI authentication or e-KYC, no
  storing or sharing the Aadhaar number, and the user must be free to use another document. Confirm with counsel
  that your use fits the Aadhaar Act and UIDAI's rules for offline verification.
- **EU / UK GDPR**: a face template used to identify someone is special-category data (Art. 9) → explicit consent,
  a DPIA before launch, a named controller (`LEGAL_COMPANY`), data-subject rights. The automatic decision has a
  human review path (operator).
- **Illinois BIPA** (and Texas, Washington): written notice and consent *before* collection, a public retention
  schedule (the privacy page states the 3-year limit), no sale. BIPA has a private right of action with statutory
  damages — if you can't guarantee the consent flow, don't offer face verification to Illinois residents.
- **Training-data question**: SFace's licence (Apache-2.0) covers the model file; like most face models it was
  trained on web-collected faces. An acquirer's lawyers may ask.

## 7. Before real users

1. Collect, with written consent, a few hundred real sessions (staff and friends first): live challenge frames and
   their own IDs. Re-measure pass rates, set `PITCH_NOD`, `YAW_TURN`, `SPOOF_MIN_REAL`, `MIN_ID_SHARPNESS`.
1b. **Re-measure the 7.2 decision weights on those cards.** Every check stores what it scored
   (`verify_state.id_why`); group the real cards by the operator's verdict and look at the totals of the ones the
   operator overturned. That is the data the weights in `app/verify/decide.py` were only guessed from, and
   `REVIEW_ID` (§4.6, point 1) is the first number to revisit once real impostor attempts exist.
2. Test real spoofs: printed photo, phone-screen replay, video replay.
3. Test real documents of each type you launch with, especially Aadhaar (with UIDAI's certificate) and TD1 cards.
4. Add Play Integrity / App Attest.
5. Legal review of `/legal/privacy` and the in-app consent text.

## 8. Re-running the measurements
```
python verifytests/eval_faces.py <lfw dir> <pairs.txt>
python verifytests/eval_liveness.py <lfw dir>      # 6.0 thresholds; not re-run for 6.0.1
python verifytests/eval_guided.py <lfw dir>        # 6.0.1 guided flow
python verifytests/eval_documents.py <lfw dir> <pairs.txt> --n 12
python verifytests/bench.py <face photos…>
python verifytests/e2e_api.py <photo A> <photo B same person> <photo other person>
python verifytests/eval_decisions.py --draws 30         # 7.2 decision rules, 7.1 replayed beside them (needs documents.json for the face scores)
python -m pytest -q verifytests/test_tn_tilted_e2e.py -p no:cacheprovider   # 7.1: drawn TN licence, tilted, real OCR + whole ID check (LFW_DIR=<lfw dir> for the face)
verifytests/test_reset_postgres.sh postgresql+asyncpg://postgres:PW@127.0.0.1:5432/throwaway_db
```
LFW is not shipped (research dataset); the scripts expect `<Name>/<Name>_0001.jpg` folders.
