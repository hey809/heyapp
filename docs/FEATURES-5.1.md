# Hey 5.1 — feature contract (server + web + Android)

All three must follow this exactly. End-to-end encryption (PROTOCOL.md) stays the law: the server never sees message
content. Anything that needs content (slash commands, link checks, masked voice, location lock, notification text) is
done on the device. Server version → `5.1.0`; Android versionCode 10 / "5.1"; web label "v5.1".
Owner decisions: SOS wipe deletes the person's chats everywhere; voice masking = on-device voice changer (no AI model);
flip goes to a decoy app / site the user picks.

## 1. Disappearing messages
- Per conversation (1:1 and group). Values: off (0), 5 min (300), 1 h (3600), 24 h (86400), 7 d (604800).
- 1:1: either person may change it. `PUT /api/conversations/{user_id}/disappearing {"seconds"}`.
  Groups: admins only. `PATCH /api/groups/{id} {"disappearing_seconds"}`.
- The server stamps `expires_at = delivered_at + seconds` on every message sent while the timer is on (scheduled
  messages: at delivery). `MessageOut.expires_at` / `GroupMessageOut.expires_at` (ISO or null).
  `ConversationOut.disappearing_seconds`, `GroupOut.disappearing_seconds`.
- A server sweeper (every 30 s) deletes expired messages, their envelopes and attachment blobs, and sends
  `{"type":"expired","ids":[…],"with":user_id}` / `{"type":"group_expired","group_id","ids":[…]}`.
  Clients also hide anything past `expires_at` locally (timer to the second) and delete local decrypted copies.
- Changing the timer sends `{"type":"disappearing","with":user_id|null,"group_id":…|null,"seconds","by":user_id}`;
  clients show a system pill: "Aarav turned on disappearing messages · 24 hours" / "… turned them off".
- View-once rules unchanged. Bubble shows a small timer icon when `expires_at` is set.

## 2. Voice masking (on-device voice changer)
- Styles: `off`, `deep` (pitch −5 semitones), `bright` (+5), `robot` (ring modulation ~50 Hz + slight pitch flatten),
  `radio` (band-pass 300–3400 Hz + soft clip). Same names and parameters on web and Android.
- Voice notes: processed on the device BEFORE encryption; the original recording is never stored or sent.
  The §2.1 plaintext gets `"voice":"deep"` (absent = real voice); the bubble shows a small mask icon + style name.
- Calls: the outgoing microphone track is processed live. Web: Web Audio graph → `MediaStreamDestination` track,
  swapped in with `RTCRtpSender.replaceTrack`. Android: only if it can be done safely with stream-webrtc-android
  (e.g. `ExternalAudioProcessingFactory`); otherwise calls stay real-voice on Android and the UI says so honestly.
- Choosing a style: a mask button next to the mic in the composer (long-press the mic on Android), and a mask control
  on the call screen. Default per user stored locally ("Voice mask: Off" in Settings → Privacy).

## 3. Private notifications
- Notifications NEVER contain message text. Setting (local, default **Hidden**):
  Hidden → title "Hey", body "New message" (or "3 new messages");
  Sender only → title = sender/group name, body "New message".
- Applies to desktop notifications on the web, Android notifications/toasts, the browser tab title (count only), and
  call notifications ("Incoming call", name only if "Sender only").
- A message sent with `/silent` carries `"silent":true` in its plaintext: the recipient gets no sound/notification.

## 4. Slash commands
Typing `/` as the first character of the composer opens a command palette above it, filtered as you type
(arrow keys / Enter / Esc on web, tap on Android). Each row: command, one-line description. Commands are handled on the
device and never sent as text.

| Command | Does |
|---|---|
| `/pin` | Pin the message you're replying to (or the last message) at the top of the chat for both people |
| `/unpin` | Remove the pinned message |
| `/disappear` | Set disappearing messages: off · 5m · 1h · 24h · 7d (`/disappear 24h`) |
| `/schedule` | Send later: opens the scheduler (`/schedule 18:30 text` fills it in) |
| `/silent` | Send without a notification (`/silent text`) |
| `/mask` | Pick a voice style for voice notes and calls |
| `/viewonce` | Send a view-once photo |
| `/locate` | Lock this chat to where you are now |
| `/check` | Analyse a link before opening it (`/check https://…`) |
| `/clear` | Clear this chat on this device only |
| `/sos` | Emergency wipe settings |
| `/hide` | Go to your decoy app / site right now |
| `/help` | List the commands |

Pins: `POST /api/messages/{id}/pin`, `DELETE /api/messages/{id}/pin` (either person, 1:1);
`POST /api/groups/{gid}/messages/{id}/pin`, `DELETE …/pin` (any member). One pin per conversation.
`ConversationOut.pinned_message_id`, `GroupOut.pinned_message_id`; event `{"type":"pinned","with"|"group_id","message_id"|null,"by"}`.
The pin bar (top of the chat, under the header) shows the decrypted text; tap → scroll to the message.

## 5. Emergency wipe (SOS switch)
- Setting (per user, on the server): off · 1 day · 3 days · 7 days · 14 days · 30 days without **sending a message**.
  `GET/PUT /api/me/sos {"after_seconds", "last_sent_at", "wipe_at", "warned"}`. Changing it from a linked browser is
  allowed; turning it on requires confirming the wipe consequence in a dialog.
- `users.last_sent_at` updates on every send (1:1, group, scheduled at creation). `POST /api/me/sos/checkin` ("I'm
  here") also resets the clock without sending a message.
- Warning: when 24 h are left (or 25 % of the period for 1 day), the server sends `{"type":"sos_warning","wipe_at"}`;
  clients show a blocking banner "Your emergency wipe runs {in 23 h} — I'm here".
- Wipe (sweeper, or `POST /api/me/sos/wipe-now` with `{"confirm":"WIPE"}`): delete every 1:1 message the user sent or
  received, every group message they sent, all their envelopes, attachments and blobs, pins referring to them,
  scheduled messages; revoke all their linked browsers; bump the phone's token version; send
  `{"type":"sos_wiped"}` to their sockets (devices wipe local keys/data and return to sign-in) and
  `contacts_changed`/`groups_changed` to the people affected. Account, profile and connections stay. Record
  `users.sos_wiped_at`; after the next sign-in the app shows "Your emergency wipe ran on {date}". Irreversible.

## 6. Flip to hide
- Android: face-down detection (accelerometer z < −8.5 m/s² for 400 ms while Hey is in the foreground), on by default
  only after the user enables it in Settings → Privacy → "Flip to hide". Action: lock Hey (app lock required on
  return) and launch the decoy app the user picked from installed launchable apps (`<queries>` for MAIN/LAUNCHER).
  No decoy picked → just lock and go to the home screen.
- Web: phones/tablets use `DeviceOrientation` (face down ≈ |beta| > 150°; iOS needs a permission tap when enabling);
  desktops use a panic key: **Esc pressed twice within 400 ms** (and `/hide`). Action: `location.replace(decoySite)`
  (default `https://www.google.com`), after setting a local "locked" flag; returning to Hey shows a lock screen that
  needs the web PIN (optional 4–6 digits, set in Settings; no PIN → "Continue" button).

## 7. Scheduled messages
- Compose → schedule (time picker, max 7 days ahead, min 1 minute). The client encrypts the envelopes immediately (to
  the devices active now) and sends `POST /api/messages` / group equivalent with `"deliver_at"` (ISO).
- Server stores it hidden from recipients; sender devices see it in the chat with `scheduled: true, deliver_at`
  ("Scheduled · Today 18:30", cancel with `DELETE /api/messages/{id}` before delivery, or "Send now"
  `POST /api/messages/{id}/send-now`). At `deliver_at` the sweeper delivers it exactly like a new message (events,
  `created_at` = delivery time, disappearing timer applied).
- `GET /api/messages/scheduled` → my pending ones (all chats) for a "Scheduled" list in Settings.

## 8. Location lock (per chat, per device)
- `/locate` or chat ⋮ → "Lock to this place": radius 100 m · 500 m · 2 km, centred on the current position.
- Stored ONLY on this device (Android EncryptedSharedPreferences, web IndexedDB) — never sent to the server.
- Outside the radius (or location unavailable/denied): the chat is hidden from the list, its notifications are
  suppressed, and opening it from anywhere shows "This chat opens only at the place you chose." Inside: normal.
  Checked on open and every 60 s while the app is visible. Removing the lock requires being inside the radius.
- Settings → Privacy & encryption explains plainly: it hides the chat on this device; it is not encryption.

## 9. Link analyser
- On-device checks for every link in a message (both sent and received), shown as a small shield on the link:
  green "Looks safe", amber "Be careful", red "Dangerous". Tapping a link opens a check sheet BEFORE opening it:
  full domain in large text (Unicode and punycode), the verdict and plain reasons, "Open link" / "Copy" / "Cancel".
- Checks: `javascript:`/`data:`/`file:` → dangerous (never open); plain `http:`; host is an IP address; punycode /
  mixed scripts / lookalike characters; brand names inside a different domain (paypal, google, apple, microsoft,
  whatsapp, meta, facebook, instagram, amazon, netflix, bank names: sbi, hdfc, icici, axis, kotak, paytm, phonepe);
  link shorteners (bit.ly, tinyurl, t.co, goo.gl, cutt.ly, is.gd, rb.gy, shorturl.at …) → "the real destination is
  hidden"; risky TLDs (.zip .mov .xyz .top .click .country .gq .tk .ml .cf .ga); `@` in the URL; very long or many
  subdomains; downloads (.apk .exe .msi .scr .bat .js .vbs .jar).
- Optional "Reveal real destination" → `POST /api/links/resolve {"url"}`: the user's own server follows up to 5
  redirects (HEAD, then GET without body, 5 s timeout, max 1 MB, no cookies, user-agent "HeyLinkCheck/1.0"),
  refuses private/loopback/link-local addresses at every hop (SSRF), returns `{"final_url","hops":[…],"status"}`.
  Rate-limited. The UI says: "Your Hey server will visit this link to see where it leads."
- `/check <url>` runs the same sheet.
