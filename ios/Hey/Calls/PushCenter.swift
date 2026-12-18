import Combine
import PushKit
import UIKit
import UserNotifications

/**
 * Push for Hey (server: `POST|DELETE /api/push/register`, `GET /api/push/threads`):
 * - APNs device token (generic "New message" alerts with no content — the server never has the text) and the PushKit
 *   VoIP token (incoming calls), registered once this phone's keys are registered (`deviceReady`), again when either
 *   token or the session token changes, and removed on sign-out;
 * - every VoIP push is reported to CallKit at once (Apple ends apps that don't), including `{"call_id","ended":true}`
 *   pushes, which are reported and ended immediately;
 * - notification permission: 8.1, explained first (`NotificationPrimer`, offered by `offerPrimerIfDue`), and iOS is
 *   asked only from its "Turn on notifications"; iOS's own `authorizationStatus` is the record of whether it was asked;
 * - a tapped notification opens its chat (`thread-id` → `GET /api/push/threads`);
 * - the app icon badge (chats with unread messages, as the server counts) is kept current while Hey is open.
 */
@MainActor
final class PushCenter: NSObject {
    static let shared = PushCenter()

    private var registry: PKPushRegistry?
    private var apnsToken: String?
    private var voipToken: String?
    private weak var model: AppModel?
    private var bag = Set<AnyCancellable>()
    private var registered: (key: String, base: String, bearer: String)?
    private var registering = false
    private var lastAttempt = Date.distantPast
    private var pendingThread: String?
    private var lastBadge = -1
    /// 8.1: the explanation has been offered this launch (`offerPrimerIfDue`), or iOS is asking right now.
    private var primerOffered = false
    private var asking = false

    /// Before 8.1: set BEFORE the system dialog, so a dialog that never appeared was never asked again. Now unused —
    /// `authorizationStatus` is the record — and removed at launch so it cannot mislead anyone reading the defaults.
    private static let legacyAskedKey = "hey.pushAsked"

    /// From `application(_:didFinishLaunchingWithOptions:)`: PushKit, the notification delegate, the APNs token.
    func start() {
        guard registry == nil else { return }
        _ = CallKitBridge.shared // the CXProvider must exist before the first VoIP push is handled
        let r = PKPushRegistry(queue: .main)
        r.delegate = self
        r.desiredPushTypes = [.voIP]
        registry = r
        UNUserNotificationCenter.current().delegate = self
        UIApplication.shared.registerForRemoteNotifications()
    }

    /// From `CallCoordinator.attach`.
    func attach(_ model: AppModel) {
        guard self.model == nil else { return }
        self.model = model
        model.objectWillChange
            .debounce(for: .milliseconds(400), scheduler: RunLoop.main)
            .sink { [weak self] _ in self?.refresh() }
            .store(in: &bag)
        NotificationCenter.default.publisher(for: UIApplication.didBecomeActiveNotification)
            .sink { [weak self] _ in self?.lastBadge = -1; self?.refresh() }
            .store(in: &bag)
        // 8.1: the answers from NotificationPrimer (presented by RootView, which cannot call in here directly)
        NotificationCenter.default.publisher(for: .heyPushPrimerAllow)
            .sink { [weak self] _ in self?.askNow() }
            .store(in: &bag)
        NotificationCenter.default.publisher(for: .heyPushPrimerLater)
            .sink { _ in
                let d = UserDefaults.standard
                d.set(d.integer(forKey: PushPrimer.laterCountKey) + 1, forKey: PushPrimer.laterCountKey)
                d.set(Date(), forKey: PushPrimer.laterAtKey)
            }
            .store(in: &bag)
        UserDefaults.standard.removeObject(forKey: Self.legacyAskedKey)
    }

    // MARK: tokens

    func apnsTokenChanged(_ hex: String) {
        apnsToken = hex
        refresh()
    }

    fileprivate func voipTokenChanged(_ hex: String?) {
        voipToken = hex
        refresh()
    }

    /// APNs sandbox: Debug builds, or a development provisioning profile (TestFlight / App Store builds have none).
    static var sandbox: Bool {
        #if DEBUG
        return true
        #else
        return apsEnvironment() == "development"
        #endif
    }

    private static func apsEnvironment() -> String? {
        guard let url = Bundle.main.url(forResource: "embedded", withExtension: "mobileprovision"),
              let data = try? Data(contentsOf: url),
              let text = String(data: data, encoding: .isoLatin1),
              let start = text.range(of: "<?xml"),
              let end = text.range(of: "</plist>") else { return nil }
        let xml = Data(text[start.lowerBound..<end.upperBound].utf8)
        guard let plist = try? PropertyListSerialization.propertyList(from: xml, format: nil) as? [String: Any],
              let ent = plist["Entitlements"] as? [String: Any] else { return nil }
        return ent["aps-environment"] as? String
    }

    // MARK: state

    private func refresh() {
        guard let model else { return }
        let signedIn = model.stage == .app && model.api.token != nil && model.me != nil
        if !signedIn {
            if let r = registered {
                registered = nil
                Self.deleteRegistration(base: r.base, bearer: r.bearer) // best effort; prefer `await model.unregisterPush()`
            }
            lastBadge = -1
            return
        }
        if model.deviceReady { registerIfNeeded(model) }
        if !model.needsPinSetup && !model.locked {
            offerPrimerIfDue()
            if let t = pendingThread {
                pendingThread = nil
                model.openFromNotification(threadId: t)
            }
        }
        updateBadge(model)
    }

    private func registerIfNeeded(_ model: AppModel) {
        guard let apns = apnsToken, let bearer = model.api.token, !registering else { return }
        let key = "\(apns)|\(voipToken ?? "")|\(bearer)|\(model.api.base)"
        guard registered?.key != key, Date().timeIntervalSince(lastAttempt) > 30 else { return }
        registering = true
        lastAttempt = Date()
        let api = model.api
        let body = PushRegisterIn(platform: "ios", token: apns, voipToken: voipToken, sandbox: Self.sandbox)
        Task {
            defer { registering = false }
            do {
                try await api.callIgnore("POST", "/api/push/register", body)
                registered = (key, api.base, bearer)
            } catch {
                // offline, or a server without push: tried again later
            }
        }
    }

    /// Removes this phone's push registration now (before signing out, while the session still works).
    func unregisterNow() async {
        guard let model, registered != nil || apnsToken != nil else { return }
        registered = nil
        try? await model.api.deleteIgnore("/api/push/register")
    }

    private static func deleteRegistration(base: String, bearer: String) {
        guard let url = URL(string: base + "/api/push/register") else { return }
        var r = URLRequest(url: url)
        r.httpMethod = "DELETE"
        r.setValue("Bearer \(bearer)", forHTTPHeaderField: "Authorization")
        URLSession(configuration: .ephemeral).dataTask(with: r).resume()
    }

    /**
     * 8.1 — notifications are never asked for cold. Once per launch, a moment after the person lands in the app: if iOS
     * has never had an answer (`.notDetermined`) and `PushPrimer.shouldOffer` agrees, RootView is told to show
     * `NotificationPrimer`. iOS is asked only from its "Turn on notifications" (`askNow`).
     */
    private func offerPrimerIfDue() {
        guard !primerOffered, !asking else { return }
        primerOffered = true
        Task {
            let settings = await UNUserNotificationCenter.current().notificationSettings()
            let d = UserDefaults.standard
            let due = PushPrimer.shouldOffer(undetermined: settings.authorizationStatus == .notDetermined,
                                             laterCount: d.integer(forKey: PushPrimer.laterCountKey),
                                             lastLaterAt: d.object(forKey: PushPrimer.laterAtKey) as? Date,
                                             now: Date())
            guard due else { return }
            try? await Task.sleep(nanoseconds: 1_000_000_000) // let the first screen settle before a sheet comes up
            NotificationCenter.default.post(name: .heyPushPrimerDue, object: nil)
        }
    }

    /**
     * 8.1 — the system dialog, after the person chose "Turn on notifications". Nothing is recorded as "asked" here:
     * iOS changes `authorizationStatus` only once the dialog has actually been answered, so if it never appeared
     * (or `requestAuthorization` failed) the status stays `.notDetermined` and the explanation is offered again on the
     * next launch.
     */
    private func askNow() {
        guard !asking else { return }
        asking = true
        Task {
            defer { asking = false }
            let ok = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])) ?? false
            if ok { UIApplication.shared.registerForRemoteNotifications() }
        }
    }

    private func updateBadge(_ model: AppModel) {
        guard UIApplication.shared.applicationState == .active else { return }
        let chats = model.conversations.filter { $0.unread > 0 }.count
        let groups = model.groups.reduce(0) { sum, g in sum + (g.unread > 0 ? 1 : 0) + g.groups.filter { $0.unread > 0 }.count }
        let n = chats + groups
        guard n != lastBadge else { return }
        lastBadge = n
        if #available(iOS 17.0, *) {
            UNUserNotificationCenter.current().setBadgeCount(n) { _ in }
        } else {
            UIApplication.shared.applicationIconBadgeNumber = n
        }
    }

    fileprivate func openThread(_ threadId: String) {
        guard !threadId.isEmpty else { return }
        pendingThread = threadId
        refresh()
    }

    /// Posts a local notification with sound when a message arrives via WebSocket while the app is in the background
    /// (or the chat is not open). Never includes message content (5.1 section 3: privacy). Tapping opens the chat.
    func postLocalNotification(threadId: String?) {
        let content = UNMutableNotificationContent()
        content.title = "Hey"
        content.body = "New message"
        content.sound = .default
        if let threadId { content.threadIdentifier = threadId }
        let request = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(request)
    }
}

/// `POST /api/push/register` body (snake_case by Api.encoder; nil `voip_token` is left out).
struct PushRegisterIn: Encodable {
    var platform: String
    var token: String
    var voipToken: String?
    var sandbox: Bool
}

extension PushCenter: PKPushRegistryDelegate {
    nonisolated func pushRegistry(_ registry: PKPushRegistry, didUpdate pushCredentials: PKPushCredentials, for type: PKPushType) {
        let hex = pushCredentials.token.map { String(format: "%02x", $0) }.joined()
        Task { @MainActor in PushCenter.shared.voipTokenChanged(hex) }
    }

    nonisolated func pushRegistry(_ registry: PKPushRegistry, didInvalidatePushTokenFor type: PKPushType) {
        Task { @MainActor in PushCenter.shared.voipTokenChanged(nil) }
    }

    /// Reports to CallKit synchronously, every time (Apple's rule since iOS 13).
    nonisolated func pushRegistry(_ registry: PKPushRegistry, didReceiveIncomingPushWith payload: PKPushPayload,
                                  for type: PKPushType, completion: @escaping () -> Void) {
        let p = payload.dictionaryPayload
        let callId = (p["call_id"] as? String) ?? UUID().uuidString
        let ended = (p["ended"] as? Bool) ?? ((p["ended"] as? NSNumber)?.boolValue ?? false)
        let name = p["name"] as? String
        let video = (p["kind"] as? String) == "video"
        let bridge = CallKitBridge.shared
        bridge.reportIncoming(callId: callId, name: name, video: video) { _ in
            if ended { bridge.reportEnded(callId: callId, reason: .remoteEnded) }
            completion()
        }
        Task { @MainActor in
            if ended { CallCoordinator.shared.pushedEnded(callId) } else { CallCoordinator.shared.pushedCall(callId) }
        }
    }
}

extension PushCenter: UNUserNotificationCenterDelegate {
    /// In the foreground Hey shows its own private toasts: no system banner.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                            withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([])
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                            withCompletionHandler completionHandler: @escaping () -> Void) {
        let thread = response.notification.request.content.threadIdentifier
        Task { @MainActor in PushCenter.shared.openThread(thread) }
        completionHandler()
    }
}

/// The UIKit app delegate (installed with `@UIApplicationDelegateAdaptor` in HeyApp): push and VoIP setup at launch.
final class HeyAppDelegate: NSObject, UIApplicationDelegate {
    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        PushCenter.shared.start()
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        PushCenter.shared.apnsTokenChanged(deviceToken.map { String(format: "%02x", $0) }.joined())
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        // Simulator / no push entitlement: messages still arrive over the socket while Hey is open.
    }
}

extension AppModel {
    /// Removes this phone's push registration. Await it right before `signOut()` (the session must still be valid).
    func unregisterPush() async {
        await PushCenter.shared.unregisterNow()
    }

    /// Opens the chat a tapped notification belongs to (`thread-id` → `GET /api/push/threads`).
    func openFromNotification(threadId: String) {
        guard !threadId.isEmpty else { return }
        run { [self] in
            // Raw JSON: thread ids are dictionary keys, which Api.decoder's snake_case conversion would rewrite.
            let data = try await api.bytes("/api/push/threads")
            guard let root = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let threads = root["threads"] as? [String: Any],
                  let t = threads[threadId] as? [String: Any] else { return }
            if (t["chat"] as? String) == "group", let gid = t["group_id"] as? String {
                path = []
                tab = .groups
                open(.groupChat(groupId: gid))
            } else if let uid = t["with"] as? String {
                path = []
                tab = .chats
                open(.chat(userId: uid))
            }
        }
    }
}
