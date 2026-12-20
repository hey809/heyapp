# Launch plan

One founder. No budget. Two app stores. An unknown app from an unknown developer, next to WhatsApp,
Signal and Telegram.

This plan assumes three things that are true of the code at version 8.0 and that no amount of copywriting
changes:

1. **A Hey server is an island.** There is no federation. (Store builds have the operator's server address built
   in since 20 Dec, so users no longer type one.) The first person on a fresh server has nobody to talk to.
2. **Both apps compile and walk sign-up → first message in CI (19–20 Dec), but neither has run on a physical
   phone.** The first real-device test is still ahead of the owner.
3. **Nothing has been tested with a real user, a real ID card or a real phone camera.**
   `VERIFICATION.md` §7 lists what must happen before real users, and it has not happened.

So this is not a plan for getting a thousand strangers to install an app. It is a plan for getting about
forty **groups** onto Hey, which is where a thousand users actually come from, in an order where each
step produces the evidence the next step needs.

---

## Phase 0 — before a single post (do not skip this)

Nothing below works if someone arrives and the app is broken. Every hour spent here is worth a week of
posting later.

- [ ] **Turn `DEMO_OTP` off.** With it on, the server hands out the sign-in code for *any* phone number.
      `READY-CHECK.bat` refuses to pass while it is on. If this is on when the first stranger arrives,
      the launch is over and the story is "privacy app shipped with an authentication bypass."
- [ ] **Run `READY-CHECK.bat` until it passes clean.** It names every setting that must be right before
      real users, with what to do about each.
- [ ] **A permanent HTTPS domain.** A `trycloudflare.com` tunnel changes address on restart, which breaks
      every person who already typed it in and breaks store review. This is listed as an open blocker in
      the README.
- [ ] **Fill the four legal placeholders** — `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL`,
      `LEGAL_JURISDICTION`. The pages render unfilled ones as highlighted TODO markers with a banner,
      specifically so an unfinished page cannot be submitted by accident. A journalist who loads
      `/legal/privacy` and sees `TODO: [Company legal name]` has their angle.
- [ ] **Build both apps for real, on a device.** Especially the Android instrumented crypto test —
      it is the only check that the `libsodium.so` actually packaged in the APK produces the protocol's
      exact bytes. The 60 JVM tests use desktop libsodium and would stay green with the shipped native
      library broken.
- [ ] **Do `VERIFICATION.md` §7 steps 1–3.** A few hundred real face sessions and real documents of each
      type you launch with, with written consent, and re-measure. Launching the badge on numbers measured
      from research photos and hand-drawn cards is the one overclaim that would be fatal, because it is
      the claim the whole product rests on.
- [ ] **Install the UIDAI certificate** (`AADHAAR_CERT_PATH`) or know that you are launching without it.
      Without it, a printed Aadhaar sheet with any name and the holder's own photo passes — `VERIFICATION.md`
      §5a calls it *"the weakest document Hey accepts, and it is the commonest one in India."*
- [ ] **Decide the licence question.** No `LICENSE` file exists. Until one does, no copy anywhere may say
      "open source" — only "the source is public and you can read it" — and r/opensource and F-Droid are
      closed. See `POSITIONING.md`, "Known weaknesses".
- [ ] **Write the one long post** (Phase 2). Have it finished and sitting in a file before launch day,
      because you will not be able to write it while the first bug reports are arriving.

---

## Phase 1 — the first forty people, from your own life

**Where:** your own phone. Family, friends, your own professional circle, the people whose numbers you
already have.

**Why first:** not as a warm-up. Three concrete jobs.

- Forty real people on real phones will find the first ten crashes, and they will forgive them. Forty
  strangers will not.
- A messenger with nobody in it demonstrates nothing. When a developer from Hacker News installs it, they
  need something to look at.
- These are the first real face checks and the first real ID cards, which is the data
  `VERIFICATION.md` §7 asks for and which no lab set can substitute for.

**What to say:** nothing like marketing. "I built a messenger. It is not finished. Will you break it for
me, and tell me the exact moment you got confused?" Ask for the confusion, not the praise — the confusion
is the product feedback and the praise is noise.

**What to watch:** the first five minutes. Sign-up, verification, first message. Write down, verbatim, the
first sentence each person says when they reach the server-address field and the first sentence they say
when the app asks for a photo of their ID. Those two sentences are your real copy, and they are worth more
than anything in this directory.

**Expect:** that several people refuse the ID step. That is fine and expected — verification is optional
and the app has "Verify later". What matters is *how many* refuse and *what they say*. If eight in ten
refuse, the FAQ's answer on the ID question is not working and nothing downstream will fix it.

---

## Phase 2 — one technically honest write-up, which is the whole launch

This is the single highest-value artefact and most of it is already written.

**Not an announcement.** An announcement reads as "look at my app" and dies. A write-up reads as "here is
something I learned" and travels. The difference is not tone; it is that a write-up gives the reader
something whether or not they ever install the app.

**The post to write:** *"Deciding, instead of deferring: rewriting an ID-verification decision engine after
almost every real card came back 'review'."*

It is already in the repository as `VERIFICATION.md` §0c. The structure is the reason it works:

1. **It opens with a failure.** 44% of genuine cards decided, 52% waiting for a human, and the owner's
   objection: *"an operator who has to look at every card is doing the model's job."*
2. **It shows the actual mechanism** — the chain of four gates replaced by one score over independent
   signals, with the weights table, the two thresholds, the anchor rule, the hard disqualifications.
3. **It leads with the limits.** §5a — *what we now accept on purpose* — lists every case where the new
   engine lets something through, with the measured false-accept rate beside it, and names the one line
   of code that reverses each. This is the section that makes the post survive.
4. **It admits the numbers are not real.** *"No real user, no real ID card and no phone-camera video was
   available. They show that the pipeline works and where its thresholds sit; they are not the accuracy
   real users will see."*

A post like that cannot be attacked for overclaiming, because it has already made every criticism an
informed reader would make. That is the only kind of post that survives in the places below.

**A second post, held in reserve:** *"Why reading dates off an identity card by table row is wrong"* —
`VERIFICATION.md` §0b. A real Tamil Nadu licence tilted 5° came back "This ID has expired" because reading
label-to-value row by row handed the issue date to an empty validity cell. The fix reads the card by
geometry: estimate the tilt from the OCR boxes, then attach each value to the label above or left of it,
and **an empty cell never borrows a neighbour's value**. It is a good, self-contained engineering story
with a real bug at the centre, and it mentions the product twice.

---

## Phase 3 — where to post, in order, and what actually survives

Ordered by how likely each is to work, not by audience size.

### 1. r/selfhosted — the most underrated channel, and the friendliest

The best first post and almost nobody aims here. A self-hostable, end-to-end encrypted messenger with a
published protocol specification is exactly this subreddit's diet, and it is markedly more tolerant of
"I made this" than r/privacy, provided you can actually be self-hosted.

**Post as:** a setup account of your own deployment. Title along the lines of *"I built a self-hosted
E2EE messenger with a verified-identity layer — here is the protocol and what it does not do."*

**What survives:** a link to `PROTOCOL.md` and `VERIFICATION.md` above the fold; Docker/deployment
instructions that work; a frank list of what is missing. **What kills it:** screenshots with no
deployment instructions, a feature list, and the word "revolutionary".

**Related, same week or later:** r/degoogle (frame: no contacts upload, no analytics; **be exact about push** — a Firebase-on
Android build uses Google's FCM and Google Play services for notifications, a Firebase-off build has no Google
dependency at run time; the core messaging works on either), r/android (frame: the permission list, which is unusually short), r/privacytoolsIO.
**Not** r/opensource until a licence exists — posting there without one gets you corrected publicly and
deservedly.

### 2. Hacker News — Show HN, once, and you only get one

HN is not hostile to self-promotion; it is hostile to *marketing*. A Show HN from a solo developer with a
working thing and a technical write-up is exactly what the site is for. A Show HN with a landing page full
of adjectives is flagged in minutes.

- **Title:** `Show HN: Hey – an E2EE messenger that ties accounts to a verified identity`. No exclamation
  mark, no "revolutionary", no em-dash rhetoric, under 80 characters. Resist naming the competitors in
  the title.
- **Link to:** the write-up or the repository, **not** the landing page. HN clicks through to code.
- **First comment, posted by you immediately:** what it is, what it does not do, what is not finished, and
  the one question you actually want answered. Put the limitations in your *own* first comment, before
  anyone else gets to find them. This single habit is the difference between a thread that goes well and
  one that does not.
- **Time:** a weekday, roughly 13:00–16:00 UTC. Post when you can sit with the thread for the next six
  hours. Do not post and go to sleep.
- **In the thread:** answer every technical criticism with a file path. Someone will ask about the double
  ratchet — the answer is "there isn't one, `PROTOCOL.md` §2 says so, here is what forward secrecy you do
  get and here is what you don't." Someone will ask who audited it — the answer is "nobody." Someone will
  say the government-ID requirement is disqualifying — they are right for their threat model, and the
  answer is "yes, and if you need to not be identified, use Signal." Never argue with the premise.
  Never say "great question".
- **Expect:** the ID requirement to dominate the thread. That is correct and useful. The top comment will
  probably be a variant of "a privacy app that wants your government ID is a contradiction." Have the
  answer from `FAQ.md` ready, and lead with *verification is optional and the app works fully without it*.

### 3. r/privacy and r/netsec — only with the limitations post, never with an announcement

These are the two most hostile to self-promotion and the two with the highest-value readers. r/privacy
removes product announcements. r/netsec removes anything that is not technical content.

**What survives:** the §0c or §0b write-up, posted as a technical article, with the product mentioned once.
**What gets removed or buried:** anything whose first paragraph is about your app. If you cannot write a
first paragraph that is useful to someone who will never install Hey, do not post here.

Read each subreddit's self-promotion rule before posting, and if the rule says no, believe it. One removal
for self-promotion is survivable; being remembered as the person who spams is not.

### 4. The owner's own geography, which is the real advantage

The owner is in India, launching internationally. This is the one place where distribution is free and
warm, and it is where Audience 1 of `POSITIONING.md` lives.

- **r/developersIndia** — the §0b OCR story, framed around a real Tamil Nadu licence, will land well here
  in a way it will not anywhere else. A real Indian document and a real bug is local, concrete and
  recognisable.
- **LinkedIn** — the right channel for the professional-practice pitch and the wrong one for everything
  else. Indian chartered accountants, advocates and company secretaries are genuinely on LinkedIn.
  The post is about impersonation fraud redirecting a client payment, not about cryptography.
- **Associations and local chapters** — district CA associations, bar association groups, trade bodies.
  One practice brings its client group with it, which solves the island problem. Offer to run it for one
  association for free and let them tell the next one.
- **Indian infosec Twitter/X** — small, interconnected, and reads protocol documents.

### 5. The store listings, treated as a channel rather than a formality

Nobody searches for "private messenger" and finds anything but Signal. Do not fight for that phrase.
Write the listing for the queries where Hey is the actual answer: *verified identity messenger*,
*messenger without contacts access*, *self hosted messenger*, *encrypted messenger no phone backup*.
The first two lines of the Play description are what gets read; spend them on the one sentence from
`POSITIONING.md` and on the no-contacts-upload fact, which is concrete and checkable in the permission
list the store already shows.

### 6. Direct APK and F-Droid — for Audience 0, once a licence exists

A direct APK alongside the stores matters for the self-hosting audience. F-Droid requires a free software
licence; without a `LICENSE` file, this channel does not exist.

### 7. Privacy journalists and newsletters — last, and only with evidence

Only after the write-up has survived a hostile thread, and only with the limits attached. The pitch is not
"please cover my app". It is "I built an identity-verified messenger, here is the write-up of what it gets
wrong, and here is why I do not recommend it to your sources." A journalist who is told not to recommend
something to activists will trust everything else you say.

---

## What the first thousand realistically looks like

Not a forecast. A sanity check that the arithmetic can close at all.

| Source | Groups | People | Honest confidence |
|---|---|---|---|
| Your own circle (Phase 1) | 3–5 | 40 | High — these are people you can call |
| r/selfhosted | 10–25 | 60–200 | Moderate — the audience fits, the self-hosting path must actually work |
| One Show HN that goes reasonably | 5–20 | 100–400 | Low variance is the point: HN is a coin flip, plan for the version where it does not land |
| r/privacy / r/netsec write-up | 2–10 | 30–120 | Low — most likely outcome is a good discussion and few installs |
| India, LinkedIn + associations | 2–6 practices | 100–500 | Moderate, and the slowest — weeks, not days, but it is the only one that compounds |
| Stores, organic | — | 50–200 | Low, and almost entirely dependent on the listing copy |

The number that actually matters in month one is not installs. It is **how many people sent a second
message on the day after they installed**, and **how many finished verification without contacting you**.
A thousand installs with nobody on day two tells you nothing except that the post went well.

---

## The first 48 hours, when things break

They will break. Plan the breaking.

### Before you post

- Both apps installed on at least two real phones you can hold.
- Server logs where you can read them live.
- An `/api/health` check you look at, which already reports `e2ee: true` and the SMS provider.
- One pinned place — a GitHub issue, a thread, a page — where you post status. Know its URL before you
  need it.
- `python -m app.tools.verify` to hand, because the review queue is where the first jam will be.
- **A written decision, in advance, about what makes you pull the listing.** Decide it calm. You will not
  decide it well at 3am.

### Triage order — do not debate it at the time

1. **Anything that leaks or impersonates.** `DEMO_OTP` on, a legal page showing a TODO, anyone signing in
   as anyone. Take the server down. A privacy app that is briefly unavailable recovers; one that briefly
   leaked does not.
2. **Nobody can sign up.** SMS not arriving is the most likely one — Twilio compliance approval is a known
   open item in the README, and an unapproved sender silently fails in some countries. Post the status,
   say which countries are affected, and say what you are doing.
3. **Nobody can send a message.** The most likely cause is a device-key mismatch: the server rejects a
   message with 400 *"Missing a device — refresh keys and retry"* when the envelope set does not cover
   every certified device. Clients are supposed to refetch and resend; if they are not, that is the bug.
4. **Verification is stuck.** The likely shapes: everyone landing in `review` and a queue you cannot clear;
   an Aadhaar card failing because the UIDAI certificate is not installed; a card in a non-Latin script
   returning "Couldn't read this ID" (the OCR reads Latin letters and digits only); someone burning all
   five daily ID attempts on photo-quality problems. The last one is partly handled — photo-quality
   retries do not consume an attempt — but the other three will generate angry mail.
5. **Cosmetic.** Everything else. Write it down, fix it next week, do not fix it live.

### What to say publicly

- **Say it first.** If you post the problem before a user finds it, you are a developer shipping. If a
  user posts it first, you are a developer hiding.
- **Name the thing, the blast radius and the time.** "Sign-in codes are not arriving for numbers outside
  India. Nobody's messages are affected. I am on it and will post again within the hour." Not "we are
  experiencing issues."
- **Never say a message was exposed unless it was, and never say it was not until you have checked.**
  On this product, that one sentence is the whole brand.
- **Do not ship a fix during the thread without testing it.** A broken fix in front of an audience that is
  already watching costs more than the original bug.

### The specific failure modes this codebase has

Worth knowing by name before launch night.

| Failure | Where it comes from | What to do |
|---|---|---|
| Anyone can sign in as anyone | `DEMO_OTP=true` | Server down immediately. This is the one that ends it. |
| App cannot reach the server | A `trycloudflare.com` address changed on restart, or a release build pointed at plain `http://` (release builds are HTTPS-only by design) | Permanent domain. The app already explains the cleartext case in words rather than failing silently. |
| Store review rejects the app as broken | The reviewer has no server address | `android/PLAYSTORE.md` §2 has the exact App Access text and the review-account mechanism. Keep the review server up through every update review. |
| Legal pages show TODO markers | `.env` placeholders unfilled | Fill them. The banner exists to stop exactly this. |
| Everything lands in `review` | Thresholds calibrated on lab data | `verify_state.id_why` records what every check scored; that is the data for re-tuning. Expect to tune. |
| Aadhaar cards verify too easily | No UIDAI certificate installed | Install it, and until then know that this is the documented weakest path. |
| The app crashes on first real build | Neither app had ever been compiled | Phase 0. Do not post before a build runs on a device you are holding. |

---

## What not to do, however tempting

- **No fake traction.** No invented user counts, no "trusted by", no press logos, no testimonials. The
  audience being courted here is specifically the audience that checks, and one fabricated number found by
  one person ends the brand permanently. There is no recovery from it for a privacy product.
- **No "military-grade", "unhackable", "we can never see anything".** The server knows metadata. Say so.
- **No comparison table that flatters Hey.** Any table that shows green ticks all the way down the Hey
  column and crosses down the others is read as dishonest by exactly the people you need, and in Hey's
  case it would also be false — see the table in `POSITIONING.md`, which has Hey losing in two rows.
- **Do not market to activists, dissidents or journalists' sources.** It would be wrong, and it is also the
  fastest route to a bad article.
- **Do not buy ads.** Not because of the budget. Because paid installs from strangers arriving at an
  unaudited, never-field-tested messenger produce bad reviews faster than good ones, and the Play Store
  rating is very hard to repair.
- **Do not post everywhere at once.** One channel, watched closely, beats five posted and abandoned. You
  cannot answer five hostile threads at the same time and the unanswered ones do more harm than no post.
