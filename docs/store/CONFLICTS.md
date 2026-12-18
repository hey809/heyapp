# Where the code, the policy and the store docs disagree

Found while writing this pack. Each item says what the three sources say, which one is wrong, who owns the fix, and
what happens if it ships unfixed. **Nothing here was fixed by guessing**, and nothing outside
`android/PLAYSTORE.md`, `ios/APPSTORE.md` and `docs/store/` was touched.

Ordered by what it costs if it ships.

---

## 1. The privacy policy says Hey has no location feature. It has one. — **report, do not fix here**

| Source | What it says |
|---|---|
| `server/app/routers/legal.py`, `/legal/privacy`, "What Hey cannot see" | "**Where you are.** Hey has no location feature and the server stores no location." |
| `android/app/src/main/AndroidManifest.xml` | declares `ACCESS_FINE_LOCATION` and `ACCESS_COARSE_LOCATION`, plus three `android.hardware.location*` features |
| `ios/project.yml` | `NSLocationWhenInUseUsageDescription: Hey checks where you are only to open chats you locked to a place. Your location never leaves this phone.` |
| `android/.../security/LocationLock.kt`, `ios/.../Core/Security/LocalStores.swift` | the place-lock feature: coordinates in `EncryptedSharedPreferences` / the Keychain, never transmitted |

**The second half of the policy sentence is right; the first half is wrong.** The server really stores no location.
But "Hey has no location feature" is a statement about the app, and the app has one, declares two permissions for it,
and asks the user for it by name.

**Why it matters more than it looks.** A Play reviewer comparing the declared permissions with the linked privacy
policy finds the app asking for precise location and the policy saying the feature does not exist. That is the exact
shape of a Data safety / policy mismatch, and the fact that the real answer is more privacy-protective than the policy
claims will not stop the flag.

**It does not change the Data safety answer.** Location stays **No** on Play and **No** on Apple's label: nothing is
transmitted, which is the test both forms apply. See `DATA-SAFETY.md`.

**Owner of the fix:** whoever owns `server/app/routers/legal.py`. Suggested replacement, which keeps the sentence's
promise and makes it true:

> **Where you are.** The Hey server stores no location, ever. Hey can lock a chat to a place, which means your phone
> compares where it is with the place you chose — that comparison happens on your phone and the coordinates are kept
> in encrypted storage there and never sent to us. The only other thing close to it is the *country* guessed from
> your connection, used to pre-fill the dialling code on the sign-in screen, which is not stored, and the "Location"
> text you may type on your own profile.

**The cost of fixing it is normally not zero.** Changing the wording of a legal page requires a **new dated version**
in `LEGAL_VERSIONS` and a matching entry in `PUBLISHED` in `server/tests/test_store_80.py` — `page_digest()` hashes
the page body and that test pins every published version to the wording it was published with. A new version makes
`GET /api/me` report `terms_current: false` for every existing account, which puts the "We've updated our Terms"
screen in front of everyone.

**Right now that cost is zero, and it will not be again.** While this pack was being written, `LEGAL_VERSIONS` moved
from `2026-12-16` to `2026-12-18` — someone is publishing a new dated version of both pages tonight. **The location
sentence should go into that same version.** Doing it now costs one edited paragraph; doing it next month costs
another version bump and a re-consent prompt for every user who has signed up by then. The sentence above is still
wrong in `server/app/routers/legal.py` as of this writing (line ~237), so it has not been picked up yet.

**Whoever is editing `server/app/routers/legal.py` tonight: this is for you, and it is one paragraph.**

---

## 2. The two review-account pairs contradict each other, and one of them could ring a real person

| Source | Numbers | Code |
|---|---|---|
| `android/PLAYSTORE.md` blocker 2 | `+91 90000 00001`, `+91 90000 00002` | "the fixed code from `REVIEW_ACCOUNTS`" |
| `ios/APPSTORE.md` §8 | `+1 000 000 0001`, `+1 000 000 0002` | `246810` |
| `server/app/config.py` | — | comment: "Use numbers that **can't belong to a real person**, e.g. `+10000000001`" |

Both sets are placeholders and both files say so, so this is not a live bug — but on launch day, under time pressure,
two different "demo account" numbers in two open documents is how a reviewer ends up with credentials that were never
created on the server. That is a straight rejection with a week's round trip.

Worse, `+91 90000 0000X` is inside a **live Indian mobile range**. If the owner types it into `REVIEW_PHONE` thinking
it is reserved, no SMS is sent (review accounts never trigger one), but the number in the Play listing is a real
person's number, and the server has an account keyed to it.

**Resolution:** use one pair, `+1 000 000 0001` / `+1 000 000 0002`, in both stores, as `server/app/config.py` itself
suggests. `normalise_phone()` in `server/app/security.py` accepts any 8–15 digits, so it validates.
`REVIEW-NOTES.md` §0 is written that way and both `PLAYSTORE.md` and `APPSTORE.md` now point at it.

---

## 3. Apple's label and the privacy manifest both say Audio Data is not collected. Voice notes say otherwise.

| Source | What it says |
|---|---|
| `ios/APPSTORE.md` §4 | "User Content → Audio Data — **No** — Voice notes and calls are end-to-end encrypted; calls are never recorded." |
| `ios/Hey/Resources/PrivacyInfo.xcprivacy` | no `NSPrivacyCollectedDataTypeAudioData` row |
| `android/PLAYSTORE.md`, Data safety | "Voice or sound recordings — **Yes** — voice notes, as encrypted blobs. Calls are never recorded" |
| `server/app/models.py` | `Attachment` with `duration_ms`; `Message.kind` includes `audio` |

The claim about calls is correct on both sides — calls go device to device and are never recorded. The claim about
**voice notes** is not: a voice note is a recording the user made, it leaves the device, and the server holds it (as
ciphertext) for the life of the chat. That is the same test under which `APPSTORE.md` §4 itself, quite correctly,
answers **Yes** to Emails or Text Messages and to Photos or Videos despite both being end-to-end encrypted. The
Android form already answers Yes. The iOS answer is the odd one out.

**Resolution:** answer **Yes** on the App Privacy label, purpose App Functionality, linked, no tracking, and say in
the purpose text that calls are never recorded. `DATA-SAFETY.md` is written that way.

**This needs one more change that is not in this role's files:** a `NSPrivacyCollectedDataTypeAudioData` dict must be
added to `ios/Hey/Resources/PrivacyInfo.xcprivacy`, or the manifest in the binary and the label in App Store Connect
will disagree — which `APPSTORE.md` §4 itself calls "the most common privacy rejection". **For the iOS build owner.**

---

## 4. `APPSTORE.md` §3's screenshot requirement is out of date, and it is the kind that stops a submission

`ios/APPSTORE.md` §3 says: "iPhone only → the 6.9" set (1320 × 2868) is required; App Store Connect scales it for
smaller iPhones."

Apple's current
[screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications)
say the required iPhone set is **"At least one screenshot for iPhone with Dynamic Island (medium display)"** —
1206 × 2622 or 1179 × 2556. 1320 × 2868 belongs to the *large* Dynamic Island class, which the page lists with no
requirement of its own; providing it is only what removes the conditional requirement for the Face ID (large) set.

Upload 1320 × 2868 alone and App Store Connect reports a missing required size, at the moment the owner thought they
were finished. `SCREENSHOTS.md` §1 gives the two sets to produce. **Fixed by pointing `APPSTORE.md` §3 at it.**

---

## 5. Status items in `PLAYSTORE.md` that have moved on

Not contradictions — things that were in flight when that file was written and are no longer. The blockers themselves
all stand.

| `PLAYSTORE.md` says | Actually, now |
|---|---|
| Blocker 3: the account-deletion page is "being added by the server engineer for 8.0 — confirm it is live before you submit" | The route exists: `@router.get("/delete-account")` in `server/app/routers/legal.py`, with a page body and a nav link. **The "confirm it is live" half still stands** — the code existing is not the page being reachable on the production host over https |
| "Push notifications — not in this build… The server's push support was APNs-only (iOS); the server engineer is adding FCM now" | The **server half is done**: `server/app/fcm.py` exists (FCM HTTP v1, data-only, mirrors the APNs payloads), and `POST /api/push/register` now accepts `platform: Literal["ios", "android"]` in `server/app/schemas.py`. The **app half is not**: there is no Firebase dependency in `android/app/build.gradle.kts`, no `google-services.json`, and nothing anywhere in `android/` calls `push/register`. So the conclusion is unchanged — **Android still has no push, and the listing must not promise it** — but the remaining work is now one client, not a client and a server |

Both are reflected in `PRE-SUBMIT.md`.

---

## 6. Two small things in `PLAYSTORE.md`'s Graphics table

| It says | Google's page says | Effect |
|---|---|---|
| App icon: "512 × 512 PNG, 32-bit, no alpha … must have **no transparency**" | "App icon: 512 x 512 px, **32-bit PNG with alpha**, max 1024 KB" | The alpha channel is part of the required format. The *design* advice underneath it is right — the artwork should fill the square, because Play applies its own shaping and transparent padding comes out as a visibly small icon. Corrected in `SCREENSHOTS.md` §1. ("No alpha" is the **feature graphic's** rule, and that one is stated correctly) |
| Screenshots: "Add a one-line caption to each in the Console's editor" | — | **There is no screenshot caption field in Play Console**, and none in App Store Connect either. Captions have to be composited into the images before upload. If the owner shoots eight clean captures expecting to add captions in the Console, they will have to go back and redo all eight. Corrected in `SCREENSHOTS.md` |

---

## 7. An overclaim in `APPSTORE.md` §3's draft description

The draft says: "Notifications that never show who wrote or what they said."

The second half is always true. The first half is true **by default** and false if the person changes it:
`ios/Hey/App/AppModel.swift` has `notifyMode` defaulting to `.hidden`, with a `.sender` mode that shows the sender's
first name; `android/.../net/Prefs.kt` has the same `notifyMode` key. The remote push payload never carries a sender
(`server/app/push.py` `MESSAGE_ALERT`, `server/app/fcm.py`) — the name appears in locally-raised notifications and
toasts when the person has asked for it.

An incoming **call** notification does carry the caller's display name, because the phone's call screen has to show
who is calling. `/legal/privacy` states this correctly.

**Resolution:** the copy in `LISTING-COPY.md` reads "never the text, and not the sender either unless you switch that
on", on both stores. One clause, and the sentence becomes true.

---

## 8. Not a conflict: three places where the two stores legitimately differ

Listed so nobody "fixes" one to match the other.

| | Why they differ |
|---|---|
| Play Location = No, Apple Location = No, but Apple **Device ID = Yes** while Play **Device or other IDs = No** | Different type definitions. Apple's "Device ID" covers the push token; Play's "Device or other IDs" covers identifiers read *from* the device (advertising ID, Android ID, IMEI, MAC). Hey's `Device.id` is app-generated. Both answers are right |
| Play expects an IARC rating around 12+ / Teen; Apple is answered **16+** | Two unrelated rating systems. IARC computes a rating from the answers; Apple's is chosen. `CONTENT-RATING.md` explains the one consequence worth deciding consciously |
| The iOS description claims things the Android one does not (calls that ring when the app is closed, CallKit, Face ID) and vice versa (typing a server address, the voice mask on calls) | Real build differences, all four verified in `LISTING-COPY.md` §4. The **Fun Room** is a fifth: it exists on the server and on iOS (`ios/Hey/Core/Net/Api.swift`, `server/app/world.py`) and **not on Android** — so it must never appear in the Play listing. This pack leaves it out of both, as a feature too odd to explain in four seconds, not because it is absent |
</content>
</invoke>
