# Verify it yourself

Hey's claim is "you do not have to take our word for it." That claim is worth nothing unless somebody actually
checks. This page is how.

It is written in four layers, from ten seconds to a full audit. Start wherever you like.

- [Layer 1 — compare the code with a friend](#layer-1--compare-the-code-with-a-friend) (10 seconds, no skills)
- [Layer 2 — look at what the server holds for your own chat](#layer-2--look-at-what-the-server-holds-for-your-own-chat) (1 minute, no skills)
- [Layer 3 — reproduce the cryptography from the specification](#layer-3--reproduce-the-cryptography-from-the-specification) (an hour, if you can run a script)
- [Layer 4 — what an independent auditor would need](#layer-4--what-an-independent-auditor-would-need)

Everything referred to here is public: the repository is **<https://github.com/hey809/heyapp>**, the protocol is
[`docs/PROTOCOL.md`](../PROTOCOL.md), and the test vectors are `server/PROTOCOL-vectors.json`.

---

## Layer 1 — compare the code with a friend

This is the one that matters, and it is the one almost nobody does. It takes ten seconds and it closes the only
hole that encryption alone cannot close (the explanation of *why* is in
[HOW-IT-WORKS.md](HOW-IT-WORKS.md)).

1. Open your chat with someone and tap the lock, or tap the code under their name. You land on **the line**.
2. At the top is a code like `PAIR-HWUO-LKGY-KMLC-NG3F`.
3. Get them to open the same page. Over the phone, in person, over any channel where you would recognise their
   voice or their face.
4. **Read yours out. Have them read theirs out.** Four groups of four characters each. The alphabet is the
   letters A–Z and the digits 2–7 only — there is no zero, one, eight or nine, so there is nothing to misread.
5. If you are in the same room you can skip the reading: show each other the QR code on that page and tap
   **Scan their code**. Same check, less talking.

**If they match**, a brass seal appears next to their name in the chat and the chat list. Nobody is in the middle
of your one-to-one chat, and you are done — you never have to repeat it unless Hey tells you something changed.
(One limit: this does not prove who is in a *group* — group membership is not signed yet, N2-M5. And a seal now
comes only from the camera scan; builds before 21 Dec also sealed from an opened link, N2-H3. See
[HOW-IT-WORKS.md](HOW-IT-WORKS.md), "What comparing codes does not cover yet".)

**If they do not match**, something is wrong. Do not shrug and carry on. Either one of you is looking at the wrong
chat, or somebody has got between you.

### Why this check cannot be faked

The code is not fetched. **Each phone works it out from the two keys it is holding**, by a published recipe —
`H20("HeyPair/v1" || smaller key || larger key)`, first ten bytes, written in base32
([PROTOCOL.md §1.3](../PROTOCOL.md)). The server is never asked what the code is, so there is nowhere for it to
put a convenient answer. Anybody substituting a key changes one of the two inputs, and two different inputs give
two different codes. You can confirm the recipe really does produce that code yourself in Layer 3.

> **One gap to be aware of**, because we would rather you heard it here. The Hey app's line page currently says
> *"When you're together, let them scan this. Then scan theirs."* — it offers the in-person route and does not
> yet spell out that you can simply read the code aloud over a call, which works from anywhere. The web app's
> line page does say it. Until the phone wording catches up: you can read it aloud, and it is just as good.

---

## Layer 2 — look at what the server holds for your own chat

You do not have to trust our inventory of what the server keeps. Hey will show you, for your own messages.

- **On the line page**, at the bottom, is a section headed **"What the server holds for this line."** It prints
  the raw envelope for the most recent message: the recipient device, the sending device, an ephemeral public
  key, which prekey was used, a nonce, and a block of ciphertext. That is the whole record. There is no text
  field in it, because there is no text field in the database.
- **Long-press any message** and choose **"What the server sees."** Hey shows that message's envelope next to the
  readable text you are looking at. Compare the two. One of them is on your phone; the other is what we store.

The same picture is laid out in plain sentences in the app, under **Settings → Privacy & encryption**, and on the
web at `/privacy`.

---

## Layer 3 — reproduce the cryptography from the specification

This is where a sceptic earns their scepticism. The point of this layer is that you never have to run Hey's code
to check Hey's claims: you implement the specification yourself, in whatever language you like, and see whether
your numbers match ours.

### What the vectors are

`server/PROTOCOL-vectors.json` is a file of fixed inputs and expected outputs for every operation in the
protocol: two users' key seeds, derived public keys, fingerprints, device certificates, a signed prekey and its
signature, all three Diffie–Hellman results, the derived message key, the exact additional-data string, the
expected ciphertext byte for byte, a file encryption with its hash, and the expected pair alias.

It is deliberately boring, and that is the feature. Boring fixed values are something three separate
implementations can be held to.

```
sha256  3505038d21e295f2f294b7244d52b7d46a28c590dfa65362e1f79a6179bb7fe3
md5     8b5d2d1f1c75f6e35f111e8f6fad0f5b
```

### Check that the three platforms are using the same file

Each platform keeps its own copy, because each test runner needs it on its own classpath or in its own bundle.
Three copies that had quietly drifted apart would each pass their own suite and fail in the real world, so there
is a script whose only job is to compare them:

```bash
./tools/check-vectors.sh
```

**We ran it. It passes:**

```
ok   ios/HeyTests/Resources/PROTOCOL-vectors.json
ok   android/app/src/sharedTest/resources/PROTOCOL-vectors.json

All three copies identical (8b5d2d1f1c75…).
```

### Reproduce the pair alias from scratch

This is the single most important number on this page, because it is the one you read aloud. Everything it needs
is in Python's standard library plus one well-known cryptography package, and none of it is Hey's code:

```python
import json, hashlib
from nacl.bindings import crypto_sign_seed_keypair

v   = json.load(open("server/PROTOCOL-vectors.json"))
apk = crypto_sign_seed_keypair(bytes.fromhex(v["users"]["alice"]["sign_seed"]["hex"]))[0]
bpk = crypto_sign_seed_keypair(bytes.fromhex(v["users"]["bob"]["sign_seed"]["hex"]))[0]

lo, hi = (apk, bpk) if apk < bpk else (bpk, apk)          # §1.3: raw-byte order
pair   = hashlib.blake2b(b"HeyPair/v1" + lo + hi, digest_size=20).digest()

A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"                     # RFC 4648 base32
def b32(bs):
    out, acc, bits = "", 0, 0
    for ch in bs:
        acc, bits = (acc << 8) | ch, bits + 8
        while bits >= 5:
            out, bits = out + A[(acc >> (bits - 5)) & 31], bits - 5
    return out + (A[(acc << (5 - bits)) & 31] if bits else "")

s = b32(pair[:10])
print("PAIR-" + "-".join(s[i:i+4] for i in (0, 4, 8, 12)))
print("expected:", v["pair"]["alias"])
```

Both lines print `PAIR-HWUO-LKGY-KMLC-NG3F`.

Note what that proves. `crypto_generichash(20, x)` in the specification is BLAKE2b with a 20-byte digest, which
is `hashlib.blake2b(x, digest_size=20)` — no libsodium needed for this part at all. You can work the pair alias
out with a hash function and a base32 table, from the specification text alone.

### Reproduce the whole protocol

The same approach extends to every other value. Written out as a fourth, independent implementation — Python,
PyNaCl and `hashlib`, written from [`PROTOCOL.md`](../PROTOCOL.md) and never calling any Hey code — **every
single vector reproduces**:

| Checked from the specification | Result |
|---|---|
| Alice's Ed25519 identity key from her seed | ✅ |
| Alice's X25519 keys derived from her Ed25519 keys | ✅ |
| Bob's X25519 public key derived from his Ed25519 key | ✅ |
| Both fingerprints: `H20("HeyFP/v1" \|\| sign_pk)` | ✅ |
| Bob's signed prekey signature verifies | ✅ |
| Alice's self-certificate `sign(sk, "HeyDevice/v1" \|\| device_id \|\| sign_pk)` | ✅ |
| The certificate Alice issues for her linked browser | ✅ |
| `dh1`, `dh2`, `dh3` (sender side) | ✅ |
| The derived message key `H("HeyMsgKey/v1" \|\| dh1 \|\| dh2 \|\| dh3)` | ✅ |
| The additional-data string, byte for byte | ✅ |
| The envelope ciphertext, byte for byte | ✅ |
| **The receiver's side** — different keys, same three secrets, decrypts to the expected plaintext | ✅ |
| The file blob and its hash | ✅ |
| The pair bytes and the pair alias | ✅ |

The receiver row is the one worth pausing on: the recipient reaches the same key from entirely different private
keys (`dh1 = spk.sk · eph.pk`, `dh2 = spk.sk · sender_idx.pk`, `dh3 = idx.sk · eph.pk`), which is the whole
mechanism, and it works.

### What the three platforms assert, and what has actually been run

Be precise about this, because it is easy to overstate:

| | The assertions exist | Have they been run? |
|---|---|---|
| **Server** (Python, 752 tests) | `server/tests/test_e2ee.py` — certificate and prekey signature verification, one envelope per active device, bundle visibility rules, re-issue on reinstall, prekey rotation | ✅ **Yes.** `cd server && python -m pytest -q tests` → 752 passed. |
| **Android** (`ProtocolVectorChecks.kt`) | ~18 shared checks over the vectors, including the pair alias byte for byte and the `PAIR-[A-Z2-7]{4}×4` format | ⚠️ **Not in this environment.** The Linux harness only *type-checks* the test against a hand-written libsodium stub and says so in its own header: "It asserts no bytes." Running the assertions needs a device or `./gradlew test`. |
| **iOS** (`ProtocolVectorTests.swift`) | 18 tests over the same vectors | ⚠️ **Not in this environment.** The Linux harness builds and runs `CoreTests.swift` only (38 tests, all passing, including a two-phone seal-and-open round trip with real libsodium). The vector tests need Xcode. |

So the honest form of the claim is: **"All three platforms assert the shared vectors byte for byte"** describes
code that exists and is pinned to one identical file — but the Android and iOS assertions have not yet been
executed anywhere we can show you. Anyone with Xcode or an Android device can execute them today; until somebody
does, the cross-platform guarantee rests on three implementations of one published, independently reproducible
specification, and not on three green test runs.

The claim to make in the meantime is the one above: the specification is public, the vectors are fixed and
identical across all three platforms, and a stranger can reproduce every value in an afternoon in a language of
their choosing. We did.

### Read the code itself

Short list, if you want to go straight to the parts that matter:

| What | Where |
|---|---|
| The protocol | [`docs/PROTOCOL.md`](../PROTOCOL.md) |
| Test vectors | `server/PROTOCOL-vectors.json` |
| The pair alias, on each platform | `android/.../crypto/HeyCrypto.kt` (`pairAlias`), `ios/Hey/Core/Crypto/HeyCrypto.swift` (`pairAlias`) |
| Bundle checking — refusing a device the account did not sign | `HeyCrypto.checkBundleDevice` on both platforms; `android/.../crypto/E2ee.kt` (`accept`), `ios/Hey/Core/E2ee.swift` |
| What the server can do with keys (verify signatures; nothing else) | `server/app/e2ee.py` |
| What the server stores | `server/app/models.py` (`Message`, `Envelope`, `Attachment`, `VerifyState`) |
| Why no plaintext can be sent | `server/app/schemas.py` (`MessageIn`, and `Strict` → `extra: forbid`) |
| Encryption at rest for verification data | `server/app/verify/store.py` |

---

## Layer 4 — what an independent auditor would need

For anyone being asked to sign their name under a review, here is what the job requires and where the current
limits are. We would rather publish this list than be handed it.

### What we can hand over today

1. **The protocol specification** — `docs/PROTOCOL.md`, complete, naming every primitive and every domain
   separation string.
2. **The full source** of the server and both apps, in one public repository.
3. **The test vectors**, provably identical across all three platforms, with a script that proves it.
4. **The server test suite** — 752 passing tests, runnable in about a minute on any machine with Python.
5. **This inventory** — [`WHAT-WE-CANNOT-SEE.md`](WHAT-WE-CANNOT-SEE.md) — written from the code, with file
   references, including the places where the code falls short of what it would be nice to claim.
6. **The claims register** — [`CLAIMS.md`](CLAIMS.md) — which marks every public claim as verified, qualified, or
   not to be made, so a reviewer can start from a list of things to disprove.

### What an auditor would ask for that we do not have yet

Stating these is not a confession; it is the difference between a security review and a press release.

1. **Reproducible builds.** Nothing today lets a user confirm that the app in the Play Store or the App Store was
   built from the public source. This is the biggest structural gap in the "check us" story: all of Layer 3
   verifies the *published* code, not the *shipped binary*.
2. **Executed vector tests on Android and iOS.** See the table above. CI that runs them on both platforms, with
   public logs.
3. **A published protocol review.** The construction is a sensible, conventional use of libsodium primitives, but
   it has not been reviewed by a cryptographer outside the project. In particular an auditor should look at: the
   absence of a double ratchet (so forward secrecy is bounded at roughly two weeks rather than per message); the
   absence of message padding (so ciphertext length leaks message length); and whether the three-DH construction
   has any weakness in the multi-device fan-out, where one plaintext is sealed independently to every device.
4. **Verified calls.** Call setup is relayed through the server and nothing binds the media keys to Hey's
   identity keys, so there is no pair alias for a call. This is a known design limit, already stated in the
   privacy policy and in [HOW-IT-WORKS.md](HOW-IT-WORKS.md), and it is the obvious next thing to close.
5. **Metadata minimisation.** The server stores who-talked-to-whom-and-when indefinitely by default and the
   ciphertext alongside it. Nothing deletes a delivered message unless a user asks. An auditor would reasonably
   ask why not, and we do not currently have a good answer.
6. **Transparency reporting.** No published record of government or law-enforcement requests, because there have
   been none yet and there is no process for publishing them when there are.
7. **A third-party penetration test** of the server, the operator review site, and the account-recovery flow —
   the recovery flow in particular, because it is the one path in the whole product that can **delete** another
   person's account, and it is gated on a face comparison.

### What a reviewer should try to break first

Offered in good faith, because a review that only reads the happy path is not a review:

- Substitute a key in a `GET /api/keys/{user_id}` response and confirm that the receiving app refuses it or warns.
  (It should: `checkBundleDevice` requires a certificate signed by the account's identity key, and a changed
  identity key raises the "line re-issued" warning.)
- Confirm the warning is only a warning. **It is.** The app records the new key, drops the seal, shows a red
  line, and carries on with the new key — the commonest reason a key changes is a reinstall. A user who ignores
  the warning is not protected by it. We think the warning is the right design; we are not going to pretend it is
  a wall.
- Register a web device without having the phone certify it, and confirm it never appears in a key bundle and
  receives no envelopes.
- The open items from our own night-2 review, which a reviewer should confirm and we would rather you found than
  missed: a group keys response with a user who is not in `/members` (N2-M5 — the apps encrypt to them today), a
  1:1 envelope filed under a different conversation (N2-M3 — it opens cleanly today), and a `hey://verify/…` link
  or a typed code that seals a line (N2-H3 — fixed 21 Dec; please confirm it stays fixed). `docs/SECURITY-AUDIT.md`, "Night 2".
- Send a message with one envelope missing, or one too many, and confirm the server rejects the whole request
  rather than delivering a partial set.
- Try to fetch somebody's key bundle without being a connection, a fellow group member, or having a pending
  request between you.
- Try to put a readable `text` field on a message.
- Look for anywhere the pair alias could come from the server rather than from the device. **There is one, and we
  found it ourselves:** the server generates an unrelated random string for each connection, named `pair_alias` in
  the API for historical reasons, which `PROTOCOL.md §1.3` says clients must ignore for display. The phone apps
  do ignore it and compute the real alias locally. The **web app's profile panel still displays the server's
  string under the label "Pair alias"** — which is a real contradiction of this page, is reported as a launch
  blocker, and must be fixed before anybody is invited to compare codes in a browser.

That last bullet is the kind of thing this document exists to surface. If you find more, we would rather hear it
from you than read it in a headline.
