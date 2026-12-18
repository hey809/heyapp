# Hey for iPhone — App Store submission guide

For **Hey 8.0 (build 19)** against **Hey server 8.0.0**. Written with the server side of the launch
(`docs/DEPLOY.md`, `docs/WEB-API.md`, `server/app/routers/legal.py`, `docs/VERIFY-CONTRACT.md`
§§7.1–7.3 and "8.0 — store readiness"). Sections are meant to be extended: add yours below rather than rewriting
these.

> **Read §11 first** — what the owner must still do by hand before the first upload. Nothing in §§1–10 is finished
> until those are done.

> **The listing itself now lives in [`docs/store/`](../docs/store/README.md).** The metadata (§3), the App Privacy
> answers (§4), the age rating (§5) and the review notes (§8) were rewritten there — counted against each field's
> limit, checked line by line against the code, and put side by side with the Play answers so the two stores can be
> kept in step from one place. Those four sections below are now pointers rather than second copies. Everything else
> in this file — the developer account, export compliance, the China/CallKit rule, the privacy-manifest match, the
> submission sequence and §11 — stays here and stands.
>
> **Four things in this file were found to be wrong while that was done** and are corrected in place below: the
> required iPhone screenshot size (§3), the Audio Data answer (§4), the legal version string (§7), and the
> "notifications never show who wrote" line in §3's draft description. The reasoning for each is in
> [`docs/store/CONFLICTS.md`](../docs/store/CONFLICTS.md).

---

## 1. Before anything: what the app must do for review

Apple rejects messengers most often for these. Server support exists for all of them; the app must expose them:

| Requirement | Guideline | Server | App |
|---|---|---|---|
| Delete account inside the app | 5.1.1(v) | `DELETE /api/me {"confirm":"DELETE"}` | Settings → **Delete account**, a confirmation that names the consequences, then sign out locally and wipe local data. |
| Report a person / messages | 1.2 | `POST /api/reports` | **Report** on profiles, 1:1 chats, group chats and on a long-pressed message (let the user pick up to 20 messages; say they'll be shown to the operator in plain text). |
| Block abusive users | 1.2 | `POST /api/users/{id}/block` (exists) | Block next to Report; offer "Report and block". |
| Agree to terms with zero tolerance before seeing user content | 1.2 | `/legal/terms`, `POST /api/auth/verify {terms_version}`, `POST /api/legal/accept`, `GET /api/legal/version`, `/api/me {terms_current}` | **Done in 8.0 A.** The phone-number step carries an **unticked checkbox** — "I agree to the Terms and Privacy Policy", both words tappable links — and **Continue is disabled until it is ticked**. The tick is never remembered across a sign-out. The version shown is recorded with the code; when the server publishes a new version, `/api/me` reports `terms_current: false` and the app shows a one-screen "We've updated our Terms" with the same checkbox before anything else. |
| Published contact information | 1.2 | `/legal/support` | Link to Support in Settings. |
| Privacy policy link in the app | 5.1.1(i) | `/legal/privacy` | **Settings → Privacy policy / Terms / Support**, one tap from the Settings root (8.0; they were two sheets deep before), and both pages are links in the sign-in checkbox. |
| No requirement to give unnecessary personal data | 5.1.1(ii) | — | **Make the ID-document photo and face check optional** (they only earn the verified badge). A mandatory ID upload is a likely rejection. |
| Suspended accounts | — | 403 `"This account has been suspended."`, socket close 4403 / event `suspended` | Show the message, sign out locally. |
| Built-in server address | 2.1 | permanent `https://hey.<domain>` (DEPLOY.md) | The App Store build must not ask for a server address. |

---

## 2. App Store Connect / developer portal checklist

**Apple Developer Program** (organisation membership if you sell as a company — the seller name shown on the store is
the legal entity; needs a D-U-N-S number).

**Identifiers** (developer.apple.com → Certificates, Identifiers & Profiles → Identifiers → +, App IDs, App):
- Explicit bundle ID **`co.peacehaven.hey`** (must match `project.yml` and the server's `APNS_BUNDLE_ID`).
- Capabilities to tick: **Push Notifications** (covers alert and VoIP pushes). Nothing else is needed for this app:
  CallKit and PushKit need no portal capability.

**Keys**: create an **APNs key** (.p8) — Keys → + → *Apple Push Notifications service (APNs)* → download once, note the
Key ID and your Team ID → give them to the server operator (`APNS_KEY_PATH`, `APNS_KEY_ID`, `APNS_TEAM_ID`;
DEPLOY.md). One key serves sandbox and production.

**Xcode / `project.yml`** (owned by the iOS build):
- Signing & Capabilities: **Push Notifications** (adds the `aps-environment` entitlement — Xcode sets `development`
  for debug and `production` for archives), **Background Modes**: *Voice over IP* and *Audio* (already in
  `UIBackgroundModes`); *Remote notifications* is not needed (alerts only, no silent pushes).
- `ITSAppUsesNonExemptEncryption` — see §6 (export compliance).
- Version **8.0**, build **19** (`project.yml`: `MARKETING_VERSION` / `CURRENT_PROJECT_VERSION`). The build number
  must increase with every upload; `codemagic.yaml` derives it as `$BUILD_NUMBER + 19`, so raise that offset when 8.0
  is superseded.

**App record** (App Store Connect → Apps → + → New App): platform iOS, name (§3), primary language English, bundle ID
`co.peacehaven.hey`, SKU `hey-ios`, user access Full Access.
- **Availability**: CallKit apps are not allowed in the **China mainland** storefront — untick China.
- **Pricing**: Free. No in-app purchases.
- **Account deletion URL** (asked for alongside the privacy policy): `https://hey.your-domain.com/legal/delete-account`
  — a public web page, no sign-in (it is what Google Play requires, and Apple accepts the same page).
- **App Privacy** (§4), **Age Rating** (§5), **URLs** (§7), **Review notes** (§8).

---

## 3. Metadata

**Superseded by [`docs/store/LISTING-COPY.md`](../docs/store/LISTING-COPY.md) §2** — name, subtitle, promotional
text, keywords, description and What's New, each with its limit and measured count, plus a table of every claim and
the file it was checked against. The draft that was here has been removed rather than left to drift.

What changed from that draft, and why:

| Field | Was | Now | Why |
|---|---|---|---|
| Name | `Hey — Private Messenger` (23) | `Hey: Private Messenger` (22) | Same string as the Play listing. An em dash in a store name also reads as a typo on a narrow screen. Fallbacks unchanged: `Hey Private Messenger`, `Hey: Private Chat & Calls` |
| Subtitle | `Encrypted chats and calls` (25) | `Encrypted chat you can check` (28) | The old one described the category; the new one carries the hook and puts *check* into Apple's search index |
| Keywords | 97 bytes, including `encrypted`, `chat`, `communities` | 98 bytes, those three dropped | Apple already indexes name and subtitle, so `encrypted` and `chat` were buying nothing once they moved into the subtitle. Note also that **each keyword must be longer than two characters** |
| Description | — | rewritten | Leads with "Most messengers ask you to trust them. Hey lets you check." States the real limitations (no backups, the voice mask is voice-notes-only on iPhone, English only) in the listing rather than leaving them to be discovered |
| "Notifications that never show who wrote or what they said" | — | "never the text, and not the sender either unless you switch that on" | **The old line was an overclaim.** `AppModel.swift` has `notifyMode` defaulting to `.hidden` with a `.sender` mode that shows the sender's first name, and a call notification carries the caller's name by necessity. One clause makes the sentence true. See `CONFLICTS.md` #7 |

**Category**: primary **Social Networking**; secondary **Productivity** (optional). **Copyright**:
`2026 [Company legal name]` — the real registered entity.

### Screenshots — the size in the old draft was wrong

This section used to say "the 6.9" set (1320 × 2868) is required; App Store Connect scales it for smaller iPhones."
Apple's current
[screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications)
say the required iPhone set is **"At least one screenshot for iPhone with Dynamic Island (medium display)"** —
1206 × 2622 or 1179 × 2556. 1320 × 2868 is in the *large* Dynamic Island class, which the page lists with no
requirement of its own; providing it is only what removes the conditional requirement for the Face ID (large) set
(1284 × 2778 / 1242 × 2688).

**Upload 1320 × 2868 alone and App Store Connect will report a missing required size**, at the moment you thought you
were finished. Produce both: **1320 × 2868 and 1206 × 2622**. Up to 10 per size; `.png`/`.jpg`/`.jpeg`; no alpha
channel.

No iPad set is needed — `project.yml` sets `TARGETED_DEVICE_FAMILY: "1"`, so Hey is iPhone-only.

The eight screens, their order, what each has to communicate and the caption to composite onto it are in
[`docs/store/SCREENSHOTS.md`](../docs/store/SCREENSHOTS.md). **There is no caption field in App Store Connect** —
captions are part of the image. Use the review accounts with invented names; never show real people's data, a real
phone number or a real identity document.

---

## 4. App Privacy ("nutrition label") answers

**Superseded by [`docs/store/DATA-SAFETY.md`](../docs/store/DATA-SAFETY.md) Part 2**, which carries this table
forward unchanged except for one correction, and sets it beside the Play Data safety answers so the two stores stay in
step. The derivation is the same: `server/app/models.py` (`User`, `Attachment`, `Message`, `Envelope`, `Device`,
`Call`, `Report`, `VerifyState`, `AdminAudit`) and `server/app/routers/legal.py` → `/legal/privacy`, not guesswork.

Unchanged and still the headline: **no third-party SDKs, no analytics, no ads, no tracking** → "Do you or your
third-party partners use data for tracking" is **No**. Biometric data (the encrypted face template) is declared under
**Sensitive Info**, and the date of birth, the ID check results and the accepted Terms version under **Other Data**.

### The correction: Audio Data is **Yes**, not No

This section answered **No** to User Content → Audio Data, reasoning that "voice notes and calls are end-to-end
encrypted; calls are never recorded". The claim about calls is right — they go device to device and are never
recorded. The claim about **voice notes** does not follow: a voice note is a recording the user made, it leaves the
device, and the server holds it (as ciphertext) for the life of the chat. That is precisely the test under which this
very section, quite correctly, answers **Yes** to Emails or Text Messages and to Photos or Videos despite both being
end-to-end encrypted. `android/PLAYSTORE.md` already answered Yes to the equivalent Play type. The iOS answer was the
odd one out.

Answer **Yes**, App Functionality, linked, no tracking, and say in the purpose text that calls are never recorded.

**This needs one change outside the store forms:** a `NSPrivacyCollectedDataTypeAudioData` dict must be added to
`Hey/Resources/PrivacyInfo.xcprivacy`, or the manifest inside the binary and the label in App Store Connect will
disagree — which is exactly the mismatch this section calls the most common privacy rejection. **For whoever owns the
iOS build.** `CONFLICTS.md` #3 has the detail.

**Keep three things in step** — a mismatch between them is the most common privacy rejection:
`Hey/Resources/PrivacyInfo.xcprivacy` (the manifest in the binary), the answers in `DATA-SAFETY.md` Part 2, and what
`server/app/routers/legal.py` says on `/legal/privacy`. They are in step on every row **except Audio Data**, above.
Generate the privacy report in Xcode (Organizer ▸ Generate Privacy Report) before each upload and read it against
that table.

---

## 5. Age rating — **16+**

**The questionnaire is answered in
[`docs/store/CONTENT-RATING.md`](../docs/store/CONTENT-RATING.md) Part 2**, alongside Play's IARC questionnaire, with
the implications of unmoderated user-generated content set out first. The answers are unchanged from this section; the
reasoning is kept here because it is the part worth re-reading before clicking.

The 2025 questionnaire rates **4+, 9+, 13+, 16+, 18+** (12+ and 17+ are gone) and the answers are mandatory. In short:
no violence, sexual content, profanity, horror, drugs, gambling, contests or medical content of the app's own;
**Unrestricted Web Access No**, **User-Generated Content Yes**, **Messaging and Chat Yes**, **Social Media No**,
**Advertising No**, **Parental Controls No**, **Age Assurance No**.

**Choose 16+, and do not let the questionnaire talk you into lower.** The server accepts anyone **13 or older** (the
date of birth is required at sign-up and anything under 13 is refused, `server/app/routers/auth.py`) and the Terms and
Privacy Policy say 13 — so the listing must not claim 18+. But Hey lets people find and message strangers (by
request), conversations are end-to-end encrypted so the operator *cannot* moderate content, and there are
disappearing and view-once messages. Those are exactly the capabilities a reviewer weighs, and they sit badly with a
4+, 9+ or 13+ listing. 16+ is the defensible answer.

`CONTENT-RATING.md` adds the one consequence to decide consciously: a 16+ App Store rating with Play's target audience
at 13 and over means a 14-year-old can install Hey on Android and not on an iPhone, while the Terms invite them on
both. That is survivable, common, and still the recommendation — but it is the owner's call to make knowingly.

If the owner would rather list **18+**, or raise the minimum to 16, the minimum age must change in the server too: the
`age < 13` check in `server/app/routers/auth.py`, its message "You must be at least 13 to use Hey", and both pages in
`server/app/routers/legal.py` — which then need a **new dated version** in `LEGAL_VERSIONS` (so every app asks for
consent again) and a matching entry in `PUBLISHED` in `server/tests/test_store_80.py`. The listing, the Terms and the
server must always agree, or it invites a 1.2 / 5.1 rejection.

Google Play's rating is a separate IARC questionnaire — see `android/PLAYSTORE.md` and `CONTENT-RATING.md` Part 1.

Revisit all of this the day a feed, public channels or an in-app browser appear.

---
## 6. Export compliance (encryption)

Hey uses encryption beyond HTTPS: end-to-end message and file encryption with libsodium (X25519, Ed25519,
XChaCha20-Poly1305, BLAKE2b), DTLS-SRTP inside WebRTC for calls, and a salted SHA-256 chain for the app PIN.

In App Store Connect answer: uses encryption **Yes**; uses only standard (non-proprietary) algorithms **Yes**; not
exempt. `project.yml` sets **`ITSAppUsesNonExemptEncryption: true`** on purpose:

- All of the cryptography is standard and published, it protects the users' own messages and calls, and the app is a
  free mass-market consumer product. That is the profile of EAR Category 5 Part 2 **mass market** (5D992.c, License
  Exception ENC §740.17(b)(1)). Since the 2021 EAR changes most such items no longer need a self-classification
  report — confirm it for your case.
- It is **not** the narrow exempt case Apple's `NO` answer means (encryption only for authentication, or only calling
  Apple's own HTTPS/OS crypto): Hey implements end-to-end encryption itself with a bundled library. `NO` would be the
  wrong answer and is the kind of thing that gets found later.
- `YES` makes App Store Connect ask the encryption questions on each upload. Once Apple accepts the documentation it
  issues an `ITSEncryptionExportComplianceCode`: add it to `info.properties` in `project.yml` so uploads stop asking.
- **France** has its own declaration regime for encryption products (ANSSI); either file it or exclude the France
  storefront until it is filed.

This is not legal advice — have it confirmed once by someone who knows export rules, then record the answer here.

---

## 7. URLs

Replace `hey.your-domain.com` with the permanent server address (DEPLOY.md). All of these are served by the Hey
server, need no sign-in, and fill the operator's name / address / email from its `.env` (`LEGAL_COMPANY`,
`LEGAL_ADDRESS`, `CONTACT_EMAIL`, `LEGAL_JURISDICTION`). **Open each one in a browser first**: the 8.0 pages show a
banner naming any `.env` key that is still missing and mark unfilled details as TODO, so nothing silently blank can
be submitted.

- **Privacy Policy URL**: `https://hey.your-domain.com/legal/privacy`
- **Support URL**: `https://hey.your-domain.com/legal/support`
- **Terms of Use (EULA)**: `https://hey.your-domain.com/legal/terms` — put it in the description (as above) and,
  optionally, App Store Connect → App Information → License Agreement → custom EULA. Apple's standard EULA also applies.
- **Account deletion**: `https://hey.your-domain.com/legal/delete-account` — a public page, no sign-in. Google Play
  *requires* a web page; Apple does not, but giving the same URL answers the reviewer's question before they ask it.
- **Marketing URL** (optional): your website.

Each page prints the version string it declares, and that is the same string the app records when the checkbox is
ticked. **Correction: that string is a date, not a release letter.** `LEGAL_VERSIONS` in
`LEGAL_VERSIONS` in `server/app/routers/legal.py` holds a pair of **dates** — it read `2026-12-16` while this was
written and had moved to `2026-12-18` an hour later, because the legal pages are being edited. **Read the current one
off the server** (`GET /api/legal/version` returns exactly those two strings, and `server/tests/test_store_80.py` pins
the app's recorded `terms_accepted_version` to it) rather than copying a date out of a document. The durable point is
only that it is a date: do not write "8.0 A" in a store form or a support reply.

If the wording of a page is changed it needs a **new dated version** there and a matching entry in `PUBLISHED` in
`tests/test_store_80.py`, or that test fails on purpose — `page_digest()` hashes the page body so a version can never
drift away from the wording it was published with. A new version also makes `GET /api/me` report
`terms_current: false` for every existing account, which puts the "We've updated our Terms" screen in front of
everyone. Before launch that inconveniences nobody, which is why
[`docs/store/CONFLICTS.md`](../docs/store/CONFLICTS.md) #1 argues for fixing the policy's location sentence now rather
than later.

---

## 8. Review notes (App Store Connect → App Review Information)

**The notes to paste are in [`docs/store/REVIEW-NOTES.md`](../docs/store/REVIEW-NOTES.md) §2**, written out in full
and extended in two ways the draft here did not cover.

Sign-in required: **Yes**. Put Account 1 in the user name / password fields (number / code) and the rest in Notes. The
server must have `REVIEW_PHONE`, `REVIEW_CODE`, `REVIEW_PHONE_2`, `REVIEW_CODE_2` set (`docs/DEPLOY.md`) — these
numbers always accept their fixed code and never get an SMS, even with `DEMO_OTP=false`
(`settings.review_accounts()` in `server/app/config.py`).

**The numbers printed in the old draft here (`+1 000 000 0001` / `246810`) are placeholders, and
`android/PLAYSTORE.md` drafted a different pair again (`+91 90000 0000X`).** Use **one** pair across both stores.
`REVIEW-NOTES.md` §0 settles it on `+1 000 000 0001` / `+1 000 000 0002`: `normalise_phone()` in
`server/app/security.py` accepts any 8–15 digits, so they validate, and unlike the `+91` pair they cannot belong to a
real person — which is what `server/app/config.py`'s own comment asks for. Two different "demo account" numbers in two
open documents is how a reviewer ends up with credentials that were never created on the server.

### What `REVIEW-NOTES.md` adds

1. **A much longer explanation of why Hey asks for a government ID**, written for a reviewer who has ten seconds and
   a 5.1.1(ii) rejection button. It leads with "the entire function of it is a badge", then the three things that turn
   the rejection around: nothing is gated behind it, it is not a third-party KYC vendor integration (the models run on
   the Hey server — `docs/VERIFICATION.md` §2), and the retention is specific and short (`REVIEW_DAYS = 7` in
   `server/app/verify/store.py`, with a sweeper that enforces it). There is no character limit on review notes, and
   the alternative to those 300 words is a week in Resolution Center.
2. **Exactly how to reach the verification flow** without photographing a real document — Settings → Verification on
   either demo account, or a fresh account where both onboarding steps offer "Verify later".

It also carries forward, unchanged, everything the draft here had: the sign-in steps including the Terms checkbox that
keeps Continue disabled, how to test messages and calls with one device or two, where Report / Block / Delete account
are, and the privacy paragraph.

### Still true, and still the thing most often skipped

Before every submission: sign in with both review accounts, check that their profiles look clean (name, username,
photo), that they are connected to each other, and that the second device is signed in if the notes promise it. Keep
the review accounts free of real people's data.

One caution the draft did not carry: the notes commit to reviewing reports **within 24 hours**. That is what guideline
1.2 effectively expects, and nothing in the server enforces it — `python -m app.tools.reports` has to be run by a
person. Keep the sentence, then actually check reports daily (§9, step 8). If the owner knows they cannot, change the
number before submitting rather than after the first complaint.

---
## 9. Submission sequence

1. **Server live** on its permanent HTTPS address with production settings (`DEMO_OTP=false`, SMS, APNs key, review
   accounts, legal details) — `/api/health` shows `"push": true`.
2. **App build** points at that address (`HEY_SERVER_URL`, §11.1); version **8.0**, build **19** or higher. Archive in
   Xcode (Any iOS Device) → Distribute → App Store Connect → Upload, or run the Codemagic **TestFlight** workflow,
   which refuses to build without the address. Answer export compliance (§6).
3. **TestFlight — internal testing** (your team, up to 100 people, no Apple review): install from TestFlight on two
   iPhones. Test: sign-in with a real number (SMS arrives), review-account sign-in, messages both ways, a push while the
   app is closed (alert says only "New message", badge counts chats, tapping opens the right chat via
   `GET /api/push/threads`), an incoming call with Hey closed (CallKit rings; caller hangs up → ringing stops),
   the Terms checkbox blocking Continue until it is ticked, report + `python -m app.tools.reports list` on the
   server, block, delete account, links to the legal pages.
   TestFlight builds use the **production** APNs environment — register with `"sandbox": false`.
4. **TestFlight — external testing**: add a group of outside testers; the first build goes through **Beta App Review**
   (usually about a day) — it needs the same review notes and demo accounts, so it is a useful dress rehearsal.
   Fix what testers find; new builds of the same version usually don't need another beta review.
5. **Store listing**: metadata (§3), screenshots, App Privacy (§4 — biometric data and date of birth are both
   declared), age rating 16+ (§5), URLs including the account-deletion page (§7), review notes (§8), availability
   without China mainland, price Free.
6. **Submit for review**: choose the build → Add for Review → Submit. Pick **manual release** (or phased release over
   7 days) so you control the launch moment. Keep the second review device online during review if the notes say so.
7. **If rejected**: answer in Resolution Center; most fixes for messengers are about §1. Server-side changes don't need
   a new build; app changes do.
8. **After launch**: check reports daily, watch push errors in the server log, keep backups running (DEPLOY.md).


---

## 10. iOS build: media, calls, push (added by the media/calls build)

**Capabilities in `project.yml`**: Push Notifications (`aps-environment`, generated `Hey/Hey.entitlements`),
`UIBackgroundModes` = audio, voip, remote-notification (the brief asked for remote-notification; if App Review asks
why, it's only for notification handling — remove it if they object, nothing depends on silent pushes).
CallKit needs no entitlement. **Exclude the China mainland storefront** (MIIT does not allow CallKit there; Hey uses
CallKit for every call, including VoIP pushes, which iOS requires to be reported to CallKit).

**Purpose strings** (Info.plist): camera (calls, photos, QR, room check, identity verification — face check and ID
photos checked by the Hey server, then deleted), microphone (calls,
voice notes), photo library add (Save Image from the share sheet), location when in use (place locks, on device),
Face ID. Photos are picked with `PhotosPicker` (no library permission needed).

**Privacy manifest** `Hey/Resources/PrivacyInfo.xcprivacy`: no tracking; collected types match §4 (phone number,
name, photos or videos, emails or text messages, other user content, user ID, device ID, other usage data — all
linked, app functionality, none for tracking; 6.0 adds sensitive info = the encrypted biometric face template, and
other data = the ID check results, the date of birth and the accepted Terms version). Required-reason APIs: UserDefaults `CA92.1`, file timestamps
`C617.1`, system boot time `35F9.1` (WebRTC / timers measure elapsed time). The WebRTC binary ships; the view-once
room check uses Vision and a bundled Core ML model, no third-party runtime (ONNX Runtime was removed in 6.0.3) —
inside the app; neither is on Apple's list of SDKs that must bring their own manifest — check the upload's privacy
report in Xcode (Organizer ▸ Generate Privacy Report) before submitting.

**Things App Review will see**
- Face check and ID check (6.0: run on the Hey server; Apple Vision on the phone only guides the camera) are
  **optional**: both onboarding steps have "Verify later"; a consent sheet comes before the first face photo.
- View-once photos: the front camera runs while one is open (room check, on device, nothing recorded) — explained
  on screen. 7.3: the photo shows only while the room is light enough, the viewer's own face is in view and no other
  camera is pointed at the screen; any of those failing destroys the photo at once. A screenshot destroys it too, and
  the sender is told either way. The checks run on Vision and a bundled Core ML model (no network, nothing uploaded,
  nothing recorded). The person looking at the photo cannot switch the checks off — they protect the sender — so if
  the camera permission is off the only choice offered is "Open without the room check", which tells the sender; and
  a phone that cannot run the checks at all does not show the photo.
- Calls: CallKit UI, no Recents entries; caller name shown only in "Sender" notification mode, otherwise "Hey call".
- Voice mask: voice notes only on iPhone; the call screen says calls carry the real voice.

**App icon / launch**: generated from the brand mark (Ink, white "hey" in Bricolage Grotesque Bold, brass dot) at
every iPhone size + 1024 marketing (`AppIcon.appiconset`), launch screen = `LaunchInk` + `LaunchMark`.

### Export compliance — iOS build note (extends §6)

`ITSAppUsesNonExemptEncryption` is set to **YES** in `project.yml` on purpose, pending the owner's decision:
- All cryptography is standard and published (libsodium: X25519, Ed25519, XChaCha20-Poly1305, BLAKE2b; TLS via iOS;
  DTLS-SRTP in WebRTC), used to protect the users' own messages and calls, in a free mass-market consumer app. That
  is the profile of EAR Category 5 Part 2 **mass-market** (5D992.c, License Exception ENC §740.17(b)(1)). Since the
  2021 EAR changes, most such items no longer need a self-classification report — confirm for your case.
- It is **not** the narrow "exempt" case Apple's `NO` answer means (encryption only for authentication, or only
  calling Apple's HTTPS/OS crypto): Hey implements end-to-end encryption itself with a bundled library. So `NO` is
  likely wrong; `YES` makes App Store Connect ask the encryption questions on upload — answer "standard algorithms",
  mass market, and upload whatever documentation it asks for (Apple may ask for the US classification and, for the
  **France** storefront, the French encryption declaration/ANSSI paperwork — or exclude France until it's filed).
- Once Apple accepts the documentation it issues an `ITSEncryptionExportComplianceCode`; add it to the Info.plist
  (in `project.yml`) so uploads stop asking. This note is not legal advice; have it confirmed once.

---

## 11. What the owner must do before the first upload (8.0)

Nothing in this file is finished until these are done. None of them is code — they are decisions, accounts and
secrets that only the owner has.

> **For the order to do these in alongside the Android side, the server, the legal pages and the listing itself, see
> [`docs/store/PRE-SUBMIT.md`](../docs/store/PRE-SUBMIT.md).** It sequences both stores into four phases and marks
> what must be true before Submit. Two notes from it that belong here: item 5 below (**Apple Developer Program
> membership, with a D-U-N-S number for an organisation**) has the longest lead time of anything in the entire launch
> and should be started first, and item 9 (**a lawyer reading the privacy policy and the biometric consent text**)
> blocks the country list rather than the upload, so it can run in parallel with everything else.

**Must be done, or the build is rejected / unusable**

1. **Set `HEY_SERVER_URL`.** `project.yml` ships it empty. A TestFlight or App Store build with no built-in address
   opens on the "Server address" step, which a reviewer cannot fill in. Set it as an environment variable in
   Codemagic (Teams/Personal settings ▸ Environment variables) to the permanent `https://hey.<domain>` address;
   `codemagic.yaml` now **fails the build** if it is missing or not `https://`, writes it into `project.yml` before
   `xcodegen`, and checks it landed in the generated project.
2. **Put the server live on that permanent address** with production settings (`DEMO_OTP=false`, real SMS, the APNs
   key, `VERIFY_KEY`, `ADMIN_PASSWORD`) — `GET /api/health` must show `"push": true`.
3. **Fill the legal `.env` keys**: `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL`, `LEGAL_JURISDICTION`,
   `LEGAL_UPDATED`, `BACKUP_DAYS`. Then open `/legal/privacy`, `/legal/terms`, `/legal/support` and
   `/legal/delete-account` in a browser and confirm **no TODO banner and no TODO markers remain**.
4. **Create both review accounts** on the live server: `REVIEW_PHONE`, `REVIEW_CODE`, `REVIEW_PHONE_2`,
   `REVIEW_CODE_2`. Sign in as each, give them clean names, usernames and photos, connect them to each other, and
   put the real numbers and codes into §8 (the ones printed there are placeholders).
5. **Apple Developer Program membership** (organisation, with a D-U-N-S number, if the seller is a company), the
   explicit App ID `co.peacehaven.hey` with Push Notifications, and the APNs `.p8` key handed to the server
   (`APNS_KEY_PATH`, `APNS_KEY_ID`, `APNS_TEAM_ID`). Set `DEVELOPMENT_TEAM` in Xcode or let Codemagic's signing do it.
6. **Untick the China mainland storefront** in Availability. CallKit is not permitted there and Hey reports every
   call, including VoIP pushes, to CallKit.
7. **Answer export compliance** (§6) and decide about the France storefront.
8. **Decide the age rating: 16+** (§5) and keep the listing, the Terms and the server's 13+ minimum consistent.

**Should be decided before submitting**

9. **Check the legal pages against a lawyer** for the countries you launch in. The server's pages are a careful
   description of what the product actually does, written by engineers — biometric data and an ID check attract
   specific consent rules (GDPR Art. 9, India's DPDP Act, BIPA-style state laws in the US).
10. **Screenshots** — **two** sets, **1320 × 2868 and 1206 × 2622** (§3: the required set is the Dynamic Island
    *medium* one, not the 6.9" set, and this item used to say otherwise). Taken with the review accounts and invented
    names, with the captions composited in — App Store Connect has no caption field. Never real people's data, a real
    phone number or a real identity document. Plan in `docs/store/SCREENSHOTS.md`.
11. **Copyright line and the seller name** in the listing: `2026 [Company legal name]` must be the real entity.
12. **Decide about the `remote-notification` background mode.** Nothing in Hey depends on silent pushes; it is in
    `UIBackgroundModes` only for notification handling. If App Review asks why, the honest answer is to remove it.
13. **Run the two review accounts through the whole flow on a real device** once the build is on TestFlight: the
    Terms checkbox, a message both ways, a push with the app closed, an incoming call with the app closed, Report,
    Block, Delete account, and every link in Settings.
