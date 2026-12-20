# How Hey keeps your messages private

Written for anyone. No background needed. Every technical word is explained the first time it appears.

If you want to check any of this rather than take our word for it, that is the whole point — see
[VERIFY-IT-YOURSELF.md](VERIFY-IT-YOURSELF.md). If you want the exact list of what our server does and does not
hold, see [WHAT-WE-CANNOT-SEE.md](WHAT-WE-CANNOT-SEE.md).

---

## The short version

Every messenger says "your messages are encrypted." Most of them are telling the truth. The part almost nobody
mentions is that you still have to trust the company to hand you the right key — and if they handed you the
wrong one, nothing on your screen would look different.

Hey's claim is not "we encrypt your messages." It is **"you do not have to take our word for it."**

Hey shows you and the person you are talking to a short code — a **pair alias**, like
`PAIR-HWUO-LKGY-KMLC-NG3F`. Both of your phones work it out on their own. The server never produces it and never
sees it. If you read yours aloud and it matches theirs, then nobody is sitting in the middle of your conversation.
If somebody is, the two codes cannot match.

That one comparison is the difference between "trust us" and "check us."

---

## The padlock on the counter

Here is what encrypted messaging actually is, with no cryptography in it.

### Sending

You want to send me a letter nobody else can read. So I buy a padlock. I keep the only key in my pocket, and I
leave the padlock **open** on a public counter, where anyone can pick it up.

You walk in, take my padlock off the counter, put your letter in a box, and snap my padlock shut on it. Now the
box is locked, and you cannot open it again — you never had the key. You hand the box to a courier.

The courier carries a locked box to me. If the courier is curious, there is nothing to be curious about. If the
courier is robbed, the robber gets a locked box. If a court orders the courier to hand over your letter, the
courier can hand over a locked box and nothing more.

> **This is what "public key cryptography" means.** The open padlock is the *public key* — it is safe to give to
> anybody, including strangers, including the courier. The key in my pocket is the *private key* — it never
> leaves my pocket. Anyone can lock; only I can unlock.

### Receiving — the half that usually gets left out

Now look at it from my side, because this is where the real question lives.

A box arrives. I open it with my key, because the padlock on it is mine. Fine. But stop and ask: **how do I know
this letter came from you?**

I don't, from the padlock alone. Anyone could have taken my padlock off the counter. The padlock proves the
letter was meant for me. It proves nothing about who sent it.

So Hey does one more thing. When you lock the box, you also mix in something only *you* have — your own private
key — in a way that only my key can undo. When the box opens correctly on my side, that is proof it was locked by
someone holding your private key. Not just "somebody sent this to me", but "you sent this to me."

> **Jargon, glossed:** in the protocol this is the step called `dh2`. Three secret handshakes go into the lock
> (`dh1`, `dh2`, `dh3`); `dh2` is the one that uses your long-term key, and so it is the one that proves it was
> you. The exact recipe is in [PROTOCOL.md §2](../PROTOCOL.md).

So far, so good. Both directions covered. Your letters are locked; mine open; each of us knows who the other is.

**And this is exactly where every ordinary encrypted messenger stops. It is also where the hole is.**

### The hole: who runs the counter?

You did not get my padlock from my hand. You got it from the counter.

**The counter is run by the courier.**

Suppose the courier is dishonest, just once, just for you and me. When you reach for my padlock, the courier
quietly puts one of *his* padlocks there instead. You take it. You lock your letter inside. You hand the box over.

The courier opens it — it is his padlock, he has the key. He reads your letter. Then he puts it in a fresh box,
snaps **my real padlock** on it, and delivers it to me. I open it with my key. I read your letter. I reply. The
same thing happens in reverse.

Both of us got our letters. Both of us saw exactly what we expected to see. Nothing was slow, nothing failed,
nothing looked wrong. And the courier read every word.

> **This is called a "man in the middle" attack.** The middle is not a hacker on your Wi-Fi — encryption already
> stops that person cold. The middle is whoever hands out the padlocks. Which is to say: the company.
>
> This is a real, structural hole in plain end-to-end encryption, not a theoretical one. It does not need a
> broken algorithm or a government back door. It needs one dishonest counter, for one pair of people, for one
> afternoon. Nobody would know.

Encryption alone cannot close this hole. The maths is fine. The problem is upstream of the maths: you were handed
the wrong padlock in the first place, and you had no way to tell.

### What Hey adds: the serial number

Every padlock has a serial number stamped into the metal. It comes from the shape of the padlock itself — change
the padlock, and you change the number. You cannot order a different padlock that carries the same number.

When you and I are connected, your phone does this:

1. It takes **your** padlock's serial number and **my** padlock's serial number.
2. It puts the two in a fixed order (so we both get the same answer regardless of who is "first") and mashes them
   together by a published recipe.
3. Out comes one short code: `PAIR-HWUO-LKGY-KMLC-NG3F`.

My phone does the identical thing, from the two padlocks it is holding.

Now: **if the courier swapped either padlock, he changed one of the two serial numbers.** You would be mixing
*his* number with mine; I would be mixing *your* number with his. Two different inputs, two different codes. The
codes cannot match. There is no padlock he can forge that produces the number he needs.

So you phone me, or we stand next to each other, and you read yours out and I read mine out. Four groups of four
characters. Ten seconds.

- **They match** → nobody swapped anything. Your padlock is genuinely mine, mine is genuinely yours. Hey draws a
  small brass seal next to your name, on that device, and you never have to do it again unless something changes.
- **They don't match** → somebody is in the middle. Stop and find out why before you say anything else.

And here is the part that makes it worth anything at all: **neither phone asks the server for this code.** Each
one works it out itself, from the padlocks it already has. There is nowhere for the server to put a convenient
answer. If we had to ask the server what the code was, the server could simply tell us both the same nice-looking
code and go on reading our mail. It doesn't, and it can't, because we never ask.

> **The jargon:** your padlock's serial number is your *fingerprint* — a short, fixed-length summary of your key
> that cannot be worked backwards into the key. The combined code is your *pair alias*, also called a *safety
> number* in other apps. Hey computes it as
> `H20("HeyPair/v1" || smaller key || larger key)`, takes the first 10 bytes and writes them in base32 — the
> letters A–Z and the digits 2–7 only, so there is no "is that a zero or an O?" when you read it out.
> [PROTOCOL.md §1.3](../PROTOCOL.md) is the exact definition. You can reproduce the example above with about
> fifteen lines of code; we show you how in [VERIFY-IT-YOURSELF.md](VERIFY-IT-YOURSELF.md).

### Scanning instead of reading

If you are in the same room, you can skip the reading aloud: each of you shows a QR code and the other scans it.
The QR carries the padlock itself, so your phone can compare it directly against the padlock it was given for
that person. Same check, less talking. In Hey, open a chat and tap the lock, or tap the alias — the page is
called **the line**.

Hey also puts your padlock into your invite QR code. On iPhone, if somebody adds you by scanning your invite code
in person, their line with you is sealed from the very first message. (On Android, scanning an invite connects you;
seal the line afterwards by scanning each other's code on the line page.)

> **Only your camera seals a line.** A seal is only worth something if it came from your own camera reading the
> other person's screen — a channel the server cannot touch. Our own security review (N2-H3, December 2026) found
> that earlier builds also let a verify or invite *link* opened from a message, or a code pasted into "type a code",
> seal a line — and a server in the middle could rewrite such a link. Fixed on both apps on 21 Dec: links and typed
> codes now only *compare* ("that code matches the key this phone holds… scan their code in person to seal"); only
> the camera scan seals. If you sealed a line by tapping a link in an older build, scan again in person.

### What comparing codes does not cover yet

Comparing the pair alias proves that the identity key you hold for someone is really theirs, and every one of
their devices must be signed by that key — so in a **one-to-one chat** a server cannot slip in an extra device
without the codes giving it away. Two things it does not prove, both open in this version (security review
`docs/SECURITY-AUDIT.md`, N2-M5 and N2-M3):

- **Group membership is not signed.** Your phone encrypts each group message to every member the server lists,
  and does not yet check that list against the members you see. A hostile server could add a hidden recipient.
- **A message does not carry its conversation inside the seal.** A hostile server could move a message from one
  chat to another chat with the same sender (from a group into your one-to-one chat, say). It still could not read
  it or change a word of it.

---

## What this protects you from, and what it does not

An honest limit stated up front is worth more than a sweeping promise. So, plainly:

### What end-to-end encryption does protect

- **Anyone watching the network.** Someone on the same café Wi-Fi, your internet provider, a network operator.
  They see locked boxes going past.
- **Anyone who steals the server, or its database, or a backup.** They get locked boxes. The keys are not there
  — they are on phones.
- **Us.** The people who run the Hey server cannot read your messages. Not "will not" — cannot. There is no
  button. The server receives the box already locked and has never held a key.
- **Anyone who asks us for your messages, including a court.** We can only hand over what we have. We have
  locked boxes.

### What it does not protect

- **The other person.** They can read what you sent them — that is the point — and they can screenshot it,
  photograph it, forward it, or show it to someone. Hey's view-once photos warn you about a screenshot or a
  camera pointed at the screen, but that is a courtesy, not a guarantee. A screen can always be photographed by
  some other means.
- **Your own phone.** If someone unlocks your phone, they read your chats, the same as if they picked up your
  diary. Hey can lock itself behind your PIN or Face ID; use it.
- **Who you talk to, and when.** The server has to know where to deliver a message, so it necessarily knows that
  you sent something to a particular person at a particular time. It does not know what. This is called
  *metadata*, we cannot encrypt it away, and [WHAT-WE-CANNOT-SEE.md](WHAT-WE-CANNOT-SEE.md) sets out exactly what
  it amounts to.
- **Your profile.** Your name, @username, photo, headline and bio are deliberately visible, because people have
  to be able to find you. Your profile photo is stored as an ordinary image file. If you would rather we could
  not see a picture of you, don't set one.
- **Calls — not in the same way.** Call audio and video go directly between the two phones and are encrypted in
  transit, and we never record them. But to set a call up, the two phones swap connection details *through the
  server*, and there is no pair alias for a call: nothing you can read aloud to check that the server passed
  those details along honestly. So a call is private from everyone **except, in theory, a Hey server that had
  been modified to attack it**. We don't do that. We are telling you it is possible because it is, and because
  the chat is the stronger of the two promises. Keep the things that matter most in the chat.
- **Group membership and group admin notices.** Who is in a group, the group's name and description, and the
  little "Aarav added Priya" notices are plain text on the server. The messages inside the group are not.
- **Everything before you check the code.** Until you compare the pair alias (or scan the QR), you are in exactly
  the position a WhatsApp user is in: encrypted, but trusting us to have handed you the right padlock. Hey's
  advantage is that you *can* step out of that position in ten seconds. It is not automatic.

### One more honest limit: the alert, not the block

A phone remembers the padlock it has seen for each person. If the server ever hands it a *different* padlock for
someone, Hey does not silently accept it. It shows a red line in the chat —
**"⟳ Priya's line was re-issued — verify it again"** — and takes the brass seal away.

But it then goes on using the new padlock. It has to: the commonest reason a padlock changes is completely
innocent. People get new phones and reinstall apps, and a new install makes new keys.

So that alert is a **warning, not a wall**. If you ignore it, you are sending to whatever padlock the server just
gave you. If you see it and you weren't expecting it — no new phone, no reinstall at their end — don't ignore it.
Compare the code again before you say anything you mind being read.

---

## A few more things worth knowing

**Each of your devices has its own keys.** Your phone and each browser you link have their own padlocks. A message
is locked separately for every one of them, so every device can read it. Your phone is the boss: it signs each
browser's keys, and other people's phones only send to browsers *your* phone has signed. Log a browser out from
your phone and its keys stop working immediately. Nothing in a browser can ever be as safe as a phone — a browser
has to keep its keys in ordinary browser storage, and no web app can do better than that, so treat a shared
computer as shared.

**Verification lives on the device, not the account.** Sealing a line on your phone does not seal it in your
browser. Nothing about it is stored on our server. That is deliberate: if the seal lived on the server, the
server could grant itself one.

**Files are locked once, separately.** A photo or a file is locked with its own fresh key, and that key travels
inside the sealed message. The server gets a blob of bytes it cannot identify. Your phone checks the blob's
fingerprint before unlocking it, so a tampered file is refused rather than opened.

**Old keys expire, slowly.** Each device replaces one of its keys every week and throws the previous one away
after two weeks. So a key stolen from a phone today unlocks at most the last fortnight of messages, not
everything you ever sent. To be clear about what this is *not*: Hey version 1 does not have a "double ratchet",
the mechanism WhatsApp and Signal use to give every single message its own key. Two weeks is the real limit and
we are not going to round it down to zero.

**There are no backups of your chats.** Not ours, not iCloud, not Google Drive. Hey turns Android's cloud backup
off and stores its keys where iCloud cannot reach them. The flip side is real and you should know it before it
happens: **if you lose your phone, you lose your message history.** We cannot restore it. Nobody can. That is
what it costs to be unable to read your messages.

**Nothing here is secret.** The whole protocol — every key, every byte, the exact recipes behind every claim on
this page — is published at [PROTOCOL.md](../PROTOCOL.md), and the code that implements it is public. Security
that depends on a secret design is not security. Go and look.
