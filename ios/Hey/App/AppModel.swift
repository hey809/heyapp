import SwiftUI
import UIKit

/// Night 2: one `beginBackgroundTask` grant, ended exactly once (`AppModel.withBackgroundTime`). Main actor only.
private final class BackgroundTask: @unchecked Sendable {
    var id = UIBackgroundTaskIdentifier.invalid
    @MainActor func end() {
        guard id != .invalid else { return }
        UIApplication.shared.endBackgroundTask(id)
        id = .invalid
    }
}

/// Forwards E2ee's "line seen" callback (any thread) to the model on the main actor, without a retain cycle.
private final class LineSeenRelay: @unchecked Sendable {
    weak var model: AppModel?
}

/**
 * The single app state — an idiomatic port of Android's HeyViewModel.kt. Everything the screens show is published here;
 * everything they do is a method here. Server access goes through `api`, encryption through `e2ee`, live events through
 * the WebSocket (`liveSocket`). Errors from actions become a toast (`toast`), a 401 signs out.
 *
 * Ownership: UI builders read the published state and call the methods; they may add behaviour only through extensions
 * in their own folders (see INTERFACES.md). Setters stay private so all state changes go through this file.
 */
@MainActor
final class AppModel: ObservableObject {

    // MARK: - infrastructure

    /// REST client (base address + token).
    let api: Api
    /// This phone's keys and TOFU table (Keychain).
    let keyStore: KeyStore
    /// End-to-end encryption (bundles, seal/open, files, linking).
    let e2ee: E2ee
    /// The WebSocket.
    let liveSocket: Live
    /// PIN + Face ID settings.
    let appLock: AppLock
    private let session: SessionStore
    private let defaults: UserDefaults
    private let placeStore: PlaceLockStore
    /// One-shot location for place locks.
    lazy var locator = Locator()
    private lazy var flip = FlipDetector { [weak self] in self?.onFlipDown() }

    // MARK: - app lock

    /// The lock screen is up (a PIN exists and Hey was away long enough, or it just started).
    @Published private(set) var locked: Bool
    /// No PIN chosen yet: the set-PIN screen shows before the app (after sign-in).
    @Published private(set) var needsPinSetup: Bool
    private var backgroundedAt: Date?
    /// Night 3 (SEC4): the phone's uptime when Hey went to the background (`LockTiming`: the clock setting can't move it).
    private var backgroundedUptime: Double?
    /// Night 3 (SEC4): why Face ID didn't unlock (the enrolment changed), for the lock screen; cleared on unlock.
    @Published private(set) var lockHint: String?
    private var foregroundObserver: NSObjectProtocol?

    // MARK: - sign-in

    /// Server address as typed (cleaned on submit). Persisted once a server answered.
    @Published var server: String
    /// The server suspended this account (403 "This account has been suspended." / socket close 4403): full-screen notice.
    @Published var suspended = false
    /// Country code, "+91" by default.
    @Published var countryCode: String
    /// The server's country list (cached after the first fetch).
    @Published private(set) var countries: [CountryEntry] = []
    /// Phone number digits as typed.
    @Published var phone: String = ""
    /// Demo mode: the code the server returned ("Test code"), else nil.
    @Published private(set) var demoCode: String?
    /// The number had no account yet.
    @Published private(set) var isNewAccount = false
    /// 7.3 F: which of the first screen's two buttons was pressed; nil before it is answered.
    @Published private(set) var authIntent: AuthIntent?
    /// 7.3 F: the other button to offer under the error ("No Hey account on this number" → Create account).
    @Published private(set) var authOffer: AuthIntent?
    /// 8.0 A: the sign-in screen's "I agree to the Terms and Privacy Policy" checkbox. Never pre-ticked; the tick is
    /// forgotten on sign-out; `versionToRecord` travels with the code.
    @Published private(set) var terms = TermsConsent()
    /// 8.0 A: the server says the Terms changed since this account accepted them — the "We've updated our Terms"
    /// screen shows over everything until it is accepted (or the person signs out).
    @Published private(set) var termsOutdated = false
    /// A sign-in request is running.
    @Published private(set) var busy = false
    /// The error to show under the sign-in field (screens may clear it).
    @Published var error: String?
    /// The signed-in account.
    @Published private(set) var me: Me?
    /// Where sign-in stands.
    @Published private(set) var stage: Stage
    /// True once signed in on this phone (face / ID can then be redone from Settings).
    private(set) var signedInBefore = false
    /// 6.0 verification status from the server (`GET /api/verify/status`), nil until loaded. Settings → Verification.
    @Published private(set) var verifyStatus: VerifyStatus?
    /// The answer to the last ID upload (the onboarding result screen reads it).
    @Published private(set) var lastIdResult: IdResult?
    private var appStarted = false
    private var lastForeground: Date?

    // MARK: - navigation

    /// The selected tab.
    @Published var tab: AppTab = .chats
    /// The pushed screens over the tabs (bind a NavigationStack to it). Appending a route loads what it needs.
    @Published var path: [Route] = [] { didSet { pathChanged(from: oldValue) } }
    /// Day 4 (D4): my profile photo is being uploaded or removed (Edit profile and My profile show a spinner on it).
    @Published private(set) var avatarSaving = false

    // MARK: - data from the server

    /// The chat list (server order: most recent first). Use `orderedConversations` for display.
    @Published private(set) var conversations: [Conversation] = []
    /// 1:1 messages by the other person's user id, oldest first (merged pages).
    @Published private(set) var threads: [String: [Message]] = [:]
    /// Group messages by group id, oldest first.
    @Published private(set) var groupThreads: [String: [GroupMessage]] = [:]
    /// More history may exist before the oldest loaded message, by chat key ("u:…" / "g:…").
    @Published private(set) var hasMoreHistory: [String: Bool] = [:]
    /// Live presence overrides (user id → online).
    @Published private(set) var online: [String: Bool] = [:]
    /// Who is typing to me right now (user id → true for ~4.5 s).
    @Published private(set) var typing: [String: Bool] = [:]
    /// Connection requests.
    @Published private(set) var requests = Requests()
    /// People search results for `peopleQuery`.
    @Published private(set) var people: [Person] = []
    /// The current people search text.
    @Published private(set) var peopleQuery = ""
    /// A people search is running.
    @Published private(set) var peopleLoading = false
    /// Loaded profiles by user id.
    @Published private(set) var profiles: [String: Profile] = [:]
    /// Loaded permissions by user id.
    @Published private(set) var permissions: [String: Permissions] = [:]
    /// People I blocked.
    @Published private(set) var blocked: [Person] = []
    /// My invite code.
    @Published private(set) var alias: Alias?
    /// The live connection is open ("Connected" in Settings → Server).
    @Published private(set) var isLive = false
    /// The chat list has loaded at least once.
    @Published private(set) var loaded = false
    /// Chats pinned on this phone (user ids, max 3), in pin order.
    @Published private(set) var pinnedChats: [String]
    /// Chats muted on this phone (user or group ids).
    @Published private(set) var mutedChats: [String]
    /// Call history.
    @Published private(set) var callHistory: [Call] = []
    /// Night 3 (IU4): the call history has been loaded once this session (before that the tab shows a skeleton, not
    /// "No calls yet"). Reset by sign-out.
    @Published private(set) var callsLoaded = false
    /// The call ringing / running on this phone.
    @Published private(set) var activeCall: Call?
    /// STUN/TURN servers for the active call.
    @Published private(set) var iceServers: [IceServer] = []
    private var seenCalls: Set<String>
    private var answeringId: String?
    /// My devices (Settings → Linked devices).
    @Published private(set) var devices: [Device] = []
    /// My groups and communities (communities hold their groups in `groups`).
    @Published private(set) var groups: [HeyGroup] = []
    /// Night 3 (IU4): the groups have been loaded once this session (skeleton until then, not the empty state).
    @Published private(set) var groupsLoaded = false
    /// Members by group id (loaded with the group info).
    @Published private(set) var groupMembers: [String: [GroupMember]] = [:]
    /// Bumped when a profile / group photo changed (forces avatar reloads).
    @Published private(set) var avatarVersion = 0
    private var known: [String: Contact] = [:]

    // MARK: - end-to-end encryption

    /// What happened when this phone tried to open each message: "m:<id>" (1:1) and "g:<id>" (groups). Absent = not yet.
    @Published private(set) var opened: [String: Opened] = [:]
    private var opening = Set<String>()
    /// Contacts' lines as this phone knows them (mirror of the TOFU table).
    @Published private(set) var lines: [String: KeyStore.Line] = [:]
    /// Each person's certified devices from their last bundle (absent = not fetched; empty = no new Hey yet).
    @Published private(set) var lineDevices: [String: [DeviceKeys]] = [:]
    /// This phone's keys are registered for the signed-in account (checked once per start).
    @Published private(set) var deviceReady = false

    // MARK: - feedback

    /// A short message at the bottom of the screen (2.8 s).
    @Published private(set) var toast: String?
    /// "photo" | "file" | "voice note" | "video" while an upload runs, else nil.
    @Published private(set) var sending: String?

    // MARK: - settings (this phone)

    /// Hide chats from screenshots / screen recording where iOS allows (privacy cover, see RootView).
    @Published private(set) var blockScreenshots: Bool

    // MARK: - 5.1

    /// System pills by chat key, newest last.
    @Published private(set) var chatNotices: [String: [ChatNotice]] = [:]
    /// My SOS settings (nil until loaded / server without 5.1).
    @Published private(set) var sos: Sos?
    /// Set when the server warned that the wipe is near.
    @Published private(set) var sosWarning: SosWarning?
    /// "Your emergency wipe ran on {date}": when it ran, until dismissed.
    @Published private(set) var sosNotice: Date?
    /// Default voice style for voice notes and calls.
    @Published private(set) var voiceStyle: VoiceStyle
    /// Private notifications mode (default hidden).
    @Published private(set) var notifyMode: NotifyMode
    /// Flip to hide is on.
    @Published private(set) var flipEnabled: Bool
    /// The decoy site opened by flip / `/hide` (nil = just lock).
    @Published private(set) var decoyURL: String?
    /// Settings → Scheduled.
    @Published private(set) var scheduledItems: [ScheduledItem] = []
    /// Scheduled list loaded once.
    @Published private(set) var scheduledLoaded = false
    /// Chats locked to a place, by chat key.
    @Published private(set) var placeLocks: [String: PlaceLock]
    /// Last check: is the phone inside each lock's circle? Absent = not checked (= locked out).
    @Published private(set) var placesInside: [String: Bool] = [:]
    /// A location check is running.
    @Published private(set) var placeChecking = false
    /// /clear: messages up to this time are hidden on this phone, by chat key.
    @Published private(set) var clearedUpTo: [String: Date]

    // MARK: - hooks for the media builder (calls, Fun Room)

    /// WebRTC signals for the active call arrive here: (callId, "offer" | "answer" | "ice", data).
    var onCallSignal: ((String, String, JSONValue?) -> Void)?
    /// The active call ended (tear down media).
    var onCallEnded: (() -> Void)?
    /// The caller's call was answered by the other side: start the offer if media is ready.
    var onCallAnswered: ((Call) -> Void)?
    /// Fun Room events (`world_update`, `world_snapshot`, `world_leave`).
    var onWorldEvent: ((String, JSONValue) -> Void)?

    // MARK: - private machinery

    private let imageCache = NSCache<NSString, UIImage>()
    private var avatarCache: [String: UIImage?] = [:]
    private var avatarTasks: [String: Task<(image: UIImage?, final: Bool), Never>] = [:]
    private var liveListener: Task<Void, Never>?
    private var tickTask: Task<Void, Never>?
    private var searchTask: Task<Void, Never>?
    private var toastTask: Task<Void, Never>?
    private var typingTasks: [String: Task<Void, Never>] = [:]
    private var burstTask: Task<Void, Never>?
    private var burstCount = 0
    private var burstName: String?
    private var burstIsGroup = false
    private var lastTypingSent = Date.distantPast
    private var lastMarked: [String: Int] = [:]
    private var lastMarkedGroup: [String: Int] = [:]
    private var lastPlaceCheck = Date.distantPast
    private var faceGatePassedFor: String?
    private var resumed = false
    /**
     * 8.0 bug fix: which signed-in account the background work belongs to. Opening messages and fetching avatars both
     * `await`, then write their answer into `opened` / `avatarCache` keyed by message id or user id. Message ids are
     * the server's own autoincrement integers, so account A's message 41 and account B's message 41 share a key:
     * a sign-out while an open was in flight wrote A's result (a `.failed`, since the keys are gone) over B's
     * message 41 — "Couldn't open this message" on a message that opens perfectly well. Every such task now carries
     * the epoch it started in and drops its answer if `signOut` / `wipeLocalData` has moved on.
     */
    private var accountEpoch = 0

    /// Keychain services Hey uses (wiped on the first launch after an install).
    static let keychainServices = ["co.peacehaven.hey.keys", "co.peacehaven.hey.session", "co.peacehaven.hey.lock", "co.peacehaven.hey.places"]

    // MARK: - init

    /// Builds the app state from what this phone stored; nothing touches the network until `onForeground()`.
    init() {
        KeyStore.wipeIfFreshInstall(services: AppModel.keychainServices,
                                    protectedDataAvailable: UIApplication.shared.isProtectedDataAvailable)
        let d = UserDefaults.standard
        let sess = SessionStore()
        let lock = AppLock()
        let places = PlaceLockStore()
        defaults = d
        session = sess
        appLock = lock
        placeStore = places
        // A saved address wins; otherwise the one built into the app (Info.plist HeyServerURL ← HEY_SERVER_URL), so the
        // App Store build opens straight on the phone-number step.
        let builtIn = (Bundle.main.object(forInfoDictionaryKey: "HeyServerURL") as? String)?
            .trimmingCharacters(in: .whitespaces) ?? ""
        let savedServer = d.string(forKey: PrefKey.server) ?? (builtIn.hasPrefix("https://") ? builtIn : "")
        let token = sess.token
        let apiRef = Api(base: savedServer, token: token)
        let ks = KeyStore()
        api = apiRef
        keyStore = ks
        let relay = LineSeenRelay()
        e2ee = E2ee(keys: ks, api: apiRef, onLineSeen: { userId, seen in
            Task { @MainActor in relay.model?.lineSeen(userId, seen) }
        })
        liveSocket = Live(url: { @Sendable in apiRef.webSocketURL() })

        server = savedServer
        countryCode = d.string(forKey: PrefKey.countryCode) ?? "+91"
        let savedMe = sess.me
        if let m = savedMe, token != nil {
            stage = AppModel.nextStage(m)
        } else {
            stage = savedServer.isEmpty ? .server : .welcome
        }
        locked = lock.hasPin
        needsPinSetup = !lock.hasPin
        pinnedChats = d.stringArray(forKey: PrefKey.pinnedChats) ?? []
        mutedChats = d.stringArray(forKey: PrefKey.mutedChats) ?? []
        seenCalls = Set(d.stringArray(forKey: PrefKey.seenCalls) ?? [])
        // 7.3 A: the room check is not the recipient's to switch off (it protects the sender), so the old
        // preference is deleted here rather than read. An account that turned it off in 7.1 is protected again.
        d.removeObject(forKey: PrefKey.removedRoomCheck)
        blockScreenshots = d.object(forKey: PrefKey.blockScreenshots) as? Bool ?? true
        voiceStyle = VoiceStyle(rawValue: d.string(forKey: PrefKey.voiceMask) ?? "off") ?? .off
        notifyMode = NotifyMode(rawValue: d.string(forKey: PrefKey.notifyMode) ?? "hidden") ?? .hidden
        flipEnabled = d.bool(forKey: PrefKey.flipHide)
        placeLocks = places.all()
        var cleared: [String: Date] = [:]
        for (k, v) in (d.dictionary(forKey: PrefKey.cleared) as? [String: Double]) ?? [:] { cleared[k] = Date(timeIntervalSince1970: v) }
        clearedUpTo = cleared
        // ---- every stored property is set; `self` may be used from here on ----
        me = savedMe
        decoyURL = d.string(forKey: PrefKey.decoyUrl)
        imageCache.totalCostLimit = 64 * 1024 * 1024

        relay.model = self
        if stage == .app { signedInBefore = true }
        lines = keyStore.lines()
        listenLive()
        // Night 2: started before the phone was unlocked (e.g. by a VoIP push after a restart): nothing above could be
        // read, so none of it is believed — it is all read again once the phone is unlocked.
        awaitingFirstUnlock = sess.unavailable || lock.unavailable || ks.unavailable
        // Night 3 (SEC4): the lock is decided as Hey STARTS to come back, before the first frame and before a `hey://`
        // link or a notification tap is handed over. Deciding it only at scenePhase `.active` left a frame of the chats
        // between the app-switcher cover going and the lock going up, and a link opened Hey to an unlocked screen.
        foregroundObserver = NotificationCenter.default.addObserver(
            forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.lockIfAwayLongEnough() }
        }
        // Night 3 (SEC4): decrypted files left by a crash / older version: tighten their protection, drop the expired.
        Task.detached(priority: .utility) { MediaStore.housekeeping() }
        if awaitingFirstUnlock {
            firstUnlockObserver = NotificationCenter.default.addObserver(
                forName: UIApplication.protectedDataDidBecomeAvailableNotification, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.reloadAfterFirstUnlock() }
            }
        }
    }

    /// Night 2: see `reloadAfterFirstUnlock`.
    private(set) var awaitingFirstUnlock = false
    private var firstUnlockObserver: NSObjectProtocol?

    /**
     * Night 2 bug fix: a start before the first unlock after a restart read an unreadable Keychain and preferences as
     * "nothing stored" — no session, no PIN, no keys — and kept that for the life of the process, so the person later
     * found Hey signed out, and signing in again made new identity keys over the real ones (old messages unreadable,
     * every contact told the line was re-issued). Now the stores cache nothing until they can be read
     * (`SecretRead.unavailable`), `KeyStore.ensureKeys` refuses meanwhile, and once the phone is unlocked everything
     * `init` decided is decided again from what is really stored.
     */
    func reloadAfterFirstUnlock() {
        guard awaitingFirstUnlock, !session.unavailable, !appLock.unavailable, !keyStore.unavailable else { return }
        awaitingFirstUnlock = false
        if let o = firstUnlockObserver { NotificationCenter.default.removeObserver(o); firstUnlockObserver = nil }
        let d = defaults
        let builtIn = (Bundle.main.object(forInfoDictionaryKey: "HeyServerURL") as? String)?
            .trimmingCharacters(in: .whitespaces) ?? ""
        let savedServer = d.string(forKey: PrefKey.server) ?? (builtIn.hasPrefix("https://") ? builtIn : "")
        let token = session.token
        if api.token == nil { api.base = savedServer; api.token = token }
        server = savedServer
        countryCode = d.string(forKey: PrefKey.countryCode) ?? "+91"
        let savedMe = session.me
        if let m = savedMe, token != nil { me = savedMe; stage = AppModel.nextStage(m) }
        else { stage = savedServer.isEmpty ? .server : .welcome }
        locked = appLock.hasPin
        needsPinSetup = !appLock.hasPin
        pinnedChats = d.stringArray(forKey: PrefKey.pinnedChats) ?? []
        mutedChats = d.stringArray(forKey: PrefKey.mutedChats) ?? []
        seenCalls = Set(d.stringArray(forKey: PrefKey.seenCalls) ?? [])
        blockScreenshots = d.object(forKey: PrefKey.blockScreenshots) as? Bool ?? true
        voiceStyle = VoiceStyle(rawValue: d.string(forKey: PrefKey.voiceMask) ?? "off") ?? .off
        notifyMode = NotifyMode(rawValue: d.string(forKey: PrefKey.notifyMode) ?? "hidden") ?? .hidden
        flipEnabled = d.bool(forKey: PrefKey.flipHide)
        placeLocks = placeStore.all()
        var cleared: [String: Date] = [:]
        for (k, v) in (d.dictionary(forKey: PrefKey.cleared) as? [String: Double]) ?? [:] { cleared[k] = Date(timeIntervalSince1970: v) }
        clearedUpTo = cleared
        decoyURL = d.string(forKey: PrefKey.decoyUrl)
        if stage == .app { signedInBefore = true }
        lines = keyStore.lines()
    }

    // MARK: - lifecycle

    /// Hey came to the foreground (scene active): lock if it was away long enough, then (re)start everything.
    func onForeground() {
        if awaitingFirstUnlock { reloadAfterFirstUnlock() } // Night 2: in case the notification came before we listened
        lockIfAwayLongEnough()
        backgroundedAt = nil
        backgroundedUptime = nil
        resumed = true
        updateFlip()
        if let last = lastForeground, Date().timeIntervalSince(last) < 1 { return }
        lastForeground = Date()
        Task.detached(priority: .utility) { MediaStore.sweepExpired() } // Night 3: disappearing files past their time
        resumeOnboarding()
        guard stage == .app, api.token != nil, !needsPinSetup else { return }
        signedInBefore = true
        startApp()
    }

    /// Hey went to the background: go offline (unless a call is running), stop timers and sensors.
    func onBackground() {
        backgroundedAt = Date()
        backgroundedUptime = ProcessInfo.processInfo.systemUptime
        // Night 3 (SEC4): "Immediately" locks now, not on the way back — nothing to race with when Hey returns.
        if appLock.hasPin && appLock.lockAfterSeconds <= 0 && stage == .app && !needsPinSetup { locked = true }
        resumed = false
        lastForeground = nil
        updateFlip()
        if activeCall == nil { stopLive() }
        stopTicker()
    }

    /// Night 3 (SEC4): locks if Hey was in the background at least the lock time (`LockTiming`). Safe to call twice.
    private func lockIfAwayLongEnough() {
        if LockTiming.shouldLock(hasPin: appLock.hasPin, backgroundedAt: backgroundedAt, backgroundedUptime: backgroundedUptime,
                                 now: Date(), uptimeNow: ProcessInfo.processInfo.systemUptime, after: appLock.lockAfterSeconds) {
            locked = true
        }
    }

    /// Registers this phone's keys first when needed (§4.1, the token changes then), then loads data and goes live.
    private func startApp() {
        appStarted = true
        run { [self] in
            do {
                try await ensureDevice()
            } catch let e as ApiError where e.isUnauthorized {
                throw e
            } catch let e as ApiError {
                showToast(e.message.isEmpty ? "Couldn't set up encryption on this phone yet" : e.message)
            } catch is CancellationError {
                return
            } catch {
                showToast("Couldn't set up encryption on this phone: \(error.localizedDescription)")
            }
            refreshAll()
            startLive()
            startTicker()
        }
    }

    /// Reloads everything from the server (pull to refresh, reconnect).
    func refreshAll() {
        guard api.token != nil else { return }
        // a message that didn't open because a lookup failed (offline) gets another try
        for (k, v) in opened where v == .failed { opened[k] = nil }
        run { [self] in saveMe(try await api.me()) }
        refreshConversations()
        refreshRequests()
        refreshCalls()
        refreshGroups()
        refreshSos()
        searchPeople(peopleQuery, debounce: false)
        if let id = openChatId { loadThread(id) }
        if let id = openGroupId { loadGroupThread(id) }
        run { [self] in
            if let c = try await api.activeCall(), c.active, activeCall == nil { onCallEvent("incoming", c) }
        }
    }

    // MARK: - app lock

    /// Chooses the first PIN (or a new one); unlocks and, right after sign-in, starts the app.
    func setPin(_ pin: String) {
        appLock.setPin(pin)
        needsPinSetup = false
        locked = false
        if stage == .app && !appStarted { signedInBefore = true; startApp() }
    }

    /// Unlocks if `pin` is right.
    @discardableResult
    func unlock(pin: String) -> Bool {
        let ok = appLock.checkPin(pin) // Night 3: also records the Face ID enrolment as trusted
        if ok { locked = false; lockHint = nil; catchUpRead() }
        return ok
    }

    /// Unlocks with Face ID / Touch ID (if enabled and available). True on success.
    @discardableResult
    func unlockWithBiometrics() async -> Bool {
        guard appLock.biometrics, AppLock.biometricsAvailable else { return false }
        // Night 3 (SEC4): a face or finger added since the PIN was last typed (by whoever knows the phone's passcode)
        // must not open Hey — the PIN, once, accepts the new enrolment.
        guard appLock.biometricsTrusted(), let trusted = appLock.trustedBiometrics else {
            lockHint = "\(AppLock.biometryName) changed on this phone. Enter your PIN once to use it again."
            return false
        }
        let ok = await AppLock.authenticateWithBiometrics(trusted: trusted)
        guard ok, locked else { return false }
        locked = false; lockHint = nil; catchUpRead()
        return true
    }

    /// Changes the PIN.
    func changePin(_ pin: String) { appLock.setPin(pin); showToast("PIN changed") }

    /// Turns Face ID unlock on/off.
    func setBiometricsEnabled(_ on: Bool) {
        appLock.biometrics = on
        if on && !locked { appLock.trustCurrentBiometrics() } // Night 3: switched on by whoever has Hey open
        objectWillChange.send()
    }

    /// Seconds in the background before Hey locks (0, 60, 300, 1800).
    func setLockAfter(seconds: Int) { appLock.lockAfterSeconds = seconds; objectWillChange.send() }

    // MARK: - sign-in

    /// The full number: country code + digits.
    var fullPhone: String { countryCode + phone.filter(\.isNumber) }

    /// The server address in use.
    var serverAddress: String { api.base }

    /// My initials.
    var initials: String { initialsOf(me?.name ?? "") }

    /**
     * 6.0 order after the code: profile (name, username, date of birth) → face → ID → app. The face and ID steps are
     * optional (App Store 5.1.1): "Verify later" remembers the skip on this phone and Settings → Verification offers
     * them again. Whether they *passed* is only ever the server's `face_verified` / `id_verified`. The ID step needs a
     * passed face, so skipping the face skips it too; an ID that went to review (or was answered at all) doesn't ask
     * again at the next start.
     *
     * The decision itself is `Onboarding.step` (pure, HeyTests/CoreTests) — 7.3 E: no date of birth means the profile
     * step whatever `profile_complete` says, so the "Add your date of birth first" dead end can't come back.
     */
    private static func nextStage(_ u: Me) -> Stage {
        let d = UserDefaults.standard
        switch Onboarding.step(me: u,
                               skippedFace: d.bool(forKey: VerifyKey.skippedFace(u.id)),
                               idDone: d.bool(forKey: VerifyKey.idDone(u.id))) {
        case .profile: return .profile
        case .face: return .face
        case .idPhoto: return .idPhoto
        case .app: return .app
        }
    }

    /// UserDefaults keys for the optional steps (new names in 6.0, so a 5.x "skipped" doesn't hide the real check).
    private enum VerifyKey {
        static func skippedFace(_ id: String) -> String { "verify6.skippedFace.\(id)" }
        static func idDone(_ id: String) -> String { "verify6.idDone.\(id)" }
    }

    /**
     * Server address step: cleans what was typed or pasted (`Api.cleanAddress`), checks `GET /api/health`, stores it
     * for good (it is used for every later start), and moves to the phone step.
     */
    func submitServer() {
        guard !busy else { return }
        error = nil
        let address = Api.cleanAddress(server)
        guard !address.isEmpty else { error = "Enter the server address shown on the laptop."; return }
        if let problem = Api.insecureAddressProblem(address) { error = problem; return } // Night 3: no http in release
        server = address
        busy = true
        Task { [self] in
            defer { busy = false }
            do {
                api.base = address
                _ = try await api.health()
                defaults.set(address, forKey: PrefKey.server)
                stage = .welcome // 7.3 F: Log in / Create account comes next
                // Best-effort: load country list and auto-detect country after a successful server check.
                loadCountriesAndGeo()
            } catch let e as ApiError {
                error = e.message
            } catch {
                self.error = Self.offlineText
            }
        }
    }

    // MARK: - 8.0 A: Terms and Privacy Policy consent

    /// Ticks / unticks the sign-in checkbox. Clears the "tick this first" error so the message never outlives it.
    func toggleTerms() {
        terms.toggle()
        if terms.accepted, error == Self.termsNotTicked { error = nil }
    }

    /// Shown under the checkbox when Continue is pressed without it (never a toast: it belongs to the control).
    static let termsNotTicked = "Tick the box to agree to the Terms and Privacy Policy."

    /// Best effort `GET /api/legal/version`, so the version recorded with the code is the server's own. Quiet: a
    /// server from before 8.0 has no such route, and the built-in `Legal.fallbackVersion` is then recorded instead.
    func loadLegalVersions() {
        guard terms.version == nil, !Api.cleanAddress(server).isEmpty else { return }
        Task { [self] in
            if let v = try? await api.legalVersions(), !v.terms.isEmpty { terms.version = v.terms }
        }
    }

    /**
     * The "We've updated our Terms" screen's Continue: records the new version against the account
     * (`POST /api/legal/accept`), then reloads `me` so `terms_current` is true again. The screen stays up if the
     * server refuses, with the reason — it must never let someone past without the acceptance stored.
     */
    func acceptUpdatedTerms() {
        guard !busy else { return }
        guard terms.accepted else { error = Self.termsNotTicked; return }
        error = nil
        busy = true
        run { [self] in
            defer { busy = false }
            let out = try await api.acceptTerms(version: terms.versionToRecord)
            // The server may already be serving a newer version than the one this screen showed. Take its word for
            // what is current and UNTICK the box: the new wording has to be agreed to deliberately, not inherited
            // from a tick that was about the old one.
            if !out.terms.isEmpty, out.terms != terms.versionToRecord {
                terms.version = out.terms
                terms.reset()
            }
            try await reloadMe()
            if !termsOutdated { showToast("Thanks. You're all set.") }
        }
    }

    /// Fetches countries from the server (once) and auto-detects the user's country via `/api/geo`.
    func loadCountriesAndGeo() {
        guard countries.isEmpty else { return }
        Task { [self] in
            // Load country list.
            if let list = try? await api.countries(), !list.isEmpty {
                countries = list
            }
            // Auto-detect country. Fall back to +91 on failure (already the default).
            if let geo = try? await api.geo(), !geo.countryCode.isEmpty {
                let cc = geo.countryCode.uppercased()
                if let match = countries.first(where: { $0.code.uppercased() == cc }) {
                    countryCode = match.dialCode
                    defaults.set(countryCode, forKey: PrefKey.countryCode)
                }
            }
        }
    }

    /// Back to the server address step (from the welcome or phone step).
    func editServer() { error = nil; authOffer = nil; stage = .server }

    /**
     * 7.3 F: "Log in" or "Create account" was pressed. The choice travels with the number so the server can refuse
     * the wrong one, and it also decides what happens after the code: logging in goes straight into the app, creating
     * an account goes on to the profile (with the date of birth), the face check and the ID check.
     */
    func chooseIntent(_ intent: AuthIntent) {
        error = nil
        authOffer = nil
        authIntent = intent
        stage = .phone
        loadCountriesAndGeo()
    }

    /// 7.3 F: the other button under the error ("No Hey account on this number" → Create account): same number, the
    /// other intent, asked again straight away.
    func switchIntent(_ intent: AuthIntent) {
        authIntent = intent
        authOffer = nil
        error = nil
        startSignIn()
    }

    /// Back to the Log in / Create account screen.
    func backToWelcome() { error = nil; authOffer = nil; stage = .welcome }

    /// Phone step: checks the server, then asks it for a sign-in code.
    func startSignIn() {
        guard !busy else { return }
        error = nil
        authOffer = nil
        let address = Api.cleanAddress(server)
        let digits = phone.filter(\.isNumber)
        if address.isEmpty { error = "Enter the server address shown on the laptop."; stage = .server; return }
        // Night 5 (N5-B6-5): the same gate as the server step and Settings. This was the one writer of api.base
        // without it, so an address that reached `server` another way was used over http for the phone number.
        if let problem = Api.insecureAddressProblem(address) { error = problem; stage = .server; return }
        if digits.count < 6 { error = "Enter a valid phone number."; return }
        // 8.0 A: no number leaves this phone before the Terms checkbox is ticked.
        if terms.blocksContinue { error = Self.termsNotTicked; return }
        server = address
        busy = true
        Task { [self] in
            defer { busy = false }
            do {
                api.base = address
                api.token = nil
                _ = try await api.health()
                let out = try await api.start(phone: fullPhone, intent: authIntent)
                defaults.set(address, forKey: PrefKey.server)
                defaults.set(countryCode, forKey: PrefKey.countryCode)
                demoCode = out.demoCode
                isNewAccount = out.isNew
                stage = .verify
            } catch let e as ApiError where e.isRateLimited {
                error = Self.rateLimitedText(retryAfter: e.retryAfter)
            } catch let e as ApiError where e.offline {
                error = Self.offlineText
            } catch let e as ApiError {
                // 7.3 F: 404 under "Log in" → offer Create account; 409 under "Create account" → offer Log in.
                error = e.message
                authOffer = authIntent?.offer(for: e)
            } catch {
                self.error = Self.offlineText
            }
        }
    }

    // MARK: - Night 3 (IU2): the sign-in errors, in one place (`SignInText`, App/AppTypes.swift)

    /// A wrong or expired SMS code.
    nonisolated static let wrongCodeText = SignInText.wrongCode
    /// The server can't be reached.
    nonisolated static let offlineText = SignInText.offline
    /// Too many tries; `rateLimitedText(retryAfter:)` adds the wait.
    nonisolated static let rateLimitedText = SignInText.rateLimited
    nonisolated static func rateLimitedText(retryAfter: TimeInterval?) -> String { SignInText.rateLimited(retryAfter: retryAfter) }
    nonisolated static func retryWaitText(_ seconds: TimeInterval?) -> String { SignInText.retryWait(seconds) }

    /// Back from the code step to the phone step.
    func backToPhone() { error = nil; authOffer = nil; stage = .phone }

    /// Code step: checks the code (or the demo code).
    func verify(code: String) {
        // Only on the code step: a late second send (after sign-in moved on) would put "Wrong code" on the next step.
        guard !busy, stage == .verify else { return }
        error = nil
        busy = true
        Task { [self] in
            defer { busy = false }
            do {
                // 8.0 A: the Terms version the checkbox was ticked for is recorded with the code.
                let out = try await api.verify(VerifyIn(phone: fullPhone, code: code.trimmingCharacters(in: .whitespaces),
                                                        termsVersion: terms.versionToRecord))
                api.token = out.token
                // An emergency wipe that ran while this phone was offline: erase what is still here first, so new keys
                // are made and registered (5.1 §5).
                if let wiped = out.user.sosWipedAt, HeyTime.iso(wiped) != defaults.string(forKey: PrefKey.sosHandled) {
                    wipeLocalData()
                    defaults.set(HeyTime.iso(wiped), forKey: PrefKey.sosHandled)
                }
                saveMe(out.user)
                session.token = out.token
                moveOn()
            } catch let e as ApiError where e.isRateLimited {
                error = Self.rateLimitedText(retryAfter: e.retryAfter)
            } catch let e as ApiError where e.offline {
                error = Self.offlineText
            } catch let e as ApiError where e.code == 400 || e.code == 401 {
                error = Self.wrongCodeText
            } catch let e as ApiError {
                error = e.message
            } catch {
                self.error = Self.offlineText
            }
        }
    }

    /// Goes to the next missing sign-up step, or into the app.
    private func moveOn() {
        guard let u = me else { return }
        let next = Self.nextStage(u)
        stage = next
        if next == .app { enterApp() }
    }

    private func enterApp() {
        signedInBefore = true
        tab = .chats
        if !needsPinSetup { startApp() } // otherwise setPin starts it (onboarding: profile → app lock → keys)
    }

    // MARK: - identity verification (6.0)

    /// The onboarding face step ended with `passed` from the server: reload me (the server set `face_verified`) and
    /// go on to the ID step.
    func faceStepPassed() {
        Task { [self] in
            await reloadMeQuietly()
            refreshVerifyStatus()
            guard stage == .face else { return }
            if me?.faceVerified != true {
                showToast("Couldn't load your account. Check the connection and tap Continue again.")
                return
            }
            moveOn()
        }
    }

    /// "Verify later" on the face step: remembered on this phone; no badge. The ID step is skipped too (it needs the face).
    func skipFace() {
        guard stage == .face, let m = me else { return }
        defaults.set(true, forKey: VerifyKey.skippedFace(m.id))
        moveOn()
    }

    /// The server answered an ID upload. verified / review → the result screen (onboarding) and the step is done;
    /// failed / retry stay with the capture screen, which shows the reason.
    func idChecked(_ result: IdResult) {
        lastIdResult = result
        refreshVerifyStatus()
        guard result.verified || result.inReview else { return }
        if let m = me { defaults.set(true, forKey: VerifyKey.idDone(m.id)) }
        Task { [self] in
            await reloadMeQuietly()
            if stage == .idPhoto { stage = .verifyResult }
        }
    }

    /// "Verify later" on the ID step: remembered; no badge.
    func skipId() {
        guard stage == .idPhoto, let m = me else { return }
        defaults.set(true, forKey: VerifyKey.idDone(m.id))
        moveOn()
    }

    /// The result screen's Continue: into the app (or whatever is still missing).
    func finishVerification() {
        guard stage == .verifyResult else { return }
        moveOn()
    }

    /// Back from the face / ID step (to the profile; from the ID step to the face step while the face isn't passed).
    func verificationBack() {
        switch stage {
        case .idPhoto: stage = (me?.faceVerified ?? false) ? .profile : .face
        case .face: stage = .profile
        default: break
        }
    }

    /// Reloads `GET /api/verify/status` (Settings → Verification, after each check). Quiet; a 401 signs out.
    func refreshVerifyStatus() {
        guard api.token != nil else { return }
        Task { [self] in
            do { verifyStatus = try await api.verifyStatus() } catch let e as ApiError where e.isUnauthorized {
                sessionEnded()
            } catch {}
        }
    }

    /// Reloads my account (face_verified / id_verified / name may have changed on the server). Throws ApiError.
    func reloadMe() async throws { saveMe(try await api.me()) }

    private func reloadMeQuietly() async {
        do { try await reloadMe() } catch let e as ApiError where e.isUnauthorized { sessionEnded() } catch {}
    }

    /// Changes only my name (ID check: "Edit name" after "Name doesn't match your profile").
    func updateName(_ name: String) async throws {
        let t = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { throw ApiError("Enter your name.") }
        saveMe(try await api.patchMe(MePatch(name: String(t.prefix(80)))))
    }

    /// Sets my date of birth (7.1: before the ID check, or "Edit date of birth" after "Date of birth doesn't match
    /// your profile"). The server un-verifies the ID when it changes; the status is reloaded.
    func updateDob(_ date: Date) async throws {
        if let p = Dob.problem(date) { throw ApiError(p.message) }
        saveMe(try await api.patchMe(MePatch(dob: Dob.format(date))))
        refreshVerifyStatus()
    }

    /**
     * The saved session isn't valid any more (401: token revoked, or the server's database was reset): sign out to the
     * phone step, from any stage — onboarding included, where `run` doesn't sign out. Keys stay on the phone; signing in
     * again registers them with the server (`ensureDevice` → POST /api/keys/device) before the app starts.
     */
    func sessionEnded(_ message: String = "Your session ended. Sign in again.") {
        guard api.token != nil || me != nil else { return }
        signOut(message)
    }

    /// A saved session that stopped mid sign-up (profile / face / ID step): check it is still valid and refresh `me`.
    private func resumeOnboarding() {
        guard [.profile, .face, .idPhoto, .verifyResult].contains(stage), api.token != nil else { return }
        Task { [self] in
            do {
                try await reloadMe()
                if stage == .profile || stage == .face || stage == .idPhoto { moveOn() }
            } catch let e as ApiError where e.isUnauthorized {
                sessionEnded()
            } catch {}
        }
    }

    /// Profile step: name + username + date of birth (7.1; sent as Gregorian "yyyy-MM-dd") (+ optional headline).
    func submitProfileBasics(name: String, username: String, headline: String, dob: Date) {
        guard !busy else { return }
        if let p = Dob.problem(dob) { error = p.message; return }
        error = nil
        busy = true
        Task { [self] in
            defer { busy = false }
            do {
                saveMe(try await api.patchMe(MePatch(
                    name: name.trimmingCharacters(in: .whitespaces),
                    username: username.trimmingCharacters(in: .whitespaces),
                    headline: headline.trimmingCharacters(in: .whitespaces),
                    dob: Dob.format(dob)
                )))
                moveOn()
            } catch let e as ApiError where e.isUnauthorized {
                sessionEnded()
            } catch let e as ApiError {
                error = e.message
            } catch {
                self.error = "Something went wrong: \(error.localizedDescription)"
            }
        }
    }

    /// Is `username` free? (available, reason when not).
    func checkUsername(_ u: String) async -> (available: Bool, reason: String?) {
        do {
            let r = try await api.checkUsername(u)
            return (r.available, r.reason)
        } catch {
            return (false, (error as? ApiError)?.message)
        }
    }

    private func saveMe(_ user: Me) {
        me = user
        session.me = user
        // 8.0 A: the server decides whether the accepted Terms are still the current ones. The re-consent screen must
        // never open with the box already ticked (a tick from this session's sign-in was for the OLD version), so the
        // tick is cleared the moment the screen becomes due.
        let outdated = Legal.needsReconsent(user)
        if outdated && !termsOutdated { terms.reset() }
        termsOutdated = outdated
        if let wiped = user.sosWipedAt, HeyTime.iso(wiped) != defaults.string(forKey: PrefKey.sosSeen) { sosNotice = wiped }
    }

    /// Signs out on this phone (keys stay: the same account signing in again keeps its identity). `message` shows on
    /// the sign-in screen.
    func signOut(_ message: String? = nil) {
        // Night 2 bug fix: the logout request used to be built inside the Task — which runs after this function has
        // returned, i.e. after `api.token = nil` below — so it went out without a bearer, got a 401, and the server
        // never revoked the session. The token now travels with the call (as Android's request is built at once).
        if let token = api.token {
            let a = api
            Task { try? await a.logout(token: token) }
        }
        endCallLocally()
        stopLive()
        stopTicker()
        api.endSession() // clears the token and disowns every request still in flight (their answers are dropped)
        session.clear()
        me = nil
        conversations = []; threads = [:]; groupThreads = [:]; hasMoreHistory = [:]; requests = Requests(); people = []
        profiles = [:]; permissions = [:]; callHistory = []; blocked = []; alias = nil
        groups = []; groupMembers = [:]; devices = []; groupsLoaded = false; callsLoaded = false
        online = [:]; typing = [:]; path = []; tab = .chats
        avatarSaving = false // Day 4 (D4)
        opened = [:]; opening = []; lines = [:]; lineDevices = [:]; deviceReady = false; known = [:]
        chatNotices = [:]; sos = nil; sosWarning = nil; scheduledItems = []; scheduledLoaded = false
        verifyStatus = nil; lastIdResult = nil
        lastMarked = [:]; lastMarkedGroup = [:]
        // 8.0: state that used to outlive a sign-out and belongs to the account that just left.
        // - `sosNotice`  — "Your emergency wipe ran on …" would greet whoever signs in next;
        // - `suspended`  — the full-screen notice sits above the sign-in screen until it is reset;
        // - `activeCall` / `iceServers` — a call and its relay credentials are the old session's;
        // - `avatarCache` / `imageCache` / MediaStore — decrypted pictures and files of the old account;
        // - `faceGatePassedFor` — a passed face gate must not carry over;
        // - `terms` — 8.0 A: the tick is NOT remembered across a sign-out.
        sosNotice = nil
        suspended = false
        activeCall = nil; answeringId = nil; iceServers = []
        avatarCache = [:]; avatarTasks.values.forEach { $0.cancel() }; avatarTasks = [:]
        imageCache.removeAllObjects()
        MediaStore.wipe()
        SecureClipboard.clearIfOurs() // Night 3: a copied message of the old account
        avatarVersion += 1
        faceGatePassedFor = nil
        accountEpoch &+= 1 // background opens/downloads still in flight belong to the account that just left
        terms.reset()
        termsOutdated = false
        sending = nil
        Task { await e2ee.reset() }
        demoCode = nil; phone = ""; error = message
        authIntent = nil; authOffer = nil
        signedInBefore = false
        appStarted = false
        stage = server.isEmpty ? .server : .welcome
    }

    // MARK: - navigation

    /// Pushes a screen (and loads what it needs). A chat with someone who asked for a face check opens the face gate.
    func open(_ route: Route) {
        path.append(route)
    }

    /// Pops the top screen. False when already at the tabs.
    @discardableResult
    func back() -> Bool {
        guard !path.isEmpty else { return false }
        path.removeLast()
        return true
    }

    /// Pops until `keep` is true for the top screen (or the tabs).
    func popTo(_ keep: (Route) -> Bool) {
        while let last = path.last, !keep(last) { path.removeLast() }
    }

    /// The 1:1 chat currently open (even if covered by its profile), or nil.
    var openChatId: String? {
        for r in path.reversed() { if case .chat(let id) = r { return id } }
        return nil
    }

    /// Night 2: the scene is active (RootView reports every scenePhase change; inactive = app switcher, Control Center).
    private var sceneActive = true

    /// Night 2: RootView's scenePhase. Back to active: the chat on top is read now (receipts held while away).
    func setSceneActive(_ active: Bool) {
        let was = sceneActive
        sceneActive = active
        if active && !was { catchUpRead() }
    }

    /// Night 2 (ChatVisibility): the person can see 1:1 chat `userId` right now.
    func lookingAtChat(_ userId: String) -> Bool {
        var onTop = false
        if case .chat(let id)? = path.last { onTop = id == userId }
        return ChatVisibility.showing(onTop: onTop, inForeground: sceneActive, appOpen: appOpen)
    }

    /// Night 2 (ChatVisibility): the person can see group chat `groupId` right now.
    func lookingAtGroup(_ groupId: String) -> Bool {
        var onTop = false
        if case .groupChat(let id)? = path.last { onTop = id == groupId }
        return ChatVisibility.showing(onTop: onTop, inForeground: sceneActive, appOpen: appOpen)
    }

    private var appOpen: Bool { stage == .app && !locked && !needsPinSetup && !termsOutdated }

    /// Night 2: the chat on top became visible again (unlocked, back from the background, a screen above it closed):
    /// what arrived meanwhile is read now.
    private func catchUpRead() {
        switch path.last {
        case .chat(let id)?: if lookingAtChat(id) { markRead(id) }
        case .groupChat(let id)?: if lookingAtGroup(id) { markGroupRead(id) }
        default: break
        }
    }

    /// The group chat currently open, or nil.
    var openGroupId: String? {
        for r in path.reversed() { if case .groupChat(let id) = r { return id } }
        return nil
    }

    private func pathChanged(from old: [Route]) {
        if path.count < old.count { catchUpRead() } // Night 2: back to a chat that was under another screen
        guard path.count > old.count, let top = path.last else { return }
        switch top {
        case .chat(let userId):
            if let c = contact(userId), !isSelf(userId), c.theirs.requireFace, faceGatePassedFor != userId {
                path[path.count - 1] = .faceGate(userId: userId)
                return
            }
            faceGatePassedFor = nil
            loadThread(userId)
        case .profile(let userId): loadProfile(userId)
        case .permissions(let userId): loadPermissions(userId)
        case .groupChat(let groupId): loadGroupThread(groupId)
        case .groupInfo(let groupId): loadGroup(groupId)
        case .line(let userId): loadLine(userId, fresh: true)
        case .linkedDevices: refreshDevices()
        case .blocked: refreshBlocked()
        case .myCode: refreshAlias()
        case .scheduled: refreshScheduled()
        case .sos: refreshSos()
        case .verification: refreshVerifyStatus()
        case .connections: refreshConversations() // Day 4 (D4)
        default: break
        }
    }

    /// The face gate passed: replace it with the chat.
    func faceGatePassed(userId: String) {
        faceGatePassedFor = userId
        if case .faceGate = path.last { path.removeLast() }
        path.append(.chat(userId: userId))
    }

    // MARK: - contacts & lookups

    /// The contact for `userId` (from the chat list, earlier chats, or me for "Message yourself").
    func contact(_ userId: String) -> Contact? {
        conversations.first { $0.contact.id == userId }?.contact ?? known[userId] ?? (isSelf(userId) ? selfContact() : nil)
    }

    /// Connected (or me).
    func isConnected(_ userId: String) -> Bool { isSelf(userId) || conversations.contains { $0.contact.id == userId } }

    /// Day 4 (D4): everyone I'm connected to (one per person, never me), in chat-list order. My connections sorts them.
    var myConnections: [Contact] { ConnectionIndex.unique(conversations.map { $0.contact }, excluding: me?.id) }

    /// Day 4 (D4): pushes My connections (the list is refreshed by `pathChanged`).
    func openConnections() { open(.connections) }

    /// "Message yourself".
    func isSelf(_ userId: String) -> Bool { me?.id == userId }

    /// Me as a contact, for the self chat.
    func selfContact() -> Contact? {
        guard let m = me else { return nil }
        return Contact(id: m.id, name: m.name.isEmpty ? "You" : m.name, username: m.username, headline: "Message yourself",
                       company: m.company, title: m.title, verified: m.verified, hasAvatar: m.hasAvatar, online: true,
                       lastSeen: nil, connectedAt: nil, via: "self", pairAlias: nil)
    }

    /// The conversation with `userId`.
    func conversation(_ userId: String) -> Conversation? { conversations.first { $0.contact.id == userId } }

    /// Chats in display order: pinned first (in pin order), then most recent; place-locked chats outside their place hidden.
    var orderedConversations: [Conversation] {
        let shown = conversations.filter { !lockedOut("u:\($0.contact.id)") }
        let pins = pinnedChats.compactMap { id in shown.first { $0.contact.id == id } }
        return pins + shown.filter { !pinnedChats.contains($0.contact.id) }
    }

    /// Online now (live presence first).
    func isOnline(_ userId: String, fallback: Bool) -> Bool { online[userId] ?? fallback }

    /// Unread 1:1 messages (badge on Chats).
    var unreadTotal: Int { conversations.filter { !lockedOut("u:\($0.contact.id)") }.reduce(0) { $0 + $1.unread } }

    /// Unread group messages (badge on Groups).
    var groupUnreadTotal: Int {
        groups.filter { !lockedOut("g:\($0.id)") }.reduce(0) { sum, g in
            sum + g.unread + g.groups.filter { !lockedOut("g:\($0.id)") }.reduce(0) { $0 + $1.unread }
        }
    }

    /// Missed calls not seen yet (badge on Calls).
    var missedCalls: Int { callHistory.filter { $0.incoming && $0.status == "missed" && !seenCalls.contains($0.id) }.count }

    /// The Calls tab was looked at.
    func markCallsSeen() {
        callHistory.forEach { seenCalls.insert($0.id) }
        defaults.set(Array(seenCalls.suffix(500)), forKey: PrefKey.seenCalls)
        objectWillChange.send()
    }

    /// A group (or a group inside a community).
    func group(_ groupId: String) -> HeyGroup? {
        groups.first { $0.id == groupId } ?? groups.flatMap { $0.groups }.first { $0.id == groupId }
    }

    /// Pin / unpin a chat in the list (this phone, max 3).
    func togglePinChat(_ id: String) {
        if let i = pinnedChats.firstIndex(of: id) { pinnedChats.remove(at: i) } else {
            if pinnedChats.count >= 3 { showToast("You can pin up to 3 chats"); return }
            pinnedChats.append(id)
        }
        defaults.set(pinnedChats, forKey: PrefKey.pinnedChats)
    }

    /// Mute / unmute a chat (no pop-ups).
    func toggleMute(_ id: String) {
        let nowMuted = !mutedChats.contains(id)
        if nowMuted { mutedChats.append(id) } else { mutedChats.removeAll { $0 == id } }
        defaults.set(mutedChats, forKey: PrefKey.mutedChats)
        showToast(nowMuted ? "Muted. No pop-ups for this chat." : "Unmuted")
    }

    // MARK: - refresh

    /// Reloads the chat list and opens the previews.
    func refreshConversations() {
        run { [self] in
            let list = try await api.conversations()
            for c in list { known[c.contact.id] = c.contact; online[c.contact.id] = nil }
            conversations = list.map { c in
                var x = c
                x.lastMessage = c.lastMessage.map(withLocalOpened) // 8.1 (B1): this phone's view-once record wins
                return x
            }
            loaded = true
            openAll(list.compactMap { $0.lastMessage })
        }
    }

    /// Reloads requests.
    func refreshRequests() { run { [self] in requests = try await api.requests() } }
    /// Reloads call history.
    func refreshCalls() { run { [self] in callHistory = try await api.callHistory(); callsLoaded = true } }
    /// Reloads blocked people.
    func refreshBlocked() { run { [self] in blocked = try await api.blocks() } }
    /// Reloads my invite code.
    func refreshAlias() { run { [self] in alias = try await api.alias() } }

    /// Searches people (debounced 350 ms while typing).
    func searchPeople(_ query: String, debounce: Bool = true) {
        peopleQuery = query
        searchTask?.cancel()
        searchTask = run { [self] in
            if debounce { try await Task.sleep(nanoseconds: 350_000_000) }
            peopleLoading = true
            defer { peopleLoading = false }
            people = try await api.people(query: query.trimmingCharacters(in: .whitespaces))
        }
    }

    /// Loads someone's profile (pops the profile screen if it's gone).
    func loadProfile(_ userId: String) {
        run { [self] in
            do {
                profiles[userId] = try await api.profile(userId: userId)
            } catch let e as ApiError where e.code == 404 {
                showToast("This profile isn't available")
                popTo { if case .profile = $0 { return false }; return true }
            }
        }
    }

    // MARK: - my profile

    /// Saves profile fields.
    func saveProfile(_ patch: MePatch, done: (() -> Void)? = nil) {
        run { [self] in
            saveMe(try await api.patchMe(patch))
            if patch.dob != nil { refreshVerifyStatus() } // 7.1: a new date of birth un-verifies the ID
            done?()
            showToast("Profile saved")
        }
    }

    /// Sets my photo (any image data; centre-cropped to square, 512×512 JPEG 0.85, no metadata).
    func setAvatar(imageData: Data) {
        run { [self] in
            avatarSaving = true; defer { avatarSaving = false } // Day 4 (D4)
            guard let jpeg = ImageTools.squareCropJpeg(from: imageData, outputPixel: 512, quality: 0.85) else { throw ApiError("Couldn't read that photo.") }
            saveMe(try await api.setAvatar(jpeg: jpeg))
            if let id = me?.id { forgetAvatar("u:\(id)") }
            showToast("Profile photo updated")
        }
    }

    /// Removes my photo.
    func removeAvatar() {
        run { [self] in
            avatarSaving = true; defer { avatarSaving = false } // Day 4 (D4)
            saveMe(try await api.removeAvatar())
            if let id = me?.id { forgetAvatar("u:\(id)") }
            showToast("Profile photo removed") // Day 4 (D4): it used to go without a word
        }
    }

    /**
     * The privacy switches show the new position at once, so the toggle never feels dead. 8.0 bug fix: when the
     * server refused the change the switch stayed in its new position anyway — it claimed, for instance, that read
     * receipts were off while the server still sent them. The old value is now put back, with the reason.
     */
    private func patchMeOptimistically(_ patch: MePatch, revert: @escaping @MainActor () -> Void, done: (() -> Void)? = nil) {
        run { [self] in
            do {
                saveMe(try await api.patchMe(patch))
                done?()
            } catch is CancellationError {
                revert()
            } catch {
                revert()
                throw error // `run` says what went wrong (and signs out on a 401)
            }
        }
    }

    /// Read receipts on/off.
    func setReadReceipts(_ on: Bool) {
        let was = me?.readReceipts
        me?.readReceipts = on
        patchMeOptimistically(MePatch(readReceipts: on), revert: { [self] in if let was { me?.readReceipts = was } })
    }

    /// Private account (hidden from search) on/off.
    func setDiscoverable(_ on: Bool) {
        let was = me?.discoverable
        me?.discoverable = on
        patchMeOptimistically(MePatch(discoverable: on), revert: { [self] in if let was { me?.discoverable = was } }) { [self] in
            showToast(on ? "You appear in search again" : "Private account: hidden from search")
        }
    }

    /// 6.1: Set a visibility field (profile photo / last seen / about) to "everyone", "connections" or "nobody".
    func setVisibility(_ field: VisibilityField, _ value: String) {
        let patch: MePatch
        let revert: @MainActor () -> Void
        switch field {
        case .profilePhoto:
            let was = me?.profilePhotoVisibility
            me?.profilePhotoVisibility = value
            patch = MePatch(profilePhotoVisibility: value)
            revert = { [self] in if let was { me?.profilePhotoVisibility = was } }
        case .lastSeen:
            let was = me?.lastSeenVisibility
            me?.lastSeenVisibility = value
            patch = MePatch(lastSeenVisibility: value)
            revert = { [self] in if let was { me?.lastSeenVisibility = was } }
        case .about:
            let was = me?.aboutVisibility
            me?.aboutVisibility = value
            patch = MePatch(aboutVisibility: value)
            revert = { [self] in if let was { me?.aboutVisibility = was } }
        }
        patchMeOptimistically(patch, revert: revert)
    }

    /// Privacy cover for chats on/off.
    func setBlockScreenshots(_ on: Bool) { blockScreenshots = on; defaults.set(on, forKey: PrefKey.blockScreenshots) }

    /// A new invite code (the old one stops working).
    func rotateAlias() {
        run { [self] in
            alias = try await api.rotateAlias()
            saveMe(try await api.me())
            showToast("New code. The old one no longer works.")
        }
    }

    /// Pause / resume my invite code.
    func setAliasEnabled(_ on: Bool) {
        run { [self] in
            alias = try await api.setAliasEnabled(on)
            showToast(on ? "People can use your code again" : "Your code is paused")
        }
    }

    // MARK: - requests & people

    /**
     * Typed or scanned someone's code: sends them a connection request. An invite QR (`hey://invite/<alias>/<pk>`) also
     * carries their identity key, and a QR read by this phone's camera with the other person present IS the
     * verification: the line is sealed from the first message (§1.3).
     *
     * 8.0: `proof` must therefore say where the code came from, and defaults to the careful answer. The same URL can
     * arrive as a tapped link from a message or another app (`RootView.onOpenURL`), where the key is whatever the
     * sender chose — such a key may only confirm a key this phone already holds, never introduce one
     * (`KeyStore.KeyProof`).
     */
    func joinWithAlias(_ code: String, proof: KeyStore.KeyProof = .openedLink, done: (() -> Void)? = nil) {
        run { [self] in
            try await ensureDevice() // the key table belongs to this account: it must exist before a key is recorded
            let url = HeyCrypto.parseHeyUrl(code)
            let aliasText: String
            if let url, url.type == "invite" { aliasText = url.alias ?? code }
            else {
                var t = code.trimmingCharacters(in: .whitespacesAndNewlines)
                if t.hasPrefix("hey://invite/") { t = String(t.dropFirst("hey://invite/".count)) }
                aliasText = t
            }
            let p = try await api.sendRequest(alias: aliasText)
            if let pk = url?.pk, !isSelf(p.id) {
                if keyStore.markVerified(userId: p.id, pk: HeyCrypto.b64(pk), proof: proof) { refreshLine(p.id) }
                else if proof == .openedLink {
                    showToast("Request sent. Scan \(p.first)'s QR code in person to seal the line.")
                } else {
                    showToast("\(p.first)'s code doesn't match the key this phone holds. Verify the line before trusting it.")
                }
            }
            done?()
            refreshRequests()
            if p.relation == "connected" {
                refreshConversations()
                showToast("You and \(p.first) are connected")
                open(.chat(userId: p.id))
            } else {
                showToast("Request sent to \(p.first). You can chat once they accept.")
            }
        }
    }

    /// Send a connection request.
    /// Night 3 (IU5): `done(true)` after it worked, `done(false)` after it failed (the toast says why) — on the main
    /// actor, once, so a row can stop its spinner and re-enable its button either way.
    func connect(_ p: Person, done: ((Bool) -> Void)? = nil) {
        run { [self] in
            var ok = false
            defer { done?(ok) }
            let updated = try await api.sendRequest(to: p.id)
            replacePerson(updated)
            refreshRequests()
            if updated.relation == "connected" {
                refreshConversations()
                showToast("You and \(p.first) are connected")
            } else {
                showToast("Request sent to \(p.first)")
            }
            ok = true
        }
    }

    /// Accept a request. `done`: see `connect`.
    func accept(requestId: String, name: String, done: ((Bool) -> Void)? = nil) {
        run { [self] in
            var ok = false
            defer { done?(ok) }
            replacePerson(try await api.accept(requestId: requestId))
            refreshRequests()
            refreshConversations()
            showToast("You and \(firstName(name)) are connected. Say hey!")
            ok = true
        }
    }

    /// Decline a request. `done`: see `connect`.
    func decline(requestId: String, done: ((Bool) -> Void)? = nil) {
        run { [self] in
            var ok = false
            defer { done?(ok) }
            try await api.decline(requestId: requestId)
            refreshRequests()
            searchPeople(peopleQuery, debounce: false)
            ok = true
        }
    }

    /// Cancel my request. `done`: see `connect`.
    func cancelRequest(requestId: String, name: String, done: ((Bool) -> Void)? = nil) {
        run { [self] in
            var ok = false
            defer { done?(ok) }
            try await api.cancel(requestId: requestId)
            refreshRequests()
            searchPeople(peopleQuery, debounce: false)
            showToast("Request to \(firstName(name)) cancelled")
            ok = true
        }
    }

    private func replacePerson(_ p: Person) {
        people = people.map { $0.id == p.id ? p : $0 }
        if profiles[p.id] != nil { loadProfile(p.id) }
    }

    /// Disconnect (confirm first in the UI).
    func removeContact(_ userId: String) {
        run { [self] in
            let name = contact(userId)?.name ?? "them"
            try await api.removeContact(userId: userId)
            path = []
            refreshConversations()
            searchPeople(peopleQuery, debounce: false)
            showToast("Disconnected. \(firstName(name)) can't message you any more")
        }
    }

    /// Block (confirm first in the UI).
    func block(_ userId: String, name: String) {
        run { [self] in
            try await api.block(userId: userId)
            path = []
            profiles[userId] = nil
            refreshConversations()
            refreshRequests()
            refreshBlocked()
            searchPeople(peopleQuery, debounce: false)
            showToast("\(firstName(name)) is blocked")
        }
    }

    /// Unblock.
    func unblock(_ userId: String, name: String) {
        run { [self] in
            try await api.unblock(userId: userId)
            refreshBlocked()
            searchPeople(peopleQuery, debounce: false)
            showToast("\(firstName(name)) is unblocked")
        }
    }

    /// Loads what we allow each other.
    func loadPermissions(_ userId: String) { run { [self] in permissions[userId] = try await api.permissions(userId: userId) } }

    /// Changes what I allow them.
    func setPermission(_ userId: String, _ patch: PolicyPatch) {
        run { [self] in
            permissions[userId] = try await api.setPermissions(userId: userId, patch)
            refreshConversations()
        }
    }

    // MARK: - 1:1 chats

    private static let pageSize = 100

    /// Loads the newest page of a chat (merged with older pages already loaded), marks it read, opens the line.
    func loadThread(_ userId: String) {
        run { [self] in
            let page = try await api.messages(userId: userId, limit: Self.pageSize).map(withLocalOpened) // 8.1 (B1)
            let minId = page.map(\.id).min() ?? Int.max
            let older = (threads[userId] ?? []).filter { $0.id < minId && !$0.scheduled }
            threads[userId] = (older + page).sorted(by: Self.byTime)
            if hasMoreHistory["u:\(userId)"] == nil { hasMoreHistory["u:\(userId)"] = page.count >= Self.pageSize }
            markRead(userId)
            openAll(page)
            loadLine(userId, fresh: true)
        }
    }

    /// Loads the page before the oldest loaded message (scroll to top). No-op when there is no more history.
    func loadOlder(_ userId: String) {
        guard hasMoreHistory["u:\(userId)"] != false, let oldest = threads[userId]?.filter({ !$0.scheduled }).map(\.id).min() else { return }
        run { [self] in
            let page = try await api.messages(userId: userId, limit: Self.pageSize, before: oldest).map(withLocalOpened) // 8.1
            hasMoreHistory["u:\(userId)"] = page.count >= Self.pageSize
            let have = Set((threads[userId] ?? []).map(\.id))
            threads[userId] = ((threads[userId] ?? []) + page.filter { !have.contains($0.id) }).sorted(by: Self.byTime)
            openAll(page)
        }
    }

    /// A message of a loaded chat.
    func message(_ userId: String, _ messageId: Int) -> Message? { threads[userId]?.first { $0.id == messageId } }

    private func markRead(_ userId: String) {
        guard lookingAtChat(userId) else { return } // Night 2: never under the lock, another screen or in the background
        guard let newest = threads[userId]?.filter({ $0.senderId == userId && $0.kind != "viewonce" && !$0.scheduled }).map(\.id).max() else { return }
        // The badge follows what is unopened here (local only; written only when it changes).
        let unread = unopenedCount(userId)
        if let c = conversation(userId), c.unread != unread { updateConversation(userId) { $0.unread = unread } }
        // Night 2: the receipt only when the newest read id moves forward (ReadMark) — never twice for the same one.
        guard ReadMark.shouldSend(newest: newest, lastSent: lastMarked[userId]) else { return }
        lastMarked[userId] = newest
        run { [self] in try await api.markRead(withUser: userId, upTo: newest) }
    }

    private func unopenedCount(_ userId: String) -> Int {
        (threads[userId] ?? []).filter { $0.senderId == userId && $0.kind == "viewonce" && !$0.opened && !$0.deleted }.count
    }

    private func updateConversation(_ userId: String, _ change: (inout Conversation) -> Void) {
        conversations = conversations.map { c in
            guard c.contact.id == userId else { return c }
            var x = c
            change(&x)
            return x
        }
    }

    private func updateMessage(_ userId: String, where test: (Message) -> Bool, _ change: (inout Message) -> Void) {
        if let list = threads[userId] {
            threads[userId] = list.map { m in
                guard test(m) else { return m }
                var x = m
                change(&x)
                return x
            }
        }
        if let last = conversation(userId)?.lastMessage, test(last) {
            var x = last
            change(&x)
            updateConversation(userId) { $0.lastMessage = x }
        }
    }

    /**
     * 8.1 (SECURITY-AUDIT.md B1 follow-up): a view-once photo this phone has opened stays opened here, whatever the
     * server says now — a hostile server can reset `opened` and keep the file it was told to delete. Every message
     * that arrives from the server passes through this; a recorded one loses its attachment id, so no path can fetch
     * it. The record is `KeyStore.viewOnceOpened` (the account's keys' Keychain service; ids only).
     */
    private func withLocalOpened(_ m: Message) -> Message {
        guard keyStore.viewOnceOpened(m.id) else { return m }
        var x = m
        x.opened = true
        x.attachmentId = nil
        return x
    }

    private func addMessage(_ incoming: Message) {
        let m = withLocalOpened(incoming) // 8.1 (B1)
        guard let my = me?.id else { return }
        openAll([m])
        let other = m.senderId == my ? m.recipientId : m.senderId
        if let list = threads[other] {
            let merged = list.contains { $0.id == m.id } ? list.map { $0.id == m.id ? m : $0 } : list + [m]
            threads[other] = merged.sorted(by: Self.byTime)
        }
        if m.scheduled {
            // only my devices see it until it's delivered; the chat row stays as it is
        } else if let conv = conversation(other) {
            let incoming = m.senderId == other && other != my
            let bump = (incoming && !lookingAtChat(other) && conv.lastMessage?.id != m.id) ? 1 : 0
            let last = conv.lastMessage
            let newer = last == nil || last?.id == m.id || (last?.createdAt ?? .distantPast) <= m.createdAt
            var updated = conv
            updated.lastMessage = newer ? m : last
            updated.unread = conv.unread + bump
            conversations = [updated] + conversations.filter { $0.contact.id != other }
        } else {
            refreshConversations()
        }
        if m.senderId == other && other != my {
            // a message from someone this phone thought wasn't on the new Hey: their keys exist now
            if lineDevices[other]?.isEmpty == true { loadLine(other, fresh: true) }
            if typing[other] == true { typing[other] = false } // Night 2: no publish when nothing changes
            if lookingAtChat(other) { markRead(other) }
        }
    }

    /// The order threads are STORED in: the server's (delivery time, then id) — page merges and ids rely on it. The order
    /// SHOWN is `visible` / `visibleGroup`, which re-sort by the sealed time as messages open (M1, Core/MessageOrder.swift).
    private static func byTime(_ a: Message, _ b: Message) -> Bool {
        a.createdAt == b.createdAt ? a.id < b.id : a.createdAt < b.createdAt
    }

    private static func byTimeGroup(_ a: GroupMessage, _ b: GroupMessage) -> Bool {
        a.createdAt == b.createdAt ? a.id < b.id : a.createdAt < b.createdAt
    }

    private func textPlain(_ value: String, silent: Bool) -> Plain {
        Plain(t: "text", text: value, sentAt: nowMillis(), silent: silent ? true : nil)
    }

    /**
     * Sends a text to a chat (1:1 or group). `silent`: the recipient gets no notification (/silent).
     *
     * Night 2: `onFailure` runs when the send didn't happen (after which the error is still shown as a toast), so the
     * composer can put the text back — it clears itself on Send, and Hey has no outbox, so a failed text was simply
     * gone. Android's `sendText(onFailed:)` does the same. Not called for a send cancelled by signing out.
     */
    func sendText(_ text: String, to ref: ChatRef, silent: Bool = false, onFailure: (() -> Void)? = nil) {
        let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return }
        let plain = textPlain(value, silent: silent)
        run { [self] in
            do {
                try await withBackgroundTime("Hey send") {
                    if let gid = ref.groupId { _ = try await sendGroupSealed(gid, kind: "text", attachmentId: nil, plain: plain) }
                    else if let uid = ref.userId { _ = try await sendSealed(uid, kind: "text", attachmentId: nil, plain: plain) }
                }
            } catch is CancellationError {
                throw CancellationError()
            } catch {
                onFailure?()
                throw error // `run` still says what went wrong (and signs out on a 401)
            }
        }
    }

    /**
     * Seals `plain` for every certified device of `userId` and of me, sends it, and shows it at once. There is no
     * `text` in the request: the server never sees it (§5.2). Retries once on "Missing a device" (inside E2ee).
     */
    @discardableResult
    private func sendSealed(_ userId: String, kind: String, attachmentId: String?, plain unsealed: Plain, deliverAt: Date? = nil) async throws -> Message {
        // Night 2 (N2-M3): the chat is sealed in, so the server can't file it under another one.
        let plain = ChatContext.direct(recipientId: userId).sealed(into: withDeliverAt(unsealed, deliverAt))
        try await ensureDevice()
        guard me != nil else { throw ApiError("Sign in again to send messages.") }
        do {
            let out = try await e2ee.sendDirect(to: userId, name: contact(userId)?.first ?? "They", kind: kind,
                                                attachmentId: attachmentId, plain: plain, deliverAt: deliverAt)
            if !isSelf(userId) { lineDevices[userId] = out.recipientDevices }
            opened["m:\(out.message.id)"] = .ok(plain)
            addMessage(out.message)
            return out.message
        } catch let e as ApiError where e.code == E2ee.noDevicesCode {
            lineDevices[userId] = []
            throw e
        } catch let e as ApiError where e.code == KeyHold.code {
            refreshLine(userId) // Night 3 (S4): the line page / pill show the hold
            throw e
        }
    }

    /// Sends a photo (any image data → 1600 px JPEG without metadata). `viewOnce` only for 1:1 chats, never to myself.
    func sendPhoto(_ imageData: Data, to ref: ChatRef, viewOnce: Bool = false, caption: String? = nil) {
        sending = "photo"
        run { [self] in
            defer { sending = nil }
            guard let jpeg = ImageTools.jpeg(from: imageData, maxPixel: 1600) else { throw ApiError("Couldn't read that photo. Try another one.") }
            let kind = (viewOnce && !ref.isGroup) ? "viewonce" : "image"
            try await sendFile(jpeg, name: "photo.jpg", mime: "image/jpeg", kind: kind, to: ref, caption: caption)
            if kind == "viewonce" { showToast("Sent as view once") }
        }
    }

    /// Sends a file / video already in memory (`kind` file | video | audio | image).
    func sendData(_ data: Data, name: String, mime: String, kind: String, to ref: ChatRef, durationMs: Int = 0, caption: String? = nil) {
        sending = kind == "video" ? "video" : (kind == "audio" ? "voice note" : "file")
        run { [self] in
            defer { sending = nil }
            if data.count > HeyCrypto.maxFileBytes { throw ApiError("Files can be up to 60 MB.") }
            try await sendFile(data, name: name, mime: mime, kind: kind, to: ref, durationMs: durationMs, caption: caption)
        }
    }

    /**
     * Sends a recorded voice note. With a voice style (5.1 §2) the audio must ALREADY be processed on the phone (the
     * media builder's voice changer); `style` is only recorded in the sealed message (`"voice"`).
     */
    func sendVoiceNote(_ data: Data, mime: String = "audio/mp4", name: String = "voice-note.m4a", durationMs: Int,
                       style: VoiceStyle = .off, to ref: ChatRef) {
        sending = "voice note"
        run { [self] in
            defer { sending = nil }
            if data.isEmpty { throw ApiError("The recording is empty.") }
            try await sendFile(data, name: name, mime: mime, kind: "audio", to: ref, durationMs: durationMs, voice: style)
        }
    }

    /// §2.2: encrypted once here, uploaded as an octet-stream blob, key/nonce/hash/name/type inside the sealed message.
    private func sendFile(_ bytes: Data, name: String, mime: String, kind: String, to ref: ChatRef, durationMs: Int = 0,
                          voice: VoiceStyle? = nil, caption: String? = nil) async throws {
        try await withBackgroundTime("Hey upload") {
            try await sendFileNow(bytes, name: name, mime: mime, kind: kind, to: ref, durationMs: durationMs, voice: voice, caption: caption)
        }
    }

    private func sendFileNow(_ bytes: Data, name: String, mime: String, kind: String, to ref: ChatRef, durationMs: Int,
                             voice: VoiceStyle?, caption: String?) async throws {
        try await ensureDevice()
        if let gid = ref.groupId {
            let up = try await e2ee.uploadGroupFile(groupId: gid, bytes: bytes, kind: kind)
            rememberSent(E2ee.fileCacheId(cipher: up.cipher), kind: kind, bytes: bytes, name: name, ref: ref)
            let plain = E2ee.filePlain(kind: kind, cipher: up.cipher, name: name, mime: mime, size: bytes.count,
                                       durationMs: durationMs, caption: caption, voice: voice?.rawValue)
            try await sendGroupSealed(gid, kind: kind, attachmentId: up.attachmentId, plain: plain)
        } else if let uid = ref.userId {
            let up = try await e2ee.uploadFile(to: uid, bytes: bytes, kind: kind)
            rememberSent(E2ee.fileCacheId(cipher: up.cipher), kind: kind, bytes: bytes, name: name, ref: ref)
            let plain = E2ee.filePlain(kind: kind, cipher: up.cipher, name: name, mime: mime, size: bytes.count,
                                       durationMs: durationMs, caption: caption, voice: voice?.rawValue)
            try await sendSealed(uid, kind: kind, attachmentId: up.attachmentId, plain: plain)
        }
    }

    /// What I just sent opens from the phone's own cache, without a download (never for view-once). Night 2 (N2-M2):
    /// kept under the sealed file's id (`E2ee.fileCacheId`), which the sent message's own plaintext gives back.
    /// Night 3 (SEC4): in a chat with a disappearing timer the copy is kept no longer than the timer from now (the
    /// server's clock may start later, at reading; an earlier delete only means it is downloaded again).
    private func rememberSent(_ cacheId: String, kind: String, bytes: Data, name: String, ref: ChatRef) {
        let timer = disappearingOf(ref)
        let expires: Date? = timer > 0 ? Date().addingTimeInterval(TimeInterval(timer)) : nil
        switch kind {
        case "viewonce": break
        case "image":
            if let img = ImageTools.downsample(bytes, maxPixel: 1400) { imageCache.setObject(img, forKey: cacheId as NSString, cost: bytes.count) }
            MediaStore.write(bytes, attachmentId: cacheId, name: name, expiresAt: expires)
        default:
            MediaStore.write(bytes, attachmentId: cacheId, name: name, expiresAt: expires)
        }
    }

    /// Delete for everyone (confirm first in the UI).
    func deleteMessage(userId: String, messageId: Int) {
        run { [self] in
            _ = try await api.deleteMessage(messageId: messageId)
            updateMessage(userId, where: { $0.id == messageId }) { $0.deleted = true; $0.envelope = nil; $0.attachmentId = nil }
            opened["m:\(messageId)"] = nil
        }
    }

    /// Tells `userId` I'm typing (at most every 3 s).
    func typingTo(_ userId: String) {
        guard Date().timeIntervalSince(lastTypingSent) >= 3 else { return }
        lastTypingSent = Date()
        liveSocket.send(.object(["type": .string("typing"), "to": .string(userId)]))
    }

    /// A view-once photo was seen: the server deletes the file for good.
    func markOpened(userId: String, messageId: Int) {
        keyStore.markViewOnceOpened(messageId) // 8.1 (B1): this phone's own record first — the server may not keep its word
        updateMessage(userId, where: { $0.id == messageId }) { $0.opened = true; $0.attachmentId = nil }
        updateConversation(userId) { $0.unread = self.unopenedCount(userId) }
        run { [self] in _ = try await api.markOpened(messageId: messageId) }
    }

    /**
     * 7.3 A/B: a view-once photo was destroyed while it was open — a camera was pointed at it, or a screenshot was
     * taken. This phone's copy is already gone; the sender is told in the background, so closing the viewer never
     * waits for the network. Nothing is written to the viewer's own account: no block, no strike (owner's decision).
     */
    func cameraDetected(userId: String, messageId: Int, reason: ViewOnceFlag = .camera) {
        keyStore.markViewOnceOpened(messageId) // 8.1 (B1): destroyed counts as opened, here as on the server
        updateMessage(userId, where: { $0.id == messageId }) {
            $0.opened = true; $0.attachmentId = nil; $0.flag = reason.rawValue
        }
        updateConversation(userId) { $0.unread = self.unopenedCount(userId) }
        run { [self] in _ = try await api.flagMessage(messageId: messageId, reason: reason) }
    }

    // MARK: - opening messages (§2)

    /// Opens messages in the background; the UI shows them as they open. The answers are dropped if the account
    /// changed while they were being decrypted (`accountEpoch`).
    private func openAll(_ list: [Message]) {
        let todo = list.filter { !$0.deleted && opened["m:\($0.id)"] == nil && !opening.contains("m:\($0.id)") }
        guard !todo.isEmpty else { return }
        todo.forEach { opening.insert("m:\($0.id)") }
        let epoch = accountEpoch
        Task { [self] in
            for m in todo {
                let o = inContext(await e2ee.open(m.envelope, senderId: m.senderId), m, notice: true)
                guard epoch == accountEpoch else { return }
                opened["m:\(m.id)"] = o
                opening.remove("m:\(m.id)")
            }
        }
    }

    private func openAllGroup(_ list: [GroupMessage]) {
        let todo = list.filter { !$0.deleted && $0.kind != "system" && $0.senderId != nil && opened["g:\($0.id)"] == nil && !opening.contains("g:\($0.id)") }
        guard !todo.isEmpty else { return }
        todo.forEach { opening.insert("g:\($0.id)") }
        let epoch = accountEpoch
        Task { [self] in
            for m in todo {
                guard let sender = m.senderId else { continue }
                let o = inContext(await e2ee.open(m.envelope, senderId: sender), m, notice: true)
                guard epoch == accountEpoch else { return }
                opened["g:\(m.id)"] = o
                opening.remove("g:\(m.id)")
            }
        }
    }

    /// Opens one message now (or returns what it already opened to). Never throws.
    func openNow(_ m: Message) async -> Opened {
        if let o = opened["m:\(m.id)"] { return o }
        let epoch = accountEpoch
        let o = inContext(await e2ee.open(m.envelope, senderId: m.senderId), m, notice: false)
        if epoch == accountEpoch { opened["m:\(m.id)"] = o }
        return o
    }

    /// Opens one group message now.
    func openNow(_ m: GroupMessage) async -> Opened {
        if let o = opened["g:\(m.id)"] { return o }
        guard let sender = m.senderId else { return .failed }
        let epoch = accountEpoch
        let o = inContext(await e2ee.open(m.envelope, senderId: sender), m, notice: false)
        if epoch == accountEpoch { opened["g:\(m.id)"] = o }
        return o
    }

    /**
     * Night 2 (SECURITY-AUDIT N2-M3): a message sealed for another chat than the one the server filed it under is not
     * shown — it opens as "Couldn't open this message" and the chat gets a red row saying why. Messages from clients
     * before night 2 carry no context and are shown as before (`ChatContext`).
     */
    private func inContext(_ o: Opened, _ m: Message, notice: Bool) -> Opened {
        if isReplay(o, m.envelope, messageKey: "m:\(m.id)") { return .failed } // Night 3, S7
        guard inContext(o, filed: .direct(recipientId: m.recipientId), fromDevice: m.envelope?.fromDev) else {
            if notice {
                let other = m.senderId == me?.id ? m.recipientId : m.senderId
                addNotice("u:\(other)", Self.movedNotice, danger: true)
            }
            return .failed
        }
        return o
    }

    private func inContext(_ o: Opened, _ m: GroupMessage, notice: Bool) -> Opened {
        if isReplay(o, m.envelope, messageKey: "g:\(m.id)") { return .failed } // Night 3, S7
        guard inContext(o, filed: .group(m.groupId), fromDevice: m.envelope?.fromDev) else {
            if notice { addNotice("g:\(m.groupId)", Self.movedNotice, danger: true) }
            return .failed
        }
        return o
    }

    /**
     * Night 3 (SEC4, S6 — PROTOCOL.md §2.1, the same rule as Android): a message opens only if its sealed plaintext has
     * exactly the field for the chat the server filed it under — 1:1: `to == recipient_id` and no `g`; group:
     * `g == group_id` and no `to`. Neither field, both, or a mismatch → "Couldn't open", for every sender, device and
     * `sent_at`. (The night-2 per-device first-context rule has nothing left to decide.)
     */
    private func inContext(_ o: Opened, filed: ChatContext, fromDevice: String?) -> Bool {
        guard let p = o.plain else { return true }
        return ChatContext.agrees(p, with: filed)
    }

    /// Night 3 (SEC4, S7): replays — see `NonceLedger`.
    let nonceLedger = NonceLedger(file: NonceLedger.appFile())

    /**
     * Night 3 (SEC4, S7): the same envelope (sending device + nonce) under ANOTHER message id is the server sending it
     * again — after "Clear chat", outside the loaded page, or a view-once photo once more. It does not open.
     */
    private func isReplay(_ o: Opened, _ env: Envelope?, messageKey: String) -> Bool {
        guard o.plain != nil, let env, let owner = keyStore.owner else { return false }
        let v = nonceLedger.check(nonceKey: NonceLedger.key(fromDev: env.fromDev, nonce: env.n), messageKey: messageKey, owner: owner)
        return v == .replay
    }

    /// Night 2 (N2-M3): the red row for a message the server moved here from another chat.
    static let movedNotice = "A message here was sealed for a different chat, so Hey didn't show it. The server may have moved it."

    /// What this phone made of a message so far (nil = still opening).
    func openedOf(_ m: Message) -> Opened? { opened["m:\(m.id)"] }
    /// What this phone made of a group message so far.
    func openedOf(_ m: GroupMessage) -> Opened? { opened["g:\(m.id)"] }

    /// The messages to show: not cleared, not expired; a second message from the same sender with the same `sent_at`
    /// is a replay and is dropped (§2.1). Scheduled ones go last.
    func visible(_ list: [Message]) -> [Message] {
        var seen = Set<String>()
        let now = Date()
        let other = list.first.map { $0.senderId == me?.id ? $0.recipientId : $0.senderId }
        let cleared = other.flatMap { clearedUpTo["u:\($0)"] }
        var sent: [Message] = [], pending: [Message] = []
        for m in list {
            if !m.scheduled, let c = cleared, m.createdAt <= c { continue }
            if let e = m.expiresAt, e <= now { continue }
            if let sentAt = opened["m:\(m.id)"]?.plain?.sentAt, !seen.insert("\(m.senderId)|\(sentAt)").inserted { continue }
            if m.scheduled { pending.append(m) } else { sent.append(m) }
        }
        return inOrder(sent) + inOrder(pending)
    }

    /// Group version of `visible`.
    func visibleGroup(_ list: [GroupMessage]) -> [GroupMessage] {
        var seen = Set<String>()
        let now = Date()
        let cleared = list.first.flatMap { clearedUpTo["g:\($0.groupId)"] }
        var sent: [GroupMessage] = [], pending: [GroupMessage] = []
        for m in list {
            if !m.scheduled, let c = cleared, m.createdAt <= c { continue }
            if let e = m.expiresAt, e <= now { continue }
            if let sentAt = opened["g:\(m.id)"]?.plain?.sentAt, !seen.insert("\(m.senderId ?? "")|\(sentAt)").inserted { continue }
            if m.scheduled { pending.append(m) } else { sent.append(m) }
        }
        return inOrder(sent) + inOrder(pending)
    }

    /// M1: the order shown (Core/MessageOrder.swift) — each message's sealed time once it is open, the server's until
    /// then. `threads` stay stored in the server's order; this runs on every read, so it follows `opened` as it fills.
    private func inOrder(_ list: [Message]) -> [Message] {
        MessageOrder.sorted(list, id: { $0.id }) { m in
            orderKey(opened["m:\(m.id)"]?.plain, scheduled: m.scheduled, deliverAt: m.deliverAt, createdAt: m.createdAt)
        }
    }

    private func inOrder(_ list: [GroupMessage]) -> [GroupMessage] {
        MessageOrder.sorted(list, id: { $0.id }) { m in
            orderKey(opened["g:\(m.id)"]?.plain, scheduled: m.scheduled, deliverAt: m.deliverAt, createdAt: m.createdAt)
        }
    }

    /// One still waiting to be delivered (mine, scheduled) is placed by when it is due.
    private func orderKey(_ plain: Plain?, scheduled: Bool, deliverAt: Date?, createdAt: Date) -> Int64 {
        let server: Date = scheduled ? (deliverAt ?? createdAt) : createdAt
        return MessageOrder.key(sentAt: plain?.sentAt, deliverAt: plain?.deliverAt) { MessageOrder.millis(server) }
    }

    /// M1: a scheduled message seals the time it is due, so it can keep its delivery position (Core/MessageOrder.swift).
    private func withDeliverAt(_ plain: Plain, _ deliverAt: Date?) -> Plain {
        guard let d = deliverAt else { return plain }
        var sealed = plain
        sealed.deliverAt = MessageOrder.millis(d)
        return sealed
    }

    /// One line of text for a message (chat list, notifications): the decrypted text, or what the message is.
    func previewText(_ o: Opened?, kind: String) -> String {
        switch o {
        case nil: return "Message"
        case .noEnvelope?: return "Sent before this phone was set up"
        case .failed?: return "Couldn't open this message"
        case .ok(let p)?:
            let caption = (p.text?.isEmpty == false) ? p.text : nil
            switch kind {
            case "text": return p.text ?? ""
            case "viewonce": return "Photo · view once"
            case "image": return caption.map { "Photo · \($0)" } ?? "Photo"
            case "audio": return "Voice note"
            case "video": return caption.map { "Video · \($0)" } ?? "Video"
            default: return p.name ?? "File"
            }
        }
    }

    /// The name a received file gets on this phone (from inside the sealed message, never from the server).
    func fileName(_ m: Message) -> String? { opened["m:\(m.id)"]?.plain?.name }

    // MARK: - media

    /// A photo in a 1:1 chat: downloaded, hash-checked, decrypted, cached. Nil if it can't be shown.
    func image(for m: Message) async -> UIImage? {
        guard let id = m.attachmentId else { return nil }
        guard let plain = await openNow(m).plain else { return nil }
        // 8.1 (B1): only a picture SEALED as a picture is fetched and kept — a relabelled view-once never is. Checked
        // before the cache too, so nothing kept by an older version is handed out either (`refuseKeep` clears it).
        guard SealedKind.mayShowAsImage(plain, serverKind: m.serverKind) else { refuseKeep(id, plain); return nil }
        // Night 2 (N2-M2): cached under the SEALED file's id — the server's id would let it swap in another photo.
        guard let cid = E2ee.fileCacheId(plain) else { return nil }
        if let img = imageCache.object(forKey: cid as NSString) { return img }
        let a = api
        guard let bytes = try? await attachmentBytes(plain: plain, persist: true, expiresAt: m.expiresAt, fetch: { try await a.attachment(id: id) }),
              let img = ImageTools.downsample(bytes, maxPixel: 1400) else { return nil }
        imageCache.setObject(img, forKey: cid as NSString, cost: bytes.count)
        return img
    }

    /// A photo in a group chat.
    func image(for m: GroupMessage) async -> UIImage? {
        guard let id = m.attachmentId else { return nil }
        guard let plain = await openNow(m).plain else { return nil }
        guard SealedKind.mayShowAsImage(plain, serverKind: m.serverKind) else { refuseKeep(id, plain); return nil } // 8.1, B1
        guard let cid = E2ee.fileCacheId(plain) else { return nil } // Night 2, N2-M2
        if let img = imageCache.object(forKey: cid as NSString) { return img }
        let a = api, gid = m.groupId
        guard let bytes = try? await attachmentBytes(plain: plain, persist: true, expiresAt: m.expiresAt, fetch: { try await a.groupAttachment(id: gid, attachmentId: id) }),
              let img = ImageTools.downsample(bytes, maxPixel: 1400) else { return nil }
        imageCache.setObject(img, forKey: cid as NSString, cost: bytes.count)
        return img
    }

    /// A view-once photo: fetched once, decrypted in memory only, never written anywhere. Throws with the reason if gone.
    func viewOncePhoto(_ m: Message) async throws -> UIImage {
        // 8.1 (B1): never a second time on this phone, even if the server says it is unopened and still has the file
        if keyStore.viewOnceOpened(m.id) { throw ApiError("You've already opened this photo. View-once photos can only be seen once.") }
        guard let id = m.attachmentId else { throw ApiError("This photo is no longer available.") }
        guard let plain = await openNow(m).plain else { throw ApiError("Couldn't open this photo.") }
        let a = api
        let bytes = try await attachmentBytes(plain: plain, persist: false, fetch: { try await a.attachment(id: id) })
        guard let img = ImageTools.downsample(bytes, maxPixel: 1400) else { throw ApiError("This photo couldn't be shown.") }
        return img
    }

    /// A file / voice note / video of a 1:1 chat: downloaded, checked, decrypted into the private cache; its URL.
    func download(_ m: Message) async throws -> URL {
        guard let id = m.attachmentId else { throw ApiError("This file is no longer available.") }
        guard let plain = await openNow(m).plain else { throw ApiError("Couldn't open this file.") }
        // 8.1 (B1): a view-once photo relabelled as a file or video must not reach the disk this way either.
        guard SealedKind.mayKeepFile(plain, serverKind: m.serverKind) else { refuseKeep(id, plain); throw ApiError(Self.notAFile) }
        let a = api
        return try await decryptedFile(plain: plain, expiresAt: m.expiresAt) { try await a.attachment(id: id) }
    }

    /// Same for a group message.
    func download(_ m: GroupMessage) async throws -> URL {
        guard let id = m.attachmentId else { throw ApiError("This file is no longer available.") }
        guard let plain = await openNow(m).plain else { throw ApiError("Couldn't open this file.") }
        guard SealedKind.mayKeepFile(plain, serverKind: m.serverKind) else { refuseKeep(id, plain); throw ApiError(Self.notAFile) } // 8.1, B1
        let a = api, gid = m.groupId
        return try await decryptedFile(plain: plain, expiresAt: m.expiresAt) { try await a.groupAttachment(id: gid, attachmentId: id) }
    }

    /// 8.1 (B1): what a refused download says. Plain words: the person sees it in place of the file.
    static let notAFile = "This message can't be saved on your phone. Hey only keeps files that were sent as files."

    /// 8.1 (B1): an attachment that must not be kept here — a view-once photo the server relabelled. Anything an older
    /// version already kept of it, in memory or on disk, goes now.
    private func refuseKeep(_ attachmentId: String, _ plain: Plain?) {
        forgetCached(attachmentId: attachmentId, plain: plain)
    }

    /// Night 2 (N2-M2): drops every decrypted copy of a file — under its sealed id, and under the server's id, where
    /// versions before night 2 kept it.
    private func forgetCached(attachmentId: String?, plain: Plain?) {
        let ids = [plain.flatMap(E2ee.fileCacheId), attachmentId].compactMap { $0 }
        for id in ids { imageCache.removeObject(forKey: id as NSString) }
        guard !ids.isEmpty else { return }
        Task.detached(priority: .utility) { for id in ids { MediaStore.remove(attachmentId: id) } }
    }

    private func decryptedFile(plain: Plain, expiresAt: Date? = nil, fetch: @escaping () async throws -> Data) async throws -> URL {
        let name = plain.name ?? "file"
        guard let cid = E2ee.fileCacheId(plain) else { throw ApiError("Couldn't open this file.") }
        let u = MediaStore.url(attachmentId: cid, name: name)
        if MediaStore.read(attachmentId: cid, name: name) != nil { MediaStore.noteExpiry(attachmentId: cid, at: expiresAt); return u }
        let bytes = try await attachmentBytes(plain: plain, persist: false, fetch: fetch)
        guard let written = MediaStore.write(bytes, attachmentId: cid, name: name, expiresAt: expiresAt) else { throw ApiError("Couldn't save this file on the phone.") }
        return written
    }

    /// §2.2: the blob must hash to the value inside the sealed message, then it is decrypted with the key from it.
    /// Night 2 (N2-M2): the disk copy is found by the sealed file's id, so a hit is the very file that was sealed.
    /// Night 3 (SEC4): `expiresAt` (a disappearing message's) goes with the disk copy, so it is deleted at that time even
    /// if Hey is closed then — the message then never comes back from the server to be swept (`MediaStore.housekeeping`).
    private func attachmentBytes(plain: Plain, persist: Bool, expiresAt: Date? = nil,
                                 fetch: @escaping () async throws -> Data) async throws -> Data {
        let name = plain.name ?? "file"
        let cid = E2ee.fileCacheId(plain)
        if persist, let cid, let cached = MediaStore.read(attachmentId: cid, name: name) {
            MediaStore.noteExpiry(attachmentId: cid, at: expiresAt)
            return cached
        }
        let blob = try await fetch()
        let bytes = try await Task.detached(priority: .userInitiated) { try E2ee.decryptAttachment(plain: plain, blob: blob) }.value
        if persist, let cid { MediaStore.write(bytes, attachmentId: cid, name: name, expiresAt: expiresAt) }
        return bytes
    }

    /// Someone's profile photo (cached; nil if they have none). Concurrent callers share one download.
    func avatar(userId: String) async -> UIImage? {
        let a = api
        return await cachedAvatar("u:\(userId)") { try await a.avatar(userId: userId) }
    }

    /// A group's photo.
    func groupAvatar(groupId: String) async -> UIImage? {
        let a = api
        return await cachedAvatar("g:\(groupId)") { try await a.groupAvatar(id: groupId) }
    }

    private func cachedAvatar(_ key: String, fetch: @escaping () async throws -> Data) async -> UIImage? {
        if let hit = avatarCache[key] { return hit }
        if let t = avatarTasks[key] { return await t.value.image }
        let epoch = accountEpoch
        let t = Task<(image: UIImage?, final: Bool), Never> {
            do {
                return (ImageTools.downsample(try await fetch(), maxPixel: 400), true)
            } catch {
                return (nil, AvatarMiss.isFinal(error)) // Night 2: offline / 5xx is asked again next time, not "no photo"
            }
        }
        avatarTasks[key] = t
        let out = await t.value
        guard epoch == accountEpoch else { return nil } // the account changed while it downloaded
        avatarTasks[key] = nil
        if out.final { avatarCache[key] = .some(out.image) }
        return out.image
    }

    private func forgetAvatar(_ key: String) {
        avatarCache[key] = nil
        avatarVersion += 1
    }

    // MARK: - end-to-end setup

    /// §4.1 + §4.3 via E2ee; persists a replaced token and reopens the socket with it.
    func ensureDevice() async throws {
        guard let user = me else { return }
        let changed = try await e2ee.ensureDevice(userId: user.id, deviceName: Self.deviceName())
        if changed {
            session.token = api.token
            if isLive || appStarted { liveSocket.restart() }
        }
        if !deviceReady {
            deviceReady = true
            lines = keyStore.lines() // seals in the chat list from the first frame after start
        }
    }

    private static func deviceName() -> String {
        var info = utsname()
        uname(&info)
        let machine = withUnsafeBytes(of: &info.machine) { raw in
            String(decoding: raw.prefix { $0 != 0 }, as: UTF8.self)
        }
        let name = "\(UIDevice.current.model) (\(machine))"
        return String(name.prefix(80))
    }

    // MARK: - sealed lines (§1.3, §6)

    fileprivate func lineSeen(_ userId: String, _ seen: KeyStore.Seen) {
        refreshLine(userId)
        if seen == .changed {
            showToast("⟳ \(contact(userId)?.first ?? "Someone")'s line was re-issued. Verify it again.")
        }
    }

    private func refreshLine(_ userId: String) { lines[userId] = keyStore.line(userId) }

    /// Night 3 (SEC4, S4): messages to `userId` are on hold (their verified line's key changed).
    func lineHeld(_ userId: String) -> Bool { !isSelf(userId) && lines[userId]?.isHeld == true }

    /// Night 3 (SEC4, S4): "Accept new key" — messages to `userId` are sealed to the new key from now on (not sealed).
    func acceptNewKey(_ userId: String) { keyStore.acceptNewKey(userId: userId); refreshLine(userId) }

    /// Fetches `userId`'s keys (and mine) for the lock line, the seal and the line page. Quiet on failure.
    func loadLine(_ userId: String, fresh: Bool = false) {
        guard let my = me?.id else { return }
        Task { [self] in
            do {
                if !deviceReady { try await ensureDevice() }
                lineDevices[userId] = try await e2ee.bundle(userId, fresh: fresh).devices
                if userId != my { lineDevices[my] = try await e2ee.bundle(my, fresh: fresh).devices }
                refreshLine(userId)
            } catch {
                // offline or not allowed: the lock line and line page stay as they were
            }
        }
    }

    /// The line with `userId` is sealed on this phone (codes compared).
    func lineVerified(_ userId: String) -> Bool { !isSelf(userId) && lines[userId]?.verified == true }
    /// Their key changed since the last check: show the "re-issued" pill.
    func lineReissued(_ userId: String) -> Bool { !isSelf(userId) && lines[userId]?.reissued == true }
    /// Dismiss the re-issued pill without verifying.
    func dismissReissued(_ userId: String) { keyStore.clearReissued(userId: userId); refreshLine(userId) }

    /// "PAIR-XXXX-XXXX-XXXX-XXXX" for my line with `userId`, computed here; nil until both keys are known.
    func pairAlias(_ userId: String) -> String? {
        isSelf(userId) ? nil : e2ee.pairAlias(theirPkB64: lines[userId]?.pk)
    }

    /// My verify QR text.
    func myVerifyQr() -> String? { me.flatMap { e2ee.myVerifyQr(userId: $0.id) } }

    /// My invite QR text (with my key).
    func myInviteQr(alias: String) -> String { e2ee.myInviteQr(alias: alias) }

    /// My identity key (base64url).
    func myIdentityPk() -> String? { keyStore.identity().map { HeyCrypto.b64($0.pk) } }

    /// "a1b2 c3d4 …" for a key (base64url).
    func fingerprintShort(_ pkB64: String?) -> String? { E2ee.fingerprintShort(pkB64) }

    /**
     * A verify code for `userId`. The key in it must be the key this phone holds for them; then, if this phone's camera
     * read it in person (`.scannedInPerson`), the line is sealed. Night 2 (N2-H3): an opened link or typed code
     * (`.openedLink`, the default) only says whether the keys agree — it never seals. Anything else is said plainly.
     */
    func verifyScanned(userId: String, text: String, proof: KeyStore.KeyProof = .openedLink) {
        run { [self] in
            let name = contact(userId)?.first ?? "them"
            guard let url = HeyCrypto.parseHeyUrl(text), let pk = url.pk else { showToast("That isn't a Hey verify code."); return }
            if url.type == "verify" && url.userId != userId { showToast("That code belongs to someone else."); return }
            if lines[userId] == nil { _ = try? await e2ee.bundle(userId, fresh: true) }
            refreshLine(userId)
            guard let held = lines[userId]?.pk else { showToast("\(name) hasn't opened the new Hey yet. Try again later."); return }
            if held != HeyCrypto.b64(pk) {
                showToast("The code doesn't match the key this phone holds for \(name). Don't trust this line until it does.")
            } else if proof == .openedLink {
                showToast("That code matches the key this phone holds for \(name). To seal the line, scan \(name)'s code in person.")
            } else if keyStore.markVerified(userId: userId, pk: held, proof: proof) {
                refreshLine(userId)
                showToast("Line sealed. You and \(name) compared codes.")
            }
        }
    }

    /// "What the server sees" for one message: everything it stores and sends for it to this phone (pretty JSON).
    // 8.1 (B1): "kind" here is `serverKind` — what the SERVER holds. It used to be `m.kind`, which since the relabel fix
    // is Hey's own verdict once a message is opened, so this record would have shown the server agreeing with Hey
    // exactly when it didn't.
    func serverView(_ m: Message) -> String {
        var o: [String: JSONValue] = [
            "id": .int(Int64(m.id)), "sender_id": .string(m.senderId), "recipient_id": .string(m.recipientId),
            "kind": .string(m.serverKind), "created_at": .string(HeyTime.iso(m.createdAt)), "text": .null,
        ]
        if let a = m.attachmentId { o["attachment_id"] = .string(a) }
        if m.size > 0 { o["size"] = .int(Int64(m.size)) }
        o["envelope"] = m.envelope.map(Self.envelopeJSON) ?? .null
        return Self.pretty(.object(o))
    }

    /// Group version of `serverView`.
    func serverView(_ m: GroupMessage) -> String {
        var o: [String: JSONValue] = [
            "id": .int(Int64(m.id)), "group_id": .string(m.groupId), "sender_id": m.senderId.map { JSONValue.string($0) } ?? .null,
            "kind": .string(m.serverKind), "created_at": .string(HeyTime.iso(m.createdAt)), "text": m.text.map { JSONValue.string($0) } ?? .null,
        ]
        if let a = m.attachmentId { o["attachment_id"] = .string(a) }
        if m.size > 0 { o["size"] = .int(Int64(m.size)) }
        o["envelope"] = m.envelope.map(Self.envelopeJSON) ?? .null
        return Self.pretty(.object(o))
    }

    /// "What the server holds for this line": the raw record of the last message in the chat, or nil.
    func lastServerView(_ userId: String) -> String? { threads[userId]?.last { !$0.deleted }.map { serverView($0) } }

    private static func envelopeJSON(_ e: Envelope) -> JSONValue {
        .object(["dev": .string(e.dev), "from_dev": .string(e.fromDev), "eph": .string(e.eph),
                 "spk": .int(Int64(e.spk)), "n": .string(e.n), "c": .string(e.c)])
    }

    private static func pretty(_ v: JSONValue) -> String {
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return (try? enc.encode(v)).flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
    }

    // MARK: - linked devices (§4.2)

    /// Reloads my devices.
    func refreshDevices() { run { [self] in devices = try await api.devices() } }

    /// A scanned `hey://link/…`: approve, then certify the browser's key with this phone's identity key.
    func approveLink(code: String) {
        run { [self] in
            try await ensureDevice()
            let out = try await e2ee.approveLink(code: code)
            refreshDevices()
            if out.certified { showToast("\(out.approved.name) is linked") }
            else { showToast("\(out.approved.name) is linked but can't read messages. Reload Hey for web and link it again.") }
        }
    }

    /**
     * After a reinstall the browsers' certs are void: Linked devices offers "Confirm". Night 3 (SEC4, S2): a row in that
     * list comes from the server, and one tap used to certify whatever key it carried — even one filed as this
     * account's own phone. Confirm now needs the browser's QR scanned with the camera (`confirmDeviceScanned`); from the
     * list alone it only says so.
     */
    func confirmDevice(_ d: Device) {
        showToast("Open Hey for web on \(d.name) and scan the QR code it shows to confirm it.")
    }

    /// Night 3 (SEC4, S2): Confirm for `d`, with the QR code read from the browser's screen by the camera.
    func confirmDeviceScanned(_ d: Device, code: String) {
        run { [self] in
            try await ensureDevice()
            guard let pk = d.signPk else { throw ApiError("\(d.name) was linked without keys. Remove it and link it again.") }
            let (_, binding) = LinkRules.split(code)
            guard LinkRules.bindingMatches(binding, expected: LinkRules.keyHash(signPkB64: pk)) else {
                throw ApiError("That QR code isn't from \(d.name), or this Hey for web is too old to confirm. Remove it and link it again.")
            }
            _ = try await e2ee.certify(deviceId: d.id, signPkB64: pk, kind: d.kind)
            refreshDevices()
            showToast("\(d.name) can read new messages")
        }
    }

    /// Signs a device out (confirm first in the UI).
    func revokeDevice(_ d: Device) {
        run { [self] in
            try await api.revokeDevice(id: d.id)
            // Night 3 (SEC4, S5): remembered here, so my own messages skip it even if the server keeps listing it.
            keyStore.recordRevoked(deviceId: d.id, signPk: d.signPk.flatMap(HeyCrypto.unb64).map(HeyCrypto.b64))
            if let my = me?.id { e2ee.bundles.invalidate(my) }
            refreshDevices()
            showToast("\(d.name) signed out")
        }
    }

    // MARK: - groups & communities

    /// Reloads groups and opens their previews.
    func refreshGroups() {
        run { [self] in
            let list = try await api.groups()
            groups = list
            groupsLoaded = true // Night 3 (IU4)
            openAllGroup(list.flatMap { g in [g.lastMessage].compactMap { $0 } + g.groups.compactMap { $0.lastMessage } })
        }
    }

    /// Loads a group's members and details.
    func loadGroup(_ groupId: String) {
        run { [self] in
            let list = try await api.groupMembers(id: groupId)
            groupMembers[groupId] = list
            keyStore.recordShownMembers(groupId, Set(list.map(\.id))) // Night 3, S10: what this phone shows
            let g = try await api.group(id: groupId)
            setGroup(groupId) { $0 = g }
        }
    }

    private func setGroup(_ gid: String, _ change: (inout HeyGroup) -> Void) {
        groups = groups.map { c in
            var x = c
            if x.id == gid { change(&x) } else {
                x.groups = x.groups.map { g in
                    guard g.id == gid else { return g }
                    var y = g
                    change(&y)
                    return y
                }
            }
            return x
        }
    }

    /// Creates a group (or a community, or a group inside community `parentId`).
    func createGroup(name: String, description: String, community: Bool, parentId: String?, members: [String], done: ((HeyGroup) -> Void)? = nil) {
        run { [self] in
            let g = try await api.createGroup(GroupIn(name: name.trimmingCharacters(in: .whitespaces),
                                                       description: description.trimmingCharacters(in: .whitespaces),
                                                       kind: community ? "community" : "group", parentId: parentId, members: members))
            // Night 3 (S10): the people I picked are the members this phone has shown.
            keyStore.recordShownMembers(g.id, Set(members + [me?.id].compactMap { $0 }))
            refreshGroups()
            done?(g)
        }
    }

    /// Renames / re-describes a group.
    func editGroup(_ groupId: String, name: String, description: String) {
        run { [self] in
            _ = try await api.editGroup(id: groupId, GroupPatch(name: name.trimmingCharacters(in: .whitespaces),
                                                                 description: description.trimmingCharacters(in: .whitespaces)))
            refreshGroups()
            loadGroup(groupId)
            showToast("Saved")
        }
    }

    /// Sets the group photo.
    func setGroupPhoto(_ groupId: String, imageData: Data) {
        run { [self] in
            guard let jpeg = ImageTools.jpeg(from: imageData, maxPixel: 900) else { throw ApiError("Couldn't read that photo.") }
            _ = try await api.setGroupAvatar(id: groupId, jpeg: jpeg)
            forgetAvatar("g:\(groupId)")
            refreshGroups()
        }
    }

    /// Adds members.
    func addGroupMembers(_ groupId: String, ids: [String]) {
        run { [self] in
            let list = try await api.addGroupMembers(id: groupId, members: ids)
            groupMembers[groupId] = list
            keyStore.recordShownMembers(groupId, Set(list.map(\.id))) // Night 3, S10
            refreshGroups()
            showToast("Added")
        }
    }

    /// Joins a community group and opens it.
    func joinGroup(_ groupId: String) {
        run { [self] in
            _ = try await api.joinGroup(id: groupId)
            refreshGroups()
            if case .groupChat(let id) = path.last, id == groupId { loadGroupThread(groupId) } else { open(.groupChat(groupId: groupId)) }
        }
    }

    /// Leaves a group (confirm first in the UI).
    func leaveGroup(_ groupId: String) {
        run { [self] in
            try await api.leaveGroup(id: groupId)
            popTo { r in
                switch r {
                case .groupChat, .groupInfo: return false
                default: return true
                }
            }
            refreshGroups()
            showToast("You left the group")
        }
    }

    /// Removes a member (admins).
    func removeGroupMember(_ groupId: String, userId: String) {
        run { [self] in try await api.removeGroupMember(id: groupId, userId: userId); loadGroup(groupId) }
    }

    /// Makes a member admin (admins).
    func makeGroupAdmin(_ groupId: String, userId: String) {
        run { [self] in try await api.makeGroupAdmin(id: groupId, userId: userId); loadGroup(groupId) }
    }

    /// Loads the newest page of a group chat (merged with older pages), marks it read.
    func loadGroupThread(_ groupId: String) {
        run { [self] in
            let page = try await api.groupMessages(id: groupId, limit: Self.pageSize)
            let minId = page.map(\.id).min() ?? Int.max
            let older = (groupThreads[groupId] ?? []).filter { $0.id < minId && !$0.scheduled }
            groupThreads[groupId] = (older + page).sorted(by: Self.byTimeGroup)
            if hasMoreHistory["g:\(groupId)"] == nil { hasMoreHistory["g:\(groupId)"] = page.count >= Self.pageSize }
            markGroupRead(groupId)
            openAllGroup(page)
        }
    }

    /// Loads the page before the oldest loaded group message.
    func loadOlderGroup(_ groupId: String) {
        guard hasMoreHistory["g:\(groupId)"] != false, let oldest = groupThreads[groupId]?.filter({ !$0.scheduled }).map(\.id).min() else { return }
        run { [self] in
            let page = try await api.groupMessages(id: groupId, limit: Self.pageSize, before: oldest)
            hasMoreHistory["g:\(groupId)"] = page.count >= Self.pageSize
            let have = Set((groupThreads[groupId] ?? []).map(\.id))
            groupThreads[groupId] = ((groupThreads[groupId] ?? []) + page.filter { !have.contains($0.id) }).sorted(by: Self.byTimeGroup)
            openAllGroup(page)
        }
    }

    private func markGroupRead(_ groupId: String) {
        guard lookingAtGroup(groupId) else { return } // Night 2, as markRead
        guard let newest = groupThreads[groupId]?.filter({ !$0.scheduled }).map(\.id).max() else { return }
        if (group(groupId)?.unread ?? 0) > 0 { setGroup(groupId) { $0.unread = 0 } }
        guard ReadMark.shouldSend(newest: newest, lastSent: lastMarkedGroup[groupId]) else { return } // Night 2
        lastMarkedGroup[groupId] = newest
        run { [self] in try await api.markGroupRead(id: groupId, upTo: newest) }
    }

    private func addGroupMessage(_ m: GroupMessage) {
        openAllGroup([m])
        if let list = groupThreads[m.groupId] {
            let merged = list.contains { $0.id == m.id } ? list.map { $0.id == m.id ? m : $0 } : list + [m]
            groupThreads[m.groupId] = merged.sorted(by: Self.byTimeGroup)
        }
        if m.scheduled { return } // only my devices see it until it's delivered
        let mine = m.senderId == me?.id
        let bump = (!mine && !lookingAtGroup(m.groupId) && m.kind != "system") ? 1 : 0
        setGroup(m.groupId) { $0.lastMessage = m; $0.unread += bump }
        if lookingAtGroup(m.groupId) && !mine { markGroupRead(m.groupId) }
        if !mine && !lookingAtGroup(m.groupId) && m.kind != "system" && !mutedChats.contains(m.groupId) && !lockedOut("g:\(m.groupId)") {
            let gid = m.groupId
            Task { [self] in
                // Never the text (5.1 §3); nothing at all for /silent.
                if await openNow(m).plain?.silent != true { notifyIncoming(group(gid)?.name ?? "Group", threadId: gid, isGroup: true) }
            }
        }
    }

    /// §3: one envelope per certified device of every current member (mine included), fetched fresh for each send.
    @discardableResult
    private func sendGroupSealed(_ groupId: String, kind: String, attachmentId: String?, plain unsealed: Plain, deliverAt: Date? = nil) async throws -> GroupMessage {
        let plain = ChatContext.group(groupId).sealed(into: withDeliverAt(unsealed, deliverAt)) // Night 2, N2-M3
        try await ensureDevice()
        // Night 2 (N2-M5): sealed only to the members Hey shows — the same list group info shows, fetched now.
        let members = try await api.groupMembers(id: groupId)
        let ids = Set(members.map(\.id))
        groupMembers[groupId] = members
        // Night 3 (SEC4, S10): someone in this answer this phone has never shown for the group — a server can add a
        // reader to ONE answer and nowhere else. Said in the chat (written by this phone, not the server) and this send
        // is held once; the next one goes to them, now that they are on record and announced.
        let newcomers = GroupNewcomers.newcomers(current: ids, lastShown: keyStore.shownMembers(groupId), me: me?.id)
        keyStore.recordShownMembers(groupId, ids)
        if !newcomers.isEmpty {
            let names = members.filter { newcomers.contains($0.id) }.map { $0.name.isEmpty ? "Someone" : $0.name }
            addNotice("g:\(groupId)", GroupNewcomers.notice(names), danger: true)
            throw ApiError(GroupNewcomers.held)
        }
        let (m, heldOut) = try await e2ee.sendGroup(groupId: groupId, kind: kind, attachmentId: attachmentId, plain: plain,
                                                    deliverAt: deliverAt, members: ids)
        // Night 3 (SEC4, S4): members whose verified line has a changed key got nothing.
        for uid in heldOut {
            refreshLine(uid)
            addNotice("g:\(groupId)", KeyHold.groupNotice(members.first { $0.id == uid }?.name ?? "a member"), danger: true)
        }
        opened["g:\(m.id)"] = .ok(plain)
        addGroupMessage(m)
        return m
    }

    /// Delete a group message for everyone (confirm first in the UI).
    func deleteGroupMessage(_ groupId: String, messageId: Int) {
        run { [self] in
            _ = try await api.deleteGroupMessage(id: groupId, messageId: messageId)
            updateGroupMessage(groupId, messageId) { $0.deleted = true; $0.text = nil; $0.envelope = nil; $0.attachmentId = nil }
            opened["g:\(messageId)"] = nil
        }
    }

    private func updateGroupMessage(_ groupId: String, _ messageId: Int, _ change: (inout GroupMessage) -> Void) {
        guard let list = groupThreads[groupId] else { return }
        groupThreads[groupId] = list.map { m in
            guard m.id == messageId else { return m }
            var x = m
            change(&x)
            return x
        }
    }

    // MARK: - calls

    private func personFor(_ userId: String) -> Person? {
        guard let c = contact(userId) else { return nil }
        return Person(id: c.id, name: c.name, username: c.username, headline: c.headline, company: c.company, title: c.title,
                      verified: c.verified, hasAvatar: c.hasAvatar, online: c.online, relation: "connected", requestId: nil)
    }

    /// Starts a call (the call screen then sets up media via the media builder's code).
    func startCall(_ userId: String, video: Bool) {
        run { [self] in
            if activeCall != nil { showToast("You're already in a call"); return }
            var c = try await api.startCall(to: userId, video: video)
            if c.person == nil { c.person = personFor(userId) }
            activeCall = c
            iceServers = (try? await api.iceServers()) ?? []
        }
    }

    /// Answers the ringing call on this phone.
    func answerCall() {
        run { [self] in
            guard let c = activeCall else { return }
            answeringId = c.id
            if let ice = try? await api.iceServers() { iceServers = ice }
            let answered0: Call
            do {
                answered0 = try await api.answerCall(id: c.id)
            } catch {
                // e.g. 409: answered on another device first — this phone must not treat that "answered" as its own.
                if answeringId == c.id { answeringId = nil }
                throw error
            }
            var answered = answered0
            answered.person = c.person
            activeCall = answered
        }
    }

    /// Declines the ringing call.
    func declineCall() {
        guard let c = activeCall else { return }
        endCallLocally()
        run { [self] in
            _ = try? await api.declineCall(id: c.id)
            refreshCalls()
        }
    }

    /// Hangs up.
    func endCall() {
        guard let c = activeCall else { return }
        endCallLocally()
        run { [self] in
            _ = try? await api.endCall(id: c.id)
            refreshCalls()
        }
    }

    /// Sends a WebRTC signal for the active call over the WebSocket.
    func sendSignal(callId: String, signal: String, data: JSONValue) {
        liveSocket.send(.object(["type": .string("signal"), "call_id": .string(callId), "signal": .string(signal), "data": data]))
    }

    private func endCallLocally() {
        guard activeCall != nil else { return }
        activeCall = nil
        answeringId = nil
        onCallEnded?()
    }

    private func onCallEvent(_ event: String, _ call: Call) {
        let current = activeCall
        switch event {
        case "incoming":
            // A call I started on another device (e.g. Hey for web) is not this phone's call.
            if current == nil && !call.incoming { return }
            if current == nil {
                answeringId = nil
                var c = call
                if c.person == nil { c.person = personFor(call.otherId) }
                activeCall = c
                run { [self] in iceServers = try await api.iceServers() }
            } else if current?.id == call.id {
                var c = call
                c.person = current?.person
                activeCall = c
            }
        case "answered":
            guard let current, current.id == call.id else { return }
            if call.incoming && answeringId != call.id {
                // Picked up on another linked device: stop ringing here.
                endCallLocally()
                showToast("Answered on another device")
                refreshCalls()
                return
            }
            var c = call
            c.person = current.person
            activeCall = c
            if !call.incoming { onCallAnswered?(c) }
        case "ended":
            guard let current, current.id == call.id else { return }
            endCallLocally()
            switch call.status {
            case "declined": showToast("Call declined")
            case "missed": showToast(call.incoming ? "Missed call" : "No answer")
            default: showToast("Call ended")
            }
            refreshCalls()
        default: break
        }
    }

    // MARK: - live events

    private func startLive() { liveSocket.start() }

    private func stopLive() {
        liveSocket.stop()
        isLive = false
    }

    private func listenLive() {
        liveListener = Task { [weak self] in
            guard let stream = self?.liveSocket.signals else { return }
            for await signal in stream {
                guard let self else { return }
                self.handleLive(signal)
            }
        }
    }

    private var catchUpTask: Task<Void, Never>?

    /**
     * Night 3 (SEC4, DO5's load test): after a reconnect, the catch-up waits a random moment (`LiveBackoff.catchUpDelay`)
     * and comes in two steps — what is on screen first (conversations, the open chat), the rest a moment later — instead
     * of every phone sending its full refresh in the same second as a restarted server comes back. One at a time.
     */
    private func catchUpAfterReconnect() {
        guard catchUpTask == nil else { return }
        let epoch = accountEpoch
        catchUpTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(LiveBackoff.catchUpDelay(unit: Double.random(in: 0..<1)) * 1e9))
            guard let self, epoch == self.accountEpoch, self.api.token != nil else { self?.catchUpTask = nil; return }
            for (k, v) in self.opened where v == .failed { self.opened[k] = nil }
            self.refreshConversations()
            if let id = self.openChatId { self.loadThread(id) }
            if let id = self.openGroupId { self.loadGroupThread(id) }
            try? await Task.sleep(nanoseconds: 700_000_000)
            guard epoch == self.accountEpoch, self.api.token != nil else { self.catchUpTask = nil; return }
            self.refreshGroups()
            self.refreshRequests()
            self.refreshCalls()
            self.run { [self] in
                if let c = try await self.api.activeCall(), c.active, self.activeCall == nil { self.onCallEvent("incoming", c) }
            }
            try? await Task.sleep(nanoseconds: 700_000_000)
            guard epoch == self.accountEpoch, self.api.token != nil else { self.catchUpTask = nil; return }
            self.run { [self] in self.saveMe(try await self.api.me()) }
            self.refreshSos()
            self.catchUpTask = nil
        }
    }

    private func handleLive(_ signal: LiveSignal) {
        switch signal {
        case .opened(let reconnected):
            isLive = true
            if reconnected { catchUpAfterReconnect() } // catch up on anything missed while offline
        case .closed(let rejected):
            isLive = false
            if rejected { run { [self] in _ = try await api.me() } } // a 401 here signs out
        case .event(let e):
            handle(e)
        }
    }

    private func handle(_ e: LiveEvent) {
        switch e {
        case .message(let m):
            addMessage(m)
            if !m.scheduled, m.senderId != me?.id, !lookingAtChat(m.senderId), !mutedChats.contains(m.senderId), !lockedOut("u:\(m.senderId)") {
                let who = contact(m.senderId)?.name ?? "Someone"
                let tid = m.senderId
                Task { [self] in
                    // Never the text (5.1 §3); nothing at all for /silent.
                    if await openNow(m).plain?.silent != true { notifyIncoming(who, threadId: tid) }
                }
            }
        case .read(let by, let upTo):
            updateMessage(by, where: { $0.recipientId == by && $0.id <= upTo && $0.kind != "viewonce" }) { $0.read = true }
        case .opened(let id, let by):
            updateMessage(by, where: { $0.id == id }) { $0.opened = true; $0.read = true }
        case .deleted(let id, let sender, let recipient):
            let other = sender == me?.id ? recipient : sender
            if threads[other]?.contains(where: { $0.id == id && $0.scheduled }) == true {
                removeMessages(other, ids: [id]) // a cancelled scheduled message (5.1 §7)
                scheduledItems.removeAll { $0.id == id }
                return
            }
            updateMessage(other, where: { $0.id == id }) { $0.deleted = true; $0.envelope = nil; $0.attachmentId = nil }
            opened["m:\(id)"] = nil
        case .flagged(let id, let by, let reason):
            // 7.3 B: the sender's chat gets a RED system row that stays — never only a toast, which can be missed.
            updateMessage(by, where: { $0.id == id }) {
                $0.opened = true; $0.read = true; $0.flag = reason ?? ViewOnceFlag.camera.rawValue
            }
            addNotice("u:\(by)", ViewOnceFlag.senderRow(reason: reason), danger: true)
            if !lookingAtChat(by) {
                showToast(notifyMode == .sender
                          ? "⚠ \(contact(by)?.first ?? "They"): \(ViewOnceFlag.senderRow(reason: reason).lowercased())"
                          : "⚠ \(ViewOnceFlag.senderRow(reason: reason))")
            }
        case .groupMessage(let m):
            addGroupMessage(m)
        case .groupDeleted(let gid, let id):
            if groupThreads[gid]?.contains(where: { $0.id == id && $0.scheduled }) == true {
                removeGroupMessages(gid, ids: [id])
                scheduledItems.removeAll { $0.id == id }
                return
            }
            updateGroupMessage(gid, id) { $0.deleted = true; $0.text = nil; $0.envelope = nil; $0.attachmentId = nil }
            opened["g:\(id)"] = nil
        case .groupsChanged:
            refreshGroups()
            groupMembers.keys.forEach { loadGroup($0) }
        case .devicesChanged:
            refreshDevices()
            if let id = me?.id { e2ee.bundles.invalidate(id) }
        case .typing(let from):
            typing[from] = true
            typingTasks[from]?.cancel()
            typingTasks[from] = Task { [weak self] in
                try? await Task.sleep(nanoseconds: 4_500_000_000)
                if !Task.isCancelled { self?.typing[from] = false }
            }
        case .presence(let user, let isOnline):
            online[user] = isOnline
            if !isOnline { typing[user] = false }
        case .contactsChanged:
            e2ee.bundles.invalidate()
            refreshConversations()
            searchPeople(peopleQuery, debounce: false)
            permissions.keys.forEach { loadPermissions($0) }
            profiles.keys.forEach { loadProfile($0) }
        case .requestsChanged(_, let name):
            refreshRequests()
            searchPeople(peopleQuery, debounce: false)
            if let name { showToast(notifyMode == .sender ? "\(firstName(name)) wants to connect with you" : "New connection request") }
        case .call(let event, let call):
            onCallEvent(event, call)
        case .signal(let callId, _, let signal, let data):
            guard activeCall?.id == callId else { return }
            onCallSignal?(callId, signal, data)
        case .expired(let ids, _):
            let set = Set(ids)
            threads.keys.forEach { removeMessages($0, ids: set) }
            if conversations.contains(where: { $0.lastMessage.map { set.contains($0.id) } ?? false }) { refreshConversations() }
        case .groupExpired(let gid, let ids):
            let set = Set(ids)
            removeGroupMessages(gid, ids: set)
            if let last = group(gid)?.lastMessage, set.contains(last.id) { refreshGroups() }
        case .disappearing(let with, let gid, let seconds, let by):
            if let gid {
                setGroup(gid) { $0.disappearingSeconds = seconds }
                addNotice("g:\(gid)", disappearNotice(by: by, seconds: seconds))
            } else if let with {
                let other = otherOf(with, by: by)
                updateConversation(other) { $0.disappearingSeconds = seconds }
                addNotice("u:\(other)", disappearNotice(by: by, seconds: seconds))
            }
        case .pinned(let with, let gid, let messageId, let by):
            if let gid { setGroup(gid) { $0.pinnedMessageId = messageId } }
            else if let with { updateConversation(otherOf(with, by: by)) { $0.pinnedMessageId = messageId } }
        case .sosWarning(let wipeAt):
            sosWarning = SosWarning(wipeAt: wipeAt ?? sos?.wipeAt)
            refreshSos()
        case .sosWiped:
            onSosWiped()
        case .world(let type, let payload):
            onWorldEvent?(type, payload)
        case .unknown(let type, let payload) where type == "avatar_changed":
            // Day 4 (D4): a connection changed or removed their photo. The old picture stayed cached for the rest of
            // the session (Android drops it on `contacts_changed`); forget it so every avatar fetches the new one.
            if let uid = payload["user_id"]?.string { forgetAvatar("u:\(uid)") }
        case .ping, .pong, .unknown:
            break
        }
    }

    // MARK: - 5.1 helpers

    private func otherOf(_ with: String, by: String?) -> String {
        let my = me?.id
        if with == my, let by, by != my { return by }
        return with
    }

    /// A row between the messages of a chat. `danger` draws it in Hey's red (7.3 B: "Camera detected — your photo was
    /// closed").
    private func addNotice(_ key: String, _ text: String, danger: Bool = false) {
        let now = Date()
        let list = chatNotices[key] ?? []
        if list.contains(where: { $0.text == text && now.timeIntervalSince($0.at) < 15 }) { return } // my change, then the event
        chatNotices[key] = Array((list + [ChatNotice(at: now, text: text, danger: danger)]).suffix(20))
    }

    private func memberFirstName(_ userId: String) -> String? {
        if let c = contact(userId) { return c.first }
        return groupMembers.values.joined().first { $0.id == userId }.map { firstName($0.name) }
    }

    private func disappearNotice(by: String?, seconds: Int) -> String {
        let who: String
        if by == nil { who = "Someone" } else if by == me?.id { who = "You" } else { who = by.flatMap { memberFirstName($0) } ?? "Someone" }
        return seconds > 0 ? "\(who) turned on disappearing messages · \(disappearLabel(seconds))" : "\(who) turned off disappearing messages"
    }

    // MARK: - 5.1 §1 disappearing messages

    /// The chat's disappearing timer in seconds (0 = off).
    func disappearingOf(_ ref: ChatRef) -> Int {
        if let gid = ref.groupId { return group(gid)?.disappearingSeconds ?? 0 }
        if let uid = ref.userId { return conversation(uid)?.disappearingSeconds ?? 0 }
        return 0
    }

    /// Sets the timer. 1:1: either person. Groups: admins only (the server checks too).
    func setDisappearing(_ ref: ChatRef, seconds: Int) {
        run { [self] in
            if let gid = ref.groupId {
                guard group(gid)?.isAdmin == true else { showToast("Only admins can change disappearing messages"); return }
                _ = try await api.editGroup(id: gid, GroupPatch(disappearingSeconds: seconds))
                setGroup(gid) { $0.disappearingSeconds = seconds }
            } else if let uid = ref.userId {
                try await api.setDisappearing(userId: uid, seconds: seconds)
                updateConversation(uid) { $0.disappearingSeconds = seconds }
            } else {
                return
            }
            addNotice(ref.key, disappearNotice(by: me?.id, seconds: seconds))
        }
    }

    /// Drops messages from a chat and every decrypted copy of them on this phone.
    private func removeMessages(_ userId: String, ids: Set<Int>) {
        guard let list = threads[userId] else { return }
        let gone = list.filter { ids.contains($0.id) }
        guard !gone.isEmpty else { return }
        threads[userId] = list.filter { !ids.contains($0.id) }
        gone.forEach { purgeLocal("m:\($0.id)", attachmentId: $0.attachmentId) }
    }

    private func removeGroupMessages(_ groupId: String, ids: Set<Int>) {
        guard let list = groupThreads[groupId] else { return }
        let gone = list.filter { ids.contains($0.id) }
        guard !gone.isEmpty else { return }
        groupThreads[groupId] = list.filter { !ids.contains($0.id) }
        gone.forEach { purgeLocal("g:\($0.id)", attachmentId: $0.attachmentId) }
    }

    private func purgeLocal(_ key: String, attachmentId: String?) {
        let plain = opened[key]?.plain // its sealed file id finds the cached copy (N2-M2)
        opened[key] = nil
        guard attachmentId != nil || plain?.hash != nil else { return }
        forgetCached(attachmentId: attachmentId, plain: plain)
    }

    /// Hides (and forgets) everything past its `expires_at`, to the second.
    private func sweepExpired() {
        let now = Date()
        for uid in Array(threads.keys) {
            let ids = Set((threads[uid] ?? []).filter { ($0.expiresAt.map { $0 <= now }) ?? false }.map(\.id))
            if !ids.isEmpty { removeMessages(uid, ids: ids) }
        }
        for gid in Array(groupThreads.keys) {
            let ids = Set((groupThreads[gid] ?? []).filter { ($0.expiresAt.map { $0 <= now }) ?? false }.map(\.id))
            if !ids.isEmpty { removeGroupMessages(gid, ids: ids) }
        }
        for c in conversations {
            guard let last = c.lastMessage, let e = last.expiresAt, e <= now else { continue }
            purgeLocal("m:\(last.id)", attachmentId: last.attachmentId)
            let replacement = threads[c.contact.id]?.last { !$0.scheduled }
            updateConversation(c.contact.id) { $0.lastMessage = replacement }
        }
        for g in groups + groups.flatMap({ $0.groups }) {
            guard let last = g.lastMessage, let e = last.expiresAt, e <= now else { continue }
            purgeLocal("g:\(last.id)", attachmentId: last.attachmentId)
            let replacement = groupThreads[g.id]?.last { !$0.scheduled }
            setGroup(g.id) { $0.lastMessage = replacement }
        }
    }

    /// Once a second while Hey is on screen: disappearing messages; every 60 s: place locks.
    private func startTicker() {
        guard tickTask == nil else { return }
        tickTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                self.sweepExpired()
                if !self.placeLocks.isEmpty, Date().timeIntervalSince(self.lastPlaceCheck) >= 60 {
                    self.lastPlaceCheck = Date()
                    self.checkPlaces()
                }
                try? await Task.sleep(nanoseconds: 1_000_000_000)
            }
        }
    }

    private func stopTicker() {
        tickTask?.cancel()
        tickTask = nil
        lastPlaceCheck = .distantPast
    }

    // MARK: - 5.1 §2 voice masking

    /// Sets the default voice style (Settings → Privacy → Voice mask).
    func setVoiceMask(_ style: VoiceStyle) {
        voiceStyle = style
        defaults.set(style.rawValue, forKey: PrefKey.voiceMask)
        showToast(style == .off ? "Voice mask off" : "Voice mask: \(style.label)")
    }

    // MARK: - 5.1 §3 private notifications

    /// Hidden (default) or sender name. Never the text.
    func chooseNotifyMode(_ mode: NotifyMode) {
        notifyMode = mode
        defaults.set(mode.rawValue, forKey: PrefKey.notifyMode)
    }

    /// The in-app pop-up for a new message from `name`: "New message" / "3 new messages".
    private func notifyIncoming(_ name: String, threadId: String? = nil, isGroup: Bool = false) {
        burstName = (burstCount == 0 || burstName == name) ? name : nil
        burstIsGroup = isGroup
        burstCount += 1
        burstTask?.cancel()
        burstTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 4_000_000_000)
            guard !Task.isCancelled, let self else { return }
            self.burstCount = 0
            self.burstName = nil
        }
        // In foreground: show a toast. In background (or chat not open): post a local notification with sound.
        if UIApplication.shared.applicationState == .active {
            // Night 2 (IncomingToast, as Android): who it's from only if the setting allows names; none over the list
            // that holds the chat (its row has just changed in front of the person).
            let listShowing = path.isEmpty && tab == (isGroup ? .groups : .chats)
            guard IncomingToast.shown(listShowing: listShowing) else { return }
            let shownName = burstName.map { isGroup ? $0 : firstName($0) }
            showToast(IncomingToast.text(count: burstCount, name: shownName, isGroup: burstIsGroup, showNames: notifyMode == .sender))
        } else {
            PushCenter.shared.postLocalNotification(threadId: threadId)
        }
    }

    // MARK: - 5.1 §4 pins

    /// The pinned message id of a chat.
    func pinnedMessageId(_ ref: ChatRef) -> Int? {
        if let gid = ref.groupId { return group(gid)?.pinnedMessageId }
        if let uid = ref.userId { return conversation(uid)?.pinnedMessageId }
        return nil
    }

    /// Pins a message for both people / the whole group.
    func pinMessage(_ ref: ChatRef, messageId: Int) {
        run { [self] in
            if let gid = ref.groupId {
                try await api.pinGroupMessage(groupId: gid, messageId: messageId)
                setGroup(gid) { $0.pinnedMessageId = messageId }
            } else if let uid = ref.userId {
                try await api.pinMessage(messageId: messageId)
                updateConversation(uid) { $0.pinnedMessageId = messageId }
            }
            showToast("Message pinned")
        }
    }

    /// Removes the pin.
    func unpin(_ ref: ChatRef) {
        run { [self] in
            guard let id = pinnedMessageId(ref) else { showToast("Nothing is pinned in this chat"); return }
            if let gid = ref.groupId {
                try await api.unpinGroupMessage(groupId: gid, messageId: id)
                setGroup(gid) { $0.pinnedMessageId = nil }
            } else if let uid = ref.userId {
                try await api.unpinMessage(messageId: id)
                updateConversation(uid) { $0.pinnedMessageId = nil }
            }
            showToast("Unpinned")
        }
    }

    /// /pin without a reply-to: pins the last message in the chat.
    func pinLast(_ ref: ChatRef) {
        var id: Int?
        if let gid = ref.groupId {
            id = visibleGroup(groupThreads[gid] ?? []).last { !$0.deleted && !$0.scheduled && $0.kind != "system" }?.id
        } else if let uid = ref.userId {
            id = visible(threads[uid] ?? []).last { !$0.deleted && !$0.scheduled }?.id
        }
        if let id { pinMessage(ref, messageId: id) } else { showToast("There's no message to pin yet") }
    }

    // MARK: - 5.1 §5 emergency wipe

    /// Reloads SOS settings (quiet on a server without 5.1).
    func refreshSos() {
        run { [self] in
            let s: Sos
            do { s = try await api.sos() } catch let e as ApiError where !e.isUnauthorized { return }
            sos = s
            sosWarning = (s.afterSeconds > 0 && s.warned) ? SosWarning(wipeAt: s.wipeAt) : nil
        }
    }

    /// Sets the period (confirm the consequence in the UI before turning it on).
    func setSosPeriod(seconds: Int) {
        run { [self] in
            sos = try await api.setSos(afterSeconds: seconds)
            sosWarning = nil
            showToast(seconds > 0 ? "Emergency wipe is on" : "Emergency wipe is off")
        }
    }

    /// "I'm here": resets the clock.
    func sosCheckin() {
        run { [self] in
            sos = try await api.sosCheckin()
            sosWarning = nil
            showToast("Thanks. The emergency wipe clock starts again.")
        }
    }

    /// "Wipe everything now": runs only if `pin` is this phone's app PIN. False = wrong PIN, nothing happened.
    func sosWipeNow(pin: String) -> Bool {
        guard appLock.checkPin(pin) else { return false }
        run { [self] in
            _ = try await api.sosWipeNow()
            onSosWiped()
        }
        return true
    }

    /// Closes "Your emergency wipe ran on …".
    func dismissSosNotice() {
        if let n = sosNotice { defaults.set(HeyTime.iso(n), forKey: PrefKey.sosSeen) }
        sosNotice = nil
    }

    /// "Your emergency wipe ran on 12 Nov 2026."
    func sosNoticeText(_ at: Date?) -> String {
        let d = HeyTime.longDate(at)
        return d.isEmpty ? "Your emergency wipe ran." : "Your emergency wipe ran on \(d)."
    }

    /// The server wiped this account: erase everything here and go back to sign-in.
    private func onSosWiped() {
        guard api.token != nil else { return } // already done (the API answer and the live event both land here)
        wipeLocalData()
        signOut("Your emergency wipe ran. Everything Hey kept on this phone was erased.")
    }

    /**
     * Keys, Keychain items, decrypted media, caches and local settings. The server address, the country code and the
     * app PIN stay (as on Android).
     */
    func wipeLocalData() {
        endCallLocally()
        keyStore.wipe()
        placeStore.wipe()
        placeLocks = [:]; placesInside = [:]
        imageCache.removeAllObjects(); avatarCache = [:]
        MediaStore.wipe()
        SecureClipboard.clearIfOurs() // Night 3
        nonceLedger.clear() // Night 3 (S7): goes with the keys
        for key in defaults.dictionaryRepresentation().keys where !PrefKey.survivesWipe.contains(key) {
            defaults.removeObject(forKey: key)
        }
        pinnedChats = []; mutedChats = []; clearedUpTo = [:]; chatNotices = [:]
        opened = [:]; lines = [:]; lineDevices = [:]; threads = [:]; groupThreads = [:]
        e2ee.bundles.invalidate()
        Task { await e2ee.reset() }
        accountEpoch &+= 1
        deviceReady = false
        voiceStyle = .off; notifyMode = .hidden
        flipEnabled = false; decoyURL = nil; updateFlip()
        scheduledItems = []
    }

    // MARK: - 5.1 §6 flip to hide

    /// Flip to hide on/off.
    func setFlipHide(_ on: Bool) {
        flipEnabled = on
        defaults.set(on, forKey: PrefKey.flipHide)
        updateFlip()
    }

    /// The decoy site (https URL) opened by flip / `/hide`; nil = just lock.
    func setDecoy(url: String?) {
        let clean = url?.trimmingCharacters(in: .whitespacesAndNewlines)
        decoyURL = (clean?.isEmpty ?? true) ? nil : clean
        defaults.set(decoyURL, forKey: PrefKey.decoyUrl)
    }

    /// Phone has the motion sensor flip needs.
    var flipAvailable: Bool { flip.available }

    private func updateFlip() {
        if resumed && flipEnabled && stage == .app { flip.start() } else { flip.stop() }
    }

    /// Day 4 (parity with Android's onFlipDown): the phone was turned face down. Not during a call (ringing or
    /// connected): laying the phone face down is how people take a call on speaker, and hiding then would lock the
    /// screen over the call controls. `/hide` typed in a chat still hides at any time.
    private func onFlipDown() {
        guard FlipRule.hides(inCall: activeCall != nil) else { return }
        hideNow()
    }

    /// /hide and flip: lock Hey (PIN needed to come back) and open the decoy site if one is set.
    func hideNow() {
        if appLock.hasPin { locked = true }
        if let s = decoyURL, let u = URL(string: s.hasPrefix("http") ? s : "https://\(s)") {
            UIApplication.shared.open(u)
        }
    }

    // MARK: - 5.1 §7 scheduled messages

    /// Encrypts `text` now (for the devices active now) and asks the server to deliver it at `at` (1 min … 7 days).
    func scheduleText(_ ref: ChatRef, text: String, at: Date) {
        let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if value.isEmpty { showToast("Write the message first"); return }
        let now = Date()
        if at < now.addingTimeInterval(55) { showToast("Pick a time at least a minute from now"); return }
        if at > now.addingTimeInterval(7 * 86_400 + 60) { showToast("You can schedule up to 7 days ahead"); return }
        let plain = textPlain(value, silent: false)
        run { [self] in
            if let gid = ref.groupId { try await sendGroupSealed(gid, kind: "text", attachmentId: nil, plain: plain, deliverAt: at) }
            else if let uid = ref.userId { try await sendSealed(uid, kind: "text", attachmentId: nil, plain: plain, deliverAt: at) }
            showToast("Scheduled · \(HeyTime.scheduleLabel(at))")
            if !scheduledItems.isEmpty { refreshScheduled() }
        }
    }

    /// Delivers a scheduled message now.
    func sendScheduledNow(_ ref: ChatRef, messageId: Int) {
        run { [self] in
            if let gid = ref.groupId {
                _ = try await api.sendGroupNow(groupId: gid, messageId: messageId)
                loadGroupThread(gid)
            } else if let uid = ref.userId {
                _ = try await api.sendNow(messageId: messageId)
                loadThread(uid)
                refreshConversations()
            }
            scheduledItems.removeAll { $0.id == messageId }
            showToast("Sent")
        }
    }

    /// Cancels a scheduled message.
    func cancelScheduled(_ ref: ChatRef, messageId: Int) {
        run { [self] in
            if let gid = ref.groupId {
                try await api.cancelGroupScheduled(groupId: gid, messageId: messageId)
                removeGroupMessages(gid, ids: [messageId])
            } else if let uid = ref.userId {
                try await api.cancelScheduled(messageId: messageId)
                removeMessages(uid, ids: [messageId])
            }
            scheduledItems.removeAll { $0.id == messageId }
            showToast("Scheduled message cancelled")
        }
    }

    /// Settings → Scheduled: my pending messages in every chat, decrypted here for the preview.
    func refreshScheduled() {
        run { [self] in
            guard let my = me?.id else { return }
            let epoch = accountEpoch
            var items: [ScheduledItem] = []
            for o in try await api.scheduled() {
                // sealed by me: the copy for this phone opens with my own keys
                let key = (o.groupId != nil ? "g:" : "m:") + "\(o.id)"
                var plain = opened[key]
                if plain == nil {
                    // Night 2 (V4): the same chat-context check as every other open — this result is cached in `opened`.
                    let filed: ChatContext = o.groupId.map { .group($0) } ?? .direct(recipientId: o.to ?? "")
                    let raw = await e2ee.open(o.envelope, senderId: my)
                    let p: Opened = !isReplay(raw, o.envelope, messageKey: key)
                        && inContext(raw, filed: filed, fromDevice: o.envelope?.fromDev) ? raw : .failed
                    guard epoch == accountEpoch else { return }
                    opened[key] = p
                    plain = p
                }
                let preview = previewText(plain, kind: o.kind)
                if o.chat == "group", let gid = o.groupId {
                    items.append(ScheduledItem(ref: .group(gid), id: o.id, deliverAt: o.deliverAt, chatName: group(gid)?.name ?? "Group", preview: preview))
                } else if let to = o.to {
                    let name = isSelf(to) ? "You" : (contact(to)?.name ?? "Contact")
                    items.append(ScheduledItem(ref: .user(to), id: o.id, deliverAt: o.deliverAt, chatName: name, preview: preview))
                }
            }
            scheduledItems = items.sorted { ($0.deliverAt ?? .distantFuture) < ($1.deliverAt ?? .distantFuture) }
            scheduledLoaded = true
        }
    }

    // MARK: - 5.1 §8 location lock

    /// True when chat `key` is locked to a place and the phone isn't there (or its location is unknown).
    func lockedOut(_ key: String) -> Bool { placeLocks[key] != nil && placesInside[key] != true }

    /// Checks where the phone is against every lock.
    func checkPlaces() {
        guard !placeLocks.isEmpty, !placeChecking else { return }
        placeChecking = true
        Task { [self] in
            let loc = await locator.current()
            placeChecking = false
            for (k, l) in placeLocks {
                placesInside[k] = loc.map { l.contains(lat: $0.coordinate.latitude, lon: $0.coordinate.longitude) } ?? false
            }
        }
    }

    /// Locks a chat to where the phone is now (radius 100 / 500 / 2000 m). Stored only on this phone.
    func lockToHere(_ ref: ChatRef, radiusM: Int) {
        Task { [self] in
            guard await locator.requestPermission() else { showToast("Allow location to lock this chat to a place"); return }
            placeChecking = true
            let loc = await locator.current(maxAge: 30)
            placeChecking = false
            guard let loc else { showToast("Couldn't find where you are. Turn on location and try again."); return }
            var all = placeLocks
            all[ref.key] = PlaceLock(lat: loc.coordinate.latitude, lon: loc.coordinate.longitude, radiusM: radiusM)
            guard placeStore.save(all) else { showToast("Couldn't save the lock on this phone"); return }
            placeLocks = all
            placesInside[ref.key] = true
            showToast("Locked to this place · \(radiusLabel(radiusM))")
        }
    }

    /// Removes a place lock — only from inside the circle.
    func removePlaceLock(_ ref: ChatRef) {
        guard let lock = placeLocks[ref.key] else { return }
        Task { [self] in
            placeChecking = true
            let loc = await locator.current(maxAge: 30)
            placeChecking = false
            let inside = loc.map { lock.contains(lat: $0.coordinate.latitude, lon: $0.coordinate.longitude) } ?? false
            placesInside[ref.key] = inside
            guard inside else { showToast("You can remove this lock only at the place you chose."); return }
            var all = placeLocks
            all[ref.key] = nil
            // 8.0 bug fix: the result was ignored, so a Keychain that refused left the lock removed on screen and
            // back again at the next start.
            guard placeStore.save(all) else { showToast("Couldn't remove the lock on this phone. Try again."); return }
            placeLocks = all
            placesInside[ref.key] = nil
            showToast("Location lock removed")
        }
    }

    // MARK: - 5.1 §9 link check

    /// "Reveal real destination": the user's own server follows the redirects (the sheet says so).
    func resolveLink(_ url: String) async throws -> LinkResolveOut { try await api.resolveLink(url: url) }

    // MARK: - /clear (this phone only)

    /// True when `createdAt` falls before what /clear hid in chat `key`.
    func clearedBefore(_ key: String, _ createdAt: Date) -> Bool { clearedUpTo[key].map { createdAt <= $0 } ?? false }

    /// Clears a chat on this phone only (decrypted copies deleted, messages hidden).
    func clearChat(_ ref: ChatRef) {
        var upTo: Date?
        if let gid = ref.groupId {
            let list = (groupThreads[gid] ?? []).filter { !$0.scheduled }
            list.forEach { purgeLocal("g:\($0.id)", attachmentId: $0.attachmentId) }
            upTo = (list.map(\.createdAt) + [group(gid)?.lastMessage?.createdAt].compactMap { $0 }).max()
        } else if let uid = ref.userId {
            let list = (threads[uid] ?? []).filter { !$0.scheduled }
            list.forEach { purgeLocal("m:\($0.id)", attachmentId: $0.attachmentId) }
            upTo = (list.map(\.createdAt) + [conversation(uid)?.lastMessage?.createdAt].compactMap { $0 }).max()
        }
        guard let upTo else { showToast("This chat is already empty"); return }
        clearedUpTo[ref.key] = max(upTo, clearedUpTo[ref.key] ?? .distantPast)
        defaults.set(clearedUpTo.mapValues { $0.timeIntervalSince1970 }, forKey: PrefKey.cleared)
        chatNotices[ref.key] = nil
        showToast("Chat cleared on this phone")
    }

    // MARK: - server address (Settings)

    /// Settings → Server → Change: points this phone at a new address of the SAME server (the tunnel address changes
    /// each time the laptop starts it). Checks `/api/health`, keeps the session, reconnects.
    func changeServer(_ input: String) {
        let address = Api.cleanAddress(input)
        guard !address.isEmpty else { showToast("Enter the server address shown on the laptop."); return }
        if let problem = Api.insecureAddressProblem(address) { showToast(problem); return } // Night 3 (SEC4)
        run { [self] in
            // Night 3 (SEC4): checked first, without the session token; only a Hey server gets it, from here on.
            _ = try await api.health(at: address)
            api.base = address
            server = address
            defaults.set(address, forKey: PrefKey.server)
            liveSocket.restart()
            refreshAll()
            showToast("Server address updated")
        }
    }

    // MARK: - helpers

    /// Runs an action; ApiError → toast (401 while signed in → sign out), other errors → toast.
    @discardableResult
    func run(_ body: @escaping @MainActor () async throws -> Void) -> Task<Void, Never> {
        Task { @MainActor [weak self] in
            do {
                try await body()
            } catch is CancellationError {
                // cancelled (e.g. a newer search): nothing to say
            } catch let e as ApiError {
                guard let self else { return }
                if e.code == 403 && e.message.contains("suspended") && self.stage == .app {
                    self.signOut(e.message)
                    self.suspended = true
                } else if e.isUnauthorized && self.isSignedInStage { self.signOut("Your session ended. Sign in again.") }
                else { self.showToast(e.message) }
            } catch {
                self?.showToast("Something went wrong: \(error.localizedDescription)")
            }
        }
    }

    /**
     * Night 2: keeps Hey running while `body` finishes after the person leaves the app. A send (sealing, the upload of
     * a photo or a 60 MB file, the message itself) used to be cut off when iOS suspended Hey a few seconds after it
     * went to the background — the text or file was lost, with a toast nobody saw. iOS grants the extra time it can
     * (usually about 30 s); the task is always ended, on success, on failure and when that time runs out.
     */
    func withBackgroundTime<T>(_ name: String, _ body: () async throws -> T) async rethrows -> T {
        let task = BackgroundTask()
        task.id = UIApplication.shared.beginBackgroundTask(withName: name) {
            // Time is up: let iOS suspend Hey (the request then fails and is reported when Hey is back).
            // iOS calls this on the main thread and needs the task ended before it returns.
            MainActor.assumeIsolated { task.end() }
        }
        defer { task.end() }
        return try await body()
    }

    /// Past the code step (a token was issued): a 401 now means the session ended.
    private var isSignedInStage: Bool { ![.server, .welcome, .phone, .verify].contains(stage) }

    /// Shows a toast for 2.8 s.
    func showToast(_ text: String) {
        toast = text
        toastTask?.cancel()
        toastTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 2_800_000_000)
            if !Task.isCancelled { self?.toast = nil }
        }
    }
}
