# Questions we expect to be asked

Written for the sceptic, not the convert. Every answer here is checkable against the code; where an answer
is "we don't know yet" or "we're worse than Signal at this", it says so. If an answer here ever stops
matching the code, the answer is wrong and the code wins.

Placeholders in `[square brackets]` are things only the operator can fill in.

---

## Why should I trust you over WhatsApp?

Don't. Check instead — that is the only thing we are actually asking.

WhatsApp encrypts your messages end-to-end too. That part is not the difference. Three things are:

1. **We don't touch your address book.** The Android app does not ask for the contacts permission at all;
   you can see that in the permission list the store shows you before you install. You find people by
   @username or by an invite code they give you. Your phone number is never searchable and is never shown
   to anyone else.
2. **You can see the record.** Long-press any message in Hey and it prints the row the server actually
   stores for it — sender, recipient, type, time, size, the sealed envelope, and `"text": null`. Not a
   diagram of how it works. The record.
3. **We are small, and that cuts both ways.** We have no advertising business, nothing to sell your
   metadata to, and no incentive to know who your friends are. We also have no security team, no audit
   and no track record. WhatsApp is better resourced than us by every measure. What we have is that you
   can read the whole thing.

**Where WhatsApp is genuinely better:** scale, reliability, your contacts are already there, and your
chats are backed up. Hey has no backup at all — if you lose your phone you lose your history, because the
keys only ever existed on it.

**If what you want is the strongest reviewed cryptography, use Signal.** It has an audited protocol with a
double ratchet, sealed sender and private contact discovery. Hey has none of those three. We are not
trying to beat Signal at being Signal.

---

## Why do you want my ID? This is a privacy app.

It is the fairest question anyone asks us, and the honest answer has four parts.

### 1. You don't have to give it

Verification is optional, in the code and not just in the copy. Both steps have a "Verify later" button.
An unverified account works completely — every message, every call, every group, the same encryption —
it just shows no verified badge. Nothing in the verification section happens until you tap "I agree" on a
separate consent screen, which accepting the terms does not give and which agreeing to does not accept
the terms.

So the real question is not "why do you want my ID" but "what do I get for it", and the answer is: other
people can see that your account belongs to a real person whose name matches a document. If that is worth
nothing to you, skip it. A large share of people will, and the product is built on that assumption.

### 2. It is the point of the product, not an add-on

Nearly every messaging harm that costs an ordinary person money is somebody **pretending to be someone
else** — the boss asking for a transfer, the bank, the relative in trouble, the recruiter, the tax
officer. Encryption does nothing about that attack. Nobody decrypted anything; you were just talking to
the wrong person.

Hey is for the conversations where that is the risk you are carrying: your accountant, your lawyer, your
doctor, the person handling your property paperwork. A badge that says "this really is a named human who
holds a document with this name" is the thing WhatsApp cannot give you, and it only means something if
it is hard to get.

### 3. Where your ID goes, concretely

This is the part that usually gets waved at, so here is the whole list.

- **It never leaves our server.** The checks run on this server with models we host. Your face and your ID
  are not sent to any other company — no KYC vendor, no cloud vision API, nobody.
- **The photos are deleted as soon as the check answers.** Camera frames are never stored. The one
  exception: if the automatic check is unsure and a person has to look, the ID photos are kept
  **encrypted for at most 7 days**, deleted when the operator decides, and deleted automatically after 7
  days regardless.
- **Your full document number is never stored.** At most the last four characters, plus a *keyed
  fingerprint* — a code made from the number with a secret key, which lets the server recognise the same
  document again but cannot be turned back into the number without that key (which is kept out of the database
  and its backups — the key is the protection, as the privacy policy says).
- **Your Aadhaar number is never stored or shared.** We use offline verification only — the signed QR code
  printed on the card, or the printed text. We do not contact UIDAI and do not use Aadhaar authentication
  or e-KYC. You may use a passport, a national ID card or a driving licence instead.
- **What is kept:** an encrypted face template (a list of numbers describing your face, encrypted with a
  key kept apart from the database), **the name printed on your ID**, the document type and issuing
  country, its expiry date, whether the checks passed and what they scored, the times, which consent
  version you gave, the last four characters of the number, the keyed fingerprint, and whether the birth
  date on the ID agreed with your profile. That is the real list, including the parts that are not
  flattering.
- **What it is never used for:** no advertising, no profiling, no training models, no sale, no sharing,
  and no looking up who a face belongs to. There is exactly one comparison between accounts: your template
  is checked against other accounts' templates to notice one person opening several verified accounts. If
  a match is found, a person reviews it; nobody is blocked automatically.
- **How long:** until you delete your account, or until you ask us to delete just the verification data
  (write to `[contact email]` — your account then simply becomes unverified), and in any case no longer
  than 3 years after you last used Hey. Deleting your account in the app deletes the template immediately.

### 4. What the badge does not prove

The badge means *someone who could produce live-looking video of this face and a photo of this ID*. It
does not prove a human was at the camera. The server receives files, not a camera feed, so a modified app
could upload a pre-recorded or deepfaked video. The fix is platform attestation — Play Integrity on
Android, App Attest on iOS — verified on the server before a check is accepted. **That is not built yet.**
Until it is, treat the badge as meaningful but not conclusive.

### If you should not verify

If being identifiable is itself your risk — you are a journalist's source, an activist, a whistleblower,
anyone for whom a record linking your identity to an account is the threat — **do not verify, and
honestly, use Signal.** Hey is the wrong tool for you and we would rather say so than sell you something
that hurts you.

---

## What can you actually see?

### What the server cannot read

Message text, photos, videos, files and voice notes. The server stores one sealed envelope per receiving
device, and it has no key for any of them. The send endpoint has no text field at all — a message that
carries one is rejected outright, and there is a test that checks it. A call goes directly between the two
devices (or through a relay) and is never recorded.

### What the server does know

It has to know this much to deliver anything, and anyone who tells you otherwise is selling something:

- **Who sent a message to whom, or to which group, and when.** There is no sealed sender.
- **What type it was** — text, photo, file, voice note, video — **how big a file was**, the name and
  duration given with an upload, and whether it was read, opened, pinned, scheduled or deleted.
- **Which device** sent it and which device it is for.
- **A call log** — who called whom, voice or video, when it started, was answered, ended, and how.
- **Your profile**: name, @username, photo, headline, bio, company, title, location, website. Profiles are
  deliberately visible, because people have to be findable. You can make your account private so it does
  not appear in search.
- **Your connections**, the permissions you set per person, and who you blocked.
- **Groups**: names, descriptions, photos, who is a member or admin, and the short "joined" / "left"
  notices. **These are not end-to-end encrypted** — they are generated by the server and contain no
  message content, but the membership is plainly visible to the server.
- **Your phone number**, to sign you in. Never shown to anyone else, never searchable.
- **Your date of birth**, which you type yourself. Private — never shown on your profile, in search, or to
  your contacts. Used to check you are at least 13 and, if you verify, to compare with the ID.
- **When you were last online**, when you last sent a message, and how many verification attempts you have
  used today.
- **The length of your messages.** Ciphertext is stored at its natural length and there is no padding in
  version 1, so the server can see that one message was short and another was long.
- **Server logs.** In the documented production setup the server runs with access logging off, so there
  is no request log at all. The convenience launcher meant for a laptop does write one — IP address, time
  and request path, and some Hey paths contain user ids. If you run a Hey server, use the production
  setting.

### Two third parties worth naming

- **Cloudflare.** The documented deployment puts the server behind a Cloudflare tunnel, which means
  Cloudflare terminates TLS and handles every request on its way through. Your messages stay sealed —
  Cloudflare sees the same ciphertext the server does — but it sees the metadata, and it sees your phone
  number during sign-in. This is true of a great many services and almost none of them say it.
- **Google's public STUN server**, used by default to find a route for a call, sees your IP address. So
  does the person you are calling, as with any direct call.

### One more thing, said before anyone finds it

The operator audit trail records the IP address behind every decision made on the review site. That is
normally the operator's own — except for an identity recovery, where it is **yours**, because there it is
you who made the decision. The audit trail is kept after an account is gone, which is the point of an
audit trail, and there is no deletion schedule for it today.

**This is where Signal is better than us.** Sealed sender and private contact discovery exist precisely to
shrink that list, and Hey has neither. Our honest position is that metadata the operator can see is still
a much better deal than content an advertising company can monetise — but it is not the same as "we see
nothing", and we will not say that.

### The one case where we see message text

If you report someone, the report sends us the reason, your note, **the messages you chose to include**,
and what their profile or the group looked like at the time. That is the only way the operator ever sees
message text, and only the messages the reporter disclosed. It works that way because otherwise there
would be no way to act on abuse at all.

### Notifications

A message notification says only "Hey — New message". No text, no sender name. It also carries a
scrambled per-chat code, so your phone can stack one chat's notifications together, and the number of
chats with something unread — Apple and Google cannot turn that code back into a person or a group.

An incoming-call notification is different: it does carry the caller's display name and account id,
because your phone's call screen has to show who is calling before you answer. If you never want a name to
reach Apple or Google, do not accept calls on Hey.

---

## How do I check any of this, rather than taking your word for it?

This is the question we most want asked.

1. **In the app, on any message.** Long-press → "What the server sees". It prints what the server stores
   and sends for that message, next to the readable text your phone decrypted. `"text"` is `null`.
2. **In the app, on any conversation.** Tap the lock or the alias → the line page: both people's devices
   and key fingerprints, whether the line is sealed, and "What the server holds for this line" — the raw
   envelope of the last message.
3. **Compare codes with the person you are talking to.** Every conversation has a pair alias,
   `PAIR-XXXX-XXXX-XXXX-XXXX`, computed independently on both phones from both identity keys. The phone
   apps never ask the server for it. If the two of you read the same code aloud, nobody is in the middle of
   your chat. (A call has no code of its own yet; its set-up passes through the server.) Scanning the
   other person's QR code seals the line.
4. **Watch for a re-issued line.** Each phone remembers the identity key of every contact it has seen. If
   the server ever returns a different key for someone, the app says so — *"{Name}'s line was re-issued —
   verify it again"* — drops the sealed state and makes you verify again. It tells you *after* alerting
   you, never silently. That alert is what a server trying to insert itself would have to survive.
5. **Read the specification.** `docs/PROTOCOL.md` is the real thing, not a summary: the key derivation, the
   envelope format, the exact bytes. It is served by the server itself and sits in the public repository.
6. **Read the verification document.** `docs/VERIFICATION.md` is unusual and we would rather you judge us
   on it than on this page. It contains every threshold, what was measured, and a "Known limits" section
   that lists the cases the system gets wrong on purpose.
   Alongside it, `docs/trust/WHAT-WE-CANNOT-SEE.md` is a category-by-category inventory of what the server
   holds and for how long, each line naming the file it was checked in, and
   `docs/trust/VERIFY-IT-YOURSELF.md` walks from a ten-second check to what an independent auditor would
   need.
7. **Check the vectors agree.** `tools/check-vectors.sh` confirms that the Android app, the iPhone app and
   the server all assert byte-identical protocol test vectors. Three copies drifting apart would each pass
   their own tests and fail in the real world; this is the check that stops that.
8. **Read the code.** The repository is public: `github.com/hey809/heyapp`. The server has more than 900 tests,
   the Android app over 130 JVM unit tests, the iPhone app over 100 (20 Dec 2026).

**A caveat we have to give you:** the repository has no licence file yet, so the source is readable but it
is not formally open source — you cannot legally fork or redistribute it until that changes. You can read
and check everything; that is a licensing gap, not a transparency one. Which licence to choose is still to be decided.

---

## What happens if you get hacked?

We would rather answer this before it happens than after.

**What an attacker with the database and the server would get:** every piece of metadata in the list
above. Profiles, connections, group memberships, the call log, who messaged whom and when. The encrypted
envelopes, which they cannot read. Encrypted face templates — the key is kept apart from the database, so
getting the database alone does not get the templates, and getting both does. The name printed on each
verified ID, document type, country, expiry, the last four characters of the number, and the keyed
fingerprints. Any reports that were filed, including the messages reporters chose to disclose. Up to
`[backup retention]` days of database backups, which contain the same unreadable envelopes.

**What they would not get:** your message text, your photos, your files, your camera frames, your ID
photos (unless one happened to be inside the 7-day review window), or any full document number.

**What they could do going forward:** this is the part most answers skip. An attacker controlling the
server could hand your contact's phone a *different* identity key and try to sit in the middle of new
messages. They cannot read anything already sent. If the phone had already seen the real key, the swap is
not quiet: it raises the "line was re-issued" alert and drops the sealed state. If the two of you had
never talked before, the phone has nothing to compare against — **only comparing the pair alias in person
catches that.** That is exactly why the pair alias is in the app and why we ask you to compare it.

Two things a hostile server could do that comparing codes does **not** catch today, both found by our own
security review (`docs/SECURITY-AUDIT.md`, "Night 2") and still open:

- **Add a hidden recipient to a group.** Group membership is not signed: the phones encrypt each group
  message to every member the server lists, and do not yet check that list against the members you see
  (N2-M5). One-to-one chats are not affected that way — every device must be signed by the person's own
  identity key, which is what the pair alias checks.
- **Move a message to a different chat** with the same sender — from a group into your one-to-one chat, for
  example. Nothing sealed inside a message says which conversation it belongs to yet (N2-M3).

A third, now fixed: in builds before 21 Dec a verify link opened from a message could mark a line "sealed"
without an in-person scan (N2-H3). Now only the camera scan seals; if you sealed a line from a link in an older
build, scan again in person.

**What we would do:** take the server down first and investigate second; say what happened, what was
reached, and when, including the parts that look bad; and notify as the law requires — India's DPDP Act
2023 has breach-notification duties and so does the GDPR where it applies.

**No system is perfectly secure, including this one.** There has been no external security audit. That is
not a thing we are hiding behind a disclaimer; it is a real gap and we have said where it is.

---

## What happens if you are subpoenaed?

**We hand over what the server has, when the law requires it, and nothing else — because there is nothing
else.** We cannot decrypt messages. There is no key on the server that opens an envelope, which is a
property of the design and not a policy we could be ordered to change. An order to produce message
content produces sealed envelopes.

What a valid legal order *can* get is the metadata list above: who you messaged, when, how often, from
which device, your profile, your connections, your group memberships, your call log, and — if you
verified — the name on your ID, the document type and country, and your encrypted face template.

**Think about what that means for you.** For most people it is an acceptable trade: nobody reads what you
said. If a social graph is itself the thing that would harm you, Hey is not sufficient protection and we
would rather you knew that now. Signal holds less. Tails and an anonymous network hold less still.

We will not claim a warrant canary, a jurisdiction that protects you, or a policy of resistance we cannot
back. `[Operator legal name]` operates this service under `[jurisdiction]`, and the honest statement is
that a small operator complies with lawful orders. The protection is in what the server does not have.

---

## Who are you?

`[Operator legal name]`, `[address]`, contact `[contact email]`. Fill these in before publishing — and if
you are reading this question on a live page and still see square brackets, that is a fair thing to hold
against us.

The truthful version: Hey is built by one developer. There is no security team, no funding, no board, no
audit and no history of operating a service for strangers. You are being asked to trust someone you have
never heard of with your messages, and that is a lot to ask.

Which is why the answer to "who are you" is not a biography. It is: **the code is public, the protocol is
specified, the verification document lists its own failures, and the app shows you the server's record.**
Everything we claim is checkable by someone who does not trust us at all. That is the only form of trust
we have any right to ask for at this stage, and anyone who tells you that a founder's story is a security
property is selling something.

---

## Smaller questions, straight answers

**Can I use Hey without a phone number?** No. Sign-in is by SMS code to a phone number, as with WhatsApp
and Signal. It is never shown to other people and cannot be searched.

**Why does it ask for a server address?** Because Hey connects to a Hey server, and you can run your own —
the server is in the same public repository. It is also the awkwardest step in the app, and we know it.
A server you run is a server where even the metadata above is yours.

**Can I message someone on a different Hey server?** No. There is no federation. Everyone in a
conversation has to be on the same server. This is a real limitation and the main reason Hey works best
for a group that joins together.

**Are my chats backed up?** No, deliberately. Keys never leave the phone, and the Android app disables
cloud backup of its own data. Lose the phone and the old messages cannot be opened again — not by you and
not by anybody. If that is unacceptable, WhatsApp's backup is the feature you want, with the exposure
that comes with it.

**What if I get a new phone?** New keys, so your contacts see the "line was re-issued" alert and verify
you again. Your old messages do not come back. If you also changed number and had verified an ID, the app
can offer to move your verification across — and that **deletes the old account entirely**, after showing
you its number with most digits hidden and making you type DELETE. There is no undo.

**Does a view-once photo really disappear?** It is deleted from the server when opened, and while it is
open the app watches for a screenshot and looks at your own front camera for another phone pointed at the
screen. **That decision is made on the viewer's phone** — no image from your camera is sent anywhere, to
us or to the sender; only a flag saying the photo was closed and which of the two reasons it was. It is a
courtesy, not a guarantee. A screen can always be photographed some other way. Treat it as such.

**Are group chats encrypted?** The messages are — one sealed envelope per device of every member. The
group's name, description, photo, membership and the "joined" / "left" notices are not; the server
generates those and can see them. And membership is not signed yet: a hostile server could add a hidden
recipient without the members seeing it (security review N2-M5, open). Groups are the weaker promise;
one-to-one chats with a compared pair alias are the strong one.

**Is there forward secrecy?** Partly, and less than Signal's. Each message uses a fresh ephemeral key on
the sender's side, and the receiver's prekeys rotate weekly, with the previous one kept 14 days so late
messages still open. So a stolen prekey opens at most the last two weeks. There is no double ratchet in
v1, which means no post-compromise healing. `PROTOCOL.md` §2 states this; we are not hiding it in a
footnote.

**Has this been audited?** No. Not by anyone. The server has more than 900 tests, the Android app over 130, the
iPhone app over 100, and all three assert byte-identical protocol vectors — that is evidence the three implementations
agree with each other, not that an expert has reviewed the design.

**Is Hey for children?** No. You must be at least 13, and older where your country requires it. The date
of birth is self-declared and anyone can type a different year, so this stops a form, not a determined
person. We are not pretending it is more than that.

**How do you make money?** Not from your data — no advertising, no profiling, no sale, no sharing, no
combining with other sources. Beyond that, there is no revenue model yet, and that is an open question
rather than a secret. Be suspicious of a free privacy app that will not tell you this; the honest version
is that this one has not solved it either.

**Can I delete everything?** Yes, in the app, without contacting anyone. It immediately and permanently
removes your account, profile, photos, face template, ID check result and any ID photo awaiting review,
connections, requests, blocks, messages you sent or received, your messages in groups, call log, devices
and push tokens. Three things survive and you should know which: reports other people filed about you,
reports you filed (kept without your identity), and the audit trail of operator decisions already made.
