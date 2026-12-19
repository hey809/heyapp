# Hey — design spec (v4)

Hey is a private messenger for founders, executives and their teams: LinkedIn's verified identity + WhatsApp's daily chat.
People open it 50 times a day. The UI must be **calm, fast to scan, and predictable**. Nothing should look like a demo.

## The one signature: the brass seal
A small scalloped brass wax seal (`SealBadge`, `SealMark` in `ui/Kit.kt`). It appears ONLY where privacy or trust is at stake:
- verified badge next to a name (face check + ID done) — `SealBadge(15.dp)` after the name;
- sealed line — the same `SealBadge`: on profiles (and people lists) it means the IDENTITY is verified (face + ID); in a chat header and the chat list it means the LINE is verified on this phone (codes compared, PROTOCOL.md §1.3) — see ENCRYPTION.md;
- view-once photos (`SealMark("1×")`);
- private account / pair alias moments.
Never use brass for decoration, buttons, links, or anything else. Cobalt is the only interactive colour.

## The background: `CipherField` (web `ui/CipherField.jsx`, Android `ui/CipherField.kt`)
Lives ONLY on Ink / dark-blue surfaces (top bars, the web rail and mobile bottom bar, the QR link page, welcome and
lock screens, profile header band, call and view-once stages, my message bubbles). Never on white or Ground.
Straight streams of 0/1 glyphs with a bright head (Blue100) and a tail fading to Blue400, running along the long axis
(down tall surfaces, across bars); on big surfaces one or two slow Morse lanes spell PRIVATE · VERIFIED · SEALED.
No locks, no curves, few elements. It must never cost a frame: on the web every stream is one element moved by a CSS
transform animation (compositor only, no per-frame JS); on Android one `graphicsLayer` translation per stream driven by
an infinite transition, bubbles get one static faint string. Fewer streams on low-end devices; a still frame under
"reduce motion". Interaction (web only): hovering lights nearby streams, a click on empty dark space ripples and flips bits.

## Motion
Water, not bounce: fast start, long soft settle — `cubic-bezier(0.22, 1, 0.36, 1)`; 160 ms for small state changes,
280 ms for tab/list switches and drawers, 420 ms for full-screen pushes on phones. Only transform and opacity.

## Tokens (`ui/theme/Theme.kt`)
| Token | Use |
|---|---|
| `HeyColors.Ink` #111A2E | primary text, primary buttons, MY message bubbles, FAB, **every top bar (`TabTopBar`, `ScreenTopBar`, chat headers) and the bottom `NavigationBar`** — white title/icons (`Surface`), `OnDarkMuted` secondary text, `CipherField(Strip)` behind, no dividers; Mini `CipherField` inside my text/voice/file bubbles |
| `HeyColors.OnDarkMuted` | secondary text and unselected nav items on Ink bars; "typing…" on Ink is `Blue400` |
| `HeyColors.Slate` #5A6478 | secondary text (previews, subtitles) |
| `HeyColors.SlateLight` | timestamps, placeholders only |
| `HeyColors.Surface` white | screens, lists, received bubbles |
| `HeyColors.Ground` #F3F4F7 | search fields, sheets' inner blocks |
| `HeyColors.Wallpaper` #ECEEF2 | chat background behind bubbles |
| `HeyColors.Line` | dividers |
| `HeyColors.Cobalt` | selected tab, unread badges, links, switches, "typing…" |
| `HeyColors.Brass` | the seal only |
| `HeyColors.Danger` | destructive text (block, delete, leave, sign out) |
| `HeyColors.Online` | the online dot only |

Type (`HeyType`): Title 22 (Display, tab titles only) · Hero 26 (Display, profile name/onboarding) · Headline 17 semibold · Body 16 · Secondary 14 · Caption 12.
Display font (Bricolage) is used ONLY for tab titles, the profile name and onboarding headlines. Everything else is Figtree (`T(...)` default).
Mono only for codes (invite code, pair alias, OTP).

Spacing: 4 dp grid. Screen gutter 16 dp. List rows 72 dp min. Avatars: 50 dp in lists, 38–40 dp in top bars, 96 dp on profiles. Touch targets ≥ 48 dp (`IconBtn` is 48).

**Heights are minimums, never exact, wherever there is text.** `heightIn(min = …)`, not `height(…)`: top bars
`min = 64.dp`, `SearchField` `min = 48.dp`, the country-code button `min = 56.dp`. An exact height clips the text
once someone turns the font size up, and the two-line bars (`ScreenTopBar`, the chat and group-chat headers) clip
first. Icon-only rows may stay exact. (8.0; iOS made the same change.)

**Control outlines and "off" states use `Slate`, not `LineStrong`.** Anything whose outline is the only thing that
shows where it is or what state it is in — an unfocused text field, an unchecked checkbox, an off switch (thumb and
outline) — needs 3:1 against the page (WCAG 1.4.11). `LineStrong` is 1.52:1; `Slate` is 5.95:1 on white and
5.41:1 on Ground. `Line` / `LineStrong` stay for dividers and *disabled* controls, which are exempt and should look
faint. Focused stays `Ink`, on stays `Cobalt`.

## Kit (use these — do not hand-roll lookalikes)
`TabTopBar`, `ScreenTopBar`, `ListRow` + `RowTitle` + `RowSubtitle`, `UnreadBadge`, `SectionHeader`, `SettingsRow`, `SwitchRow`, `InsetDivider`,
`SearchField`, `EmptyState`, `Fab`, `ConfirmDialog`, `HeySheet` + `SheetAction`, `SealBadge`, `SealMark`, `ListBottomPadding`.
Existing: `T`, `HeyButton` (PRIMARY is Ink now; 50/36 dp), `IconBtn`, `AvatarImage`, `Chip` (rarely), `Toast`, `Divider`, `RemoteImage`.

## UX rules (the ones that annoy people when broken)
1. **Same place, every time.** Tabs: title left, actions right in the top bar (search, ⋮). Screens: back arrow top-left, title, actions right. Primary creation action = the FAB bottom-right. Never put a primary button in a header row.
2. **No explaining.** Remove helper sentences that describe what a screen is. One short line only where a decision has a consequence (e.g. in a confirm dialog). No eyebrows/uppercase labels; use `SectionHeader` (sentence case).
3. **Destructive actions are never one tap.** Block, disconnect, leave, delete, sign out, remove device → `ConfirmDialog`. They live in ⋮ menus / long-press / the bottom of a settings page, never next to a frequent action.
4. **Lists are rows, not cards.** No bordered cards around list items. Rows separated by whitespace or `InsetDivider`. Cards only for a single grouped block (e.g. a profile section) and then without borders: `Surface` on `Ground`.
5. **Long-press = context actions** on chats (pin, mute, view profile, delete…) and messages (copy, delete for everyone). Also reachable from ⋮ so it isn't hidden.
6. **Feedback < 150 ms.** Every tap has ripple; sending shows the message instantly; uploads show "Sending photo…" inline.
7. **Empty states** use `EmptyState` with one action at most.
8. **Copy**: sentence case, plain verbs. Buttons say exactly what happens ("Send request", "Accept", "Block"). The same action keeps the same word everywhere.
9. **Status text** in chat headers: "online", "typing…", "last seen today at 14:05" (lowercase like WhatsApp), "tap here for info" fallback.
10. Accessibility: icon buttons have labels; contrast ≥ 4.5:1 for text; don't rely on colour alone (unread = badge + bold time).

## Screen blueprints
**Bottom nav (4):** Chats · Groups · People · Calls. Material `NavigationBar` on Ink (cipher strip behind), white selected item on a translucent Blue400 indicator, `OnDarkMuted` unselected, Cobalt badges for unread / requests / missed. Status-bar and system-nav icons are light on the tabs (`StatusBarIcons(darkIcons = false)`); pushed screens with an Ink top bar over a white body use `StatusBarIcons(darkIcons = false, darkNavIcons = true)`.

**Chats tab:** `TabTopBar("Hey")` with search (expands into `SearchField`) + ⋮ (main menu). Filter chips row under it: All · Unread · Groups? (only All/Unread). List of `ListRow`: avatar, name + seal, preview (Slate; "typing…" in Cobalt; view-once/camera states), time (Caption, Cobalt+semibold when unread), `UnreadBadge`, pin/mute icons small. Pinned first. FAB "New chat" (Edit/Chat icon) → `HeySheet`: "New group", "New community", "Message yourself", "Find people", then the connection list.

**Chat screen:** `Wallpaper` background. Top bar: back · avatar 38 + name (+seal) + status line (tap → profile) · video · voice · ⋮ (View profile, Permissions, Search? no, Mute/Unmute, Pin, Disconnect, Block). Bubbles: mine = Ink, white text, 18 dp radius with 4 dp tail corner; theirs = white. Time + ticks INSIDE the bubble bottom-right (Caption). Consecutive messages from the same sender are grouped (2 dp gap, tail only on the last). Day separators: small centered pill on Wallpaper. Composer: rounded field (Surface) containing [text] + paperclip + camera(photo) icons inside the right edge; round 48 dp button outside: mic when empty, send when text. Attachments open a `HeySheet` grid: Photo, View once (seal), Video, Document. Self chat ("Message yourself"): title "You", subtitle "Message yourself", no call buttons, no view-once.

**Profile (someone):** LinkedIn-like. Ink header band (120 dp) under the status bar with back + ⋮; avatar 96 overlapping the band edge; name (Hero, Display) + seal; headline; "Title at Company · Location". Action row: Message (primary) / Connect / Pending / Accept + secondary circle buttons (voice, video) when connected. Sections as plain blocks: About, Experience (title + company), Connection (pair alias in Mono + date), then a list of SettingsRow actions: Permissions, Mute, Block (danger), Disconnect (danger).

**My profile:** same layout as someone's profile, with "Edit profile" instead of Message, camera badge on the avatar to change photo, verification block (face / ID rows with status → Settings → Verification), invite code row.

**Settings:** `ScreenTopBar("Settings")`, first row = me (avatar 56, name + seal, headline) → My profile. Then sections with `SettingsRow`/`SwitchRow`: Account (Invite code & QR, Linked devices, Verification), Privacy (Private account, Read receipts, Block screenshots, Room check — stated, not switchable since 7.3, Blocked people), Security (App lock), Server, then Sign out and Delete account (danger, both behind a `ConfirmDialog`) at the bottom, version caption.

**Verification (6.0):** order is phone → code → profile → face → ID → result; face and ID each have "Verify later". Consent page (white, plain sentences, "I agree" / "Not now") before the first face photo. Face challenge: white page, camera in an oval (216×284 dp) with a Cobalt ring that fills per step, the prompt in 22 sp semibold under it, one reserved line for the hint (`Warn`) or "Step 2 of 4". ID capture: `Stage` full-bleed camera, card window with corner brackets (brackets turn `Ok` green when sharp), white "Take photo" always available. Results: one round mark (Success check / Cobalt hourglass / Warn exclamation), Hero title ("Verified ✓", "Under review", "Try again"), the server's reason as the one line under it. The brass seal itself is still shown only next to names. Settings → Verification: two status rows + "What Hey keeps".

**People:** `TabTopBar("People")` + scan-QR icon + ⋮. `SearchField` pinned under the bar. Requests block first (rows with small Accept/Decline). Results as `ListRow` with ONE trailing small button (Connect / Pending / Message). Tap row → profile.

**Groups:** `TabTopBar("Groups")` + ⋮. Communities shown as a header row + indented group rows. FAB "New group". Group chat = same visual system as chat (sender names in Cobalt-deep 13 sp semibold above the first bubble of a run).

**Calls:** `TabTopBar("Calls")`. Rows: avatar, name, arrow icon (missed = Danger) + "Today, 14:05", trailing call-back icon button. Empty state.

**Onboarding (phone → code → profile → face → ID):** Ink full-bleed welcome, white sheet for forms, one decision per screen, primary button pinned to the bottom above the keyboard.

## Words for permissions, failures and waiting (8.0)
- **A permission prompt says three things:** what Hey does with it, what still works if you say no, and (if it
  can be changed later) where. The quiet button on a question says **"Not now"**, not "Cancel" —
  `ConfirmDialog(dismissLabel = "Not now")`. "Cancel" is for confirming something destructive.
- **Every claim in a permission prompt is checked against the code before it ships.** The notification prompt says
  a notification "never shows what was said — at most who it is from". True because `notify/HeyNotifications.kt`
  sets the body to the fixed text "New message", and the title is the sender only when the notification setting
  allows it, otherwise "Hey" (`HeyViewModel.notifyIncoming`). If either changes, the prompt must.
- **A toast is one short line.** `showToast` clears after 2.8 s — about ten words. Anything longer, or anything the
  person needs to act on later (such as "turn it back on in Settings"), belongs on a surface that stays.
- **A list never draws nothing.** Loading shows a line of text; empty shows `EmptyState`; failed says what happened
  and offers "Try again". `Loading()` (in `Slash.kt`) is `fillMaxSize` and measures to nothing inside a
  `LazyColumn` item — inside a list, use a row with its own height (see `ChatsScreen`).

## The step counter (8.0)
Creating an account shows "Step N of 5" above each headline: number → code → profile → face → ID. Logging in shows
**no number**, because what a returning account still owes is decided by `HeyViewModel.nextStage` from the account
itself — a login can finish at the code or carry on through all five — and a counter that guesses wrong is worse
than none. Settings → Verification shows no number either.

- The rule is `Onboarding` in `ui/screens/SignIn.kt`, plain Kotlin, tested by
  `app/src/test/java/co/peacehaven/hey/OnboardingStepsTest.kt` (8 tests).
- **Known duplication:** steps 4–5 are written out again in `Verification.kt` (`onboardingStep`). It cannot call
  `Onboarding`, because the type-check harness (`run-ui73.sh`) replaces `SignIn.kt` with a stub that does not
  declare it, and a reference would turn that harness red. Both derive the order from `Stage`, so only the total
  (5) is repeated. Once the app builds for real, delete `onboardingStep` and call `Onboarding.stepLabel`.
- On the ID screens the step rides in `ScreenTopBar`'s subtitle; on the white onboarding pages it is a Caption
  line above the headline.

## 8.0 audit — what was weak, and what was done about it
Written before changing anything, then kept as the record. Most of the app was already in good shape: the kit, the
type scale, the face-consent page, the view-once refusal copy and the empty states were sound and were left alone.

**First five minutes**
- *No screen said where you were or how much was left.* Sign-up is five steps and none was numbered; the face
  challenge's own "Step 2 of 4" (poses inside one check) was the only count, and it read as the whole journey.
  → Step counter, above.
- *The profile page did not say the name has to match the ID.* The ID check compares them, so a nickname failed
  the ID step minutes later for a reason the person never saw. → Helper text under "Full name".
- *The ID screen did not earn the ID photo.* The data promises were on the consent page before the face check —
  possibly minutes earlier, and never seen at all when coming in from Settings → Verification. → The same promises,
  in the same words, on the screen that asks for the photo (deleted after the check; ID number never kept; stays on
  Hey's server).
- *The first screen after sign-up could be blank.* Chats drew nothing at all while loading. → "Loading your chats…".
- *Every cold start flashed the wrong navy.* `windowBackground` was `#0B1F4B`, the app's Ink is `#111A2E`. → New
  `@color/ink`; the launcher icon keeps its own colour.

**Permission prompts**
- *Notifications* asked "Allow Hey to notify you about messages and calls?" with "Cancel": nothing on what is shown,
  nothing on what happens if you refuse. → Rewritten, "Not now".
- *Microphone, refused:* "Allow the microphone to record a voice note" — an instruction with nothing to act on.
  → "Voice notes need the microphone. You can still type and send photos."
- *Camera for the ID:* said what was wanted but not that there is a way round it. → Says nothing is sent before
  "Use photo", and that a photo from the phone works instead.
- Camera for the face check, QR scanning and view-once already handled refusal well; unchanged.

**Accessibility (from docs/ACCESSIBILITY.md, in the orchestrator's order)**
- View-once: the fixed 10-second close is gone; the photo stays until closed or left, and every room check still
  closes it at once. "Once" is still enforced by `markOpened` on the way out. The header says "Showing"/"Paused"
  (a live region). **iOS still has the 10-second timer** — the two apps now differ until iOS follows.
- View-once watermark: hidden from screen readers (`clearAndSetSemantics`) — it was the viewer's name and number
  read out 16 times.
- Top bars: minimum heights at all eight sites, including the **group-chat header**, the ID camera, the ID review
  and the QR scanner, which the audit's list did not name.
- Online: the dot is named "online" for TalkBack everywhere; the People and group-member lists also write the word.
  The chat list does not — its subtitle is the message preview — so there the dot (present or absent, a shape
  difference, not only a colour one) plus the chat header's "online" carry it.
- Video call: End call has its own row; the widest row is now 236 dp.
- Contrast: switches, field outlines, the country-code button and the **Terms checkbox** moved to `Slate`.
- Face check: from 20 s left in a step, "N seconds left for this step" and **"I need more time"**, which restarts
  the step's clock (repeatable). The server session still bounds the whole check — its lifetime is the backend's.

**"What the server sees" and relabelled messages (B1, SECURITY-AUDIT.md)**
- The panel's raw JSON shows `serverKind` — the server's own, untrusted label — not the sealed kind. Showing the
  sealed kind there made the server look more honest than it is.
- When the two disagree (`kindTampered`), the panel opens with "This message's label was altered by the server"
  and one plain sentence: what the server said, what the sender sealed, and that Hey goes by the sealed one
  (`tamperNote` in `Chat.kt`, shared with group chats).
- `HeyViewModel.image` / `groupImage` refuse anything whose sealed kind is not "image", so a view-once photo the
  server relabelled as a photo is never fetched with `persist = true`.

**Left open, on purpose (each is a structural change in a file no harness can type-check)**
- A refused microphone needs a lasting hint in the composer with a link to the app's settings, not only a toast.
- **A9** — every message bubble claims a tap that does nothing. Fixing it means either a tap opens the message menu
  (a behaviour change to try on a device first) or hiding the click action from TalkBack only. Not guessed at.
- **A12, two items:** the "Remove animations" setting is read once per process (`CipherField.kt`), and bottom-nav
  labels may truncate at the largest font sizes (needs a device to judge).
- Strings live in Kotlin, not `res/values/strings.xml`; translation needs them moved. Not tonight.

## 8.0 wave 3
**Accessibility, the rest of the list (docs/ACCESSIBILITY.md)**
- A5: small buttons are 48 dp (were 44). A6: every placeholder on a `Ground` field uses `Slate` — five sites, three
  more than the audit named (search, chat composer, group composer, group search, the /-tools composer).
- A7: **two shared tokens changed** — `Danger` `#B5362C` (5.01:1 on `DangerBg`, 5.95:1 on white) and `Alert`
  `#FFB3AC` (5.12:1 on the view-once pill; Alert only ever sits on dark). iOS uses the same values; keep them equal.
- A8: `IconBtn(enabled = false)` for a control drawn but not usable — TalkBack says "disabled". Used for the dimmed Send.
- A10: decoration on top of a button gets `clearAndSetSemantics {}` and no click of its own (taps fall through).
- A11: live status text that ticks (a call's running time) gets a FIXED spoken description ("Connected") as its
  live region, so it is announced when the state changes and never once a second.
- A12: a label under a button that already carries it is hidden from TalkBack; `ListRow` is a button only when a
  tap does something.

**View-once, the phone's own record** — see `net/ViewOnceRecord.kt`. A photo shown on this phone stays "opened" on
this phone whatever the server later says. The viewer: if the camera fails mid-view, the screen drops the photo and
it cannot be fetched again — strict, and correct for "once".

**Push** — `notify/` (Push.kt, HeyPush.kt, HeyMessagingService.kt, HeyApplication.kt). A push uses the notifications
Hey already has; a message push always reads "Hey · New message". Off until the build has the Firebase values
(PLAYSTORE.md, "Push notifications (Firebase)"). The permission is still asked by the in-app primer after sign-in.
