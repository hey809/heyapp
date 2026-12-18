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
