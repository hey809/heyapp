# What the Hey server can and cannot see

An inventory, category by category: what the server holds, in what form, and for how long.

Every line below was checked against the code, not against the protocol document, and each one names the file it
was checked in. Where the server *does* know something, it says so plainly and says why. There are no
"military-grade" sentences on this page. A limitation stated up front buys more trust than a sweeping claim, and
one overclaim found by one journalist is the whole brand.

Line numbers are from version 8.0 and will drift; the file names and function names will not.

**Scope.** This describes the server software in this repository. If you use a Hey server run by somebody else,
this page describes the code they are running, not the promises they personally make about it.

---

## At a glance

| | The server can read it | The server holds it but cannot read it | Not on the server at all |
|---|---|---|---|
| Message text | — | ✅ ciphertext | — |
| Photos, files, voice notes, videos | — | ✅ ciphertext | — |
| File names, types, durations, real sizes | — | ✅ inside the ciphertext | — |
| Who messaged whom, and when | ✅ | — | — |
| Message type (text / photo / file / …) | ✅ | — | — |
| Encrypted size of each message and file | ✅ | — | — |
| Read, opened, deleted, pinned, scheduled | ✅ | — | — |
| Group membership, names, admin notices | ✅ | — | — |
| Profile: name, @username, bio, photo | ✅ | — | — |
| Phone number | ✅ | — | — |
| Date of birth | ✅ (never shown to others) | — | — |
| Face template | — | ✅ encrypted at rest | — |
| Camera frames from the face check | — | — | ✅ never stored |
| ID document images | — | ⚠️ only a manual review, ≤ 7 days | otherwise never stored |
| Full ID / Aadhaar number | — | — | ✅ never stored |
| Your location | — | — | ✅ never sent |
| Your address book | — | — | ✅ never uploaded |
| Pair alias / sealed state | — | — | ✅ device only |
| Private keys | — | — | ✅ device only |

---

## 1. Message text

**What the server holds:** nothing readable. The `messages` table has a `text` column and it is `NULL` on every
row created since version 5. The content lives in the `envelopes` table — one row per receiving device, holding
an ephemeral public key, a nonce and a ciphertext (`app/models.py`, `class Message`, `class Envelope`).

**Can the server read it?** No. The decryption key is derived from three Diffie–Hellman operations involving
private keys that exist only on the sender's device and the recipient's device. The server never has either.

**Can the server be *asked* to store plaintext?** No. `MessageIn` (`app/schemas.py:259`) inherits from `Strict`,
which sets `{"extra": "forbid"}`. A client that sends a `text` field is rejected with HTTP 422 before any handler
runs. We confirmed this directly against the schema: `MessageIn(to=…, kind="text", text="hello")` raises
`extra_forbidden`.

**How long:** **ciphertext stays until something deletes it.** There is no general retention limit. The sweeper
(`app/lifecycle.py`, `sweep_once`) deletes a message only when one of these applies: the chat's disappearing
timer ran out, the sender deleted it for everyone, a view-once photo was opened, the emergency wipe fired, or an
account was deleted. Otherwise the undecryptable envelope sits in the database indefinitely. We would rather tell
you that than imply the server forgets on its own.

**The one exception, and it is a real one:** if a person **reports** someone, their own device attaches the
specific messages they chose to disclose, in readable form, to the report (`app/models.py`, `class Report`,
field `messages`). The server cannot read those messages until someone in the conversation decides to show them.
Reporting is the only path by which the operator ever sees any message text.

---

## 2. Attachments — photos, files, voice notes, videos

**What the server holds:** a blob of bytes with `content_type = "application/octet-stream"`, which is the HTTP
way of saying "unidentified bytes" (`app/routers/attachments.py:26`, `ENCRYPTED`). The file is encrypted once on
the sending device; its key, nonce, hash, real name, real MIME type, real size and duration travel inside the
sealed message, not alongside it (`PROTOCOL.md §2.2`; Android `HeyViewModel.sendFile`, iOS `E2ee.swift`).

**Can the server read it?** No. It does not have the file key and cannot tell a photo from a PDF.

**What the server *does* know about each attachment** (`app/models.py`, `class Attachment`):

- the **encrypted size** in bytes — which is the real size plus a 16-byte authentication tag, so for practical
  purposes the server knows how big your file is;
- the **kind** you declared (`image`, `viewonce`, `file`, `audio`, `video`) — the server needs it to apply the
  recipient's per-person permissions;
- who uploaded it and who it was for;
- a `filename` field and a `duration_ms` field (see the two honest notes below);
- whether it has been used, deleted, and when it was created.

> **Honest note 1 — the filename column.** The database has a `filename` column that *could* hold your real file
> name. All three clients deliberately send the literal string `"blob"` instead: Android
> `HeyViewModel.kt:1384`, iOS `Api.swift:541`, and the web bundle (`new File([...], "blob", …)`). So in practice
> the server stores the word "blob" and the real name is inside the ciphertext. We are pointing at the column
> rather than leaving it out, because the column exists and a future client could fill it in.

> **Honest note 2 — media duration.** On Android and iOS the duration sent to the server is hard-coded to `0`
> (`HeyViewModel.kt:1384`; `E2ee.swift:325` and `:333`) and the real duration travels encrypted. **The web app
> sends the real duration** as the `duration_ms` form field. So if you record a voice note in a browser, the
> server learns how many seconds long it is. From a phone, it does not. This is an inconsistency between the
> clients, not a design decision, and it is flagged for fixing.

**How long:** as long as the message it belongs to. A view-once photo's file is deleted from disk the moment it
is opened or flagged (`app/routers/messages.py`, `mark_opened` and `flag_message`).

---

## 3. Who talks to whom

**The server knows this, completely, and it cannot be otherwise.** A `messages` row carries `sender_id` and
`recipient_id` in plain text, because the server has to know which mailbox to put the sealed box in. There is no
version of a delivery service that does not know the address on the envelope.

The server therefore also knows, for each of your contacts: that you are connected, how you connected (search or
invite code), when, the per-person permissions each of you set, and who you have blocked
(`app/models.py`, `class Connection`, `class ConnPolicy`, `class Block`).

**What this means in practice.** Message *content* is sealed. The *pattern* is not. Somebody with the database
could see that you message a particular journalist most evenings, even though they could not read a word of it.
For most people that is an acceptable trade. For some people it is not, and those people should know it before
they rely on Hey.

**What the server does *not* learn here:** your phone's address book. Hey never uploads contacts. You find people
by @username or by an invite code, so the server never sees the list of people you know but have not added.

---

## 4. When

Every message row has `created_at`, to the microsecond. In addition the server records, per message
(`app/models.py`, `class Message`): `read_at`, `opened_at` (view-once), `deleted_at`, `expires_at` (disappearing
timer), `deliver_at` (scheduled send), and `flag` — `"camera"` or `"screenshot"` when a view-once photo was closed
because the viewer's phone saw a camera pointed at the screen or a screenshot being taken.

On your account the server records `last_seen` and `last_sent_at` (the latter drives the emergency wipe). Whether
you are online *right now*, and whether you are typing, is held in memory only and never written down
(`app/realtime.py`, `app/world.py`). Your position in a group's Fun Room is also memory-only.

You can turn read receipts off (`read_receipts` on your account), and you can hide "last seen" from people who
are not connections. Both are honoured in the data other people are sent. Neither hides the timestamps from the
server itself.

---

## 5. Group membership

**Plain text, deliberately, and we are not going to dress it up.** The server holds each group's name,
description, kind, parent community and photo, and the full membership list with each person's role and join time
(`app/models.py`, `class Group`, `class GroupMember`).

Group **messages** are sealed exactly like one-to-one messages — one envelope per device of every current member.
**But "every current member" is whatever the server says it is.** Membership is not signed, and the apps do not yet
check the list they encrypt to against the member list they show (security review N2-M5, open). The server cannot
read a group message it was not given an envelope for — but a hostile server could give itself one, by listing a
hidden recipient. One-to-one chats do not have this gap: every device must be signed by the person's identity key.
Group **notices** are not: "Aarav created the group", "Aarav added Priya, Rahul", "Priya left", "A member left"
are composed by the server as plain-text rows with `kind="system"` (`app/routers/groups.py:112`, `_system`). They
contain display names.

One consequence worth stating: because those notices have no sender, they are **not** removed when a person
deletes their account. The notice naming them stays in the group's history. The messages they sent are deleted.

For each group message the server knows the sender, the time and the type.

> **Correction to the protocol document.** `PROTOCOL.md §2` states "(group cap: 50 members)". **No such cap is
> enforced anywhere** — not on the server (`app/routers/groups.py` has no member limit) and not in either app.
> The only related bound is `envelopes: max_length=500` on a message (`app/schemas.py:264`), which caps how many
> devices one message may be sealed for, not how many people are in a group. Since every group message needs one
> envelope per device of every member, a group large enough to exceed 500 member-devices would fail validation
> rather than get a clear error. Reported, not fixed here: changing the cap would change the protocol's meaning,
> not just its wording.

---

## 6. Profile data

Visible by design, because people have to be able to find each other. The server stores, and other signed-in Hey
users can see: your name, @username, headline, bio, company, job title, location text, website, profile photo,
your invite code, whether you have a verified badge, when you joined, and (subject to your settings) when you
were last seen (`app/models.py`, `class User`; `app/services.py`, `person_out` / `profile_out`).

**Your profile photo is not end-to-end encrypted.** It is stored as an ordinary image file and the server can
open it. It has to be: other people's apps fetch and display it. If you would rather we could not see a picture
of you, do not set one. (The operator review site can also display it, next to an ID check awaiting review, as
the nearest thing to a face to compare a document portrait with — `app/routers/admin.py:604`.)

You can make your account private (`discoverable = false`), which keeps you out of people search, and you can set
who sees your photo, your last-seen and your "about" to everyone / connections / nobody.

> **Fixed 20 Dec 2026 (SECURITY-AUDIT H1).** The visibility setting used to be applied only where the server
> *describes* you (the `has_avatar` flag), while `GET /api/users/{user_id}/avatar` served the image to any signed-in
> user. That endpoint now applies the same check and answers "No photo." to anyone your setting excludes
> (`app/routers/auth.py:367-380`). So "you choose who sees your photo" is true — with the qualifier above: the server
> itself can still open it, because it is not end-to-end encrypted.

---

## 7. Phone number

**The server holds your phone number in plain text**, in the `users.phone` column, unique and indexed
(`app/models.py:18`). It has to: it is how your account is identified and how a sign-in code reaches you.

- **Other people never see it.** It appears only in `MeOut` — the description of your own account, sent only to
  you (`app/services.py`, `me_out`). It is in no schema anybody else receives, and it is not searchable.
- **It goes to Twilio.** If the operator has set up SMS, your number is sent to Twilio (a company in the United
  States) so it can text you a code. Twilio generates, sends and holds that code; the Hey server never sees it
  and never stores it, and asks Twilio whether what you typed was right (`app/sms.py`, `app/routers/auth.py`).
- **In demo mode only**, with no SMS provider configured, a code is generated and stored locally in the
  `otp_codes` table for 10 minutes. Demo mode must never be on for real users, and the server prints a large
  warning banner at startup when it is.
- **One masked exception.** During identity recovery, if your ID document already belongs to another account and
  your face, name and date of birth all match it, the server shows you that account's number with most digits
  hidden — `+91••••1234` — so you can recognise your own old account (`app/countries.py`, `masked_phone`). If
  anything does not match, you are told nothing about the other account at all.

**Your date of birth** is also stored, and is private in the strict sense: it is returned only to you, never on
your profile, never in search, never to your contacts (`app/models.py:35`). It is used to check you are at least
13 and, if you verify an ID, to compare against the document.

---

## 8. Face template

**Only if you choose to verify, and only after you tap "I agree" on a separate consent screen.** Ticking the
Terms box at sign-in does not permit a single camera frame (`app/routers/verify.py`, `_need_consent`).

**What is kept:** 128 numbers (an SFace embedding — `app/verify/face.py:189`), sealed with
XChaCha20-Poly1305 under `VERIFY_KEY`, a 32-byte key that lives in the server's `.env` file and **not** in the
database and **not** in database backups (`app/verify/store.py`). Your user id is the associated data, so a
sealed template copied onto another account's row will not open.

**What is never kept:** the camera frames. They exist in memory for the length of the request and are dropped
(`app/routers/verify.py`, `face_enrol` — `del frames`). Nothing is written to disk.

**Honest limit, which we will not round off:** a template is not a photograph and Hey has no feature that turns
one back into a picture. We are not going to tell you it is impossible. Researchers have shown that a rough,
blurry likeness can sometimes be rebuilt from numbers of this kind by someone with the right tools *and* the
template itself. That is exactly why the template is encrypted under a key held outside the database. What we
promise is that we never rebuild a face from one, and that we keep it locked.

**What it is used for:** checking it is still you on a new phone or at a face gate, comparing against the portrait
on your ID, and noticing one person opening several verified accounts (which sends the check to a human, never an
automatic block).

**How long:** until you delete your account, or ask for your verification data to be deleted — and in any case no
longer than **3 years** after you last used Hey. That last limit is not a promise someone has to remember: the
sweeper enforces it every 30 seconds (`app/routers/verify.py`, `RETENTION_DAYS = 3 * 365` and `purge`).

---

## 9. ID document images

**Normally: never stored.** The photos of your document are read into memory, the check runs, the answer is sent,
and the bytes are dropped (`app/routers/verify.py`, `id_check` — `images.clear()`).

**The one exception:** if the automatic check cannot decide — for example your name matches only partly — the
answer is `review`, and the front and back images are sealed with the same `VERIFY_KEY` into a single file under
`<DATA_DIR>/verify/`, so a human operator can look and decide (`app/verify/store.py`, `save_review`). They are
deleted when the operator decides, when the account is deleted, or automatically after **7 days**, whichever
comes first, whether anyone looked or not (`REVIEW_DAYS = 7`; `purge` sets the check to "Review timed out — try
again"). When the operator views them they are unsealed into memory for that one response and never written to
disk or cached (`app/routers/admin.py:778`).

**What is stored from the check itself** (`app/models.py`, `class VerifyState`): the name printed on the
document, the document type, the issuing country, its expiry date and whether it was valid, the match scores and
which rule decided, the times, and **at most the last four characters** of the document number.

**What is never stored:** your full Aadhaar number or any other full document number. In its place the server
keeps a keyed fingerprint — `HMAC-SHA256(VERIFY_KEY, "type|country|NUMBER")` (`app/verify/store.py`,
`fingerprint`). Because it is keyed, nobody without `VERIFY_KEY` can test a guessed number against the database.
It lets the server recognise the same document on a second account. Without `VERIFY_KEY` it cannot be turned back
into the number; *with* the key, someone could test guessed numbers against it — so the key is the protection, which
is why it lives in `.env`, never in the database or its backups (the privacy policy says the same).
The date of birth read from your document is compared with your profile's and is **not** stored a second time.

Aadhaar is handled offline only: the signed QR code or the printed text. The server does not contact UIDAI and
does not use Aadhaar authentication or e-KYC.

---

## 10. Location

**Never sent to the server. There is no location field in the API.** We checked: no latitude, longitude or
coordinate field exists in `app/schemas.py` or `app/models.py`.

Hey has a feature called a **place lock** — a chat that only opens within a chosen distance of a place. The
coordinates for it are stored on the device and nowhere else: Android keeps them in
`EncryptedSharedPreferences` (`android/.../security/LocationLock.kt`), iOS in the Keychain
(`ios/Hey/Core/Security/LocalStores.swift`, service `co.peacehaven.hey.places`). The comparison happens on the
phone. The iOS permission prompt says it in one line: *"Your location never leaves this phone."*

Two things that are adjacent to location but are not it:

- The **country** guessed from your connection, read from Cloudflare's `CF-IPCountry` header purely to pre-fill
  the dialling code on the sign-in screen. It is not stored (`app/routers/geo.py`).
- The **"Location" text** you may type on your own profile, which is a string you chose and which other people
  can see.

The coordinates in Fun Room are positions in a drawn room, between 0 and 1 — not geography — and they are held in
memory only (`app/world.py`).

---

## 11. Things that are only ever on your device

- **Private keys.** Android: `EncryptedSharedPreferences` under a Keystore-held master key
  (`crypto/KeyStore.kt:217`). iOS: Keychain, every item
  `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`, which keeps them out of iCloud backups
  (`Core/Crypto/Keychain.swift:35`). Web: IndexedDB, because a browser cannot do better, and the in-app privacy
  page says exactly that.
- **The pair alias and the sealed state.** Computed on the device; stored on the device. Never on the server.
  Sealing a line on your phone does not seal it in your browser — deliberately, because a seal the server could
  write is a seal the server could grant itself.
- **The list of keys your phone has seen** for each contact, which is what produces the "line was re-issued"
  warning.
- **Your app PIN or Face ID setting**, and place locks.
- **Everything the view-once camera check looks at.** The frames from the viewer's front camera are examined on
  that phone and thrown away. What reaches the server is a single word — `"camera"` or `"screenshot"` — telling
  the sender their photo was closed. No picture and nothing from the camera is sent anywhere.

**No chat backups exist.** Android's cloud backup is switched off (`android:allowBackup="false"`); iOS keys are
device-only. If you lose your phone you lose your history, and we cannot restore it. That is the price of not
being able to read your messages.

---

## 12. Things the server knows that are easy to forget

Stated here so they cannot be discovered later and called a cover-up.

- **The length of your messages.** The ciphertext is stored at its natural length, so the server can see that one
  message was short and another was long. There is no padding in version 1.
- **Push notifications.** A message notification carries no text and no sender: literally `{"title": "Hey",
  "body": "New message"}`, plus a scrambled per-chat code (an HMAC under the server secret) so your phone can
  stack one chat's notifications, plus the number of chats with something unread
  (`app/push.py:53`, `thread_id`; `app/fcm.py:180`). Apple and Google cannot read that code back into a person or
  a group. **An incoming-call notification is different:** it carries the caller's display name and account id,
  because your phone's call screen has to show who is calling before you answer (`app/push.py:296`,
  `app/fcm.py:190`). If you never want a name to reach Apple or Google, do not accept calls on Hey.
- **Calls.** A call log: who called whom, voice or video, when it started, was answered and ended, and how it
  ended (`app/models.py`, `class Call`). The audio and video go directly between the devices and are never
  recorded. But the two phones swap their connection details *through the server*
  (`app/routers/calls.py:177`, `relay_signal`) and nothing binds those details to your Hey identity keys — so
  there is no pair alias for a call and nothing you can read aloud to check. By default the STUN server used to
  find a route is a public one run by Google, which sees your IP address; so does the person you call, as with
  any direct call.
- **Your devices.** For your phone and each linked browser: its name, its public keys, when it was added and
  last seen, and its push token.
- **One IP address, on purpose.** The operator audit trail records the IP of every decision made on the review
  site — the operator's own, except for an identity recovery, where it is **yours**, because there it is you who
  made the decision (`app/models.py`, `class AdminAudit`, `actor_ip`). It holds nothing from any document. It is
  kept after the account is gone, which is the point of an audit trail, and there is no deletion schedule for it
  today.
- **Server logs.** In the documented production setup, uvicorn runs with `--log-level warning`, so there is no
  access log (`docs/DEPLOY.md:190`). The convenience launcher for the owner's own laptop
  (`server/START-SERVER.bat`) runs uvicorn at its default level, which **does** write an access log — IP address,
  time, and the request path, and some Hey paths contain user ids (`/api/messages/{user_id}`,
  `/api/keys/{user_id}`). No message content is in them. If you operate a Hey server, use the production setting.
- **Cloudflare.** The documented deployment puts the server behind a Cloudflare tunnel, which means Cloudflare
  terminates TLS and handles every request on its way through (`docs/DEPLOY.md`). Message content stays sealed —
  Cloudflare sees the same ciphertext the server does — but Cloudflare sees the metadata, and sees your phone
  number during sign-in.
- **Database backups** keep the same sealed envelopes for up to 14 days by default and are then overwritten
  (`BACKUP_DAYS`). `VERIFY_KEY` is not in them, so face templates in a backup are unreadable even to the
  operator.
- **Reports** filed about you are kept after you delete your account, so the operator can act on them. Reports
  you filed are kept with your identity removed.
