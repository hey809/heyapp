# Data safety and privacy labels — answered

Play's **Data safety** form and Apple's **App Privacy** label, question by question, with the answer, the reason, and
the file that proves it.

> **Re-checked against the code on 20 Dec 2026 (night 2) — read this box first.** Two things changed since this
> pack was written, and one answer now depends on a build decision:
>
> 1. **The Android app now contains Firebase Cloud Messaging** (`firebase-messaging` through the Firebase BoM,
>    `android/app/build.gradle.kts:193-194`; `notify/HeyPush.kt`, `notify/HeyMessagingService.kt`). It is
>    **switched on only when the build has the four `hey.firebase.*` values**; without them Firebase is never
>    initialised (`FirebaseInitProvider` is removed in the manifest). So the Play answers below come in two
>    versions — **"Firebase off"** and **"Firebase on"** — and you must fill the form for the bundle you actually
>    upload. See "Device or other IDs" and "App info and performance" below. iOS is not affected: it uses APNs
>    directly, with no SDK.
> 2. **Before you upload a Firebase-on bundle, the privacy policy must change.** `/legal/privacy` (version
>    2026-12-18) still says *"the current Android app does not use it yet, so an Android phone's details are not
>    sent to Google for notifications"*, and `/legal/support` says Android can only notify while the app is running.
>    Both become false the moment a Firebase-on build ships. That is the server owner's file; the request is in
>    [`CONFLICTS.md`](CONFLICTS.md) #9 and [`../trust/CLAIMS-CHECK.md`](../trust/CLAIMS-CHECK.md).
> 3. Resolved since writing: the location sentence in the policy (CONFLICTS #1) and the Audio Data row in
>    `PrivacyInfo.xcprivacy` (CONFLICTS #3) are both fixed in the code.

**A false Data safety answer gets an app removed, not warned.** Google compares the form with the app's behaviour and
with the privacy policy. So: every answer below was checked against `server/app/models.py`,
`server/app/routers/legal.py` (the policy the listing links to), `android/app/src/main/AndroidManifest.xml`,
`android/app/build.gradle.kts` and `ios/Hey/Resources/PrivacyInfo.xcprivacy`. Where those sources disagree with each
other, it is recorded in [`CONFLICTS.md`](CONFLICTS.md) rather than smoothed over — **read that file before you fill
either form in.**

Two definitions do all the work, and they are not the same:

- **Play: "collected"** = transmitted off the user's device. **"shared"** = transferred to a third party. Processing
  that happens only on the phone is neither.
- **Apple: "collected"** = data that leaves the device in a form the developer can access for longer than is needed to
  serve the request. Data processed only on device is not collected.

That is why some rows below differ between the two stores on purpose. Do not "fix" them to match.

---

# Part 1 — Google Play Data safety

## Overview questions

| Question | Answer | Why |
|---|---|---|
| Does your app collect or share any of the required user data types? | **Yes** | a phone number alone would make it Yes |
| Is all of the user data collected by your app encrypted in transit? | **Yes** | see below — this is true of the transport, not only of the messages |
| Do you provide a way for users to request that their data be deleted? | **Yes** | in-app: ⋮ menu → Settings → Delete account, immediate and permanent (`DELETE /api/me` with `{"confirm":"DELETE"}`; both apps ask you to type DELETE and your app PIN — Android `ui/screens/Profile.kt` `DeleteAccountDialog` (changed 20 Dec), iPhone, `ios/Hey/UI/Screens/Settings/SettingsScreens.swift:178`). Also a public web page |
| Does your app have a data-deletion URL? | **Yes** | `https://hey.your-domain.com/legal/delete-account`. Play requires a **web page**, not only an in-app button. The route exists in `server/app/routers/legal.py` (`@router.get("/delete-account")`) — confirm it loads on the live host before you submit |

### "Encrypted in transit — Yes" rests on one attribute

`android/app/src/main/res/xml/network_security_config.xml` sets `cleartextTrafficPermitted="false"` with
`<certificates src="system" />`, so a release build can open only an https connection, and only against the system
trust store. On top of that, messages, photos, files and voice notes are end-to-end encrypted before they reach the
transport at all.

**The honest answer flips to No if that attribute is ever `"true"`.** The file's own comment says so, and
`android/PLAYSTORE.md` says so. Debug builds override it (`app/src/debug/res/xml/…`) and that is fine — debug builds
are not uploaded. If you ever flip the release one to demo against a laptop, flip it back **before** you build the
bundle you upload.

iOS needs no equivalent answer: App Transport Security is at its default, which is HTTPS-only, and `ios/project.yml`
adds no exception (`ios/APPSTORE.md` §10).

## Data types, one by one

### Personal info

| Type | Collected | Shared | Required / optional | Purposes | Why |
|---|---|---|---|---|---|
| **Name** | Yes | No | Required | App functionality, Account management | `User.name`, shown on your profile to other signed-in users |
| **Phone number** | Yes | No | Required | Account management | `User.phone`. Sign-in code only. Never shown to other users and not searchable (`models.py`: "never shown to others"). It does reach the SMS provider — that is a service provider, not a third-party transfer; the policy names it |
| **Email address** | No | — | — | — | The app has no email field anywhere |
| **User IDs** | Yes | No | Required | App functionality | `User.id`, `User.username`, `User.alias_code` (the invite code) |
| **Address** | No | — | — | — | Never asked for |
| **Race and ethnicity, Political or religious beliefs, Sexual orientation** | No | — | — | — | Never asked for |
| **Other info** | Yes | No | Partly optional | App functionality, Account management, **Fraud prevention and security** | Three different things: **date of birth** (`User.dob` — required, used for the 13+ refusal and the ID comparison, returned only to the person themselves); the **optional free-text profile** (`headline`, `bio`, `company`, `title`, `location`, `website`); and the **optional verification data** — the encrypted face template and the ID check result. See the description box below |

### Contacts — **No**, and say so out loud

Hey holds no `READ_CONTACTS` permission (checked: it is not in `android/app/src/main/AndroidManifest.xml`) and never
reads the phone's address book. You connect by sharing a code or scanning a QR. This is worth stating in the form's
free text as well as in the listing — it is one of the few things in the Data safety section that is a genuine
differentiator rather than a disclosure.

### Messages

| Type | Collected | Shared | Required | Purposes | Why |
|---|---|---|---|---|---|
| **Other in-app messages** | Yes | No | Required | App functionality | Stored only as sealed envelopes the server cannot open: `Message.text` is "always NULL since v5", content lives in `Envelope.ciphertext`, one row per recipient device. Declared Yes anyway, because the ciphertext and the delivery metadata do leave the device |
| **Emails** | No | — | — | — | — |
| **SMS or MMS** | No | — | — | — | Hey never reads or sends SMS from the app; the sign-in code arrives as an ordinary SMS the person reads themselves |

### Photos and videos

| Type | Collected | Shared | Required | Purposes | Why |
|---|---|---|---|---|---|
| **Photos** | Yes | No | Required | App functionality | **Two different things, and the difference matters.** Chat photos are encrypted blobs the server cannot open. Your **profile photo and group photos are stored in a form the server can read** (`Attachment.purpose` = `avatar` \| `group`) because other users have to see them — you control who with Settings → Privacy → Profile photo. The optional ID check also uploads photos of your face and ID, deleted as soon as the check answers (ID photos under manual review: encrypted, at most 7 days — `REVIEW_DAYS = 7` in `server/app/verify/store.py`) |
| **Videos** | Yes | No | Required | App functionality | Encrypted blobs only |

### Audio

| Type | Collected | Shared | Required | Purposes | Why |
|---|---|---|---|---|---|
| **Voice or sound recordings** | **Yes** | No | Required | App functionality | Voice notes, as encrypted blobs (`Attachment` with `duration_ms`, `Message.kind = "audio"`). **Calls are never recorded** — audio and video go directly between the two devices or through a TURN relay that forwards encrypted packets, and never pass through the Hey server (`/legal/privacy`, "What is said or shown in a call") |
| **Music files, Other audio files** | No | — | — | — | — |

### Files and docs

| Type | Collected | Shared | Required | Purposes |
|---|---|---|---|---|
| **Files and docs** | Yes | No | Required | App functionality |

Encrypted blobs. The real filename travels **inside** the sealed message, so the server does not hold it in readable
form.

### App activity

| Type | Collected | Shared | Required | Purposes | Why |
|---|---|---|---|---|---|
| **Other user-generated content** | Yes | No | Required | App functionality | Group and community names and descriptions, and system notices like "joined" / "left" (`GroupMessage.kind = "system"`, the one case where `text` is non-NULL and it is server-written). Also `Report.note` and the profile snapshot a report carries. **These are not end-to-end encrypted** — the policy says so too |
| **Other actions** | Yes | No | Required | App functionality | The delivery metadata the server cannot avoid having: who messaged whom and when, message kind and size, read / opened / pinned / scheduled / deleted markers, the call log (`Call`), connections and requests, group membership, blocks, `last_seen`, `last_sent_at` (the emergency-wipe clock), and reports filed |
| **App interactions** | No | — | — | — | Not recorded |
| **In-app search history** | No | — | — | — | Not recorded |
| **Installed apps** | **No** | — | — | — | The decoy-app picker reads the launcher list **on the phone only** and sends nothing. It uses a `<queries>` element scoped to launcher activities, not `QUERY_ALL_PACKAGES` |
| **Other actions / Web browsing history** | No | — | — | — | "Reveal real destination" asks the server to follow one link and keeps nothing (`server/app/links.py`, `/legal/privacy`) |

### Location — **No, both Approximate and Precise**

Hey reads location for exactly one feature: locking a chat to a place. The coordinates are written to an encrypted
file **on the phone** (`android/.../security/LocationLock.kt` uses `EncryptedSharedPreferences`;
`ios/.../Core/Security/LocalStores.swift` uses the Keychain) and **nothing posts a position to the server**. Play's
form is about data that leaves the device, so the answer is No.

**Two things to be ready to explain, because a reviewer will see them:**

1. The manifest declares `ACCESS_FINE_LOCATION` and `ACCESS_COARSE_LOCATION`. A declared location permission with a
   "No" on the form looks like an error until someone reads the rationale. Put the rationale in the form's free text,
   and keep the wording identical to the permission rationale in `android/PLAYSTORE.md` and to
   `NSLocationWhenInUseUsageDescription` in `ios/project.yml` ("Your location never leaves this phone").
2. `GET /api/geo` lets the server guess the **country from the IP address** to pre-select the dial code. That is the
   server seeing an IP, as any web server does, not the app sending a location. The policy already describes it
   exactly that way and says it is not stored.

> The privacy policy (version 2026-12-18, "What Hey cannot see → Where you are") now describes place locks
> correctly: the app asks for location only for that feature and the place never leaves the phone. The old
> "Hey has no location feature" sentence is gone, so the form, the policy and the permission now agree.

### Device or other IDs — **depends on the build: No (Firebase off) / Yes (Firebase on)**

**Firebase off** (no `hey.firebase.*` values in the build): **No.** No advertising ID, no Android ID, no IMEI, no
MAC. The `Device` rows on the server hold an **app-generated** id and public keys for one install, created by Hey
rather than read from the phone. There is no `AD_ID` permission in the manifest and no ads SDK.

**Firebase on**: **Yes — Collected, not shared, required (for notifications while Hey is closed), purpose App
functionality.** Two identifiers now leave the phone:

- the **FCM registration token**, which the app sends to the Hey server (`POST /api/push/register`,
  `net/Api.kt:180`; stored as `Device.push_token`) and Google holds to route pushes;
- the **Firebase installation ID (FID)**, which the Firebase Installations SDK (pulled in by `firebase-messaging`)
  generates and sends to Google. Firebase's own disclosure page says it *"generates and collects a per-installation
  identifier (FID)"*, and that Cloud Messaging *"collects the app's version"* and a "Firebase user agent" —
  [Prepare for Google Play's data disclosure requirements](https://firebase.google.com/docs/android/play-data-disclosure).

"Shared" stays **No**: Google processes this as Hey's service provider for push, which Play's definition of
sharing excludes. The same page says Firebase does not transfer the data to third parties except subprocessors.
Delivery-metrics export to BigQuery is **off** (it needs `setDeliveryMetricsExportToBigQuery(true)`, which Hey never
calls) and there is no Google Analytics SDK, so no notification-interaction events are logged.

Note that **Apple's label says Device ID = Yes** for the same app (see Part 2). That is not an inconsistency to fix:
Apple's "Device ID" type covers the push token. With Firebase on, Play's answer becomes Yes too, for the same reason.

### App info and performance — **No (both builds)**

No crash reporting, no performance monitoring, no analytics, no attribution SDK. Checked by reading
`android/app/build.gradle.kts` (20 Dec): AndroidX, Compose, CameraX, kotlinx-serialization, OkHttp, biometric,
fragment, exifinterface, zxing, stream-webrtc, onnxruntime, lazysodium, JNA, security-crypto — **and
`firebase-messaging` (via the Firebase BoM)**. No Crashlytics, no Google Analytics, no Performance Monitoring.

With Firebase on, Firebase sends Google the app version and a "Firebase user agent" (platform and SDK versions),
which its disclosure page says is *"never linked to a user or device identifier"* and is used for "platform and
version adoption". That is SDK housekeeping, not diagnostics Hey receives; the answer stays **No**. If you prefer the
cautious reading, answering **Other app performance data — collected, not shared, App functionality** is also
defensible; do not answer "Crash logs" or "Diagnostics" — none exist.

**Re-check before every release** with `./gradlew :app:dependencies`. If Crashlytics, Analytics or any other
Firebase product ever appears, this answer changes — and so does the label.

### Financial info, Health and fitness, Calendar — **No**

None of it exists in the app.

## The free-text box for face and ID verification

Play gives you a description field per data type. Paste this against **Personal info → Other info**:

```
Identity verification is optional. Hey works fully without it; an unverified account simply has no verified badge.
Nothing is collected until the person taps "I agree" on a separate in-app consent screen (consent version 2026-11),
which is recorded with the acceptance and is NOT implied by agreeing to the Terms.

What is processed: a few camera frames of the face while following on-screen prompts, and a photo of an identity
document (Aadhaar card, passport, national ID card or driving licence).

What the server keeps: a face template (a list of numbers, not a photograph; Hey has no feature that turns it back
into a picture) encrypted with a key held apart from the database; the name printed on the ID; document type, issuing
country, expiry; the check results and scores; at most the last four characters of the document number; a keyed HMAC
fingerprint of the document number, so one document can verify only one account (the number cannot be recovered from
it without the server's secret key, which is kept out of the database and its backups); and whether the date of
birth on the document agreed with the profile. To catch one person opening several verified accounts, the face
template is also compared with other accounts' templates; a match goes to a human reviewer, never an automatic block.

What is never kept: the camera frames, the photos of the ID (except encrypted for at most 7 days while a human review
is pending), the full document number, the full Aadhaar number, and the date of birth read from the document.

Purpose: fraud prevention, security and compliance — never advertising, profiling, model training, sale or sharing.
The checks run on the Hey server itself with self-hosted software; the face and the ID are never sent to any other
company. Deleted when the account is deleted, on request, and in any case 3 years after the person was last seen.
```

**The legal exposure here is real and is not Play's form.** `docs/VERIFICATION.md` §6 lays it out: a face template used
to identify someone is special-category data under GDPR Art. 9 (explicit consent, a DPIA before launch, a named
controller), India's DPDP Act 2023 requires consent-based processing with a clear notice and erasure on withdrawal,
and Illinois BIPA requires written notice and consent before collection and carries a private right of action with
statutory damages. §6 also flags that the in-app consent text (version `2026-11`) was **not** updated when 7.1 added
cross-account face comparison as a new purpose, and says counsel should decide whether that needs a new version and
re-consent. **Have a lawyer read `/legal/privacy` and the in-app consent text for every country you list in, before
you list in it.** That is a pre-submission item, not a post-launch one.

---

# Part 2 — Apple App Privacy ("nutrition label")

Starting point: `ios/APPSTORE.md` §4, which was derived from the server models rather than guessed. The table below is
that one, **with two corrections** and the reasons for them.

**Tracking:** "Do you or your third-party partners use data for tracking?" → **No.** The iOS app's only packages are
`swift-sodium` and `WebRTC` (`ios/project.yml`); there is no analytics, ads, attribution or crash SDK, and push goes
straight to APNs with no Firebase. `PrivacyInfo.xcprivacy` sets `NSPrivacyTracking` to false with an empty
`NSPrivacyTrackingDomains`.

Unless a row says otherwise: purpose **App Functionality**, **Linked to the user: Yes**, **Used for tracking: No**.

| Category → type | Collect? | Why |
|---|---|---|
| Contact Info → **Phone Number** | Yes | `User.phone`. Sign-in; also reaches the SMS provider. Never shown to others, not searchable |
| Contact Info → **Name** | Yes | `User.name` (profile, visible to others) and `VerifyState.name_on_id` (read from the ID, compared with the profile name, never shown to others) |
| Contact Info → Email, Physical Address, Other | No | Never asked for |
| Health & Fitness, Financial Info, Purchases | No | None. Free app, no in-app purchases |
| **Location → Precise / Coarse** | **No** | Place locks are evaluated on the phone; coordinates go only to this phone's Keychain (`PlaceLockStore`). `NSLocationWhenInUseUsageDescription` says so in the words the user sees. The profile "location" is free text → *Other User Content* |
| Contacts | No | The address book is never read |
| User Content → **Photos or Videos** | Yes | Profile and group photos are stored in readable form (`Attachment.purpose` = `avatar` \| `group`); chat photos and videos are end-to-end encrypted and the operator cannot open them; the optional checks upload face frames and ID photos, deleted when the check answers, except ID photos under review (encrypted, ≤ 7 days: `VerifyState.review_blob` / `review_until`) |
| User Content → **Emails or Text Messages** | Yes | Message *contents* are end-to-end encrypted (`Message.text` always NULL; only `Envelope` ciphertext stored) — but Apple's definition of this type includes **sender and recipients**, which the server must know to deliver, and **reports** (`Report.messages`) carry the message text a reporter chose to disclose. Purposes: **App Functionality and Other Purposes** (safety / moderation) |
| User Content → **Audio Data** | **Yes — corrected** | `ios/APPSTORE.md` §4 answered **No** here, on the grounds that voice notes are end-to-end encrypted and calls are never recorded. The second half is right; the first half does not follow. A voice note is a recording the user created, it leaves the device, and the developer holds it (as ciphertext) for as long as the chat lasts — which is exactly the test Apple's definition applies, and exactly the reasoning §4 itself used to answer **Yes** for Emails or Text Messages and for Photos or Videos. Answer Yes, and say in the purpose string that calls are never recorded. `PrivacyInfo.xcprivacy` now has the matching `NSPrivacyCollectedDataTypeAudioData` row (checked 20 Dec) |
| User Content → **Other User Content** | Yes | `User.headline / bio / company / title / location / website`, group names and descriptions (not end-to-end encrypted), `Report.note`, the profile snapshot in a report |
| User Content → Customer Support | No | Support is by email, outside the app |
| User Content → Gameplay Content | No | — |
| Browsing History, Search History | No | Not recorded. "Reveal real destination" asks the Hey server to follow one link and keeps nothing |
| Identifiers → **User ID** | Yes | `User.id`, `User.username`, `User.alias_code` |
| Identifiers → **Device ID** | Yes | `Device.id` plus the Apple push tokens (`Device.push_token`, `Device.voip_token`), stored per device so notifications can be sent |
| Usage Data → **Other Usage Data** | Yes | `User.last_seen`, `User.last_sent_at`, the call log (`Call`: who, when, answered, ended, how), `Message.read_at` / `opened_at`, `Device.last_seen` |
| Usage Data → Product Interaction, Advertising Data | No | Nothing recorded |
| Diagnostics — crash, performance, other | No | No crash or performance reporting of any kind. Revisit the day a crash SDK is added |
| **Sensitive Info** | **Yes** | **Biometric data.** The optional face check computes a face template from a few camera frames and stores it encrypted on the Hey server (`VerifyState.face_template`, sealed with `VERIFY_KEY`). Kept to re-check the same person (a new phone, a chat that asks for a face check) and to notice one face opening several verified accounts. Collected **only after the separate in-app biometric consent** (`VerifyState.consent_version` = `2026-11`, `consented_at`), which agreeing to the Terms does not give. Purpose: App Functionality (account verification, preventing impersonation and fraud). Linked: Yes. Tracking: No. Deleted with the account |
| **Other Data** | Yes | Three things, all App Functionality, linked, no tracking: **date of birth** (`User.dob`, required since 7.1, private — the server returns it only to the person themselves, used to refuse under-13 accounts and to compare with a verified ID; Apple has no type for it); **ID check results** (`VerifyState`: document type, issuing country, expiry and expiry state, the name / face / DOB verdicts and scores, MRZ and Aadhaar checksums, timestamps, at most the last four characters of the document number, and the keyed HMAC fingerprint — the full number, the Aadhaar number and the date of birth read from the ID are never stored); and the **accepted Terms version and time** (`User.terms_accepted_version` / `terms_accepted_at`) — a consent record, not a profile attribute |
| Surroundings, Body, Other Diagnostic Data | No | The view-once room check runs entirely on the phone (Vision plus a bundled Core ML model). No frame leaves the device and nothing is recorded |

### Correction 2: the version string

`ios/APPSTORE.md` §7 says each legal page "prints the version string it declares (8.0 A, `LEGAL_VERSIONS` in
`app/routers/legal.py`)". `LEGAL_VERSIONS` now holds **dates**, not release letters:

```python
LEGAL_VERSIONS: dict[str, str] = {
    "privacy": "<a date>",
    "terms":   "<a date>",
}
```

It read `2026-12-16` when this was written and had moved to `2026-12-18` an hour later, because the legal pages were
being edited at the same time. **So do not copy a date out of this pack.** Read it off the live server —
`GET /api/legal/version` returns exactly the two strings, and `server/tests/test_store_80.py` pins the app's recorded
`terms_accepted_version` to it. The durable point is only this: it is a **date**, and "8.0 A" must not appear in a
store form or a support reply.

### Keep three things in step

A mismatch between these is the commonest privacy rejection:

1. `ios/Hey/Resources/PrivacyInfo.xcprivacy` — the manifest inside the binary
2. the answers above, typed into App Store Connect
3. what `/legal/privacy` says

They are in step on every row, Audio Data included, as of 20 Dec 2026. Generate the privacy report in Xcode
(Organizer ▸ Generate Privacy Report) before each upload and read it against this table — `ios/APPSTORE.md` §10 lists
the required-reason APIs it should show (`CA92.1`, `C617.1`, `35F9.1`).
</content>
</invoke>
