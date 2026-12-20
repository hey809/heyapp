# Positioning

Who Hey is for, the one sentence, and what it is not. Written against the code as it stands at version 8.0.
Every factual claim here is sourced to a file in this repository; the sources are listed in
[`CLAIMS.md`](CLAIMS.md) at the end of this document set. Nothing in this file may be used in a store
listing or a post until it still matches the code.

---

## The one sentence

> **Hey is an encrypted messenger where you can check both halves of trust: that the person is who they
> say they are, because their account is tied to a real identity document, and that nobody else can read
> the conversation, because the app shows you the exact record the server keeps.**

*(20 Dec: "tied to a real identity document" is true only of verified accounts — verification is optional — and
"nobody else can read the conversation" is checkable for **one-to-one** chats by comparing the pair alias; group
membership is not signed yet, so for groups it rests on the server's member list — security review N2-M5. Keep
the sentence for 1:1 framing; never use it about groups without that limit.)*

Short form, for places where one line is all you get:

> **Know who you are talking to. Check that nobody else can read it.**

The sentence is built so that no competitor can say it. WhatsApp cannot say "tied to a real identity
document". Signal will not say it, by design. Neither of them shows you the server's own record of your
message inside the app. Hey does: long-press any message and it prints the row the server stores, with
`"text": null` in it.

---

## The fight we are not having

**Signal owns "the private messenger."** It has a decade of academic scrutiny, a published and audited
protocol with a double ratchet, sealed sender, private contact discovery, a foundation behind it, and the
reflexive endorsement of every security professional who gets asked. Hey has one developer, a protocol
composed from libsodium primitives, no external audit, and no double ratchet in v1 — `PROTOCOL.md` §2 says
so in its own text. On the axis Signal competes on, Hey is behind, and pretending otherwise is the fastest
way to lose the only audience that would have listened.

**WhatsApp owns the network.** Three billion people. No amount of correctness closes that. Anyone whose
decision is "where are my people" has already decided.

So Hey does not enter as "more private than Signal" or "WhatsApp but safer". It enters on a different
axis, where neither of them is standing.

## The axis Hey is actually on

Signal's design goal is to **minimise identity**: know as little as possible about who you are. That is
the right goal for a source talking to a journalist. It is the wrong goal for a client talking to their
accountant, and it leaves a real problem untouched.

Almost every messaging harm that costs ordinary people money is an **impersonation** harm, not an
interception harm. Nobody decrypted the message. Somebody pretended to be the boss, the bank, the
relative, the recruiter, the tax officer. End-to-end encryption is irrelevant to that attack — it
protects the content of a message from a stranger who is not even trying to read it.

Hey inverts one axis and keeps the other:

| | WhatsApp | Signal | Hey |
|---|---|---|---|
| Can the operator read the message? | No | No | No |
| Can you check that for yourself, in the app? | No | Safety numbers | Safety numbers **and** the server's own record, shown as JSON |
| Do you know the other person is a real, named human? | No | No, by design | Yes, if they verified: name matched against a government document, portrait matched against a live face check |
| Can you be anonymous? | Phone number | Phone number, username | **No** |
| Does it upload your address book? | Yes | Hashed contact discovery | **No — the Android app does not even ask for the contacts permission** |

That third row is the product. That fourth row is the price, and it is a real price.

---

## The first audience

Not "everyone". Not even "privacy-conscious people". The first audience is constrained by a fact about
the code that marketing does not get to argue with:

> **A Hey server is an island.** There is no federation between servers. The first person on a fresh server has
> nobody to talk to. *(20 Dec: the store builds of both apps now have the operator's server address built in —
> `hey.serverUrl` on Android, `HEY_SERVER_URL` on iPhone — so a store user no longer types one. A self-hoster's
> own build, or a debug build, still shows the server-address box.)*

A messenger that is not one global network cannot be sold to individuals one at a time. So the first
audience must be people who **arrive in groups** and for whom **"type in a server address" reads as a
feature rather than a defect**. That is a small, specific set of people, and they are the only ones worth
spending the first month on.

### Audience 0 — people who will read the code before they trust it

Self-hosters. The kind of person who already runs Nextcloud, Immich, a Matrix homeserver or a Pi-hole and
who treats "trust me" as a null statement. Roughly: r/selfhosted, r/degoogle, the Hacker News reader who
opens the repository before the landing page.

Why them first, and not as a warm-up but as the actual strategy:

1. **They are the only ones who can check the claim.** Hey's whole pitch is *checkable*. A claim that
   nobody checks is a claim nobody believes. This audience checks, publicly, and their checking is the
   evidence every later audience will rely on. One sceptical developer writing "I read the protocol doc
   and the envelope format is what it says" is worth more than any copy on this page.
2. **They have no network-effect problem.** They bring four to thirty people — a family, a team, a club —
   and they run the server themselves. The island problem disappears.
3. **They are reachable for free.** This is the only audience a solo founder with no budget can reach
   at all, and they congregate in places that cost nothing to post in.
4. **The thing that repels everyone else attracts them.** A server address field, no cloud backup, keys
   that never leave the phone, a 13,000-word protocol specification served at `/PROTOCOL.md` — these
   are liabilities on the Play Store and assets here.

What they will object to, and we should expect it: the government ID requirement, the absence of an audit,
the absence of a double ratchet, and **the absence of a licence file**. See "Known weaknesses" below.

### Audience 1 — small professional practices and the closed groups around them

The audience that makes Hey a business rather than a project, reached *through* Audience 0's write-ups
and through the owner's own network in India.

Independent chartered accountants, tax practitioners, advocates, company secretaries, insurance agents,
doctors in private practice, property agents, recruiters, tutors. Also the closed groups that already vet
their own members by hand: alumni associations, resident welfare associations, trade bodies, co-operative
societies, investment clubs.

Why this group specifically:

- **They already run their client relationship on WhatsApp and already know it is wrong.** They are not
  being told about a problem; they are being handed the thing they have complained about.
- **Both halves of the pitch bite at once.** The advice is confidential by professional duty — that is
  the encryption half. And the single most expensive fraud in their world is somebody impersonating them
  to redirect a client's payment, or impersonating a client to extract documents — that is the identity
  half. One product answers both; nothing else on their phone does.
- **They want to prove who they are.** This is the crucial inversion. For a journalist's source, a
  government ID requirement is a threat. For a credentialed professional whose entire business rests on
  being identifiably themselves, it is a *credential*. The verified badge is something they will ask for,
  not something they tolerate. That is the only context in which the hardest part of this product stops
  being an obstacle.
- **They arrive with their group.** One practice brings twenty to two hundred clients, on one server.
- **They are the owner's own market.** The owner is in India, where the professional-services WhatsApp
  group is near-universal and where impersonation fraud is a daily, well-reported, costed harm.

### Not the first audience, however tempting

- **Journalists and their sources.** Hey is actively wrong for them. An identity document tied to an
  account is precisely the record a source must not create. Say this out loud, every time; it is the
  single most credibility-earning sentence available to us.
- **Activists and dissidents under a hostile government.** Same reason, more so. Hey must never be
  marketed to them. If a privacy journalist asks "would you recommend this to an activist?", the answer
  is **no, use Signal**, and that answer is a marketing asset, not a failure.
- **People who want anonymity for any other reason.** Hey has nothing for them.
- **The general public.** Not until the server-address step, the first real builds, and a store-ready
  default deployment exist. Marketing to them now burns the one launch we get.

---

## What Hey is not

Each of these is in the copy because leaving it out is what gets a privacy product destroyed.

- **Not anonymous.** Verification is optional — the app has "Verify later" on both steps and an
  unverified account works fully, with no badge (`server/app/routers/legal.py`, privacy page: *"Verification
  is optional. You can use Hey without it; unverified accounts simply show no verified badge."*) — but an
  account still needs a working phone number, and the whole point of the badge is to not be anonymous.
- **Not metadata-private.** The server necessarily knows who sent a message to whom, when, what type it
  was, how big a file was, and which device. There is no sealed sender and no private contact discovery.
  `PROTOCOL.md` opens with that sentence; the privacy page repeats it. Signal is better here and we say so.
- **Not audited.** No external security audit has been done. The protocol is one person's composition of
  libsodium primitives, with more than 900 server tests, over 130 Android JVM tests, over 100 iOS tests, and three byte-identical
  copies of the protocol test vectors — which is evidence of internal consistency, not of an auditor's
  signature.
- **Not a double ratchet.** `PROTOCOL.md` §2: per-envelope ephemeral keys on the sender side, prekeys
  rotated weekly on the receiver side, so a stolen prekey opens at most the last two weeks. No post-compromise
  healing. Signal's ratchet is better and the specification says so.
- **Not backed up.** Keys never leave the phone, `allowBackup=false` in the Android manifest, no history
  is sent to a newly linked browser. Lose the phone, lose the history. WhatsApp is more convenient and
  this is the trade.
- **Not proof of a human at the camera.** There is no Play Integrity or App Attest yet, so a modified app
  can upload pre-recorded or deepfaked video. `VERIFICATION.md` §5 states the honest ceiling: the badge means
  *"someone who can produce live-looking video of this face and a photo of this ID"*, not more.
- **Not "we can never see anything".** We can see metadata. We can see what a reporter chooses to disclose
  in a report. We can see a review operator's queue. We hold an encrypted face template and the name printed
  on your ID. This is a better deal than the alternatives, and it is not nothing.
- **Not proven at scale.** It has never been run with real users. Both apps now build and walk sign-up →
  first message in CI on an emulator and a simulator (20 Dec); neither has run on a physical phone yet.
- **Not a replacement for WhatsApp.** Nobody is moving three billion contacts. Hey is the second messenger
  on the phone, for the conversations where it matters who is on the other end.

---

## Where Hey loses, specifically

Written so that the first journalist to ask finds we got there first.

| Against | Where we lose | What we say |
|---|---|---|
| Signal | Audit, double ratchet, sealed sender, private contact discovery, anonymity, reputation, funding | "Signal is better if you need to not be identified, or if you need the strongest reviewed protocol. We are better if you need to know who you are talking to." |
| WhatsApp | Network, polish, backup, delivery reliability, support | "Nobody is leaving WhatsApp. Keep it. Use Hey for the conversations where impersonation would cost you." |
| Telegram | Network, features, bots, channels | "Telegram's default chat is not end-to-end encrypted. Hey's only mode is." |
| Any KYC vendor | Accuracy on real documents | "Ours runs on our own server with models we host, which is why your face and your ID are not sent to another company. The accuracy numbers in `VERIFICATION.md` are from research photos and documents we drew ourselves, not from real users, and the document says that first." |
| An auditor | Everything | "Nothing has been audited. The code is public so that the first auditor does not need our permission." |

---

## Known weaknesses in the *marketing* position, for the owner

Flagged rather than hidden. Three of these need a decision before launch.

1. **There is no `LICENSE` file in the repository.** The repository is public, so the source is readable,
   but without a licence it is not open source and nobody may legally fork or redistribute it. Every piece
   of copy in this directory therefore says "the source is public and you can read it", never "open source".
   That is a weaker sentence than it needs to be, and r/opensource and F-Droid are closed to us until it
   changes. Adding a licence is a one-file decision with an outsized marketing return. **Owner's call, and
   it is not mine to make.**
2. **The operator's identity is unset.** `LEGAL_COMPANY`, `LEGAL_ADDRESS`, `CONTACT_EMAIL` and
   `LEGAL_JURISDICTION` render as TODO markers today. "Who are you?" is one of the five questions the FAQ
   has to answer, and it cannot be answered from the code. Every placeholder in these documents is marked.
3. **The server-address step.** It is a genuine asset for Audience 0 and a genuine conversion wall for
   everyone else. The iOS App Store build already requires a built-in address (`ios/APPSTORE.md`: *"The App
   Store build must not ask for a server address"*), so the two platforms will behave differently at launch.
   Marketing needs to know which story each store tells.
