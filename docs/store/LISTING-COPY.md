# Listing copy — final, paste-ready

Every field both stores ask for, with **the limit beside it and the count of what is written**. Counts were measured,
not estimated. Paste these exactly; if you change a word, re-count.

Two notes before you start:

- Apple counts **Keywords in bytes**, everything else in characters. An em dash (—) is 3 bytes, a bullet (•) is
  3 bytes. The counts below give bytes wherever it matters.
- Replace `hey.your-domain.com` with the real permanent address everywhere it appears. If you forget one, the
  listing links to nothing.

---

## 1. Google Play

### Identity

| Field | Limit | Value | Count |
|---|---|---|---|
| App name | 30 characters | `Hey: Private Messenger` | **22** |
| Short description | 80 characters | see below | **76** |
| Full description | 4,000 characters | see below | **2,839** |
| Category | — | Communication | — |
| Email | — | the same address as `CONTACT_EMAIL` in the server's `.env` | — |
| Website | — | `https://hey.your-domain.com/legal/support` | — |
| Privacy policy | — | `https://hey.your-domain.com/legal/privacy` | — |

Limits confirmed on Google's own page
([Add preview assets to showcase your app](https://support.google.com/googleplay/android-developer/answer/1078870),
[Set up your app's store listing](https://support.google.com/googleplay/android-developer/answer/113469)): the app name is limited to 30 characters, the short description to 80 and the full description to 4,000, and the limits apply to both full-width and half-width characters.

**Do not put a superlative, a price, a rating or an emoji in the app name.** Google's page warns that repetitive or irrelevant keyword usage in the app name, short description or full description can result in app suspension, and the name is the field most often caught by it.

### Short description — limit 80, written 76

Shown under the icon in search results. This is the four-second field: for most people it is the only sentence they
read before deciding.

```
Encrypted chat you can check yourself. Verified people. No ads, no trackers.
```

Why those words: *check yourself* is the whole product in two words and no competitor claims it; *verified people* is
the second differentiator; *no ads, no trackers* is what people scan a privacy app's listing for. "Encrypted" has to
be in here because it is the search term — but it is not the lead.

Two alternates at the same length, if the owner prefers:

```
A messenger you can check, not just trust. Encrypted chat, verified people.
```
(75)
```
Messages only you two can open — and a code you can check. No ads, no trackers.
```
(79 characters, 81 bytes — Play counts characters, so this fits)

### Full description — limit 4,000, written 2,839

```
Most messengers ask you to trust them. Hey lets you check.

Every message, photo, file, voice note and video is locked on your phone before it leaves it, and can be opened only by the people in the chat. The Hey server keeps sealed envelopes it cannot open — not the operator, not your network, not whoever ends up with the server.

CHECK IT YOURSELF, DON'T TAKE OUR WORD
• Every chat has a code both phones work out on their own. Scan each other's code in person and the line is sealed.
• If that person reinstalls Hey or changes phones, their key changes — you see that the line was re-issued and the seal comes off until you compare codes again.
• The chat screen shows you which of their devices can open the chat.
• The encryption is X25519, Ed25519 and XChaCha20-Poly1305, from libsodium. Standard, published, and written down in full in the server's PROTOCOL.md.

VERIFIED PEOPLE
A verified badge means Hey compared a government ID with the person's face and with the name on their profile. It is optional — Hey works without it. The check runs on the Hey server you connect to, with software hosted there: your face and your ID are never sent to another company, and your full ID number is never stored.

YOU DECIDE WHAT REACHES YOU
Permissions per person: let someone message you but not call you, send photos but not files. Change it and it applies at once. Turn off read receipts. Hide yourself from search. Block or report anyone.

THINGS THAT DISAPPEAR
Disappearing messages from five minutes to seven days. View-once photos, where the viewer's own front camera looks for another camera pointed at the screen before the photo opens — and destroys it and tells you if it finds one. Schedule a message for later. Clear a chat on this phone only. Set an emergency wipe: stop using Hey for as long as you choose and your chats are deleted everywhere.

PRIVATE BY DEFAULT, NOT BY SETTING
Message notifications say "New message" — never the text, and not the sender either unless you switch that on. Voice notes and calls can go out through a voice mask. Lock a chat to a place, so it opens only where you chose. Lock Hey behind a PIN or your fingerprint. Turn the phone face down to hide it.

NO ADS, NO TRACKERS
No ads, no trackers, no analytics, no advertising ID. Nothing is sold and nothing is shared. Hey never reads your phone's contact list — you connect by sharing a code or scanning a QR.

GOOD TO KNOW BEFORE YOU INSTALL
• Notifications arrive while Hey is open and connected. Close Hey and messages wait quietly until you open it again.
• A call ends if you leave Hey while it is running. Video calls continue in a small window.
• There are no backups. Your keys never leave this phone, so if you lose it or uninstall Hey, old messages cannot be opened again.
• English only for now.

You must be 13 or older to use Hey.
```

**Two checks before you paste (re-verified 20 Dec 2026):**

1. **"Block or report anyone" is true only once the Android app has Report.** Today the Android app has **Block**
   (chat menu, profile) but **no Report anywhere** — no screen, no call to `POST /api/reports` in `android/`. The
   iPhone app has it. Google Play's User Generated Content policy requires "an in-app system for reporting and
   blocking objectionable UGC and users"
   ([Play UGC policy](https://support.google.com/googleplay/android-developer/answer/9876937)), so the Android build
   **cannot be submitted without it anyway** — it is blocker #11 in [`PRE-SUBMIT.md`](PRE-SUBMIT.md). Do not remove
   "or report" to make the copy true; add Report to the app.
2. **The notifications bullet depends on the build.** The Android app now contains Firebase Cloud Messaging, active
   only when the build carries the four `hey.firebase.*` values (`android/app/build.gradle.kts`, `notify/HeyPush.kt`).
   - **Firebase off:** keep the bullet above as written.
   - **Firebase on:** replace it with `• Notifications say only "New message" — never the text, and not the sender unless you switch that on.`
     (and delete the now-duplicate sentence from PRIVATE BY DEFAULT if you want), and update the privacy policy
     **before** uploading — [`CONFLICTS.md`](CONFLICTS.md) #9.

**Do not delete "GOOD TO KNOW BEFORE YOU INSTALL".** The facts in it will otherwise arrive as one-star reviews in
week one: no push on a Firebase-off build, calls die on backgrounding, and there are no backups. *(The old first bullet,
"you type its address when you first open the app", was removed on 20 Dec: store builds now have the server address
built in — `BuildConfig.SERVER_URL` from `hey.serverUrl`, and `SignIn.kt:572` hides the server row in a release
build that has one.)*

### Keyword field — Play does not have one

This is worth being clear about, because the brief asked for it: **Play has no keyword field.** Search terms are taken
from the app name, the short description and the full description, which is why the words above were chosen as they
were. Do not keyword-stuff to compensate; see the suspension warning above.

What Play *does* have is **Tags** — up to 5, chosen from the Console's fixed list, under Store settings → App category
and tags. They cannot be typed freely. Pick the closest 3–5 from the list, which for a Communication app should offer
something like: **Messaging**, **Chat**, **Video Calling**, **Privacy** / **Security**. Take what the list actually
offers; if a tag below is not there, leave it rather than picking a worse one.

Terms the description already covers for search, so you do not need to force them anywhere: encrypted, private,
messenger, chat, messaging, calls, video, voice, disappearing, groups, verified, server, secure, privacy.

### Promotional text — Play does not have one either

That is an App Store field only (§2). Play's nearest equivalent is the short description, which **is** indexed for
search — so unlike Apple's promotional text, changing it changes your ranking. Change it rarely.

### What's new — limit 500 characters

**Hey 8.0 has never shipped.** Both apps now compile and pass their tests in CI (`docs/STATUS.md`, 20 Dec), but neither
has been published, so no user has ever had 7.x. A changelog describing what 8.0 changed would be read by people for whom nothing changed. Use the
first-release text.

**Use this (first release) — 487 characters:**

```
Hey's first release.

Messages, photos, files, voice notes and video are locked on your phone and opened only by the people in the chat. Compare a safety code with someone in person and the line is sealed — if their key ever changes, you see it.

Also in this release: per-person permissions, disappearing messages, view-once photos, voice and video calls, groups and communities, an optional ID check, PIN and fingerprint lock, and an emergency wipe.

No ads, no trackers, no analytics.
```

**Keep this for the first update after launch — 410 characters.** If closed or open testers already had a 7.x build
and you want them to see what moved, use this instead:

```
What's new in 8.0

- You now agree to the Terms and Privacy Policy before your first sign-in, and Hey asks again when they change.
- Delete your account from Settings, or ask for it from a page on the web.
- Answer and Decline on an incoming-call notification now work from the lock screen.
- Signing in as a second account on the same phone no longer shows anything from the first one.
- Built for Android 16.
```

---

## 2. App Store

Limits confirmed on Apple's own pages
([App Information](https://developer.apple.com/help/app-store-connect/reference/app-information/app-information),
[Platform Version Information](https://www.developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information)): the Name must be at least two characters and no more than 30, and the Subtitle can't be longer than 30; Promotional Text can't be longer than 170 characters, Description is limited to 4,000 characters, Keywords are up to 100 **bytes** of content with each keyword longer than two characters, and What's New in this Version is limited to 4,000 characters.

### Identity

| Field | Limit | Value | Count |
|---|---|---|---|
| App Name | 30 characters | `Hey: Private Messenger` | **22** |
| Subtitle | 30 characters | `Encrypted chat you can check` | **28** |
| Promotional Text | 170 characters | see below | **162** |
| Keywords | 100 bytes | see below | **98 bytes** |
| Description | 4,000 characters | see below | **3,032** |
| What's New | 4,000 characters | see below | **462** |
| Primary category | — | Social Networking | — |
| Secondary category | — | leave empty, or Productivity | — |
| Price | — | Free, no in-app purchases | — |
| Copyright | — | `2026 [Company legal name]` — the real registered entity | — |

**Name:** `ios/APPSTORE.md` §3 drafted `Hey — Private Messenger` (23) with an em dash. Use the colon form above
instead, so the two stores show the same name; an em dash in a store name also reads as a typo on a narrow screen.
Check availability the moment you create the app record — if `Hey: Private Messenger` is taken, the fallbacks in
APPSTORE.md §3 still apply (`Hey Private Messenger`, `Hey: Private Chat & Calls`).

**Subtitle:** replaces APPSTORE.md's `Encrypted chats and calls` (25), which described the category rather than the
product. "Encrypted chat you can check" carries the hook and puts *check* into Apple's search index, which indexes
name + subtitle + keywords.

### Promotional Text — limit 170, written 162

The one field you can change **without shipping a build**. Use it for launch news and nothing structural.

```
Hey is new. Messages only the people in the chat can open, a safety code you can compare in person, and an optional ID check so a real person is on the other end.
```

### Keywords — limit 100 bytes, written 98 bytes, 13 keywords

No spaces (a space costs a byte and buys nothing), no repeats of words already in the name or subtitle — Apple
already indexes those — and nothing shorter than three characters.

```
secure,messaging,privacy,calls,video,voice,disappearing,groups,verified,e2ee,sealed,safety,texting
```

Already covered by the name and subtitle, so deliberately absent: **hey, private, messenger, encrypted, chat, check**.

**Never put a competitor's name in here.** `whatsapp`, `signal`, `telegram` in the keyword field is a straightforward
metadata rejection and, for a privacy brand, a bad look when someone notices.

Dropped from APPSTORE.md §3's draft: `encrypted` and `chat` (now in the subtitle, so they were buying nothing) and
`communities` (one low-volume term for 12 bytes).

### Description — limit 4,000, written 3,032

```
Most messengers ask you to trust them. Hey lets you check.

Every message, photo, file, voice note and video is locked on your iPhone before it leaves it, and can be opened only by the people in the chat. The Hey server keeps sealed envelopes it cannot open — not the operator, not your network, not whoever ends up with the server.

CHECK IT YOURSELF, DON'T TAKE OUR WORD
• Every chat has a code both phones work out on their own. Scan each other's code in person and the line is sealed.
• If that person reinstalls Hey or changes phones, their key changes — you see that the line was re-issued and the seal comes off until you compare codes again.
• The chat screen shows you which of their devices can open the chat.
• The encryption is X25519, Ed25519 and XChaCha20-Poly1305, from libsodium. Standard, published, and written down in full in the server's PROTOCOL.md.

VERIFIED PEOPLE
A verified badge means Hey compared a government ID with the person's face and with the name on their profile. It is optional — Hey works without it, and it is never required to send a message. The check runs on the Hey server, with software hosted there: your face and your ID are never sent to another company, and your full ID number is never stored.

YOU DECIDE WHO REACHES YOU
People connect by request or with your private invite code. Set permissions per person: let someone message you but not call you, send photos but not files. Turn off read receipts. Hide yourself from search. Block or report anyone in two taps.

THINGS THAT DISAPPEAR
Disappearing messages from five minutes to seven days. View-once photos, where the viewer's own front camera looks for another camera pointed at the screen before the photo opens — and destroys it and tells you if it finds one, or if it is screenshotted. Schedule a message for later. Clear a chat on this iPhone only. Set an emergency wipe: stop using Hey for as long as you choose and your chats are deleted everywhere.

CALLS
Encrypted voice and video calls that go straight between the two iPhones, on the iPhone call screen, so they ring even when Hey is closed.

PRIVATE BY DEFAULT, NOT BY SETTING
Notifications say "Hey — New message" — never the text, and not the sender either unless you switch that on. Lock a chat with Face ID, a PIN or a place. Voice notes can go out through a voice mask. Turn the iPhone face down to hide it.

GROUPS AND COMMUNITIES
Groups, communities of groups, announcements and pinned messages.

NO ADS, NO TRACKERS
No ads, no trackers, no analytics. Nothing is sold and nothing is shared. Hey never reads your contacts — you connect by sharing a code or scanning a QR.

GOOD TO KNOW BEFORE YOU INSTALL
• There are no backups. Your keys never leave this iPhone, so if you lose it or delete Hey, old messages cannot be opened again.
• A call carries your real voice; the voice mask is for voice notes.
• English only for now.

You must be 13 or older to use Hey.

Terms: https://hey.your-domain.com/legal/terms
Privacy: https://hey.your-domain.com/legal/privacy
```

**The iOS description is not the Android one.** The differences, re-checked 20 Dec 2026:

| | Android | iPhone |
|---|---|---|
| Server address | built in for store builds (`hey.serverUrl` → `BuildConfig.SERVER_URL`) — same as iPhone now | built in (`HEY_SERVER_URL`) |
| Push notifications | **only in a Firebase-on build** (FCM, data-only); none in a Firebase-off build | APNs alerts and VoIP pushes |
| Calls ringing while the app is closed | Firebase-on: an FCM `call` push raises the full-screen ringing notification (`HeyMessagingService.kt`). Firebase-off: no | CallKit — "they ring even when Hey is closed" |
| Calls in the background | end when you leave Hey (no foreground service) | CallKit carries them |
| Voice mask | voice notes **and** calls | voice notes only |
| Report | **missing — must be added before submission** (PRE-SUBMIT #11) | chat menu, profile, long-press a message |

Say each of these on the right store only.

### What's New — limit 4,000, written 462

First release on iPhone.

```
Hey is now on iPhone.

Messages, photos, files, voice notes and video are locked on your phone and opened only by the people in the chat. Compare a safety code with someone in person and the line is sealed — if their key ever changes, you see it.

Also in this first release: per-person permissions, disappearing messages, view-once photos, CallKit voice and video calls, groups and communities, an optional ID check, Face ID and PIN lock, and an emergency wipe.
```

### URLs

Unchanged from `ios/APPSTORE.md` §7 — Privacy Policy, Support, Terms of Use (EULA), Account deletion, optional
Marketing. All four legal pages are served by the Hey server and need no sign-in.

---

## 3. Words that must not appear in either listing

| Do not write | Why | Say instead |
|---|---|---|
| military-grade, bank-grade, unbreakable, unhackable | Play Misrepresentation; App Store 2.3.1. Means nothing and invites a security researcher to disprove it | "X25519, Ed25519 and XChaCha20-Poly1305, from libsodium" |
| nobody can ever read your messages | Not true of a phone someone else is holding, or of a screenshot | "can be opened only by the people in the chat" |
| perfect forward secrecy, future secrecy | **Hey does not have it.** The app's own Line page says "Hey doesn't use a double ratchet yet" and that stolen current keys could open up to the last two weeks of received messages | say nothing; do not raise the subject in the listing |
| anonymous, untraceable | Sign-up is a phone number | "your number is never shown to other people and can't be searched" |
| we can't be forced to hand anything over | A claim about law, not code | "the server holds sealed envelopes it cannot read" |
| background calling, calls keep running (Android) | No foreground service; the call dies (`android/PLAYSTORE.md`, Declarations) | on Android, say nothing about calls in the background |
| notifications when the app is closed (Android) — **on a Firebase-off build** | Firebase-off builds never start FCM (`notify/HeyPush.kt`) | the "GOOD TO KNOW" paragraph says the truth; on a Firebase-on build, use its alternative bullet |
| "your ID number is never stored" (without "full") | The server keeps the last four characters (`VerifyState.id_number_masked`) and a keyed fingerprint (`doc_fingerprint`) | "your full ID number is never stored" |
| "the face template cannot be turned back into a face" | The privacy policy itself says a rough likeness can sometimes be rebuilt from such numbers | "not a photograph; Hey has no feature that turns it back into one, and it is kept encrypted" |
| WhatsApp, Signal, Telegram | Trademark use in metadata | "most messengers" |
| verified means you know exactly who you are talking to | The check has known limits (`docs/VERIFICATION.md` §5a) | "a verified badge means Hey compared a government ID with the person's face and the name on their profile" |

---

## 4. Claims and where they were checked

Every non-obvious sentence in the copy above, and the file that justifies it. Everything here was read against source;
since 19–20 Dec both apps also build in CI and walk sign-up → first message on an emulator / simulator
(`tools/android-screens.sh`, `ios/HeyUITests/SignUpWalkTests.swift`), but nothing has run on a physical phone yet, so
"checked" still means checked against source, not observed on a device. Rows re-verified on 20 Dec 2026 say so.

| Claim in the listing | Checked against | Verdict |
|---|---|---|
| Messages, photos, files, voice notes, video are end-to-end encrypted; the server holds sealed envelopes | `server/app/models.py`: `Message.text` is "always NULL since v5 (end-to-end encrypted)", and `Envelope` holds `ciphertext` per recipient device with the comment "it cannot open it" | True |
| X25519, Ed25519, XChaCha20-Poly1305, libsodium | `docs/PROTOCOL.md`; `ios/APPSTORE.md` §6; `android/app/build.gradle.kts` pins lazysodium + JNA | True |
| A code both phones work out on their own; scan in person and the line is sealed | `android/.../ui/screens/Line.kt`: "Every chat has a pair alias that both phones work out on their own. Compare codes in person (open the line page and scan each other) and the line is sealed." | True — and note it is **scanning**, not reading a number aloud. The copy says "scan" |
| A re-issued line breaks the seal and you see it | Same file: "You'll see that their line was re-issued and the seal comes off until you compare codes again." | True |
| The chat screen shows which of their devices can open the chat | `Line.kt` renders `"$first's devices"` and `"Your devices"` via `DeviceList` | True — it is the **Line page**, reached from the chat. "The chat screen shows" is loose; acceptable, but if you want it exact, say "the chat's Line page" |
| Verified badge = government ID compared with face and profile name | `docs/VERIFICATION.md` §1; `server/app/verify/pipeline.py`, `names.py`, `decide.py` | True |
| Verification is optional | `Verification.kt` / `OnboardingView.swift`: both steps carry a "Verify later" button; `CONSENT_VERSION` gate in `server/app/routers/verify.py` | True |
| Face and ID never sent to another company | `docs/VERIFICATION.md` §2 — YuNet, SFace, MiniFASNet, PP-OCRv3, zxing, all self-hosted on the Hey server | True |
| Your **full** ID number is never stored | `server/app/models.py` `VerifyState` docstring: "Never: the ID number, the Aadhaar number…"; only `id_number_masked` (≤ last 4) and an HMAC `doc_fingerprint` | True **with "full"** — the copy said "your ID number is never stored" until 20 Dec, which is partly false because the last four characters are kept |
| Per-person permissions, including message-but-not-call | `server/app/models.py` `ConnPolicy`: `allow_messages`, `allow_images`, `allow_files`, `allow_audio`, `allow_video`, `allow_voice_calls`, `allow_video_calls` | True |
| Turn off read receipts; hide from search | `User.read_receipts`, `User.discoverable` ("False = private account: hidden from search") | True |
| Disappearing messages 5 minutes – 7 days | `Connection.disappearing_seconds` / `Group.disappearing_seconds`; `Slash.kt` maps "5m" → 300 and refuses beyond `7L * 86_400` | True |
| View-once: the viewer's front camera looks for another camera, destroys the photo and tells the sender | `android/.../detect/PhoneDetector.kt` (ONNX), `ios/Hey/Media/ViewOnceGuard.swift`; `Message.flag` = "camera" \| "screenshot"; `/legal/privacy` §View-once | True. Note the copy says "tells **you**" (the sender) — which is who is told |
| Schedule a message | `Message.deliver_at`, `GroupMessage.deliver_at` | True |
| Clear a chat on this phone only | `Groups.kt` "Clear chat" + `clearedBefore(...)` — a local mark, nothing sent | True |
| Emergency wipe | `User.sos_after_seconds` / `sos_warned_at` / `sos_wiped_at`; `Safety.kt`: "If you don't send a message for …, Hey deletes your chats everywhere" | True |
| Notifications say "New message", never the text | `android/.../notify/HeyNotifications.kt` line 76 ("The body is always \"New message\" — never the message content") and `.setContentText("New message")`; `server/app/push.py` `MESSAGE_ALERT`; `server/app/fcm.py` | True |
| …**and not the sender either unless you switch that on** | `ios/Hey/App/AppModel.swift`: `notifyMode` defaults to `.hidden`, and a `.sender` mode exists that shows the sender's first name. `net/Prefs.kt` has the same `notifyMode` key on Android | **This qualifier is required.** Without it the sentence is false for anyone who turns the setting on. APPSTORE.md §3's old line "Notifications that never show who wrote or what they said" was an overclaim; it is fixed here |
| Voice mask on voice notes **and** calls (Android) | `android/.../voice/CallVoiceMask.kt`, `MaskedRecorder.kt`; `Safety.kt`: "For voice notes and calls. Your voice is changed on this phone before it's encrypted" | True on Android |
| Voice mask on voice notes only (iPhone) | `ios/APPSTORE.md` §10: "Voice mask: voice notes only on iPhone; the call screen says calls carry the real voice" | True — hence the separate line in the iOS description |
| Lock a chat to a place | `android/.../security/LocationLock.kt`; `ios/.../Core/Security/LocalStores.swift` `PlaceLockStore` | True. The privacy policy (2026-12-18) now describes it correctly |
| Block or report anyone (Android) | Block: `ui/screens/Chat.kt:359`, `Profile.kt:389,463` (block menu items). Report: **nothing in `android/`** | **Partly false today** — Block only. Must be fixed in the app before submission (Play UGC policy); see the note under the description |
| Lock Hey behind a PIN or fingerprint / Face ID | `security/AppLock.kt`, `Core/Security/AppLock.swift`, manifest `USE_BIOMETRIC`, `NSFaceIDUsageDescription` | True |
| Turn the phone face down to hide it | `security/FlipToHide.kt`, `Core/Security/FlipDetector.swift` | True |
| No ads, no trackers, no analytics, no advertising ID | `android/app/build.gradle.kts` dependency list — no Crashlytics, no Analytics, no ads SDK, and no `AD_ID` permission in the manifest; `PrivacyInfo.xcprivacy` declares `NSPrivacyTracking` false with no tracking domains | True. **Note:** the Android app now includes `firebase-messaging` (push only, started only when the build has Firebase values). That is not analytics or tracking, but it means "no third-party SDKs" or "no Google code" must **not** be said about Android |
| Hey never reads your contact list | No `READ_CONTACTS` in `android/app/src/main/AndroidManifest.xml`; no contacts API on iOS; `/legal/privacy` "Hey never uploads your phone's contacts" | True |
| Connect by sharing a code or a QR | `User.alias_code`, `ConnRequest.via` = "search" \| "alias"; `MyCode.kt`, `LineAndCode.swift` | True |
| 13 or older | `server/app/routers/auth.py` refuses under 13; `MIN_AGE` 13 in `docs/VERIFICATION.md` §3; both legal pages say 13 | True |
| ~~Android: you type the server address on first run~~ | `HeyViewModel.kt:275` falls back to `BuildConfig.SERVER_URL`; `SignIn.kt:572` hides the server row in a release build that has one | **No longer true for store builds** (20 Dec) — removed from the copy |
| iPhone: calls ring when Hey is closed | `ios/Hey/Calls/PushCenter.swift`, `CallKitBridge.swift`; `Device.voip_token`; `server/app/push.py` | True **once APNs is configured** — `GET /api/health` must report `"push": true`. Until then the claim is false in practice. See `PRE-SUBMIT.md` |
| Android: notifications only while Hey is open | Changed 19–20 Dec: the app now has an FCM client (`notify/HeyPush.kt`, `HeyMessagingService.kt`, `Api.registerPush` → `POST /api/push/register`), active only with the four `hey.firebase.*` build values | **True only of a Firebase-off build.** Pick the bullet that matches the bundle you upload |
| No backups; old messages cannot be opened again | `Line.kt`: "Your keys never leave this phone. If you uninstall Hey or lose the phone, old messages can't be opened again" | True |

### Two things the copy deliberately does not say

- **Forward secrecy.** `Line.kt` states plainly: "Hey doesn't use a double ratchet yet. Someone who stole this
  phone's current keys could open up to the last two weeks of messages sent to it." Nothing in the listing implies
  otherwise, and nothing should.
- **How good the ID check is.** `docs/VERIFICATION.md` §5a lists what it accepts on purpose — a weak face match when
  the rest of the card agrees, and a printed Aadhaar card with no UIDAI certificate on the server. The listing
  describes what the check *does* ("compared a government ID with the person's face and the name on their profile")
  and never what it *guarantees*.
</content>
</invoke>
