# Accessibility audit — Hey 8.0

A work list for the Android and iOS UI leads. Audited against **WCAG 2.2 AA**, Android's Material/TalkBack
guidance and Apple's HIG/VoiceOver guidance.

## Status on 21 December 2026 — re-checked against the code

The audit below was written on 18 Dec. Since then both UI leads have worked through it (Android wave 3, commit
`c93dfed`; night 2; iOS `5e5a6c7`, `9f60d45`). Each row was re-verified by reading the working tree on 21 Dec;
"open" means the code still shows the problem, "not re-checked" means I did not confirm it either way tonight.
The detailed sections further down are the original findings, kept for their reasoning and fixes.

| § | Item | Status | Evidence |
|---|---|---|---|
| 1 | View-once 10 s timer | **Fixed** (both) | Android `ui/screens/ViewOnce.kt:188,242` ("Was a countdown… With no timer"); `docs/STATUS.md` |
| 2 | Face step dies after 30 s | **Partly** — sessions now live up to 300 s while the person makes progress | `server/app/routers/verify.py:40` `SESSION_MAX_SECONDS = 300`; per-step client timing not re-checked |
| 3 | Online dot: not announced | **Fixed** (both) | Android `ui/Components.kt:160` `contentDescription = "online"` (rows merge it); iOS `Kit/Avatar.swift` |
| 3 | Online dot: colour alone | **Partly** — the word "online" is now written in the People list and group members | Android `People.kt:111` ("online · …"), `Groups.kt:720`; the chats list still shows only the dot |
| I1 | Nothing announced to VoiceOver | **Fixed** | `ios/Hey/UI/Kit/Feedback.swift:87` posts every toast as an announcement |
| I3 | Settings switches merged away | **Fixed** | `ios/Hey/UI/Kit/Rows.swift:240-242` (`.accessibilityValue(isOn ? "On" : "Off")`) |
| A1 | Fixed 64 dp top bars | **Fixed** | `heightIn(min = 64.dp)` at `ui/Kit.kt:149,172`, `Chat.kt:310`, `Groups.kt:944`, `SignIn.kt:257`, `Verification.kt`, `MyCode.kt:350`, `Chats.kt:393` |
| I4 | Chat header fixed height | **Fixed** | `ChatsTab.swift:275` `minHeight: 64`; `TopBars.swift` |
| I2 | Brass status text | not re-checked (brass is still used as text for "sealed" in `LineAndCode.swift:35`, `ProfileScreens.swift:311`) | — |
| A2 | Off switch 1.52:1 | **Fixed** | `ui/Kit.kt:339`, `Components.kt:475-477` (Slate thumb and border) |
| A3 | Video-call row overflows | **Fixed** | `ui/screens/Calls.kt:401` |
| A4 | Search field 46 dp | **Fixed** | `ui/Kit.kt:361` `heightIn(min = 48.dp)` |
| A6 / A6b / I6 | Placeholders and borders | **Fixed** (Android Slate 5.41:1; iOS composer prompt Slate) | `ui/Kit.kt:367`, `Slash.kt:600`; `ChatView.swift:727` |
| A7 | Red view-once cards | **Fixed** | `ui/theme/Theme.kt:65`, `Chat.kt:702` |
| A5 | Android small buttons | **Fixed** (48 dp) | `ui/Components.kt:232` |
| I5 | iOS small buttons 36 pt | **Open** | `ios/Hey/UI/Kit/Controls.swift:72` still `small ? 36 : 50`. Link chips in bubbles now have a 44 pt target (`Bubbles.swift:128`) |
| A8 | Dead Send announced | **Fixed** | `ui/Components.kt:265`, `Chat.kt:562` |
| I8 | Dead Send announced (iOS) | not re-checked | — |
| A9 | Bubbles claim a tap that does nothing | **Fixed (night 2)** | text bubbles use `longPressOnly("Message actions", …)` — `Chat.kt:977,1021,1039,1256`, `Groups.kt:1354` |
| A10 | Second unnamed photo button | **Fixed** | `Groups.kt:639-646` (`clearAndSetSemantics {}`, no click) |
| A11 | Call status not announced | **Fixed** | `Calls.kt:345` live region |
| A12 | `ListRow` long-press-only row announced as a button | **Fixed (night 2)** | `ui/Kit.kt:209-217`: `Role.Button` only with `onClick`; long-press-only rows expose "More actions" |
| A12 | Call button label read twice | **Fixed** | `Calls.kt:481` `clearAndSetSemantics {}` on the label |
| A12 | "Remove animations" read once | **Open** | `ui/CipherField.kt:225-227` still `remember {}` with no key |
| I7 | Call-control labels at AX sizes | not re-checked (`CallScreen.swift:106` still `lineLimit(1)`, 11 pt) | — |
| I9 | Row actions need a long press | **Fixed (night 2)** | `ios/Hey/UI/Kit/Rows.swift:47` `accessibilityAction(named: "More actions")`; bubbles use `.contextMenu` (`Bubbles.swift:178`), which VoiceOver exposes |
| — | Fields named by their label; decorative row icons silent | **Fixed (night 2, new)** | `5e5a6c7`: `Rows.swift` icon `.accessibilityHidden(true)`; onboarding / profile fields labelled |
| I10 | No dark theme | Open (note, not a WCAG failure) | `ios/Hey/App/HeyApp.swift:22` `.preferredColorScheme(.light)` |
| I11 | PiP preview drag-only | **Open** | no accessibility action in `Calls/CallScreen.swift` |

**Still open, in order:** I5 (36 pt small buttons), colour-alone online dot in the chats list, A12 animation
staleness, I11, then the not-re-checked rows (I2, I7, I8) on a device.

## How this was produced, and what it is worth

**No screen reader was run.** There is no device, emulator, Android SDK or Xcode in this workspace, and neither
app has ever been compiled. Everything below was read out of the source.

Two kinds of finding, marked on every item:

| Mark | Meaning |
|---|---|
| **MEASURED** | Computed or read directly from the code. Contrast ratios are real sRGB relative-luminance ratios from the hex values in the theme files. Missing attributes, hard-coded sizes and fixed heights are quoted from the line given. These do not need a device to be believed. |
| **NEEDS DEVICE** | A reasoned expectation that must be confirmed with TalkBack / VoiceOver, Dynamic Type at AX5, or a real screen width. Stated as an expectation, not a fact. |

Contrast thresholds used: **4.5:1** body text, **3:1** large text (≥18 pt regular / ≥14 pt bold) and UI
components / meaningful graphics (WCAG 1.4.11). Android `sp` and iOS `Font.custom(…, relativeTo:)` both scale
with the user's font setting — so a hard-coded `sp`/`pt` *number* is not by itself a failure; a hard-coded
number inside a **fixed-height container** is. That distinction is applied throughout rather than flagging all
~200 size literals.

**Blockers** are marked `[BLOCKER]`: things that would plainly be raised in store review or that leave a
screen-reader user unable to finish a core task.

> **Fixed while this audit was being written.** The iOS lead was editing `UI/Kit/` during the audit and has
> already landed fixes for three items: the fixed-height top bars (I4), the search-field prompt contrast (part
> of I6), and the unannounced online dot on iOS (part of shared item 3). Those are marked **FIXED** below rather
> than deleted, so the Android lead can see what to copy — Android still has all three. Line numbers in the
> Android sections were re-checked against `SignIn.kt` and `Verification.kt` after those files were edited too.
> Anything not marked FIXED was re-verified against the working tree.

---

## Summary

`§` is the section below. Android items are `A…`, iOS `I…`, shared ones are numbered.

| § | Item | Platform | Severity |
|---|---|---|---|
| **1** | View-once photo closes after a fixed 10 s, no way to extend | both | **[BLOCKER]** WCAG 2.2.1 |
| **2** | Face-verification step dies after 30 s, no warning, no extension | both | **[BLOCKER]** WCAG 2.2.1 |
| **I1(a)** | Toast — the app's only "sent / failed" channel — silent to VoiceOver | iOS | **[BLOCKER]** WCAG 4.1.3 |
| **I1(b,c)** | Nor is any other state change announced (verifying, connecting) | iOS | **[BLOCKER]** WCAG 4.1.3 |
| **3** | Online dot conveys state by colour alone | both | **[BLOCKER]** WCAG 1.4.1 |
| **3** | …and is not announced at all | Android | **[BLOCKER]** WCAG 1.1.1 — *iOS FIXED tonight* |
| **I3** | Settings switches merged away — on/off state not announced | iOS | **[BLOCKER]** WCAG 4.1.2 |
| **A1** | Top bars are a fixed 64 dp — clips at large text, on every screen | Android | **[BLOCKER]** WCAG 1.4.4 |
| **I4** | …same bug, chat header only (`TopBars.swift` FIXED tonight) | iOS | **[BLOCKER]** WCAG 1.4.4 |
| **I2** | Verification-status text in brass: 1.93:1 and 3.54:1 | iOS | high, WCAG 1.4.3 |
| **A2** | Off-state switch is 1.52:1 against white — all but invisible | Android | high, WCAG 1.4.11 |
| **A3** | Video-call control row overflows a 360–393 dp phone | Android | high |
| **A4** | Search field fixed at 46 dp — under target size, and clips | Android | medium |
| **A6b** | Unfocused text-field border is 1.52:1 | Android | medium, WCAG 1.4.11 |
| **A6 / I6** | Placeholders on tinted fields at 4.32–4.34:1 | both | medium, WCAG 1.4.3 — *iOS search FIXED tonight* |
| **A7** | Red "Camera detected" card and pill at 3.96:1 / 4.46:1 | both | medium, WCAG 1.4.3 |
| **A5 / I5** | Small buttons below the platform minimum (44 dp / 36 pt) | both | medium |
| **A8 / I8** | Dead "Send" button announced as actionable | both | medium, WCAG 4.1.2 |
| **A9** | Every message bubble claims a tap action that does nothing | Android | medium, WCAG 4.1.2 |
| **A11** | Call status never announced | Android | medium, WCAG 4.1.3 |
| **I7** | Call-control labels break the control row at large Dynamic Type | iOS | medium, WCAG 1.4.4 |
| **I9** | Row context actions unreachable without a long press | iOS | medium |
| **I10** | No dark theme on either platform (not a WCAG failure — see section) | both | note |
| **A10, A12, I11** | Smaller items | both | low |

### What is already right

Worth saying, because it changes where the effort should go. Android labels nearly every icon-only control
(`IconBtn` takes a mandatory `label`; `clickable` sites carry `onClickLabel`; decorative glyphs correctly use
`contentDescription = null` next to visible text). The Android toast is already a polite live region; the face
challenge prompt is already a live region. On iOS, `IconBtn` clamps itself to 44 pt, read ticks and the unread
badge carry labels, decorative SF Symbols are `accessibilityHidden`, and the call controls are labelled and
expose `.isSelected`. Read receipts and the link-check verdicts already differ in **shape**, not only colour.
The gaps below are specific, not systemic.

---

## Both platforms — three decisions the leads should make together

These three are design-level. Fixing them per-platform without agreeing the behaviour will produce two
different apps.

### 1. [BLOCKER] View-once photo is destroyed after exactly 10 seconds, with no way to extend
**MEASURED.**
- Android: `android/app/src/main/java/co/peacehaven/hey/ui/screens/ViewOnce.kt:79` `VIEW_SECONDS = 10`;
  countdown at `:179-186`, `if (left == 0) vm.back()` at `:184`.
- iOS: `ios/Hey/Media/ViewOnce.swift:100` `@State private var left = 10`; countdown at `:188-193`,
  `if left == 0 { model.back() }` at `:193`.

WCAG 2.2.1 Timing Adjustable requires a time limit to be turnable-off, adjustable to 10× the default, or
extendable after a warning — unless the limit is *essential*. It is not essential here: the product promise is
"view **once**", not "view for ten seconds". Ten seconds is not enough for someone who reads slowly, who uses
a screen magnifier and must pan around the photo, or who has a cognitive disability. The timer already pauses
correctly when the photo is hidden, so the pause machinery exists.

**Fix (needs one agreed behaviour):** either (a) make the duration a setting with 10 s / 30 s / 60 s / "until I
close it", or (b) add a "Keep open" action that extends by 10 s, offered at 3 s remaining, repeatable. Both
preserve "once". (b) is the smaller change: `left` is already mutable state in both files.

### 2. [BLOCKER] Face-verification step is abandoned after 30 seconds, with no warning
**MEASURED.**
- Android: `ui/screens/Verification.kt:252` `STEP_TIMEOUT_MS = 30_000L`; enforced at `:295`.
- iOS: `ios/Hey/Media/FaceVerifyView.swift:209` `stepTimeout: TimeInterval = 30`; enforced at `:237` and `:257`.

Four steps, 30 s each, and the UI never shows that time is running out — the user simply gets "Let's try that
again" and must start a whole new session. A user with a tremor, limited neck movement, or who is working out
what "turn your head left" means from an audio prompt will routinely miss 30 s. A liveness check does have a
genuine *security* reason for a bound, which is why this is 2.2.1-with-an-argument rather than a flat
violation, but 30 s silent is not defensible and the server is the thing holding the session, so the client
cannot fix this alone.

**Fix:** raise the per-step budget (60–90 s is still sound liveness) **and** surface it: show the remaining
time, and at 10 s remaining offer "I need more time" that resets the step budget at least once. Server change
needed for the session lifetime — this one belongs to the backend owner as well; name it in the handover.

**Scope note, honestly:** the face check is skippable ("Verify later" —
`Verification.kt:628`, `FaceVerifyView.swift:556`), so this blocks *becoming verified*, not *using the app*.
Since verified identity is the product's headline claim, an unverifiable disabled user is still a serious
commercial and EAA problem, but it is not a locked front door.

### 3. [BLOCKER] The online dot is green and nothing else, and no screen reader ever reads it
**MEASURED, both parts.**

*Colour alone (WCAG 1.4.1).* The only indication a person is online, in the chats list, the people list and the
group member list, is a green circle:
- Android `ui/Components.kt:129-138` `OnlineDot`, placed at `:123` and `:400`; used at
  `ui/screens/Chats.kt:209,350`, `ui/screens/People.kt:109,194`, `ui/screens/Groups.kt:711`.
- iOS `ios/Hey/UI/Kit/Avatar.swift:40-53` `OnlineDot`, placed at `:33` and `:100`; used at
  `ChatsTab.swift:158,248`, `PeopleTab.swift:112`, `GroupScreens.swift:229`.

The dot is `HeyColors.Online` `#1E9E62` on `Surface` `#FFFFFF` = **3.43:1**, which passes 3:1 as a graphic but
carries meaning no red-green colour-blind user reliably gets, with no shape or text alternative in the row.
(The chat *header* is fine — `Chat.kt:284-292` writes the word "online" in the status line.)

*Not announced (WCAG 1.1.1) — **Android only; iOS FIXED tonight**.* On Android `OnlineDot`
(`ui/Components.kt:129-138`) has no semantics at all, so being online is a green dot and nothing else.

iOS had the same bug in a subtler form and has already fixed it: `Avatar.swift:51` set
`.accessibilityLabel("online")` on the dot, but `AvatarImage`'s bare `.accessibilityElement()` at `:106`
defaults to `children: .ignore` and discarded it. As of tonight the dot is explicitly
`.accessibilityHidden(true)` at `:51` with the state moved up to `:109`:
`.accessibilityLabel(online ? "\(name), online" : name)`. **Android should copy exactly this.**

**Fix (Android):** mirror the iOS approach — have `AvatarImage` / the row set
`contentDescription = if (online) "$name, online" else name`, or append "· online" to the existing
`RowSubtitle`.

**Fix (still open on both):** the *visual* second cue. iOS now announces the state but a sighted
red-green colour-blind user still has only a green circle. Give the dot a shape that differs when offline (a
ring vs a filled disc, or a small notch), or put the word in the row subtitle — the subtitle option fixes
Android's announcement and both platforms' colour-alone in one change, which is why it is the recommendation.

---

## Android — `android/app/src/main/java/co/peacehaven/hey/`

Ordered by user impact.

### A1. [BLOCKER] Top bars are a fixed 64 dp and will clip the title at large font sizes
**MEASURED (the fixed height) / NEEDS DEVICE (the exact scale at which it clips).**
- `ui/Kit.kt:148` — `TabTopBar`: `.height(64.dp)` holding a 22 sp Display title.
- `ui/Kit.kt:171` — `ScreenTopBar`: `.height(64.dp)` holding a **19 sp title plus a 12 sp subtitle**, two lines.
- `ui/screens/Chat.kt:300` — the chat header: the same fixed 64 dp holding a 16 sp name plus a 12 sp status.

Also `ui/screens/SignIn.kt:240` — the onboarding bar, same fixed 64 dp.

These cover every screen in the app. `height()` is an exact constraint, so at Android's largest font setting
(`fontScale` 2.0) the 19 sp + 12 sp stack needs roughly 75–85 dp of line boxes inside 64 dp and Compose will
clip it. The two-line bars (`ScreenTopBar`, chat header) fail first — likely somewhere around `fontScale`
1.3–1.5.

**Fix:** `.heightIn(min = 64.dp)` on all four, and let the bar grow. **iOS fixed this tonight** —
`TopBars.swift:38` and `:87` are now `.frame(minHeight: HeySpace.barHeight)`. Copy that change; the two
platforms' bars will otherwise diverge.

### A2. [BLOCKER-adjacent] The off-state switch is 1.52:1 against the page — effectively invisible
**MEASURED.**
- `ui/Kit.kt:304` — `SwitchRow`: `uncheckedTrackColor = HeyColors.Line` `#E6E8EE` = **1.23:1** on `Surface`
  `#FFFFFF`; `uncheckedBorderColor = HeyColors.LineStrong` `#CDD2DC` = **1.52:1** on `#FFFFFF`; white thumb on
  the `Line` track = **1.19:1**.
- `ui/Components.kt:433` — `Toggle`: `uncheckedTrackColor = HeyColors.LineStrong` = **1.52:1** on `#FFFFFF`,
  white thumb on it = **1.52:1**.

WCAG 1.4.11 wants 3:1 for the parts of a control needed to identify it and its state. Nothing here reaches 2:1.
Every privacy switch in a privacy app — read receipts, who can see your photo, allow images, allow calls — is a
control whose state a low-vision user cannot read. On a product selling control over your data, a user who
cannot see whether a protection is on is the worst possible failure mode.

**Fix:** `uncheckedTrackColor = HeyColors.Line` with `uncheckedBorderColor = HeyColors.Slate` `#5A6478`
(**5.95:1** on white, comfortably over 3:1), and darken the unchecked thumb or give it a
`HeyColors.Slate` border. Keep the checked state as is — `Cobalt` `#2350D8` track is 6.54:1 and white thumb on
it is 6.54:1, both fine.

### A3. The video-call control row overflows a normal phone and clips the End-call button
**MEASURED arithmetic / NEEDS DEVICE to confirm the clip.**
`ui/screens/Calls.kt:382-408`. On a **video** call the row holds five 48 dp `CallControl`s plus the 64 dp
`RoundCallButton`, with `Arrangement.spacedBy(8.dp)`:

```
5 × 48 + 64 + 5 × 8  = 344 dp content
+ Row padding 10 dp × 2  +  Column padding 20 dp × 2  = 404 dp required
```

Common widths: 360 dp, 393 dp (Pixel), 412 dp. A `Row` does not shrink fixed-size children, so on a 360 dp
phone it overflows by 44 dp; the parent centres it, so ~22 dp is lost off **each** edge and the End-call button
loses a third of itself. On a 393 dp phone it is ~5 dp a side.

**Fix:** wrap in `horizontalScroll`, or drop the spacing to 6 dp and the secondary controls to 44 dp, or move
End onto its own row as iOS already does (`CallScreen.swift:218-220`). The iOS layout is the better pattern;
copying it also removes the divergence.

### A4. The search field is a fixed 46 dp — under the touch minimum and it will clip
**MEASURED.**
`ui/Kit.kt:324` — `.height(46.dp)` with a 16 sp `BasicTextField` inside. Two problems: 46 dp is below Android's
48 dp target minimum, and the exact height clips the field text as the font scale rises.

iOS already fixed exactly this and left a comment saying so — `Controls.swift:156`:
`.frame(minHeight: 46) // grows with Dynamic Type instead of clipping the text`. Android was not updated.

**Fix:** `.heightIn(min = 48.dp)`.

### A5. Small buttons are 44 dp, under Android's 48 dp minimum
**MEASURED.** `ui/Components.kt:202` — `val h = if (small) 44.dp else 50.dp`.

The comment above it records a deliberate 36 dp → 44 dp raise, and notes that small buttons are the main action
in a list row ("Connect", "Accept", "Unblock"). 44 dp is the *iOS* minimum; Android's is 48 dp and Play's
pre-launch accessibility report flags anything under it. Passes WCAG 2.2 AA 2.5.8 (24 × 24 CSS px), fails the
platform guideline — so: not a WCAG violation, but a near-certain store-review note.

**Fix:** `44.dp` → `48.dp`. The comment already establishes the rows are 72 dp, so nothing moves.

### A6. Placeholder text on tinted fields at 4.34:1
**MEASURED.** `HeyColors.SlateLight` is `#697387`. It is 4.77:1 on white — fine, and the comment at
`ui/theme/Theme.kt:28-34` shows it was deliberately darkened for exactly that reason. It fails only where it
sits on **`Ground`**, and there are exactly two such places:

| Site | Pair | Ratio | Verdict |
|---|---|---|---|
| `ui/Kit.kt:330` — `SearchField` placeholder | `#697387` on `Ground` `#F3F4F7` | **4.34:1** | **fail** |
| `ui/screens/Chat.kt:514` — composer "Message" | `#697387` on `Ground` `#F3F4F7` | **4.34:1** | **fail** |

Checked and **passing**, listed so they are not re-opened: every `OutlinedTextField` placeholder in
`SignIn.kt` (`:320, 461, 491, 654, 970`) sits on a `Surface` container — `heyFieldColors()` sets
`focused/unfocusedContainerColor = HeyColors.Surface` at `SignIn.kt:111-112` — so those are 4.77:1. The chat
timestamps (`Chat.kt:731`) are on white or Ink bubbles, not on the wallpaper, so they pass too.

**Fix:** use `HeyColors.Slate` `#5A6478` (5.41:1 on `Ground`) for placeholders on tinted fields. **iOS fixed
exactly this tonight** and left the reasoning in the code — `Controls.swift:142`:
*"`slate`, not `slateLight` — the prompt sits on Ground, where slateLight is 4.32:1 (under AA)"*, and again at
`ScreenKit.swift:285`. Placeholder text is real content here: it is the only thing telling you what a field is
for.

### A6b. The unfocused text-field border is 1.52:1
**MEASURED.** `ui/screens/SignIn.kt:118` — `unfocusedBorderColor = HeyColors.LineStrong` `#CDD2DC` on
`Surface` `#FFFFFF` = **1.52:1**; `disabledBorderColor = HeyColors.Line` = 1.23:1. These outlines are the only
thing marking where a field is, which is exactly what WCAG 1.4.11 asks to be 3:1. The *focused* border is
`Ink` (17.34:1), so the problem is every field the user is not currently in — i.e. the whole sign-up form at a
glance, which is the first screen anyone sees.

**Fix:** `unfocusedBorderColor = HeyColors.Slate` `#5A6478` (5.95:1), or at minimum `#9AA2B1` (3.02:1) if the
current lightness must be roughly kept. Same token choice as A2 — agree one and use it for both.

### A7. The red view-once cards and pill are marginally under 4.5:1
**MEASURED.**
- `ui/screens/Chat.kt:882-902` — the "Screenshot taken" / "Camera detected" / "Photo destroyed" cards:
  title is `HeyColors.Danger` `#C23B30` on `HeyColors.DangerBg` `#FBE7E5` = **4.46:1** at 15 sp SemiBold
  (`Chat.kt:1197`). Fails 4.5:1 by 0.04. The subtitle, `Slate` on `DangerBg` = 5.01:1, passes.
- `ui/screens/ViewOnce.kt:362-373` — the "Room check" pill: `HeyColors.Alert` `#FF8F85` text on
  `Alert` at 14 % over `Navy700` (composited `#4B4862`) = **3.96:1** at 12 sp SemiBold. Fails.
  The "Clear" variant, `Ok` `#5CD6A0` on `#345266` = 4.55:1, just passes.

**iOS is identical, same numbers, same fix** — the token values are shared, so these are one change made twice:
- `ios/Hey/UI/Screens/Chat/Bubbles.swift:200` fills the card with `HeyColors.dangerBg` and
  `ios/Hey/Media/ViewOnce.swift:50` sets the title to `HeyColors.danger` at 15 pt semibold → **4.46:1**.
- `ios/Hey/Media/ViewOnce.swift:345-352` builds the same pill — `HeyColors.alert` text on
  `alert.opacity(0.14)` over a `HeyColors.navy700` panel (`:361`) → **3.96:1**.

**Fix (both platforms):** `Danger`/`danger` → `#B5362C` gives 4.85:1 on `DangerBg`. For the pill, raise the
backing to 22 % opacity or use `#FFB3AC`, which reaches 5.3:1 on `#4B4862`.

**Colour-alone, checked and clean — on both platforms.** This was the item I most expected to fail, and it
does not. The red cards each carry words ("Camera detected", "Photo destroyed", "Screenshot taken"), the
Room-check pill carries the word "Clear" or "Hidden" beside its dot, and each check line pairs a
**check-or-cross glyph** with the text: `ViewOnce.kt:408-418` with
`contentDescription = "Passed"/"Failed"`, and `ViewOnce.swift:641` / `CheckLine` on iOS. A red-green
colour-blind user reads every one of these states from the words and the shape, not the hue. The contrast
numbers above still need fixing, but **no second cue needs inventing**. Same for read receipts (one tick vs
two, `Chat.kt:740-748` / `Bubbles.swift:58-68`) and the link verdicts (shield / triangle / no-entry,
`Slash.kt:376-380` / `ChatTools.swift:399-402`).

The one place colour genuinely is the only cue is the online dot — shared item 3.

### A8. A dead "Send" button is announced as actionable
**MEASURED.** `ui/screens/Chat.kt:548` —
`IconBtn(Icons.AutoMirrored.Outlined.Send, "Send", {}, …, background = HeyColors.Ink.copy(alpha = 0.3f))`.
The button is dimmed visually but `clickable` is still enabled with an empty lambda, so TalkBack announces an
enabled "Send" button that does nothing. WCAG 4.1.2: the state is not exposed.

**Fix:** give `IconBtn` an `enabled: Boolean = true` parameter and pass `enabled = false` here;
`Modifier.clickable(enabled = false)` sets the disabled semantics for free.

### A9. ~~Every message bubble claims a tap action that does nothing~~ — **FIXED (night 2)**
**MEASURED.** `ui/screens/Chat.kt:911`, `:955`, `:973` —
`combinedClickable(onClick = {}, onLongClick = onLong)` with no `role` and no `onClickLabel`. TalkBack will
offer "double tap to activate" on every bubble in every thread and nothing will happen; the real action
(long-press for the menu) is buried behind that.

**Fix:** drop `onClick = {}` and keep only `onLongClick`, or set
`onClickLabel = "Message actions"` and make the tap open the menu.

### A10. ~~The camera badge on the group photo is a second, unnamed button~~ — **FIXED**
**MEASURED.** `ui/screens/Groups.kt:638-644` — a 26 dp `Box` with its own
`clickable(role = Role.Button, onClick = changePhoto)` and `Icon(…, contentDescription = null)`. The parent
avatar at `:629` already carries `.semantics { contentDescription = "Change group photo" }` and the same
action, so TalkBack gets two targets: one named, one announced as a bare "Button". Also 26 dp, well under
48 dp.

**Fix:** remove the badge's `clickable` (the parent handles the tap) and add
`Modifier.clearAndSetSemantics {}` so it is pure decoration.

### A11. ~~Call status is never announced~~ — **FIXED**
**MEASURED.** `ui/screens/Calls.kt:259-264, 332` — `status` moves through "Calling…" → "Connected" →
duration, in a plain `T()` with no `liveRegion`. A blind user hears nothing when the call connects. The toast
next to it (`Calls.kt:411`) *is* a live region, so the mechanism is already in the file.

**Fix:** wrap the status `T` in `Modifier.semantics { liveRegion = LiveRegionMode.Polite }`, but **only while
`!connected`** — making the ticking duration a live region would make TalkBack announce every second. Gate it:
`.then(if (!connected) Modifier.semantics { liveRegion = … } else Modifier)`.

### A12. Smaller items
- **MEASURED.** `ui/screens/Calls.kt:452-458` — `LabeledCallButton` puts `label` on the button's
  `contentDescription` *and* renders the same word as visible text below it, so VoiceOver/TalkBack says
  "Decline… Decline". Fix: `Modifier.clearAndSetSemantics {}` on the `T`.
- **MEASURED.** `ui/CipherField.kt:221-223` — "Remove animations" is read once inside `remember {}` with no
  key, so turning the setting on mid-session leaves the cipher strip animating until the process restarts. The
  check itself (`ANIMATOR_DURATION_SCALE == 0f`) is the right one and the `StillStreams` fallback at `:243` is
  correct — this is only the staleness. Fix: read it from a `DisposableEffect` with a
  `ContentObserver`, or at minimum key the `remember` on a lifecycle resume counter.
- **NEEDS DEVICE.** `ui/HeyApp.kt:403-412` — bottom-nav labels are 12 sp, `maxLines = 1`, inside Material3's
  fixed-height `NavigationBar`. "Groups"/"People" will truncate at large font scales. `alwaysShowLabel = true`
  is right; the container is the limit. Low severity (the icons remain, and the label is on the item's
  semantics regardless).
- **MEASURED.** `ui/Kit.kt:208` — `ListRow` sets `role = Role.Button` whenever `onClick` **or** `onLongClick`
  is set, so a long-press-only row is announced as a button whose tap does nothing. Fix: set the role only
  when `onClick != null`.
- **MEASURED.** Group avatars at `ui/screens/Groups.kt:215` use `contentDescription = null` on the photo. That
  is correct inside a row that names the group, but confirm no group avatar appears alone anywhere.
- **MEASURED, no action.** `HeyColors.Brass` `#A47A2A` is 3.89:1 on white. It is used only as the **seal
  graphic** (`ui/Kit.kt:80-103`, `:107-131`) and as a 56 dp icon tint (`Chat.kt:577`), never as text — 3.89:1
  clears the 3:1 graphics threshold, and `SealBadge` carries `contentDescription = "Verified"`. Fine as is.
  **iOS does use it as text** — see I2.

---

## iOS — `ios/Hey/`

### I1. [BLOCKER] Nothing is ever announced to VoiceOver
**MEASURED.** There is not one `UIAccessibility.post(notification: .announcement, …)` or
`AccessibilityNotification.Announcement(…).post()` anywhere in `ios/Hey`. Verified by search across the whole
tree.

What this costs, concretely:

**(a) The toast is silent — `ios/Hey/UI/Kit/Feedback.swift:43-57`.** The toast is the app's single channel for
"that worked" and "that didn't": message send failed, "Hold a little longer to record", "Couldn't play this
voice note", every error. It carries `.accessibilityAddTraits(.updatesFrequently)` at `:55`.
**`.updatesFrequently` does not announce anything** — it only tells VoiceOver an already-focused element's value
changes often, so it should not re-read stale values. A toast that appears and vanishes is never focused, so it
is never read. A VoiceOver user gets no feedback at all.

Android fixed this exact bug and left the note at `ui/Components.kt:258-261`: *"it was invisible to screen
readers — now it is a polite live region"*. iOS was not updated. This is the cheapest high-impact fix in the
whole audit.

**(b) Face-verification prompts are silent — `ios/Hey/Media/FaceVerifyView.swift:483-524`.** The prompt block
has `.accessibilityAddTraits(.updatesFrequently)` at `:523` and the same thing applies: the step prompt ("turn
your head left" → "nod") changes and VoiceOver says nothing. Android does this properly with
`liveRegion = LiveRegionMode.Polite` at `Verification.kt:352`. Combined with the 30 s timeout (shared item 2),
a blind iOS user cannot complete verification: no prompt, and a clock they cannot see.

**(c) Call connection is silent — `ios/Hey/Calls/CallScreen.swift:69-71, 233-238`.** Same pattern.

**Fix, one helper, used in all three places:**

```swift
func announce(_ text: String) {
    guard UIAccessibility.isVoiceOverRunning else { return }
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) {
        UIAccessibility.post(notification: .announcement, argument: text)
    }
}
```

Call it from `toastHost` when `text` becomes non-nil (`Feedback.swift:61-70`), from `FaceFlow`'s phase change,
and from `CallEngine.phase` reaching `.connected`. Keep `.updatesFrequently` where it is — it is not wrong,
just not sufficient.

### I2. Verification-status text in brass: 1.93:1 and 3.54:1
**MEASURED.** `HeyColors.brass` `#A47A2A` and `brassBright` `#D9B66C` are seal-graphic colours being used as
body text on light backgrounds. Android uses `Slate` or `Warn` in the same places and is correct.

| Site | Text | Pair | Ratio |
|---|---|---|---|
| `Media/FaceVerifyView.swift:537` | the face-check **hint** ("move into better light") via `sub(_:warn:)` | `brassBright` `#D9B66C` on white | **1.93:1** |
| same, over the scan circle | same hint | `#D9B66C` on `ground` `#F3F4F7` | **1.76:1** |
| `UI/Screens/People/LineAndCode.swift:35` | the line status sentence, 14 pt medium | `brass` `#A47A2A` on white | **3.89:1** |
| `UI/Screens/People/ProfileScreens.swift:311` | "Sealed on this phone", 12 pt medium | `brass` `#A47A2A` on `ground` `#F3F4F7` | **3.54:1** |
| `Media/IdCaptureView.swift:689` | ID result when **not** verified | `brassBright` on the light variant | **1.93:1** |

The 1.93:1 one is the worst single number in the audit, and it is on the sentence that tells the user *how to
finish verifying*. The cause is visible in the code: `sub(_:warn:)` at `FaceVerifyView.swift:536-539` returns
`brassBright` unconditionally while **every other colour in that view** switches on `onDark`
(`:339-340, 503-515`). The light path is reached — `Media/FaceScanView.swift:169` calls
`FaceCheckView(mode: .check, onDark: false)` for the face gate on a chat.

**Fix:**
- `FaceVerifyView.swift:537` → `.foregroundColor(warn ? (onDark ? HeyColors.brassBright : HeyColors.warn) : muted)`.
  `warn` `#8A5A00` is **5.93:1** on white, and is already the token Android uses for the same hint
  (`Verification.kt:369`).
- `LineAndCode.swift:35` and `ProfileScreens.swift:311` → `HeyColors.slate` (5.95:1 / 5.41:1), matching
  Android's `Line.kt:111-114`. The seal badge beside it already carries the "verified" signal visually; the
  words already differ ("Sealed on this phone" vs "Not verified yet"), so nothing is lost and colour-alone
  stays satisfied.
- `IdCaptureView.swift:689` → add the `onDark` branch the other two arms already have.

### I3. [BLOCKER] Settings switches: the on/off state is merged away
**MEASURED in the code / NEEDS DEVICE to confirm what VoiceOver actually says.**
`ios/Hey/UI/Kit/Rows.swift:191-214` — `SwitchRow` renders a `Toggle` inside `SettingsRow`, and `SettingsRow`
ends with `.accessibilityElement(children: .combine)` at `:178` plus
`.accessibilityAddTraits(action != nil ? .isButton : [])` at `:179`.

`children: .combine` flattens descendants into one element. The `Toggle` stops being its own accessibility
element, so its switch trait, its on/off **value** and its toggle action are expected to be lost, and the row
should read as "<title>, button" with no state. Tapping still toggles (the row's own `onTapGesture` at `:177`
does it), so the control *works* — the user just cannot hear whether it is on or off, or confirm what their tap
did, and `announce()` does not exist yet (I1) to tell them.

Same reasoning as Android A2, but worse: there the state is merely hard to *see*; here it is not exposed at all.
Across every privacy toggle in the app.

**Fix:**
```swift
SettingsRow(...) { Toggle("", isOn: $isOn)... }
    .accessibilityElement(children: .ignore)
    .accessibilityLabel(subtitle.map { "\(title). \($0)" } ?? title)
    .accessibilityValue(isOn ? "On" : "Off")
    .accessibilityAddTraits(.isToggle)
    .accessibilityAction { isOn.toggle() }
```
Confirm on device with VoiceOver before and after — this is the one item where I most want the behaviour
verified rather than inferred.

### I4. ~~Top bars are a fixed 64 pt~~ — **FIXED tonight, one site remains**
`UI/Kit/TopBars.swift:38` and `:87` are now `.frame(minHeight: HeySpace.barHeight)`. Nothing to do there.

**Still open:** `UI/Screens/Chat/ChatView.swift:189` — the chat header is its own view and still uses
`.frame(height: HeySpace.barHeight)` (64 pt, `UI/Theme.swift:168`) around a 16 pt semibold name (`:163`) plus
a status line (`:168`). **MEASURED.** Same one-word fix: `height:` → `minHeight:`. It was presumably missed
because it does not live in `TopBars.swift`.

### I5. Small buttons are 36 pt, under the 44 pt HIG minimum
**MEASURED, still present after tonight's edits.** `UI/Kit/Controls.swift:72` —
`.frame(minHeight: small ? 36 : 50)`.

Android deliberately raised its equivalent to 44 dp and documented why (`Components.kt:198-202`: small buttons
are the primary action in list rows). iOS is still at 36 pt, which is under Apple's own 44 × 44 pt minimum and
is a standard App Review accessibility note.

**Fix:** `36` → `44`. Note `IconBtn` already does the right thing at `Controls.swift:106`
(`self.size = max(size, HeySpace.touch)`) — apply the same floor here.

### I6. Composer placeholder at 4.32:1 — **search field FIXED tonight**
**MEASURED.** `HeyColors.slateLight` `#6B7385` on `HeyColors.ground` `#F3F4F7` = **4.32:1** (4.76:1 on white,
which is fine — the comment at `UI/Theme.swift:36-38` shows the same deliberate darkening as Android).

Already fixed: `UI/Kit/Controls.swift:142` (search field) and `UI/Screens/Common/ScreenKit.swift:285` now use
`slate`, each with a comment giving the 4.32:1 figure.

**Still open:** `UI/Screens/Chat/ChatView.swift:714` —
`prompt: Text("Message").foregroundColor(HeyColors.slateLight)`, on the `ground` composer capsule (`:736`).
The composer lives in `ChatView.swift`, not `Controls.swift`, so it was missed by the same sweep that caught
the other two — the same reason the chat header missed the top-bar fix (I4).

**Fix:** `slateLight` → `slate`, matching the two sites already changed.

Checked and **passing**, so they are not re-opened: the `slateLight` chevrons at
`SettingsScreens.swift:27` and `ScreenKit.swift:211, 515` are pure affordance glyphs needing 3:1, which 4.32:1
clears.

### I7. Call-control labels will break the control row at large Dynamic Type
**MEASURED (the scaling font) / NEEDS DEVICE (the width at which it breaks).**
`Calls/CallScreen.swift:106` — `Text(label).font(HeyFont.body(11)).lineLimit(1)` under each 60 pt
`RoundControl`. `HeyFont.body` defaults to `relativeTo: .body`, so 11 pt scales all the way to the AX sizes.

At the default size the video row is `5 × 60 + 4 × 18 = 372 pt` (`CallScreen.swift:207-218`), which fits a
375 pt iPhone SE with about 1.5 pt a side. "Camera off" at 11 pt is ~55 pt and fits inside its 60 pt control;
at AX5 that label is 3–4× wider, every control's `VStack` widens to its label, and the `HStack` has no scroll
and no wrap. The row will compress or overflow.

**Fix:** `.minimumScaleFactor(0.7)` plus `.lineLimit(2)` on the label, and cap the label font with
`.dynamicTypeSize(...DynamicTypeSize.accessibility1)` on the control row — control *labels* are one of the few
places where capping is legitimate, because the controls themselves stay full size and the VoiceOver label is
unaffected. Worth noting the structure here is better than Android's (A3): End already sits on its own row.

### I8. A dead "Send" button is announced as actionable
**MEASURED.** `UI/Screens/Chat/ChatView.swift:785` —
`IconBtn("paperplane.fill", label: "Send", tint: .white, size: 48, background: HeyColors.ink.opacity(0.3)) {}`.
Dimmed, labelled "Send", with an empty action and no `.disabled(true)`. Identical to A8.

**Fix:** `.disabled(true)` on it, or `.accessibilityHidden(true)` since the enabled variant at `:741` is the
real control.

### I9. ~~Row context actions are unreachable without a long press~~ — **FIXED (night 2)**
**MEASURED.** `UI/Kit/Rows.swift:56` — `.onLongPressGesture(minimumDuration: 0.45) { longPress?() }`.
SwiftUI does not expose a long-press gesture as an accessibility action, so the row's context actions (pin,
mute, delete) have no VoiceOver or Switch Control equivalent. Android is better off here: Compose maps
`combinedClickable(onLongClick:)` to a real `OnLongClick` semantics action that TalkBack surfaces in its
Actions menu.

**Fix:** add `.accessibilityAction(named: "Actions") { longPress?() }` alongside the gesture. One line, and it
also helps Full Keyboard Access users. Same for `UI/Screens/Chat/Bubbles.swift` message bubbles if they use the
same pattern.

### I10. The app is pinned to light appearance
**MEASURED.** `ios/Hey/App/HeyApp.swift:22` — `.preferredColorScheme(.light)`. On Android the equivalent is
`ui/theme/Theme.kt:105` using only `lightColorScheme`, with no `values-night` resources anywhere.

**This is not a WCAG failure** — 2.2 AA does not require a dark theme, and the task asked me to check light
*and* dark, so the honest answer is: **there is no dark theme to check on either platform.** Every ratio in this
document is a light-theme ratio, and that is the complete picture.

It is worth flagging anyway because pinning `.light` means iOS **Smart Invert** (a common low-vision setting)
has to do all the work itself, and the app never honours a system dark preference. If dark mode is on the
roadmap, do it before the palette grows — the `onDark` branches already scattered through both codebases
(`brassBright`, `onDarkMuted`, `alert`, `ok`, `readOnDark`) are most of a dark palette already, and those
values measure well on `Ink`: `onDarkMuted` 9.50:1, `alert` 7.86:1, `ok` 9.56:1, `brassBright` 8.97:1,
`readOnDark` `#8FB4FF` 8.37:1. Not tonight's work.

### I11. Smaller items
- **MEASURED.** `Calls/CallScreen.swift:255-277` — `LocalPreview` is repositioned by drag only, with no
  accessibility action, so a VoiceOver or Switch Control user cannot move the picture-in-picture preview off
  whatever it is covering. It does have a label and a flip hint (`:276-277`). Fix:
  `.accessibilityAction(named: "Move preview") { corner = (corner + 1) % 4 }`.
- **MEASURED.** `UI/Screens/Chat/ChatView.swift:714` — the composer `TextField("")` relies on `prompt:` for its
  name and does set `.accessibilityLabel("Message")` at `:722`. Correct. Noted only to confirm it was checked.
- **NEEDS DEVICE.** `UI/Kit/Rows.swift:82, 100` — `RowTitle`/`RowSubtitle` keep `.lineLimit(1)` inside a
  growing `minHeight: 72` frame, so at AX sizes the row grows but the name and preview still truncate to one
  line. Acceptable for a preview, poor for a name. Consider `.lineLimit(1)` → `.lineLimit(2)` on `RowTitle`
  only, gated on `dynamicTypeSize.isAccessibilitySize`.

---

## What I could not check at all

Stated plainly so nobody reads this document as complete.

- **Actual reading order.** Neither TalkBack's nor VoiceOver's traversal order was observed. Overlays are the
  risk: the call overlay (`CallOverlay`, `ui/screens/Calls.kt`), the view-once stage, and the chat composer
  sitting over a `LazyColumn`. Decorative layers that need checking for focus traps:
  `ui/CipherField.kt` behind every top bar (it sets `interactive = false` at `HeyApp.kt:362`, which looks
  right), and the rotated 900 dp watermark `Column` at `ui/screens/ViewOnce.kt:259-267`, which repeats the same
  stamp string 16 times with no `clearAndSetSemantics` — TalkBack may read the user's own name and phone
  fragment sixteen times. **Check that one first;** it is the most likely nasty surprise.
- **Whether any gesture is reachable.** Drag-to-reposition, swipe actions, long-press targets.
- **Dynamic Type at AX1–AX5 and Android `fontScale` 2.0.** Every text-scaling finding above is read from fixed
  heights in code, not from a clipped screenshot.
- **Real screen widths.** A3 and I7 are arithmetic.
- **TalkBack/VoiceOver announcement wording** for the combined elements (I3 especially).
- **Focus visibility** for Full Keyboard Access / external keyboards — not examined.
- **The web app** under `server/` — out of the scope I was given (both *apps* = Android and iOS).

## Suggested order of work

1. **One hour, biggest return:** I1(a) the iOS toast announcement, plus the remaining `height` → `minHeight`
   changes — four bars on Android (A1) and the one iOS chat header that tonight's fix missed (I4). No logic,
   one word each.
2. **Then the privacy switches:** A2 (contrast) and I3 (VoiceOver state). These are the items where the gap
   between the app's promise and its behaviour is widest.
3. **Then the timing decisions:** shared items 1 and 2, which need the owner and the backend owner, not just
   the UI leads.
4. **Then the contrast sweep:** I2, A6/A6b/I6, A7 — mechanical once the tokens are agreed. Three of these are
   the *same* `slateLight`-on-`Ground` mistake in different files; fix it as one token decision, not five
   patches.
5. **Last:** the touch-target bumps (A5, I5) and the announcement plumbing for calls and verification
   (A11, I1(b), I1(c)).

**A note on tonight's parallel work:** the iOS fixes that landed during this audit each missed a sibling site —
the top-bar fix missed the chat header, the placeholder fix missed the composer. Both were missed because the
component lives outside `UI/Kit/`. When applying any fix below, grep the whole tree for the pattern rather than
the file.

## For other roles

- **Backend / verification owner:** the 30 s per-step verification timeout cannot be fixed in the clients
  alone — the server holds the session lifetime (shared item 2). Named, not touched.
- **Product / owner:** view-once requires the viewer's own face in frame in a lit room
  (`ui/screens/ViewOnce.kt:130`, `Media/ViewOnceGuard.swift`). A blind user will not reliably aim a phone at
  their own face, and a user who cannot hold a phone at face height cannot either, so view-once may be
  unusable for them regardless of labelling — and the photo itself can never be described. That is a design
  question about who the feature is for, not a line to patch. Worth an explicit decision before launch rather
  than discovering it in a review.
- **Copy owner:** the fix for shared item 5 ("· online" in the row subtitle) is a copy change as much as a code
  change.

## Verification

No code was changed by this audit — `docs/ACCESSIBILITY.md` is the only file written, so no test suite was
affected and none was run. The contrast figures were computed with a short sRGB relative-luminance script
(WCAG 2.x formula, including alpha compositing for the layered pills) written outside the repository; they are
reproducible from the hex values quoted on each line. Every file and line reference was read directly.

Because other agents were editing the same tree, every line reference was re-checked against the working tree
after the audit was drafted; the files that moved under it were `SignIn.kt`, `Verification.kt`,
`UI/Kit/TopBars.swift`, `UI/Kit/Controls.swift`, `UI/Kit/Avatar.swift`, `UI/Theme.swift`,
`UI/Screens/Common/ScreenKit.swift` and `UI/Onboarding/OnboardingView.swift`. Line numbers elsewhere may still
drift as tonight's work lands — the quoted code, not the number, is the thing to search for.
