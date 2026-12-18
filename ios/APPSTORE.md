# Hey for iPhone — App Store submission guide

For **Hey 8.0 (build 19)** against **Hey server 8.0.0**. Written with the server side of the launch
(`hey-server/DEPLOY.md`, `hey-server/WEB-API.md`, `hey-server/app/routers/legal.py`, `prod/VERIFY-CONTRACT.md`
§§7.1–7.3 and "8.0 — store readiness"). Sections are meant to be extended: add yours below rather than rewriting
these.

> **Read §11 first** — what the owner must still do by hand before the first upload. Nothing in §§1–10 is finished
> until those are done.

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

## 3. Metadata draft

- **Name** (≤ 30): `Hey — Private Messenger` (23). Check availability when creating the record; fallbacks:
  `Hey Private Messenger`, `Hey: Private Chat & Calls`.
- **Subtitle** (≤ 30): `Encrypted chats and calls` (25).
- **Category**: primary **Social Networking**; secondary **Productivity** (optional).
- **Keywords** (≤ 100 bytes, comma-separated, no spaces, don't repeat words from the name):
  `encrypted,secure,chat,messaging,calls,video,disappearing,privacy,groups,e2ee,verified,communities` (97).
- **Promotional text** (≤ 170): `Messages only the people in the chat can read. Disappearing messages, view-once photos,
  verified profiles and an emergency wipe — on your own private server.`
- **Description**:

```
Hey is a private messenger for people who want their conversations to stay theirs.

END-TO-END ENCRYPTED
Every message, photo, file, voice note and video is locked on your phone and opened only on the devices of the people in the chat. The Hey server stores sealed envelopes it cannot read.

YOU DECIDE WHO REACHES YOU
People connect by request or with your private invite code. For every contact you choose what they may send you and whether they may call. Block or report anyone in two taps.

PRIVATE BY DESIGN
• Disappearing messages, from 5 minutes to 7 days
• View-once photos
• Scheduled messages
• Notifications that never show who wrote or what they said
• Lock chats with Face ID, a PIN or a place
• Emergency wipe: if you stop using Hey for the days you choose, your chats are deleted everywhere

CALLS
Encrypted voice and video calls, straight from device to device, with the iPhone call screen.

GROUPS AND COMMUNITIES
Groups, communities of groups, announcements, pinned messages and a playful Fun Room.

VERIFIED PEOPLE
Optional face check and ID verification earn a verified badge, so you know who you're talking to.

No ads. No tracking. Your data is never sold.

Terms: https://hey.your-domain.com/legal/terms
Privacy: https://hey.your-domain.com/legal/privacy
```

- **What's New** (first release): `Hey is now on iPhone.`
- **Screenshots**: iPhone only (`TARGETED_DEVICE_FAMILY = 1`) → the 6.9" set (1320 × 2868) is required; App Store
  Connect scales it for smaller iPhones. Use the review accounts with invented names; never show real people's data.
- **Copyright**: `2026 [Company legal name]`.

---

## 4. App Privacy ("nutrition label") answers

Derived from what the Hey server actually stores — `hey-server/app/models.py` (`User`, `Attachment`, `Message`,
`Envelope`, `Device`, `Call`, `Report`, `VerifyState`, `AdminAudit`) and the page that describes it,
`hey-server/app/routers/legal.py` → `/legal/privacy` — not from guesswork. Hey has **no third-party SDKs, no
analytics, no ads, no tracking**: answer **"No"** to "Do you or your third-party partners use data for tracking".
Unless a row says otherwise, every type is **App Functionality** only, **Linked to the user: Yes**, **Used for
tracking: No**.

**New since this file was last touched: date of birth (7.1) and biometric data (6.0 face template).** Both are
declared below. Do not submit the old answers.

| Category → type | Collect? | Why (what the server row actually holds) |
|---|---|---|
| Contact Info → **Phone Number** | Yes | `User.phone`. Account sign-in; also sent to the SMS provider. Never shown to other users and not searchable. |
| Contact Info → **Name** | Yes | `User.name` (profile, visible to other users) and `VerifyState.name_on_id` — the name read from the ID in the optional check, stored and compared with the profile name, never shown to others. |
| Contact Info → Email, Physical Address, Other Contact Info | No | Never asked for. |
| Health & Fitness, Financial Info | No | — |
| Location → Precise / Coarse | **No** | The place lock is evaluated on the phone and the coordinates are written only to this phone's Keychain (`PlaceLockStore`); nothing is sent (`NSLocationWhenInUseUsageDescription` says so). The profile "location" is free text → *Other User Content*. |
| **Sensitive Info** | **Yes** | **Biometric data.** The optional face check computes a **face template** from a few camera frames and stores it encrypted on the Hey server (`VerifyState.face_template`, sealed with `VERIFY_KEY`). Kept to re-check that it is still the same person (a new phone, a chat that asks for a face check) and to notice one face opening several verified accounts; deleted with the account, or on request. Collected **only after the in-app biometric consent** (`VerifyState.consent_version` + `consented_at`), which is separate from and additional to the Terms checkbox. Purpose: App Functionality (account verification, preventing impersonation and fraud). Linked: Yes. Tracking: No. |
| Contacts | No | The address book is never read. |
| User Content → **Photos or Videos** | Yes | The profile photo and group photos are stored readable (`Attachment.purpose = avatar | group`). The optional checks upload **face frames and ID photos**, which are checked and deleted as soon as the check answers — except ID photos sent to manual review, kept **encrypted for at most 7 days** (`VerifyState.review_blob` / `review_until`). Photos and videos sent in chats are end-to-end encrypted and the operator cannot open them. |
| User Content → **Emails or Text Messages** | Yes | Message *contents* are end-to-end encrypted (`Message.text` is always NULL; only `Envelope` ciphertext is stored) and the operator cannot read them — but Apple's definition includes **sender and recipients**, which the server must know to deliver, and **reports** (`Report.messages`) carry the message text the reporter chose to disclose. Purposes: App Functionality **and Other Purposes (safety / moderation)**. |
| User Content → **Other User Content** | Yes | `User.headline / bio / company / title / location / website`, group names and descriptions (not end-to-end encrypted), `Report.note`. |
| User Content → Audio Data | No | Voice notes and calls are end-to-end encrypted; calls are never recorded. |
| User Content → Customer Support | No | Support is by email, outside the app. (Yes the day an in-app support form appears.) |
| User Content → Gameplay Content, Other | No | — |
| Browsing History, Search History | No | Not recorded. "Reveal real destination" asks the user's own server to follow one link and keeps nothing. |
| Identifiers → **User ID** | Yes | `User.id`, `User.username`, `User.alias_code` (the invite code). |
| Identifiers → **Device ID** | Yes | `Device.id` and the Apple push tokens (`Device.push_token`, `Device.voip_token`), stored per device so notifications can be sent. |
| Purchases, Financial Info | No | Free, no in-app purchases. |
| Usage Data → **Other Usage Data** | Yes | `User.last_seen`, `User.last_sent_at` (the emergency-wipe clock), the call log (`Call`: who/when/answered/ended/how it ended), read and opened markers (`Message.read_at`, `opened_at`), `Device.last_seen`. |
| Usage Data → Product Interaction, Advertising Data | No | Nothing recorded. |
| Diagnostics (crash, performance, other) | No | No crash or performance reporting of any kind. (Revisit the day a crash SDK is added.) |
| **Other Data** | **Yes** | Two things, both App Functionality, linked, no tracking: <br>• **Date of birth** — `User.dob`, entered on the profile and **required** since 7.1/7.3 E. Apple has no "date of birth" type, so it belongs here. Private: the server returns it only to the person themselves (`MeOut`), never on a profile, in search or to contacts. Used to refuse under-13 accounts and, if an ID is verified, to compare with the date of birth on the document (only the verdict, `VerifyState.dob_result`, is kept — never the date read from the ID). <br>• **ID check results** — `VerifyState`: document type, issuing country, expiry and expiry state, the name/face/DOB verdicts and their scores, MRZ/Aadhaar checksums, timestamps, at most the **last four characters** of the document number, and a **keyed fingerprint** of the document number (HMAC, so the same document is recognised on a second account but the number cannot be recovered). The full document number, the Aadhaar number and the date of birth read from the ID are **never stored**. <br>• The accepted Terms version and when (`User.terms_accepted_version` / `terms_accepted_at`, 8.0 A) also sits here — a consent record, not a profile attribute. |
| Surroundings, Body, Other Diagnostic Data | No | The view-once room check runs entirely on the phone (Vision + a bundled Core ML model). No frame leaves the device and nothing is recorded. |

Apple's definition: data is "collected" when it leaves the device in a way the developer can access for longer than
needed to serve the request; data processed only on device is not collected
([App privacy details](https://developer.apple.com/support/app-privacy-on-the-app-store)). Declaring the delivery
metadata, the reports and the verification data conservatively is safer than a label App Review finds incomplete.

**Keep three things in step** — a mismatch between them is the most common privacy rejection:
`Hey/Resources/PrivacyInfo.xcprivacy` (the manifest in the binary), the answers above, and what
`hey-server/app/routers/legal.py` says on `/legal/privacy`. Generate the privacy report in Xcode (Organizer ▸
Generate Privacy Report) before each upload and read it against this table.

---

## 5. Age rating — **16+**

The 2025 questionnaire rates **4+, 9+, 13+, 16+, 18+** (12+ and 17+ are gone) and the answers are mandatory. Honest
answers for Hey:

- Violence, sexual content, profanity, horror, drugs, gambling, contests, medical: **None**. The app ships no such
  content of its own; what users send is covered by the capability questions below.
- **Unrestricted Web Access: No** — links open in Safari, outside the app; there is no in-app browser.
- **User-Generated Content: Yes** — profiles, photos, group names and descriptions are visible to other signed-in
  users through search.
- **Messaging and Chat: Yes** — direct and group messages, voice and video calls.
- **Social Media: No** — no feed, no likes, no shares, no amplification.
- **Advertising: No.** **Parental Controls: No.** **Age Assurance: No** — the ID check compares the date of birth on
  the document with the profile; it is not used to establish age for rating purposes.

**Choose 16+, and do not let the questionnaire talk you into lower.** The server accepts anyone **13 or older** (the
date of birth is required at sign-up and anything under 13 is refused, `app/routers/auth.py`), and the Terms and
Privacy Policy say 13 — so the listing must not claim 18+. But Hey lets people find and message strangers (by
request), conversations are end-to-end encrypted so the operator *cannot* moderate content, and there are
disappearing and view-once messages. Those are exactly the capabilities a reviewer weighs, and they sit badly with a
4+, 9+ or 13+ listing. 16+ is the defensible answer.

If the owner would rather list **18+**, the minimum age must be raised in the server too: the `age < 13` check in
`app/routers/auth.py`, the message "You must be at least 13 to use Hey", and both pages in `app/routers/legal.py`
(which then needs a **new dated version** in `LEGAL_VERSIONS`, so every app asks for consent again). The listing, the
Terms and the server must always agree, or it invites a 1.2 / 5.1 rejection.

Google Play's rating is a separate IARC questionnaire — answer it the same way (see `hey-app3/PLAYSTORE.md`).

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

Each page prints the version string it declares (8.0 A, `LEGAL_VERSIONS` in `app/routers/legal.py`); that is the same
string the app records when the checkbox is ticked. If the wording of a page is changed, it needs a **new dated
version** there, or `tests/test_store_80.py` on the server fails on purpose.

---

## 8. Review notes (App Store Connect → App Review Information)

Sign-in required: **Yes**. Demo account: put Account 1 in the user name / password fields (number / code), and the
rest in Notes. The server must have `REVIEW_PHONE`, `REVIEW_CODE`, `REVIEW_PHONE_2`, `REVIEW_CODE_2` set
(DEPLOY.md) — these numbers always accept their fixed code and never get an SMS, even with `DEMO_OTP=false`.

```
Hey is an end-to-end encrypted messenger. Sign in with a phone number and a 6-digit code.

DEMO ACCOUNTS (no SMS is sent to these numbers; the code is fixed)
  Account 1: phone +1 000 000 0001   code 246810   ("Review One")
  Account 2: phone +1 000 000 0002   code 246810   ("Review Two")

HOW TO SIGN IN
1. The app opens on "Log in or Create account" — tap "Log in" (both accounts already exist).
2. Choose country +1 and type 0000000001.
3. TICK the checkbox "I agree to the Terms and Privacy Policy" — Continue stays disabled until it is ticked.
   Both words are links to our Terms and Privacy Policy, which are also the URLs in this listing.
4. Tap Continue, then enter 246810.
The two accounts are already connected to each other, so you can message and call straight away.

IDENTITY VERIFICATION IS OPTIONAL — PLEASE DO NOT GET STUCK ON IT
Hey offers a face check and an ID-document check. They are OPTIONAL and only add a verified badge; they are never
required to use the app (App Store 5.1.1(ii)).
  • Both accounts above are ALREADY past them, so a reviewer signing in with them goes straight to the chats.
  • If you create a fresh account to see the flow: after the profile step the face check appears with a
    "Verify later" button, and so does the ID check. Tapping "Verify later" on either one goes straight into the
    app with no badge. Settings > Verification offers the checks again at any time.
  • Before the first face photo the app asks for separate biometric consent (what is collected, that the photos are
    deleted after the check, that an encrypted face template is kept, and that it is deleted with the account).
    Agreeing to the Terms does NOT imply that consent.
  • Both checks run on our own server with self-hosted models. No third party receives the photos.

TO TEST MESSAGES AND CALLS
• With two devices: sign in with Account 1 on one and Account 2 on the other. Send messages, photos and voice notes;
  start a voice or video call — the other iPhone rings through the system call screen, also when Hey is closed.
• With one device: sign in with Account 1. Account 2 is signed in on our test iPhone, which we keep online during
  [hours, time zone]; it replies to messages and you can call it.
• Notifications say only "Hey — New message" by design: Hey never shows who wrote or what they said.

WHERE TO FIND
• Report a person or messages: open a chat or a profile > ... > Report (long-press a message to include it).
• Block: same menu > Block. "Report and block" does both.
• Delete account: Settings > Delete account (in the app, immediate and permanent). There is also a public web page
  explaining it: https://hey.your-domain.com/legal/delete-account
• Terms and Privacy Policy: in the sign-in checkbox, and in Settings > Privacy policy / Terms / Support.
• Our Terms carry zero tolerance for objectionable content and abusive users. Reports are reviewed within 24 hours
  and offending accounts are suspended; a suspended account is signed out and told so.

PRIVACY
Messages, photos, files and voice notes are end-to-end encrypted; our server stores only sealed envelopes it cannot
read. Location (for "lock a chat to a place") never leaves the phone. The view-once room check runs on the phone
with Apple Vision and a bundled Core ML model — nothing is uploaded and nothing is recorded.
Privacy policy: https://hey.your-domain.com/legal/privacy

Contact during review: [name], [phone], [email]
```

Before every submission: sign in with both review accounts, check that their profiles look clean (name, username,
photo), that they are connected, and that the second device is signed in if the notes promise it. Keep the review
accounts free of real people's data.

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
10. **Screenshots** — the 6.9" set (1320 × 2868), taken with the review accounts and invented names. Never real
    people's data.
11. **Copyright line and the seller name** in the listing: `2026 [Company legal name]` must be the real entity.
12. **Decide about the `remote-notification` background mode.** Nothing in Hey depends on silent pushes; it is in
    `UIBackgroundModes` only for notification handling. If App Review asks why, the honest answer is to remove it.
13. **Run the two review accounts through the whole flow on a real device** once the build is on TestFlight: the
    Terms checkbox, a message both ways, a push with the app closed, an incoming call with the app closed, Report,
    Block, Delete account, and every link in Settings.
