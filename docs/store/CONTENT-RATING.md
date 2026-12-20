# Content rating questionnaires — answered

Two separate questionnaires, two separate systems, one set of facts. Answer both from the same honest picture of the
app and they will land in slightly different places, which is normal and not a problem.

## Read this before you answer either one

Hey is a messaging app with **user-generated content** and **no content moderation that works on message content** —
and that combination has consequences the owner should understand before clicking anything.

1. **You cannot pre-moderate, and you must not claim you do.** Messages are end-to-end encrypted; the server holds
   sealed envelopes (`Message.text` is always NULL — content is in `Envelope.ciphertext`). The operator cannot read a
   message unless a reporter's own device discloses it. Ticking a "content is moderated" box you cannot back up is
   both a false declaration and, when a complaint arrives, a much worse position than having said so plainly.

2. **What you *can* say, because it is true and built:** the Terms carry zero tolerance for objectionable content and
   abusive users; every profile, chat, group and individual message can be reported (`POST /api/reports`, up to 20
   messages per report, and the reporter is told the disclosed messages go to the operator in readable form); every
   user can be blocked (`POST /api/users/{id}/block`); the operator reviews reports and can suspend an account
   (`python -m app.tools.reports list|show|resolve --ban` — the `/admin` review site handles **verification** reviews
   only, not reports: `server/app/routers/admin.py` has no report view); a suspended account is signed out and told
   that it is suspended (403 `"This account has been suspended."`, socket close 4403) — it is not told the reason.

   ⛔ **Re-checked 20 Dec 2026: the server and the iPhone app have Report; the Android app does not.** Android has
   Block (chat menu, profile) but no Report screen and no call to `POST /api/reports`. Until the Android UI owner adds
   it, every "can be reported" sentence in this file is true of iPhone only, and the Android build fails Play's UGC
   requirement for "an in-app system for reporting and blocking objectionable UGC and users"
   ([Play UGC policy](https://support.google.com/googleplay/android-developer/answer/9876937)). Do not answer the
   IARC moderation question for Android until it ships. `PRE-SUBMIT.md` #11. That is exactly the set of four things Play's
   User Generated Content policy and App Store guideline 1.2 ask for: a published content policy, in-app reporting,
   in-app blocking, and acting on reports.

3. **Both stores will test it.** A reviewer will look for Report and Block and will reject the app if they cannot find
   them in a couple of taps. `REVIEW-NOTES.md` tells them exactly where they are.

4. **Rating too low is the dangerous direction.** An unmoderated social app rated for young children is a removal,
   not a correction. Rating one notch high costs some installs and nothing else.

5. **Do not opt into Designed for Families**, and do not set a target audience below 13. The server refuses a date of
   birth under 13 (`server/app/routers/auth.py`) and both legal pages say 13.

---

# Part 1 — Google Play: the IARC questionnaire

Category: **Social networking / communication**.

| Question | Answer | Reasoning |
|---|---|---|
| Violence — realistic, cartoon, fantasy or any depiction | **No** | The app ships no content of its own. What users send is covered by the UGC questions below — that is what those questions are for; do not answer Yes here on their behalf |
| Sexuality or nudity | **No** | Same reasoning |
| Profanity or crude humour | **No** | Same reasoning |
| Controlled substances — drugs, alcohol, tobacco | **No** | — |
| Gambling, simulated gambling, real-money contests | **No** | — |
| Horror or fear themes | **No** | — |
| Does the app allow users to interact or communicate with each other? | **Yes** | One-to-one chat, group chat, communities, voice and video calls |
| Can users exchange user-generated content — text, photos, video, files? | **Yes** | All of those, plus voice notes |
| Is that content moderated? | **Partly — and write the detail in the free-text box** | Use the paragraph below verbatim. Do not claim pre-moderation |
| Can users share their current location with other users? | **No** | Location never leaves the phone. The place lock is evaluated on-device and nothing posts a position (`security/LocationLock.kt`, `PlaceLockStore`). There is no location-sharing feature at all |
| Does the app let users purchase digital goods? | **No** | Free, no in-app purchases, no ads |
| Does the app share the user's personal information with third parties? | **No** | No ads, no analytics, no data sales. Service providers (SMS, push, hosting) are processors, not third-party recipients |
| Does the app contain or link to content unsuitable for children? | **No** | No content of its own and no in-app browser — links open outside the app |
| Is this a "news" app? | **No** | — |
| Minimum age stated in your terms | **13** | `server/app/routers/legal.py`, both pages; the server refuses a younger date of birth |

### The moderation free-text box

```
Hey is an end-to-end encrypted messenger. Message content is encrypted on the sender's device and the operator
cannot read it, so there is no pre-moderation or automated scanning of message content, and we do not claim any.

What exists instead: our Terms set zero tolerance for objectionable content and abusive users; any profile, chat,
group or individual message can be reported from inside the app (a report discloses only the messages the reporter
chooses, which their own device sends to us in readable form); any user can be blocked, and "Report and block" does
both at once; reports are reviewed by the operator and an account that breaks the Terms is suspended, after which it
is signed out and told it has been suspended. Profiles, group names and group descriptions are not end-to-end encrypted and can be
acted on directly.
```

### Expected outcome

**ESRB Teen / PEGI 12 / USK 12 / IARC 12+**, with the **"Users Interact"** interactive element because of unmoderated
user-to-user content. That is the ordinary result for a messenger and is what the large messengers carry. IARC
computes the rating from the answers — you do not choose it, so if it comes out differently, something above was
answered differently from this table and the difference is worth finding before you accept the certificate.

Interactive elements to expect: **Users Interact** = yes. **Shares Location** = no. **Digital Purchases** = no.

### App content → Target audience and content

- **Target age: 13 and over.**
- **Do not** opt into the Designed for Families programme.
- Expect Play's follow-up questions about appealing to children: answer that the app does not target children, has no
  child-appealing content, and has no ads.

---

# Part 2 — App Store: the age rating questionnaire

The current questionnaire rates **4+, 9+, 13+, 16+, 18+** — 12+ and 17+ are gone — and the capability answers are
mandatory. Apple's notice: *"Provide responses to the updated age rating questions for each of your apps by January
31, 2026, to avoid an interruption when submitting your app updates in App Store Connect"*
([Age Rating Updates](https://developer.apple.com/support/upcoming-requirements/requirement-20260131a)). A new app
record answers them on creation; there is nothing to migrate.

Apple guideline 1.2 asks UGC apps for four things: *"A method for filtering objectionable material from being posted
to the app; A mechanism to report offensive content and timely responses to concerns; The ability to block abusive
users from the service; Published contact information"*
([App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)). Hey has the last three. For the
first, message content cannot be filtered by design (end-to-end encrypted); the server-visible text (names, usernames,
bios, group names and descriptions) is **not** filtered today either. Say so honestly in the review notes if asked;
a server-side word filter on those fields is the cheap mitigation (requested from the server owner in
`docs/trust/CLAIMS-CHECK.md`).

| Question | Answer | Reasoning |
|---|---|---|
| Violence, sexual content, profanity, horror, drugs, gambling, contests, medical information | **None** | The app ships none of its own; what users send is covered by the capability questions |
| **Unrestricted Web Access** | **No** | Links open in Safari, outside the app. There is no in-app browser. (The "Reveal real destination" tool asks the Hey server to follow a link and report where it goes — it does not render the page) |
| **User-Generated Content** | **Yes** | Profiles, photos, group names and descriptions are visible to other signed-in users through search |
| **Messaging and Chat** | **Yes** | Direct and group messages, voice and video calls |
| **Social Media** | **No** | No feed, no likes, no shares, no amplification, no follower graph |
| **Advertising** | **No** | No ads of any kind |
| **Parental Controls** | **No** | The app has none |
| **Age Assurance** | **No** | The ID check compares the date of birth on the document with the profile; it is not used to establish age for rating purposes, and it is optional |

### Choose 16+, and do not let the questionnaire argue you down

The reasoning, from `ios/APPSTORE.md` §5 and unchanged here: Hey lets people find and message strangers (by request),
conversations are end-to-end encrypted so the operator **cannot** moderate content, and there are disappearing and
view-once messages. Those are the capabilities a reviewer weighs, and they sit badly with a 4+, 9+ or 13+ listing.

### The one thing to decide consciously

A **16+** App Store rating and a **13 and over** Play target audience are not contradictory — they are two systems
answering two different questions — but together they mean a 14-year-old can install Hey on Android and not on an
iPhone, while the Terms invite them on both. That is survivable and common, and it is the recommendation here, but it
is the owner's call and they should make it knowing what it is.

The two ways to make it tidier, and what each costs:

- **Rate 13+ on Apple.** Cheaper for reach, and it matches the Terms. It also invites a 1.1 / 1.2 conversation about
  an unmoderated stranger-messaging app with disappearing media rated for 13-year-olds, which is the conversation you
  least want to have during your first review.
- **Raise the minimum to 16 everywhere.** Then it must change in **three** places or it invites a 1.2 / 5.1 rejection
  for inconsistency: the `age < 13` check and its message in `server/app/routers/auth.py`, and both pages in
  `server/app/routers/legal.py` — which then need a **new dated version** in `LEGAL_VERSIONS`, which makes every
  existing app ask for consent again, and a matching entry in `server/tests/test_store_80.py`'s `PUBLISHED`. Not a
  launch-week change.

**Whatever is chosen, the listing, the Terms and the server must agree.** That is the rule; the rating number is a
judgement.

If the owner would rather list **18+**, the same three-place change applies, with 18 instead of 16.

Revisit all of this the day a feed, public channels or an in-app browser appear.
</content>
</invoke>
