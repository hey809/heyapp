# Hey iOS — interfaces for the UI and media builders

The core is done: crypto, keys, network, live events, app state, design system, onboarding and lock. Build on it with
the APIs below; don't re-implement any of it. Every public member in the code has a one-line doc comment — this page
is the map. Android equivalents in brackets.

## Folder ownership

| Folder | Owner | Rule |
|---|---|---|
| `Hey/Core/**`, `Hey/App/**`, `Hey/UI/Theme.swift`, `Hey/UI/Kit/**`, `Hey/UI/Onboarding/**`, `Hey/UI/Lock/**`, `HeyTests/**`, `project.yml` | core | Ask before changing. Bugs: fix minimally and say so. |
| `Hey/UI/Screens/**` | **UI builder** | Every screen (see "Screens" below). `ChatsTab`, `GroupsTab`, `PeopleTab`, `CallsTab`, `RouteView` keep their names (RootView uses them). `MediaHooks.swift` in it is the media builder's to delete (see "Media hooks"). |
| `Hey/Media/**`, `Hey/Calls/**` | **media builder** | Camera, QR scan/generate, face check, ID capture, voice notes + voice changer, view-once viewer + room check (ONNX), video/file pickers, WebRTC calls (+ CallKit if wanted). |
| `Hey/UI/Onboarding/OnboardingView.swift` → `VerificationFlowView` | core | 6.0: embeds `FaceCheckView` / `IdCheckView` / `IdResultView` from `Hey/Media` and calls the AppModel verification methods below. |

8.1 note: that split was the 6.0–8.0 division of labour. The launch push gave **all of `Hey/UI/**` and `Hey/App/**`**
to one owner (the iOS UI/UX lead), who also keeps this file. `Hey/Core/**`, `Hey/Media/**`, `Hey/Calls/**`,
`project.yml` and `tools/**` are still other people's — see "8.1 — iOS UI audit" for what was found in them.

Both builders may **add** behaviour to `AppModel` only through `extension AppModel { … }` in their own folders.
AppModel's state setters are `private(set)`: an extension can read every `@Published` value and call every method below,
but changes state only through those methods (or the hooks). If you need a new state field or a setter, ask the core.
Add packages only in `project.yml` (WebRTC is there; ONNX was removed in 6.0.3, see README). Run `xcodegen` after adding files.

## App shell (`Hey/App`)

- `HeyApp` creates one `AppModel` and injects it: every view uses `@EnvironmentObject private var model: AppModel`.
- `RootView`: onboarding (`model.stage != .app`) → `SetPinView` (`model.needsPinSetup`) → `MainView`; `LockView` over
  everything when `model.locked`; `PrivacyCover` when not active (app switcher) or when the screen is recorded and
  `model.blockScreenshots`; `onOpenURL` handles `hey://invite|link|verify`; scenePhase → `onForeground/onBackground`.
- `MainView`: `NavigationStack(path: $model.path)` around a `TabView(selection: $model.tab)` (Ink tab bar via
  `HeyAppearance`), `navigationDestination(for: Route.self) { RouteView(route:) }`, toasts, SOS banners. System nav
  bars are hidden: every screen draws `TabTopBar` / `ScreenTopBar`.
- Navigation: `model.open(.chat(userId:))`, `model.back()`, `model.popTo { … }`, or `NavigationLink(value: Route…)`.
  Appending a route loads what it needs (thread, profile, group, line, devices, alias, scheduled, SOS). A `.chat` to a
  person who requires a face check is replaced by `.faceGate`; after the scan call `model.faceGatePassed(userId:)`.

### Types (`AppTypes.swift`)
`Stage` (.server .welcome .phone .verify .profile .face .idPhoto .verifyResult .app — 7.3 F adds `.welcome`,
the Log in / Create account screen) · `AppTab` (.chats .groups .people .calls) · `Route`
(chat, faceGate, profile, permissions, viewOnce, groupChat, groupInfo, createGroup, me, settings, editProfile, myCode,
scan(mode: .alias/.link/.verify, target:), line, privacy, blocked, linkedDevices, lockSettings, sos, flipHide,
scheduled, verification) · `ChatRef` (`.user(id)` / `.group(id)`, `.key` = "u:…"/"g:…") · `ChatNotice` · `ScheduledItem` ·
`ChatNotice.danger` (7.3 B: a red system row) · `SosWarning` · `VoiceStyle` (.off .deep .bright .robot .radio) · `NotifyMode` (.hidden .sender) · `disappearOptions`,
`sosOptions`, `placeRadii`, `disappearLabel(_:)`, `radiusLabel(_:)` · 8.1 `SignUpStep` (`.label(for: Stage)` →
"Step 2 of 3", `.number(of:)`, `.total` — pure, tested in `HeyTests/UITests.swift`, drawn by `StepLabel`).

`Legal` (Core/Legal.swift, pure, 8.0 A): `Legal.Page` (.terms .privacy .support, `.title`, `.path`) ·
`Legal.url(_:server:)` · `Legal.fallbackVersion` · `Legal.needsReconsent(_:)` ·
`Legal.shouldRetryWithoutTermsVersion(_:)` · `TermsConsent`. Views: `TermsCheckbox(server:accepted:onToggle:)`
and `LegalLinkRow(icon:title:page:server:)` in Screens/Common/ScreenKit.swift, `TermsUpdatedView` in
UI/Onboarding/OnboardingView.swift (shown by RootView over everything while `model.termsOutdated`).

## AppModel (`@MainActor final class AppModel: ObservableObject`) [HeyViewModel]

All actions are fire-and-forget: errors become `model.toast` (a 401 signs out). Async ones (`async`) return values.

**State (read-only)**
- session: `me`, `stage`, `busy`, `error` (settable), `server`/`countryCode`/`phone` (settable, bound by onboarding),
  `demoCode`, `isNewAccount`, `authIntent` / `authOffer` (7.3 F), `locked`, `needsPinSetup`, `appLock` (`.biometrics`, `.lockAfterSeconds`, `.failedAttempts`)
- 8.0 A consent: `terms` (`TermsConsent`: `.accepted`, `.blocksContinue`, `.versionToRecord`) · `termsOutdated`
  (the "We've updated our Terms" screen is due) · `toggleTerms()` · `loadLegalVersions()` · `acceptUpdatedTerms()`
  · `AppModel.termsNotTicked` (the message shown under the checkbox). `startSignIn()` refuses while
  `terms.blocksContinue`; `verify(code:)` sends `terms.versionToRecord`; `signOut()` resets the tick.
- lists: `conversations` (use `orderedConversations`), `threads[userId]`, `groupThreads[groupId]`, `hasMoreHistory[key]`,
  `groups` (communities hold `groups`), `groupMembers[groupId]`, `requests`, `people`, `peopleQuery`, `peopleLoading`,
  `profiles[userId]`, `permissions[userId]`, `blocked`, `alias`, `devices`, `callHistory`, `activeCall`, `iceServers`
- presence: `online[userId]` (use `isOnline(_:fallback:)`), `typing[userId]`, `isLive`, `loaded`
- encryption: `opened["m:<id>"|"g:<id>"]` (`Opened.ok(Plain)` / `.noEnvelope` / `.failed`), `lines[userId]`
  (`KeyStore.Line`: pk, verified, reissued…), `lineDevices[userId]` (empty = "hasn't opened the new Hey yet"), `deviceReady`
- feedback: `toast`, `sending` ("photo" | "file" | "voice note" | "video")
- local settings: `pinnedChats`, `mutedChats`, `blockScreenshots`, `voiceStyle`, `notifyMode`, `flipEnabled`,
  `decoyURL`, `clearedUpTo`, `avatarVersion`
- 5.1: `chatNotices[key]`, `sos`, `sosWarning`, `sosNotice`, `scheduledItems`, `scheduledLoaded`, `placeLocks`,
  `placesInside`, `placeChecking`
- derived: `orderedConversations`, `unreadTotal`, `groupUnreadTotal`, `missedCalls`, `openChatId`, `openGroupId`,
  `fullPhone`, `serverAddress`, `initials`, `flipAvailable`

**Lifecycle / lock**: `onForeground()`, `onBackground()`, `refreshAll()`, `setPin(_:)`, `unlock(pin:) -> Bool`,
`unlockWithBiometrics() async -> Bool`, `changePin(_:)`, `setBiometricsEnabled(_:)`, `setLockAfter(seconds:)`

**Sign-in** (screens done by core): `submitServer()`, `editServer()`, 7.3 F `chooseIntent(_ AuthIntent)` /
`switchIntent(_:)` / `backToWelcome()`, `startSignIn()`, `backToPhone()`, `verify(code:)`,
`submitProfileBasics(name:username:headline:dob:)`, `checkUsername(_:) async -> (available, reason)`, `signOut(_:)`,
`sessionEnded(_:)` (401 from any signed-in stage → the welcome screen), `changeServer(_:)` (Settings ▸ Server: new
tunnel address, same session). 7.3 F: the chosen intent rides with `POST /api/auth/start`; its 404 ("No Hey account on
this number") under Log in and 409 ("This number already has a Hey account") under Create account set `authOffer`, and
the phone step shows that one button (`AuthIntent.offer(for:)`, pure, tested).

**Verification (6.0, `prod/VERIFY-CONTRACT.md`)** — the server decides; nothing here sets `faceVerified` /
`idVerified` locally (`MePatch` has no such field any more; `/api/me/id-photo` is no longer called):
`verifyStatus` (`VerifyStatus?`), `lastIdResult` (`IdResult?`), `refreshVerifyStatus()`, `reloadMe() async throws`,
`updateName(_:) async throws` (ID "Edit name"), onboarding: `faceStepPassed()`, `skipFace()`, `idChecked(_ IdResult)`,
`skipId()`, `finishVerification()` (result → app), `verificationBack()`. Order: `nextStage` → `Onboarding.step`
(pure, tested) = profile → face (unless passed or skipped) → ID (only after a passed face; unless verified, answered
verified/review, or skipped) → app. **7.3 E: a missing `me.dob` means the profile step on its own**, whatever
`profile_complete` says — the cause of iOS's "Add your date of birth first" at the ID check.
7.3 D identity recovery: `POST /api/verify/id` can answer `status: "recover"` with `IdResult.recover`
(`masked_phone`, `created_at`, `token`); `IdCheckView` then shows the confirmation screen (what gets deleted, the
masked number, the day the old account was created, a typed `DELETE` → `AccountRecovery.confirms`, and a Cancel that
touches neither account) and `Api.verifyRecover(token:)` deletes the old account and verifies this one.

**Navigation**: `open(_:)`, `back()`, `popTo(_:)`, `faceGatePassed(userId:)`

**Lookups**: `contact(_:)`, `conversation(_:)`, `isConnected(_:)`, `isSelf(_:)`, `selfContact()`, `group(_:)`,
`message(_:_:)`, `isOnline(_:fallback:)`, `lockedOut(_ key:)`, `clearedBefore(_:_:)`, `disappearingOf(_:)`,
`pinnedMessageId(_:)`

**People**: `searchPeople(_:debounce:)`, `loadProfile(_:)`, `connect(_:)`, `accept(requestId:name:)`,
`decline(requestId:)`, `cancelRequest(requestId:name:)`, `joinWithAlias(_:done:)` (typed code or scanned invite QR —
seals the line when the QR carries a key), `removeContact(_:)`, `block(_:name:)`, `unblock(_:name:)`,
`refreshBlocked()`, `loadPermissions(_:)`, `setPermission(_:_:)`, `refreshRequests()`

**Me**: `saveProfile(_:done:)`, `setAvatar(imageData:)`, `removeAvatar()`, `setReadReceipts(_:)`,
`setDiscoverable(_:)`, `refreshAlias()`, `rotateAlias()`, `setAliasEnabled(_:)`,
`setBlockScreenshots(_:)`, `togglePinChat(_:)`, `toggleMute(_:)`, `markCallsSeen()`

**Chats (1:1 and groups via `ChatRef`)**
- load: `loadThread(_:)`, `loadOlder(_:)`, `loadGroupThread(_:)`, `loadOlderGroup(_:)`, `refreshConversations()`,
  `refreshGroups()`, `loadGroup(_:)`
- show: `visible(_:)` / `visibleGroup(_:)` (drops cleared, expired, replays; scheduled last), `openedOf(_:)`,
  `openNow(_:) async -> Opened`, `previewText(_:kind:)`, `fileName(_:)`, `serverView(_:)` ("What the server sees"),
  `lastServerView(_:)`
- send: `sendText(_:to:silent:)`, `sendPhoto(_:to:viewOnce:caption:)` (any image data → 1600 px JPEG, no metadata),
  `sendData(_:name:mime:kind:to:durationMs:caption:)` (file / video), `sendVoiceNote(_:mime:name:durationMs:style:to:)`
  (audio must already be voice-processed when `style != .off`), `scheduleText(_:text:at:)`, `typingTo(_:)`
- act: `deleteMessage(userId:messageId:)`, `deleteGroupMessage(_:messageId:)`, `markOpened(userId:messageId:)`
  (view-once seen), `cameraDetected(userId:messageId:reason:)` (7.3 A/B: the room check closed a view-once photo —
  `.camera` or `.screenshot`; the sender gets a red system row), `pinMessage(_:messageId:)`, `unpin(_:)`,
  `pinLast(_:)`, `setDisappearing(_:seconds:)`, `clearChat(_:)`, `sendScheduledNow(_:messageId:)`,
  `cancelScheduled(_:messageId:)`, `refreshScheduled()`
- media: `image(for:) async -> UIImage?` (Message / GroupMessage; downloaded, hash-checked, decrypted, cached),
  `viewOncePhoto(_:) async throws -> UIImage` (memory only), `download(_:) async throws -> URL` (decrypted file in
  `Caches/files`), `avatar(userId:) async`, `groupAvatar(groupId:) async`, `setGroupPhoto(_:imageData:)`
- groups admin: `createGroup(name:description:community:parentId:members:done:)`, `editGroup(_:name:description:)`,
  `addGroupMembers(_:ids:)`, `joinGroup(_:)`, `leaveGroup(_:)`, `removeGroupMember(_:userId:)`, `makeGroupAdmin(_:userId:)`

**Sealed lines (PROTOCOL §1.3, §6)**: `loadLine(_:fresh:)`, `lineVerified(_:)` (→ SealBadge), `lineReissued(_:)`
(→ "re-issued" pill), `dismissReissued(_:)`, `pairAlias(_:)` ("PAIR-XXXX-…"), `myVerifyQr()`, `myInviteQr(alias:)`,
`myIdentityPk()`, `fingerprintShort(_:)`, `verifyScanned(userId:text:)`

**Linked devices (§4.2)**: `refreshDevices()`, `approveLink(code:)` (scanned `hey://link/…`; confirm first),
`confirmDevice(_:)` (re-certify after reinstall), `revokeDevice(_:)`

**Calls** (signalling only; media is the media builder's): `startCall(_:video:)`, `answerCall()`, `declineCall()`,
`endCall()`, `sendSignal(callId:signal:data:)`. Hooks to set from `Hey/Calls`: `onCallSignal(callId, "offer"|"answer"|"ice", data)`,
`onCallAnswered(call)` (caller: send the offer), `onCallEnded()`. Observe `activeCall` (status ringing/connected, `incoming`,
`isVideo`, `person`) and `iceServers`. The live socket stays open in the background while `activeCall != nil`.

**5.1**: `refreshSos()`, `setSosPeriod(seconds:)` (confirm before turning on), `sosCheckin()`, `sosWipeNow(pin:) -> Bool`,
`dismissSosNotice()`, `sosNoticeText(_:)`, `setVoiceMask(_:)`, `chooseNotifyMode(_:)`, `setFlipHide(_:)`,
`setDecoy(url:)`, `hideNow()` (/hide), `checkPlaces()`, `lockToHere(_:radiusM:)`, `removePlaceLock(_:)`,
`resolveLink(_:) async throws -> LinkResolveOut`, `wipeLocalData()`. Fun Room events: hook `onWorldEvent(type, payload)`;
send with `model.liveSocket.send(JSONValue)`; `model.api.groupWorld(id:)`.

**Helpers**: `run { [self] in … }` (async action with standard error handling, for extensions), `showToast(_:)`,
`ensureDevice() async throws`.

## Lower layers (use through AppModel unless you have a reason)

- `HeyCrypto` (static): PROTOCOL §0–§3 — `b64/unb64/base32/hex/unhex`, `hash/hash20`, `signKeypair/signSeedKeypair`,
  `idxFromSign`, `boxKeypair/boxSeedKeypair`, `spkSignature/verifySpk`, `makeCert/verifyCert`, `checkBundleDevice`,
  `fingerprint/fingerprintShort/fingerprintFull`, `pairBytes/pairAlias`, `verifyUrl/inviteUrl/parseHeyUrl`,
  `encryptEnvelope/decryptEnvelope`, `encryptFile/decryptFile`. Types `KeyPair`, `DeviceKeys`, `Envelope`, `Plain`
  (§2.1 incl. `voice`, `silent`), `FileCipher`, `HeyUrl`.
- `KeyStore`: Keychain (`co.peacehaven.hey.keys`, AfterFirstUnlockThisDeviceOnly) — `identity()`, `idx()`,
  `ensureKeys`, prekeys (`currentSpk*`, `spkSk(id:)`, `prekeyDue/newPrekey/commitPrekey`), TOFU (`line`, `lines`,
  `observe`, `markVerified(userId:pk:proof:)`, `clearReissued`), `wipe()`. 8.0: `KeyStore.KeyProof` says where a
  key came from — `.scannedInPerson` (the camera, so it may seal a line this phone has never seen) or
  `.openedLink` (a `hey://` URL from a message or another app, which may only CONFIRM a key already held).
  `AppModel.joinWithAlias(_:proof:done:)` defaults to `.openedLink`; only the scanner passes `.scannedInPerson`.
- `E2ee` (actor): `ensureDevice(userId:deviceName:)`, `bundle(_:fresh:)`, `groupBundles(_:)`, `accept(_:)`,
  `seal(_:to:)`, `sendDirect(…)`, `sendGroup(…)` (both retry once on "Missing a device"), `open(_:senderId:)`,
  `uploadFile/uploadGroupFile`, `filePlain(…)`, `decryptAttachment(plain:blob:)`, `certify(…)`, `approveLink(code:)`,
  `pairAlias(theirPkB64:)`, `myVerifyQr`, `myInviteQr`, `bundles` (cache).
- `Api`: every endpoint of WEB-API.md / FEATURES-5.1 (same names as Android's Api.kt) + 6.0 `verifyConsent`,
  `faceStart`, `facePose` (6.0.1), `faceVerify`, `faceCheck`, `verifyId`, `verifyStatus`; `ApiError(message, code, retryAfter)`
  (`isUnauthorized`, `isRateLimited`, `keysOutdated`), `Api.decoder/encoder` (snake_case, ISO dates), `cleanAddress(_:)`, `webSocketURL()`.
- `Live`: `start/stop/restart/send(JSONValue)`, `signals: AsyncStream<LiveSignal>` (consumed by AppModel only).
  `LiveEvent` enumerates every server event.
- `Models.swift`: `Me, Person, Profile, Contact, Conversation, Message, GroupMessage, HeyGroup` (not `Group`: SwiftUI
  owns that name), `GroupMember, KeyBundle` (not `Bundle`), `Device, Call, IceServer, Sos, ScheduledOut, LinkResolveOut,
  Permissions/Policy/PolicyPatch, MePatch, Requests/ConnRequest, Alias, WorldUser`… Dates are `Date`.
- `HeyTime`: `parse`, `iso`, `shortTime`, `clockTime`, `longDate`, `dayLabel`, `lastSeenText`, `scheduleLabel`,
  `durationText(ms:)`, `sizeText`. `firstName(_:)`, `initialsOf(_:)`.
- `LinkAnalyser`: `findLinks(_:) -> [LinkSpan]` (UTF-16 offsets, `range(in:)`), `analyse(_:) -> LinkReport`
  (`verdict` .safe/.caution/.danger + `label`, `reasons`, `unicodeHost`, `asciiHost`, `canOpen`, `shortener`, `openUrl`).
- `ImageTools.downsample/jpeg`, `MediaStore` (decrypted files), `AppLock`, `Locator`, `FlipDetector`, `PlaceLock`.

## Design system (`Hey/UI`) [ui/theme/Theme.kt, ui/Kit.kt]

- Tokens: `HeyColors.*` (ink, slate, slateLight, ground, wallpaper, surface, cobalt, brass, line, `control` (8.1: the
  stroke of an unticked box / unselected radio / field edge, ≥ 3:1 — `lineStrong` is 1.52:1 and is for dividers),
  danger, online, onDarkMuted…), `HeyFont.display/body/mono(size, weight)` (Bricolage / Figtree / JetBrains Mono, bundled and
  registered via `UIAppFonts`), `HeyType` sizes, `HeySpace` (gutter 16, row 72, avatars 50/38/96, touch 44, bar 64),
  `HeyMotion.small/medium/large`, `HeyAppearance.apply()`, `.inkStatusBar()`.
- Kit: `TabTopBar(title) { actions }`, `ScreenTopBar(title, subtitle:, onBack:) { actions }`,
  `ListRow { leading } content: { RowTitle; RowSubtitle } trailing: { … }` + `.onTap {}` / `.onLongPress {}`,
  `RowTitle(_:verified:color:sealText:)` (8.1: `sealText` is what the seal MEANS in this list — "Line sealed" in the
  chat list, "Verified" elsewhere), `RowSubtitle(_:color:)`, `UnreadBadge(count:)`, `SectionHeader(_:)`,
  `SettingsRow(icon:title:subtitle:danger:action:) { trailing }`, `SwitchRow(icon:title:subtitle:isOn:)`,
  `InsetDivider`, `HeyDivider`, `SearchField(text:placeholder:autoFocus:)`, `EmptyState(icon:title:message:actionLabel:action:)`,
  `Fab(_:label:action:)`, `.confirmDialog(isPresented:title:message:confirmLabel:danger:onConfirm:)`,
  `.heySheet(isPresented:) {}` / `.heySheet(item:) {}`, `SheetAction`, `SealBadge(size:)`, `SealMark(text:size:dim:onDark:)`,
  `HeyLogo`, `AvatarImage(id:name:hasPhoto:isGroup:size:online:)` (authed load + cache), `Avatar`, `toneFor(_:)`,
  `ToastView` / `.toastHost(_:)`, `HeyButton(_:variant:small:icon:enabled:fullWidth:action:)` (.primary .outline
  .ghost .danger .white .ghostLight), `IconBtn(_:label:tint:size:background:action:)` (≥ 44 pt), `Chip`,
  `PressFadeStyle`, 8.1 `Announce.say(_:)` / `.announcing(_:)` (Kit/Feedback.swift — VoiceOver announcements; every
  toast is already announced by `toastHost`). Also reusable from the onboarding / lock files:
  `HeyTextField`, `FieldError`,
  `UnevenTopRoundedRectangle` (UI/Onboarding), `PinShell` (UI/Lock), `PrivacyCover`, `SosBanners` (App/RootView).

## Screens (`Hey/UI/Screens`, UI builder)

| File | Types | What |
|---|---|---|
| `RouteView.swift` | `RouteView` | every `Route` → its screen (`.faceGate` → media `FaceGateScreen`, `.viewOnce` → `ViewOnceScreen`) |
| `Tabs/ChatsTab.swift` | `ChatsTab`, `chatPreview(_:_:selfChat:)` | search, All/Unread, pinned/muted, decrypted previews, typing, swipe pin/mute/read, long-press actions, New chat sheet (Message yourself, New group, New community, Find people, connections), "Connecting…" bar |
| `Tabs/GroupsTab.swift` | `GroupsTab`, `groupPreview(_:_:)` | communities + their groups (Add group for admins), plain groups, swipe mute/info, FAB New group / New community |
| `Tabs/PeopleTab.swift` | `PeopleTab`, `InviteCodeEntry` | search, requests (Accept/Decline), sent (Pending → cancel), results (Connect/Pending/Accept/Message), scan QR, "Have an invite code?" |
| `Tabs/CallsTab.swift` | `CallsTab` | history (direction, missed red, day, time, length), call back, long-press actions |
| `Chat/ChatView.swift` | `ChatView(ref:)` | ONE screen for 1:1, self and group chats: header (seal, status, calls, ⋮ incl. Report / Block / Disconnect / Leave), wallpaper, grouped bubbles, day pills, unread divider, older pages on scroll-up, typing, system + disappearing pills, pin bar, re-issued banner, location-locked state, composer (lock line, "Sending …", slash palette, attach sheet: Photo or video / View once / Document, mic → `VoiceRecorderBar`, long-press send: Send later / Send without notification, long-press mic: voice mask), scheduled bubbles (Send now / Cancel) |
| `Chat/Bubbles.swift` | `MessageBubble`, `BubbleShape`, `MetaRow`, `LinkedText`, `LinkChips`, `TextMetaLayout`, `TypingBubble` | bubbles (mine Ink + 4 pt tail), time/ticks/timer/scheduled, links (tap → link check, never the browser), long-press: Pin, Copy, What the server sees, Report…, Delete for everyone |
| `Chat/ChatTools.swift` | `slashCommands` (13), `SlashPalette`, `ChatSheet`, `DisappearSheet`, `VoiceMaskSheet`, `CommandsSheet`, `LocateSheet`, `PlaceLockedView`, `ScheduleSheet`, `ScheduledActions`, `LinkCheckSheet`, `ServerSeesSheet`, `ReportSheet`, `NotifyModeSheet` | 5.1 tools + report |
| `Chat/ChatItem.swift` | `ChatItem` | read-only view over `Message` / `GroupMessage` for the chat |
| `Groups/GroupScreens.swift` | `CreateGroupView`, `GroupInfoView` | new group / community (member picker), info (photo for admins, members: profile / make admin / remove, add members, community groups, disappearing, mute, leave, edit) |
| `People/ProfileScreens.swift` | `ProfileShell`, `ProfileView`, `PermissionsView`, `MeView`, `EditProfileView` | LinkedIn-style Ink band, seal, relation actions, About / Experience / Connection (pair alias), ⋮ and rows: permissions, mute, line, Report, Block / Unblock, Disconnect; my profile (PhotosPicker, remove photo), edit (username checked as you type) |
| `People/LineAndCode.swift` | `LineView`, `MyCodeView`, `ScanView` | line page (alias, verify QR, Scan their code, devices + fingerprints, sealed since, server record), invite code & QR (share, scan, new code, pause, type a code), scanner screen for `.scan` (uses `QRScannerView`; the media builder's `ScanCodeScreen` is not routed) |
| `Settings/VerificationScreen.swift` | `VerificationSettingsView`, `VerifyFlowSheet`, `VerifyFlowKind` | 6.0 Settings → Verification: server status, do / redo face + ID, tries left, what is stored |
| `Settings/SettingsScreens.swift` | `SettingsView`, `AboutSheet`, `EncryptionInfoSheet`, `DeleteAccountSheet`, `PrivacyView`, `SosView`, `FlipHideView`, `ScheduledView`, `BlockedView`, `LinkedDevicesView`, `LockSettingsView` | Settings (me, account, privacy, app lock, server change keeping the session, About with Privacy policy / Terms / Support links, Sign out, **Delete account**: what is deleted, typed DELETE + PIN) and its pages |
| `Common/ScreenKit.swift` | `ConfirmSpec` + `.confirmAlert`, `Haptics`, `ChoiceRow`, `FilterPill`, pills, `GroundField`, `GroupAvatarView`, `TabMenu`, `SuspendedNotice`, `LegalConsentLine`, 8.1 `ConnectionNotice` (shown by `ChatsTab` and `ChatView`) and `NotificationPrimer` (written, not presented — see "8.1 — iOS UI audit") | shared pieces |
| `AppModel+Screens.swift` | `deleteAccount()`, `report(userId:groupId:reason:note:messages:)`, `reportMessages(from:in:selected:)`, `legalURL(_:)`, `ReportReason`, `ReportMessage`, `LegalPage` | `DELETE /api/me {"confirm":"DELETE"}` (then wipe + sign out); `POST /api/reports` (≤ 20 messages, text ≤ 4000, note ≤ 2000, 429 worded); `<server>/legal/terms|privacy|support` |

## Media hooks (UI builder ↔ media builder)

All in `Hey/Media` / `Hey/Calls` (media builder). `Hey/UI/Screens/MediaHooks.swift` (the stubs) was deleted.

**Chat bubbles** (the chat draws frame, caption, links and time; mine-ness: `model.isMine(_:)`)
- `MediaBubbleContent(message: Message | GroupMessage, showCaption: Bool = false)` — photo (decrypted thumbnail → tap:
  full-screen `ImageViewer`, pinch / double-tap zoom, share sheet incl. Save Image), video (tap: download + decrypt →
  `AVPlayer` full screen; the decrypted copies are deleted when the player closes), file (tap: Quick Look, share from
  there). It also renders `audio` (→ `VoiceNoteBubble`) and `viewonce` (→ `ViewOnceBubble`) if handed those.
- `VoiceNoteBubble(message: Message | GroupMessage)` — play / pause (one note at a time, `VoicePlayback.shared`),
  waveform decoded from the file (tap / drag to seek), duration, mask icon + style name when the sealed message has
  `voice`. WebM notes from the web: "Voice note recorded on the web — open it on the web or Android" (not decodable on iOS).
- `ViewOnceBubble(message: Message)` — the view-once card (seal + texts); "Open photo" → `.viewOnce` route.

**Screens / routes**
- `ViewOnceScreen(messageId: Int, userId: String)` — the `.viewOnce` route. 7.3 A, the strict viewer: three checks a
  frame, cheapest first (`ViewOnceGuard.swift` — darkness from the pixel buffer's luma, face ≥ 80 % visible, then
  another camera), 10 frames a second, one frame in flight; the photo is drawn only while all of them pass. Any
  failure destroys the photo, marks it opened and leaves AT ONCE — the server is told afterwards, from the
  background. Light and face need 2 consecutive bad frames, a camera closes on the first. Screenshot → destroyed +
  `cameraDetected(reason: .screenshot)`; screen recording / background → hidden and paused; name + last 4 digits
  watermark.
  The rules run on frameworks inside iOS, no Swift package: Vision (`VNDetectFaceRectanglesRequest`) for the face,
  Core ML (`Hey/Resources/PhoneDetector.mlpackage` through `VNCoreMLRequest`, `.scaleFill`) for the phone — one
  `VNImageRequestHandler` pass gives both. `PhoneDetector.swift` owns that; `tools/coreml/` holds the conversion.
  **The protection is the sender's, so the recipient cannot switch it off**: there is no room-check setting any more
  (`PrefKey.removedRoomCheck` is deleted at launch) and no "open it anyway". `ViewOnceAccess.gate` (pure, tested)
  decides before anything is fetched — camera permission denied is the one door left, and it opens the photo once
  while telling the SENDER (`cameraDetected(reason: .unchecked)`); a missing model or a broken camera REFUSES to
  open and leaves the message unopened for another phone.
- `FaceGateScreen(userId:)` — the `.faceGate` route (Vision face scan → `model.faceGatePassed(userId:)`).
- 6.0 verification (`FaceVerifyView.swift`, `IdCaptureView.swift`, `VerifyCapture.swift`):
  `FaceCheckView(mode: .enroll | .check, onDark:, consented:, onPassed:, onLater:)` — consent sheet
  (`VerifyConsentSheet`) → `FaceFlow` (6.0.1 server-led: face/start → small frames to face/pose, steps / progress /
  hints only from its answers, full-size twins of the `ok` frames kept via `FaceAnalyzer.grab()` → face or face/check); `IdCheckView(onResult:onLater:)` — `IdFlow`: type → card-framed capture with `CardDetector` +
  `AutoShutter` → review → `/api/verify/id`; failed/retry shown in place (Retake, Edit name via `EditNameSheet`);
  `IdResultView(result:onDark:)` — Verified / Under review. `VerifyCopy` holds the consent and "what is stored" words.
- `FaceScanPanel(onDark:onDone:)` — on-device presence scan only; 6.0: used by the face gate when the account has no
  verified face (a verified face is re-checked with `FaceCheckView(mode: .check)`).

**Composer**
- `VoiceRecorderBar(chat: ChatRef, onClose: (() -> Void)? = nil)` — replaces the composer row while recording; starts
  recording when it appears (asks for the microphone), style menu (defaults to `model.voiceStyle`), Delete / Send.
  16 kHz mono PCM in memory → `VoiceFx` (exact Android/web parameters) → real voice: AAC `.m4a` (`audio/mp4`),
  a style: 16-bit WAV (`audio/wav`, as Android) → `model.sendVoiceNote(…, style:)`. Notes under 0.7 s aren't sent.
- `.mediaAttachSheet(isPresented:chat:)` — optional ready-made attach sheet: Photo or video, Camera (photo or video),
  Document, View once (1:1 only).
- `AppModel.sendPicked(_ item: PhotosPickerItem, to:viewOnce:)` (videos are re-encoded to H.264 MP4 ≤ 720p, metadata
  stripped), `sendDocument(_ url:to:)` (`.fileImporter` URL), `sendCameraPhoto(_:to:viewOnce:)`,
  `sendVideoFile(_:to:) async throws`, `microphoneAllowed() async`, `cameraAllowed() async`, `openAppSettings()`.
- `MediaItem` (`.direct(Message)` / `.group(GroupMessage)`), `model.openedOf/openNow/image(for:)/download(_:)` for it.

**QR**: `QRCodeImage(text:)` (CoreImage, Ink on white), `QRScannerView(rearmAfter: = 2.5, onCode:)` (back camera,
AVCaptureMetadataOutput; the `.scan` route is the UI builder's `ScanView`).

**Calls** (`Hey/Calls`)
- **`CallOverlay()`** — the ONE view to mount over MainView / RootView (core): nothing without a call; the full-screen
  `CallScreen` while ringing / in a call; a green pill at the top when minimised (tap to return). Needs the
  `AppModel` environment object.
- Screens keep calling `model.startCall(_:video:)`; `CallCoordinator` (attached in `HeyApp.init`) does the rest:
  CallKit, permissions, WebRTC, answering (`CallCoordinator.shared.accept()` / `hangUp()` / `toggleMute()`).
  `CallCoordinator.shared.inCall` — a call rings or runs (voice notes / players stay off its audio session).
- Voice mask on calls is NOT available on iPhone (the WebRTC build has no capture post-processing hook); the call
  screen's Voice button says so. Voice notes use the mask.

**Push** (`Hey/Calls/PushCenter.swift`): APNs + PushKit set up at launch (`HeyAppDelegate`); registered with
`POST /api/push/register` after `deviceReady`; permission asked once after the first unlocked visit; badge kept current;
a tapped notification opens its chat via `model.openFromNotification(threadId:)` (`GET /api/push/threads`).
**Sign-out**: call `await model.unregisterPush()` right before `model.signOut()` (DELETE needs the live session; a
best-effort DELETE with the old token also runs after sign-out).

## For the core (UI builder asks)

- **Suspended accounts**: any 403 with detail "This account has been suspended.", WebSocket close 4403, or
  `{"type":"suspended"}`. The screens can't hook `run`/`Live`, so the core should catch these centrally, sign out
  locally and show `SuspendedNotice(text:onDone:)` (Common/ScreenKit.swift) full-screen over everything.
- **Sign-in consent**: put `LegalConsentLine(server: model.server)` under the phone step's button (links to
  `<server>/legal/terms` and `/legal/privacy`).
- **Call screen**: mount `CallOverlay()` (Hey/Calls) over MainView / RootView, above `LockView`'s level if calls
  should stay controllable while locked (CallKit's own UI already shows on the lock screen).
- Verification is never required by the screens (My profile shows Face / ID status and links to Settings → Verification).

## 8.1 — iOS UI audit

The screens were read end to end before anything was changed, against one question: does an iPhone user believe this
app with their private conversations? Most of it holds up — the design system, the words in the confirms, the
verification copy and the empty states are better than this section's length suggests. What follows is only what was
specifically weak, where, and what was done. **Nothing was restyled for its own sake.**

### What the type-check does and does not cover (read this before editing a screen)

`run.sh` checks **48 named files**, not the folder. These are **not** in it, and a mistake in them is invisible until
Xcode: `App/HeyApp.swift`, `Screens/Chat/ChatView.swift`, `Chat/Bubbles.swift`, `Chat/ChatTools.swift`, all four
`Screens/Tabs/*`, `Screens/Groups/GroupScreens.swift`, and `Calls/PushCenter.swift` (no PushKit / UserNotifications stubs). They are stood in for by `tools/linux-harness/Shims.swift`, so
**their types must keep the signatures Shims declares** (`ChatsTab()`, `ChatView(ref:)`, `CreateGroupView(parentId:community:)`…).
Shared logic therefore belongs in a *checked* file (`Kit/*`, `Screens/Common/ScreenKit.swift`, `App/AppTypes.swift`)
with the uncovered screen only calling it — that is why 8.1's new pieces live where they do.

### Weak, and fixed

| Where | What was wrong | 8.1 |
|---|---|---|
| **Sign-up, all of it** | No step ever said where you were or how much was left. The first thing that counted steps was the face check's "STEP 1 OF 2", which reads as step 1 of the whole sign-up. | `SignUpStep` (App/AppTypes.swift, pure, 4 tests) + `StepLabel` on the phone, code and profile steps: "Step 1 of 3". The address and Log in / Create account are before the account exists; face and ID are optional and say so. |
| **The ID step** (`VerificationFlowView.idStep`) | Opened straight onto `IdCheckView`'s "Which ID do you have?". The single biggest ask in the app had no sentence for why it was being made, who sees the photo, or that it can be skipped — and picking a type is also what makes iOS ask for the camera. | One screen first: what the seal buys, that nobody but the server ever sees the document, that the camera comes next, and that Settings ▸ Verification keeps it waiting. "Photograph my ID" / "Verify later". A separate screen, not a header, because `IdCheckView` draws a live preview in a `GeometryReader` and needs the height. |
| **The lock screen** | **No exit at all.** Forget the PIN and you are left tapping a keypad: no explanation, nothing to press, and `locked` is `private(set)` so no screen can get out of it. | "Forgot your PIN?" under the keypad → what the position actually is (only a hash is kept, so nobody can send it back) and what getting back in costs (reinstall; the account returns, messages sealed to this phone's keys do not). `PinShell` gained `footer:` / `onFooter:`. |
| **Choosing the PIN** | "4 to 6 digits. You'll use it to open Hey." — said nothing about it being unrecoverable, which is the one thing worth knowing *before* choosing. | Says it. |
| **The unticked Terms checkbox** | `lineStrong` on white is **1.52:1** — WCAG 1.4.11 wants 3:1 for a control's state. The one box the stores require you to find and tick was all but invisible, and the Continue button beside it is disabled until it is ticked. | New token `HeyColors.control` (#848D9E, 3.34:1 on white, 3.04:1 on Ground) for the box, `ChoiceRow`, `SelectCheck`, text-field borders and the `.outline` button. Dividers keep `lineStrong`. |
| **Placeholder text on Ground** | `slateLight` on Ground is **4.32:1**, under AA — and a placeholder often carries the only instruction a field has ("HEY-XXXX-…"). | `slate` (5.41:1) for prompts in `SearchField` and `GroundField`. `slateLight` is untouched elsewhere: on white it is 4.76:1 and carries the timestamps. |
| **Danger text on `dangerBg`** | 4.46:1 — fails AA by a hair, in the re-issued-line banner and the camera-detected pill, which are the two rows that matter most. | `dangerBg` → #FCEBEA (4.60:1). Indistinguishable by eye. |
| **Every top bar** | 64 pt fixed, with a title that scales with Dynamic Type: at the accessibility sizes the title was clipped top and bottom on every screen in the app. | `minHeight` + `minimumScaleFactor` in `TabTopBar`, `ScreenTopBar` and `ChatView`'s own header. |
| **Fixed-height rows in onboarding** | `ServerRow` (44), the country-code button (54), `DobField`'s empty state (54), the six code boxes (52) all clipped their contents at large text sizes. | `minHeight` everywhere; the code digits shrink (`minimumScaleFactor`) because six boxes cannot widen. |
| **The composer's lock line** | `lineLimit(1)`, so the one sentence that says who can read what you are about to send was cut off mid-promise at larger sizes. | Two lines. |
| **Online** | A green dot and nothing else: `AvatarImage` puts `.accessibilityElement()` over it, which discards the dot's own label, so VoiceOver never said it. | The avatar's label says it — "Aarav, online". |
| **Missed calls** | Same words and the same icon as an answered incoming call, differing by red text alone. | "Missed · Today, 14:05" and its own symbol. |
| **"Connecting…"** | One grey word on a grey strip, in the Chats tab only, leaving the user to guess whether it mattered. It matters in exactly one way: the live socket carries *incoming* messages, typing and presence — sending goes over HTTPS and keeps working. | `ConnectionNotice` (ScreenKit) says that, and the **chat screen** shows it too, which is where it costs you something. |
| **The seal in the chat list** | Said "Verified" to VoiceOver where the mark means *the line is sealed* — the same badge, a different claim. | `RowTitle(sealText:)`; the chat list passes "Line sealed". |
| **Notifications were asked for cold** (`Calls/PushCenter.swift`, assigned) | 1.5 s after the first unlocked visit, iOS's one-shot dialog came over an empty Chats tab with nothing explained — and the "asked" flag was set *before* the dialog, so one that never appeared was never asked again. | `NotificationPrimer` comes first (RootView sheet, behind the lock / PIN / updated Terms). iOS is asked only from "Turn on notifications". The record of whether iOS asked is its own `authorizationStatus`, so an unanswered dialog is offered again. "Not now" waits 3 days, at most 3 times (`PushPrimer`, AppTypes.swift, 4 tests). PushCenter and RootView talk through three `Notification.Name`s because checked files see PushCenter only through Shims. |
| **Face check: 30 s per step, then start over** (`Media/FaceVerifyView.swift`, assigned) | Nothing said time was passing, and running out restarted the whole check in a new session. | "Need more time" appears with 20 s left (WCAG 2.2.1 asks for 20 s of warning) and restarts the *step's* clock in the same session, keeping accepted frames (`FaceFlow.moreTime`). The seconds are shown in the last 10. A session past the server's 300 s cap ("This check has expired") becomes the ordinary "Let's try that again" instead of an error. No server change was needed. |
| **Face-check warnings on a light screen** (`FaceVerifyView.sub`, assigned) | `brassBright` regardless of background: 1.93:1 on white. | `HeyColors.warn` (5.93:1) on light, brassBright (8.97:1) stays on Ink. |
| **A relabelled view-once photo could be saved as an ordinary one** (B1 follow-up, `Core/` + `App/`) | `image(for:)` opened the message and then fetched, decrypted, cached and wrote it to `MediaStore` with no kind check; `download(_:)` did the same for files, so the server relabelling a view-once as `image`, `file` or `video` put it on disk. | Both go through `SealedKind.mayShowAsImage` / `mayKeepFile` on the OPENED plaintext (authenticated, so the server cannot change it) before the cache or the network; a refused attachment is also removed from the cache and `MediaStore` in case an older build kept it. 6 tests (`HeyTests/ViewOnceTests.swift`). |
| **A server could show a view-once photo twice** (B1 follow-up) | `opened` was the server's word alone. | `KeyStore.viewOnceOpened` / `markViewOnceOpened`: this phone's own record (ids only), written by `markOpened` and `cameraDetected` BEFORE the server is told, applied to every message arriving from the server (`withLocalOpened`: opened, attachment id dropped) and checked by `viewOncePhoto`. It lives with the account's keys — wiped by `wipe()`, emptied when another account's keys are made — and deliberately survives sign-out, which the keys also do. 6 tests. |
| **"What the server sees" showed Hey's verdict as the server's** | Since the relabel fix `m.kind` is the sealed kind once opened, and `serverView` printed it as the server's `kind`. | It prints `serverKind`. The sheet also says the server's label in words and, when `kindTampered`, "The server changed how this message was labelled. Hey used the label sealed inside the message: …" (`KindLabel`, AppTypes.swift, 3 tests). |
| **"Full date of birth is never stored"** (`VerifyCopy.stored`, legal review) | Untrue: the date typed on the profile is kept on the account. | Now says exactly what is true: the profile's date is kept, visible only to its owner; the date READ FROM the ID is not — only whether it matched (server `dob_result`). |
| **Every privacy toggle** | `SettingsRow` combines its children, which swallowed the `Toggle`: VoiceOver said "Hide in screen recordings, button" and never whether it was **on**. In a privacy app that is the state that matters. | `SwitchRow` declares itself as one control with a value ("On" / "Off"), the subtitle folded into the label (it was being dropped too) and a double-tap that flips it. |
| **Nothing was ever announced** | No `UIAccessibility.post` anywhere in the app. `.updatesFrequently` marks an element as changing often; it does not read the change out, so every error — all of which arrive as toasts — was silent. | Every toast in the app is now announced by `toastHost` (`Announce`, Kit/Feedback.swift; the same text twice within a second is said once, because two toast hosts can be on screen together). `ChatView` also announces "Sending photo", and the face check announces each step, the time warning and the result. The harness's UIKit stub gained `UIAccessibility` so this is type-checked. |
| **View-once closed itself after 10 seconds** (`Media/ViewOnce.swift`, owner's decision, assigned) | "View once" and "view for ten seconds" are not the same promise. A photo of a document or a long message vanished mid-read, and the only way to see the rest was the thing this screen exists to prevent. | The timer, its countdown and its bar are gone. The photo stays until the viewer closes it, the room check fails or a screenshot is taken — all unchanged. `seen` still decides whether it is marked opened. "Paused" still shows while a check is failing. |

### Weak, and deliberately not fixed tonight

- **Dark Mode is not designed, and the app pins itself light** (`HeyApp`: `.preferredColorScheme(.light)`). That is the
  right call for tonight — every token in `Theme.swift` is a fixed light colour, so a partial dark mode would put
  near-black text on the system's dark `List`, `DatePicker` wheel and menus. Doing it properly means per-trait colours
  (colour sets in `Assets.xcassets` or `UIColor(dynamicProvider:)`, which the harness stubs cannot express) plus a pass
  over every `.white` literal and every place `ink` is used as *text*. Post-launch. **One thing is missing meanwhile:**
  `preferredColorScheme` only covers the SwiftUI tree, so UIKit-presented surfaces (the photo picker, Quick Look,
  `AVPlayer`, share sheets, the launch screen) still follow the system and appear dark around a light app — see
  "For the owner: project.yml" below.
- **`NavigationStack` wraps the `TabView`**, with one `model.path` for all four tabs, so a tab does not keep its own
  history. It works and every screen draws its own bar, but it is not the iOS shape and cannot be changed safely
  without a build.
- **Swipe-back is a real risk, not a known failure.** Every pushed screen hides the system nav bar
  (`.toolbar(.hidden, for: .navigationBar)`). In UIKit that reliably killed `interactivePopGestureRecognizer`;
  `NavigationStack` is said to keep it. **Nobody here can test it, and it is the first thing to check on a device** —
  an iPhone user swipes before they look for a Back button. Every screen does draw one, so nothing traps the user.
- **Fixed icon sizes.** 57 `.font(.system(size:))` on SF Symbols across 16 files do not scale with Dynamic Type. All
  text does scale, nothing clips because of them, and 57 edits across mostly unchecked files buys less than it risks.
- **A row with buttons in it** (`PeopleTab.incomingRow`: Accept / Decline inside a `ListRow` that combines its
  children) reads to VoiceOver as one element with actions rather than two buttons. Changing `ListRow`'s accessibility
  shape would change every list in the app; it wants a device to judge.
- **Toasts are the error channel** (`model.toast`), so an error still cannot say what to do next (it IS announced
  now). Persistent, actionable errors are the right answer and a bigger change than tonight allows.

### Still open, in files not assigned here

- `Media/IdCaptureView.swift`, the ID type picker: "The photos are deleted after the check." An ID that goes to a
  person for review is kept encrypted for up to 7 days first (`VerifyCopy.stored` says so). Worth the same care as
  the date-of-birth line.
- View-once, one gap left (`Media/ViewOnce.swift`): the photo is marked opened when the viewer CLOSES (`seen`). If
  Hey is killed while the photo is on screen, nothing is recorded — locally or on the server — and it can be opened
  again. Calling `model.markOpened` the first time `seen` becomes true would close it.
- The harness (8.1): `run.sh` and `test.sh` now each build in a private temp directory removed on exit
  (`HEY_HARNESS_KEEP=1` keeps it), so concurrent runs no longer delete each other's modules, and `test.sh` no longer
  needs `run.sh` first. `test.sh` also runs `HeyTests/UITests.swift` and `ViewOnceTests.swift` (with `Hey/App/AppTypes.swift`).

## Known gaps (not in the core)

- **Not compiled with Xcode here** (no Mac). 8.1: `tools/linux-harness/run.sh` type-checks 48 files (Core, App,
  Kit, onboarding, settings, profile, root, lock, the verification media files, and since 7.3 `ViewOnce.swift`,
  `ViewOnceGuard.swift`, `PhoneDetector.swift` and `Onboarding.swift`) with Swift 6.0.3 against stand-ins of the
  Apple frameworks (incl. new `CoreML` and `Vision` Core ML stand-ins); `test.sh` runs `CoreTests` and, since 8.1,
  `UITests` and `ViewOnceTests` on Linux (65 tests at 8.1). The Core ML model itself cannot be EXECUTED off macOS, so `tools/coreml/verify_on_mac.py` has to be
  run once on a Mac. The chat screens, calls and the remaining media
  files are not in that set. `PhoneDetector.run()` sits behind `#if canImport(OnnxRuntimeBindings)`, so the ONNX half
  of it is reviewed, not compiled, here. First `xcodebuild` may still surface errors where the stand-ins differ from
  Apple's SDK.
- CipherField (animated 0/1 streams behind Ink surfaces) and the tab bar's translucent Blue400 selection indicator
  are not drawn (not in this UI build either).
- Media/calls (see "Media hooks"): voice mask on live calls isn't available on iPhone (voice notes only); web voice
  notes in WebM/Opus can't play on iPhone; ONNX Runtime was removed from `project.yml` in 6.0.3, so the view-once
  room check no longer needs it: 7.3 A runs the face rule on Vision and the phone rule on a Core ML model that ships
  in the bundle (`tools/coreml/`). Adding that package back is not an option — it blocked the owner's build.
- Core edits by the media builder (flagged): `HeyApp.swift` (`@UIApplicationDelegateAdaptor`, eager `AppModel`,
  `CallCoordinator.shared.attach`). 6.0 removed `finishFace(verified:)`, `submitIdPhoto(jpeg:)`, `skipIdPhoto()`.
- Flip to hide on iPhone can't launch another app or go to the Home screen: it locks Hey and opens the decoy *site*
  (`setDecoy(url:)`), like the web.
- ATS: https only (per brief). A laptop server reached by `http://192.168…` won't work; use the tunnel address, or
  add `NSAllowsLocalNetworking` to `project.yml` if LAN testing is wanted.
- Screenshots can't be blocked on iOS; the app switcher snapshot and screen recordings are covered instead.
