# Screenshot plan

What to shoot, in what order, what each one has to communicate, and the caption that goes on it — at the exact pixel
sizes each store will accept.

**Captions are part of the image.** Neither store has a caption field for screenshots: not Play Console, not App Store
Connect. Every caption below has to be composited onto the picture before you upload it. (`android/PLAYSTORE.md`
previously said to "add a one-line caption to each in the Console's editor" — there is no such editor; that line is
corrected here and in that file.)

---

## 1. Sizes, exactly

### App Store — two iPhone sets, and no iPad set

From Apple's
[screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications):

| Display class | Accepted portrait sizes | Requirement |
|---|---|---|
| iPhone with Dynamic Island, **medium** | **1206 × 2622** or 1179 × 2556 | **Required.** "At least one screenshot for iPhone with Dynamic Island (medium display)" |
| iPhone with Dynamic Island, **large** | **1320 × 2868**, 1290 × 2796 or 1260 × 2736 | Not required on its own — but providing it is what makes the Face ID (large) set unnecessary |
| iPhone with Face ID, large | 1284 × 2778 or 1242 × 2688 | "Required if app runs on iPhone and screenshots for iPhone with Dynamic Island (large display) aren't provided" |
| iPad, any size | — | **Not needed.** `ios/project.yml` sets `TARGETED_DEVICE_FAMILY: "1"`, so Hey is an iPhone-only app |

**So produce two sets: 1320 × 2868 and 1206 × 2622.** That satisfies the required medium set, and because the large
Dynamic Island set is present, the Face ID large set is not asked for. Up to 10 per size; `.png`, `.jpg` or `.jpeg`;
**no alpha channel or transparency**.

> `ios/APPSTORE.md` §3 said "the 6.9" set (1320 × 2868) is required; App Store Connect scales it for smaller iPhones."
> That is no longer right, and it is the kind of wrong that stops a submission on the day: the 6.9" set belongs to the
> *large* Dynamic Island class, and Apple's required set is the *medium* one. Upload only 1320 × 2868 and App Store
> Connect will tell you a required size is missing. APPSTORE.md now points here.

### Google Play — one phone set, but make it 9:16

From [Add preview assets to showcase your app](https://support.google.com/googleplay/android-developer/answer/1078870):

| Asset | Spec |
|---|---|
| Phone screenshots | 2 to 8. PNG or JPEG, up to 8 MB each. Each side between 320 and 3,840 px. 9:16 portrait, 16:9 landscape or both. For phone and tablet screenshots the longer side may be at most 2.3× the shorter side |
| To be eligible for Play's recommendation formats | **at least 4 screenshots at 1080 px minimum**, 9:16 portrait (min **1080 × 1920**) or 16:9 landscape (min 1920 × 1080) |
| App icon | 512 × 512, **32-bit PNG with alpha**, up to 1,024 KB |
| Feature graphic | 1024 × 500, JPEG or **24-bit PNG with no alpha** |
| 7-inch and 10-inch tablet | **Skip.** Hey holds the portrait lock on large screens with the API 36 resizability opt-out and must not be listed for tablets (`android/PLAYSTORE.md`, Known limitations 7) |

**Compose the Play set on a 1080 × 1920 canvas.** This is the one thing in this document that is easy to get wrong: a
raw capture from the test phone is 1080 × 2400, which is 9:20, not 9:16. Play will *accept* it — 2400 / 1080 = 2.22,
inside the 2.3 rule — but it does **not** meet the 9:16 requirement for the recommendation formats, so the app quietly
becomes ineligible to be featured. Since every screenshot below is a designed image with a caption on it anyway, place
the phone capture into a 1080 × 1920 frame and you satisfy both rules at once.

> `android/PLAYSTORE.md` says "2–8, 16:9 or 9:16, ≥ 1080 px on the short side" and then "shoot on a 1080 × 2400
> device". Both halves are individually true and together they miss the 9:16 point above. That file now points here.

### One more correction worth knowing

`android/PLAYSTORE.md` describes the 512 icon as "32-bit PNG, no alpha". Google's page says **32-bit PNG with alpha**
— the alpha channel is part of the required format. What is true is the *design* advice underneath it: the artwork
should fill the square, because Play applies its own shaping, and transparent padding comes out as a visibly small
icon. Export a 512 × 512 32-bit PNG whose artwork reaches the edges. (No alpha is the **feature graphic's** rule, and
that one `PLAYSTORE.md` has right.)

---

## 2. Before you shoot anything

- Two review accounts, invented names, no real photographs of people, **no real phone numbers**, **no real ID
  document** in any frame.
- Light mode. Hey's ink-and-brass palette reads better light at thumbnail size.
- A seeded chat with believable but obviously fictional content. Nothing that reads as a real conversation.
- **`DEMO_OTP` must be OFF on the server you shoot against.** With it on, the code screen prints the sign-in code and
  shows a "Skip for now" button — and that ends up in screenshot 8, in the store, forever. (`android/PLAYSTORE.md`,
  Release checklist, "Server, before you submit".)
- For the verification screens, shoot the **"Verify later"** state or the explainer page. Never a live face scan.
- Caption style: one line, sentence case, 2–6 words where possible, same position and type size on every image, high
  contrast. At thumbnail size in search results the caption is often more legible than the UI behind it — write it to
  be read on its own.

### What the CI screenshots are good for — and why none of them can be uploaded as-is

Since 19–20 Dec every push produces screenshots of both apps (`docs/STATUS.md`):

| | Where | What it captures |
|---|---|---|
| Android | `android.yml` → "Crypto on a real Android" job → artifact **`android-screenshots`** (made by `tools/android-screens.sh`) | launch, sign-up phone/number/terms/code, date-of-birth picker, profile, PIN, the app, each tab, the ⋮ menu, Find people, New chat, Settings, an empty chat, a sent message, and launch at large text — PNG plus the UI tree (what TalkBack reads) |
| iPhone | `ios.yml` → artifacts **`ios-screenshots`** (`tools/ios-screens.sh`, normal and largest text) and the walk's screenshots exported from `walk.xcresult` (`ios/HeyUITests/SignUpWalkTests.swift`) | launch, phone filled, profile filled, the chats list, each tab, a chat after sending "Message yourself" |

**Use them for:** choosing frames (they show exactly what each screen looks like in the current build), checking that
every screen in §3 actually exists and is reachable, catching truncation at large text before you design around it,
and the accessibility record. They are the fastest way to plan the shoot without a phone.

**Do not upload them.** Every one of them is disqualified by at least one of these:

1. **They are debug builds against a throwaway CI server with `DEMO_OTP` on.** The Android code step shows the demo
   code and "Skip for now" (the §2 rule above), and a debug Android build always shows the server-address row
   (`SignIn.kt:572` — `BuildConfig.DEBUG` forces it). A reviewer comparing that with the release build sees a screen
   that does not exist.
2. **Wrong sizes.** The emulator and the runner's simulator are whatever the CI image carries; none is 1080 × 1920
   (Play) or 1206 × 2622 / 1320 × 2868 (App Store). Re-shoot at the sizes in §1.
3. **Content.** Names like "Message yourself" with no second person, empty chat lists and the CI phone number make
   poor marketing and §3's key frames (the Line page, permissions, view-once, verification explainer) are not in the
   walks at all.

**How to get store frames with the least effort:** sign two fictional review accounts into a **release-configured**
build (server address built in, `DEMO_OTP=false` on the server, §2), seed one believable chat, and capture §3's eight
screens on a device or simulator at the §1 sizes — then composite the captions. If someone extends the walks to do
this automatically, they need a release-like build flavour and a server with `DEMO_OTP` off plus the two
`REVIEW_PHONE` accounts; that is a CI change for the Android/iOS owners, not a docs one.

---

## 3. The order

**Play shows the first 2–3 in search results; the App Store shows the first 2–3 in its search results and the first
one in the Today/Apps cards.** Treat the first two as the whole pitch and everything after as reassurance.

### 1 — A chat. *This is the install decision.*

**Must communicate, in under a second:** this is a messenger, it looks good, and there is something about it you can
check.

Shoot the chat screen with ink bubbles, the lock line under the composer, and the sealed-line indicator visible at the
top. A short, warm, fictional exchange — not lorem, not a joke.

> **Caption: "A messenger you can check, not just trust."**

Why this and not the chat list: a chat list of invented names communicates "a messaging app" and nothing else. A chat
communicates the same thing and carries the hook. The lock line and the seal are the only pixels in the whole app that
say what Hey is for.

### 2 — The Line page: the safety code and both people's devices. *This is the differentiator.*

**Must communicate:** the claim in screenshot 1 is real and here is the mechanism — a code you compare, and a list of
exactly which devices can read this chat.

Shoot `Line.kt` / `LineAndCode.swift` with the pair alias in full, the QR, and both device lists populated (one phone
each; a linked browser on one of them is good — it shows the list is honest).

> **Caption: "Scan each other's code. The line is sealed."**

Nothing else in the store does this. If only two screenshots were ever seen, these two should be them.

### 3 — Per-person permissions

**Must communicate:** control that is finer than block/unblock, and instant.

The Permissions screen with some switches off — "can message", "can send photos" on; "can call", "can send files"
off. The asymmetry is the point; all-on reads as a settings screen with nothing to say.

> **Caption: "Decide what each person can send you."**

### 4 — A view-once photo in the viewer

**Must communicate:** the photo is protected by the phone that is looking at it, not by a promise.

The viewer with the countdown and the room-check line. Show the explanation text — this feature is strange enough that
it needs its own sentence on the image.

> **Caption: "Your own camera checks the room first."**

Careful with the wording. Not "nobody can screenshot it" — on iPhone a screenshot is possible, and what Hey does is
destroy the photo and tell the sender (`android/PLAYSTORE.md`, Known limitations 3).

### 5 — Verification

**Must communicate:** verified people exist here, the check is optional, and it runs on your own server.

Settings → Verification showing the face and ID steps with the "Verify later" option visible. Showing that it is
skippable is not a weakness in the shot — it is the answer to the first objection a privacy-minded installer has.

> **Caption: "Verified people. Checked on your own server."**

### 6 — Privacy settings

**Must communicate:** these are defaults, not a configuration project.

Disappearing messages, private notifications, voice mask, read receipts, hide from search — on one scroll.

> **Caption: "Private by default, not by setting."**

### 7 — Emergency wipe / Safety

**Must communicate:** there is an answer for the worst case.

The Safety screen with the emergency-wipe period set and its plain explanation visible ("If you don't send a message
for …, Hey deletes your chats everywhere").

> **Caption: "If you go quiet, everything goes with you."**

### 8 — Sign-in

**Must communicate:** your server, your rules — and, on Android, honestly, that there is an address to type.

The server address field, Log in / Create account, and the **unticked** Terms checkbox with both links visible. The
checkbox being in the shot is a small gift to the reviewer: guideline 1.2 and Play's policy both want it, and here it
is in the listing.

> **Caption: "Your server. Your rules."**

### Both stores, both sets

Shoot once, composite twice. Play gets 1080 × 1920; the App Store gets 1320 × 2868 and 1206 × 2622 of the same eight.
Play's maximum is 8, Apple's is 10 per size — eight is the right number for both, and the eighth is already weaker
than the first.

---

## 4. Feature graphic (Play only) — 1024 × 500

Keep what `android/PLAYSTORE.md` specifies: ink background, the cipher field, the Hey mark, and "Private by design."
One change to consider: **"A messenger you can check."** is the same length and is the line the rest of the listing is
built on. The feature graphic sits above the screenshots on the listing page and above the fold on a phone, so it
should say the same thing as screenshot 1, not something adjacent to it.

No alpha, 24-bit PNG or JPEG. No screenshots inside it, no device frames, no store badges, no calls to action
("Download now") — Play's metadata policy covers all four.

## 5. Promo video

Skip for launch. Both stores make it optional, a bad one costs installs, and nothing about Hey's pitch needs motion
that the Line screenshot does not already carry.
</content>
</invoke>
