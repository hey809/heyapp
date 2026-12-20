# Review notes — what the human reviewer reads

Two reviewers, two different problems. *(8.1: both apps now have the server address built in — Android through
`hey.serverUrl` / the `HEY_SERVER_URL` CI secret, iOS through `HEY_SERVER_URL` — so neither reviewer sees a server
address box. Build the store bundles with it set; CI refuses to build a release without it.)* The App Store reviewer's first problem is the **government ID**: a messenger that photographs an
identity document looks, for about ten seconds, exactly like something that should be rejected under 5.1.1(ii). Both
notes below solve their reader's problem in the first paragraph.

---

## 0. Fill these in first

Everything in angle brackets is a placeholder. **The numbers and codes printed in `ios/APPSTORE.md` §8 and in
`android/PLAYSTORE.md` blocker 2 are placeholders too, and they do not agree with each other** — see
[`CONFLICTS.md`](CONFLICTS.md) #2. Pick one pair, set it on the live server, and use the same pair in both stores.

| Placeholder | What it is | Where it comes from |
|---|---|---|
| `<server>` | the permanent HTTPS address, e.g. `hey.your-domain.com` | `docs/DEPLOY.md`; also `HEY_SERVER_URL` for the iOS build |
| `<phone 1>` / `<code 1>` | review account 1 | `REVIEW_PHONE` / `REVIEW_CODE` in the server's `.env` |
| `<phone 2>` / `<code 2>` | review account 2 | `REVIEW_PHONE_2` / `REVIEW_CODE_2` |
| `<contact name/phone/email>` | a human the reviewer can reach | the owner |

**Use numbers that cannot belong to a real person.** `server/app/config.py` says so in as many words and suggests the
`+1 000 000 0001` form. `normalise_phone()` in `server/app/security.py` accepts any 8–15 digits, so
`+1 000 000 0001` and `+1 000 000 0002` both work, and neither can ring a stranger. The `+91 90000 0000X` numbers
drafted in `android/PLAYSTORE.md` are in a live Indian mobile range and should not be used.

These two numbers always accept their fixed code and **never trigger an SMS**, even with `DEMO_OTP=false`
(`settings.review_accounts()` in `server/app/config.py`). That is the mechanism that makes a reviewer sign-in possible
without turning on a sign-in bypass for the whole world.

Before every submission: sign in as both accounts, check their names, usernames and photos are clean and fictional,
check they are connected to each other, and check that the second device is online if the notes promise it.

---

## 1. Google Play

### App content → App access

Choose **"All functionality is restricted"** and add one instruction with the following. The store bundle has the
server address built in (`hey.serverUrl`), so the reviewer never sees a server-address screen — do not tell them to
type one.

> **Two lines below depend on the build (re-checked 20 Dec 2026).**
> - **Report** — the Android app has **no Report today** (Block only). Google Play's UGC policy requires in-app
>   reporting, so the Android build cannot be submitted until the Android UI owner adds it (`PRE-SUBMIT.md` #11).
>   The "WHERE TO FIND" lines assume it has been added with the same entry points as iPhone; **check them against
>   the build you upload** and correct the path if the Android UI puts it elsewhere.
> - **Notifications** — keep the "no push service" bullet only for a **Firebase-off** build. For a **Firebase-on**
>   build replace it with: `• Notifications arrive even when Hey is closed. They say only "New message" — never the
>   text, and not the sender unless the person turns that on.`

```
This build connects to our Hey server, which we keep running for review. Please sign in with:

  Account 1:       phone <phone 1>, code <code 1>   ("Review One")
  Account 2:       phone <phone 2>, code <code 2>   ("Review Two")

No SMS is sent to those two numbers; the code is fixed and always accepted.

HOW TO SIGN IN
1. On the first screen, choose "Log in" (both accounts already exist).
2. Pick the country code shown in the number above and type the rest of the digits.
3. TICK the checkbox "I agree to the Terms and Privacy Policy". Continue stays disabled until it is ticked. Both
   words in that row are links to the pages this listing points at.
4. Tap Continue, then type the code.

The two accounts are already connected to each other and already verified, so a chat is open straight away.

IDENTITY VERIFICATION IS OPTIONAL. Both accounts above are already past it. If you create a fresh account to see it,
every step offers "Verify later" and tapping that goes straight into the app. See the note below about why Hey asks
for an ID at all.

TWO THINGS THAT ARE DESIGNED THIS WAY, NOT BROKEN
• Notifications appear only while Hey is open and connected. This Android build has no push service, so if you close
  Hey, messages wait silently until you open it again. We say this in the listing.
• A voice or video call ends if you leave Hey during it. There is no foreground service. Video calls continue in a
  small picture-in-picture window.

WHERE TO FIND WHAT YOU WILL LOOK FOR
• Report: open a chat, a profile or a group > menu > Report. Long-press a message to include it in the report.
• Block: same menu > Block, or "Report and block".
• Delete account: top-right menu > Settings > Delete account, type DELETE (and the app PIN) — in the app,
  immediate and permanent.
  Also a public web page:
  https://<server>/legal/delete-account
• Terms and Privacy Policy: in the sign-in checkbox, and in Settings.

Contact during review: <contact name>, <contact phone>, <contact email>
Please tell us before the review ends if you need the server kept up longer.
```

Keep the review server up for the whole review **and every update review after it**. A `trycloudflare.com` tunnel
changes address when it restarts, which turns a passed review into a rejected one; use a stable hostname
(`android/PLAYSTORE.md` blocker 2, and blocker "a permanent HTTPS address" in `docs/DEPLOY.md`).

---

## 2. App Store Connect → App Review Information

Sign-in required: **Yes**. Put Account 1's number and code in the user name / password fields and the rest in Notes.
The iOS build has the server address built in (`HEY_SERVER_URL`), so unlike the Play reviewer this one never sees a
server-address screen — do not tell them to type one.

```
Hey is an end-to-end encrypted messenger. Sign in with a phone number and a 6-digit code.

DEMO ACCOUNTS (no SMS is sent to these numbers; the code is fixed and always accepted)
  Account 1: phone <phone 1>   code <code 1>   ("Review One")
  Account 2: phone <phone 2>   code <code 2>   ("Review Two")

HOW TO SIGN IN
1. The app opens on "Log in or Create account" — tap "Log in" (both accounts already exist).
2. Choose the country code shown above and type the rest of the digits.
3. TICK the checkbox "I agree to the Terms and Privacy Policy". Continue stays disabled until it is ticked. Both
   words are links to our Terms and Privacy Policy — the same URLs as in this listing.
4. Tap Continue, then enter the code.
The two accounts are already connected to each other, so you can message and call straight away.

WHY HEY ASKS FOR A GOVERNMENT ID — PLEASE READ THIS BEFORE YOU DECIDE
Hey's purpose is that you can check who you are talking to. Alongside encryption, a person may choose to prove that
their account belongs to a real human being whose name matches an identity document. If they do, other users see a
verified badge next to their name. That is the entire function of it: a badge.

  • It is OPTIONAL in the sense guideline 5.1.1(ii) means. Every account can send and receive messages, make calls,
    join groups and use every feature without it. Nothing is gated behind it. Both steps of the flow have a
    "Verify later" button, and neither account above needed it.
  • The photos are checked and then deleted. Camera frames of the face and the photo of the document are used for
    the check and deleted as soon as it answers. If an automatic check is uncertain and a person has to look, the
    document photos are kept encrypted for at most 7 days and then deleted automatically.
  • The full document number is never stored. We keep at most its last four characters and a keyed one-way
    fingerprint, which lets us see that the same document has already verified another account; without the
    server's secret key (kept out of the database and its backups) it cannot be turned back into the number. Aadhaar numbers are never stored and we do not contact UIDAI — only the signed QR code printed on the
    card is read, offline.
  • A separate consent comes first. Before the first face photo, the app shows its own consent screen explaining
    what is collected, that the photos are deleted, that an encrypted face template is kept, and that it is deleted
    with the account. Agreeing to the Terms does NOT give that consent.
  • Nothing is sent to a third party. Both checks run on our own server with software we host. No identity-
    verification vendor, no cloud face API, no data broker. The face template is a list of numbers, not a
    photograph; Hey has no feature that turns it back into one, and it is stored encrypted.
  • It is never used for age verification, advertising, profiling or training models.

HOW TO REACH THE VERIFICATION FLOW, IF YOU WANT TO SEE IT
  Easiest — on either account above: Settings > Verification. It offers the face check and the ID check at any time,
  and they can be left at any point.
  From a fresh account: create an account with any phone number, fill in the profile step, and the face check
  appears next with a "Verify later" button. Tapping it moves to the ID check, which also has "Verify later".
  Tapping that goes into the app with no badge and nothing missing.
  Please do not photograph a real identity document. "Verify later" shows the whole flow without one.

TO TEST MESSAGES AND CALLS
• With two devices: Account 1 on one, Account 2 on the other. Send text, photos, a file and a voice note; start a
  voice call and a video call — the other iPhone rings on the system call screen, including when Hey is closed.
• With one device: sign in as Account 1. Account 2 is signed in on our test iPhone, which we keep online during
  <hours, time zone>; it replies to messages and you can call it.
• Notifications say only "Hey — New message" by design. Hey never puts the message text in a notification, and does
  not show who sent it unless the person turns that on in Settings.

WHERE TO FIND WHAT YOU WILL LOOK FOR
• Report a person or messages: open a chat or a profile > ... > Report (long-press a message to include it).
• Block: same menu > Block. "Report and block" does both.
• Delete account: ... > Settings > Delete account, type DELETE and the app PIN — in the app, immediate and
  permanent. Public web page explaining it:
  https://<server>/legal/delete-account
• Terms and Privacy Policy: in the sign-in checkbox, and in Settings > Privacy policy / Terms / Support.
• Our Terms carry zero tolerance for objectionable content and abusive users. Reports are reviewed within 24 hours
  and offending accounts are suspended; a suspended account is signed out and told that it has been suspended.

PRIVACY
Messages, photos, files and voice notes are end-to-end encrypted; our server stores only sealed envelopes it cannot
read. Calls go directly between the two devices and are never recorded. Location, which is used only to let someone
lock a chat to a place, never leaves the phone. The view-once room check runs on the phone with Apple Vision and a
bundled Core ML model — nothing is uploaded and nothing is recorded.
Privacy policy: https://<server>/legal/privacy

Contact during review: <contact name>, <contact phone>, <contact email>
```

---

## 3. Why the ID explanation is the most important paragraph in this file

A reviewer who does not understand it reads "messenger" plus "photograph your passport" and reaches for 5.1.1(ii) —
*apps may not require users to provide personal information that is not relevant*. The rejection is not unreasonable;
it is what the guideline is for. Three things turn it around, and all three are true of this build:

1. **Nothing is gated behind it.** `Verification.kt` and `OnboardingView.swift` both put "Verify later" on both steps,
   and the server never requires verification to send a message. The honest sentence is "it earns a badge", and that
   is the sentence to lead with.
2. **It is not an identity *vendor* integration.** The usual reason this gets rejected is that an ID photo goes to a
   third-party KYC service. Here it does not go anywhere: `docs/VERIFICATION.md` §2 lists the models (YuNet, SFace,
   MiniFASNet, PP-OCRv3, zxing) and they all run on the Hey server the user is already trusting with their account.
3. **The retention is specific and short.** "Deleted as soon as the check answers; at most 7 days if a human has to
   look" is a verifiable claim (`REVIEW_DAYS = 7` in `server/app/verify/store.py`, and a sweeper that enforces it),
   and specific retention reads completely differently from "we keep it as long as necessary".

Do not shorten this paragraph to save space. There is no character limit on review notes, and the alternative to
these 300 words is a rejection and a week in Resolution Center.

## 4. One thing not to promise in the notes

`android/PLAYSTORE.md` and `ios/APPSTORE.md` both say reports are reviewed **within 24 hours**, and the Apple note
above repeats it, because Apple's 1.2 effectively expects it. It is a commitment by a solo operator, not a feature of
the code: nothing in the server enforces it, and `python -m app.tools.reports` has to be run by a person. Keep the
sentence — it is what 1.2 asks for — and then actually check reports daily, as `ios/APPSTORE.md` §9 step 8 says. If
the owner knows they cannot, change the number in the notes before submitting rather than after the first complaint.
</content>
</invoke>
