import Foundation

/// One server → client event on `/api/ws` (WEB-API.md "Live events", FEATURES-5.1.md), decoded by `type`.
enum LiveEvent {
    /// A 1:1 message (new, or an update with the same id, e.g. a delivered scheduled one). Carries this device's envelope.
    case message(Message)
    /// A group message (same rules).
    case groupMessage(GroupMessage)
    /// `by` read my messages up to `upTo`.
    case read(by: String, upTo: Int)
    /// `by` opened my view-once message `id`.
    case opened(id: Int, by: String)
    /// A 1:1 message was deleted for everyone (or my scheduled one cancelled).
    case deleted(id: Int, senderId: String, recipientId: String)
    /// A camera was pointed at my view-once photo `id`.
    case flagged(id: Int, by: String, reason: String?)
    /// `from` is typing to me.
    case typing(from: String)
    /// Someone came online / went offline.
    case presence(user: String, online: Bool)
    /// Connections changed (accept, remove, block, a contact's profile, an SOS wipe).
    case contactsChanged
    /// Requests changed; `name` is set when someone new asked to connect.
    case requestsChanged(from: String?, name: String?)
    /// Groups / members changed.
    case groupsChanged
    /// A group message was deleted (or my scheduled one cancelled).
    case groupDeleted(groupId: String, id: Int)
    /// My devices changed (linked, certified, removed).
    case devicesChanged
    /// A call: `event` = incoming | answered | ended.
    case call(event: String, call: Call)
    /// WebRTC signalling relayed by the server: `signal` = offer | answer | ice.
    case signal(callId: String, from: String?, signal: String, data: JSONValue?)
    /// 5.1 §1: a chat's disappearing timer changed (`with` for 1:1, `groupId` for groups).
    case disappearing(with: String?, groupId: String?, seconds: Int, by: String?)
    /// 5.1 §1: 1:1 messages expired.
    case expired(ids: [Int], with: String?)
    /// 5.1 §1: group messages expired.
    case groupExpired(groupId: String, ids: [Int])
    /// 5.1 §4: the pin changed (`messageId` nil = unpinned).
    case pinned(with: String?, groupId: String?, messageId: Int?, by: String?)
    /// 5.1 §5: the emergency wipe runs at `wipeAt` unless I check in.
    case sosWarning(wipeAt: Date?)
    /// 5.1 §5: the server wiped this account.
    case sosWiped
    /// Keep-alive from the server.
    case ping
    /// Answer to a client ping.
    case pong
    /// Fun Room events (`world_update`, `world_snapshot`, `world_leave`): passed through raw (Android ignores them).
    case world(type: String, payload: JSONValue)
    /// Anything newer than this app.
    case unknown(type: String, payload: JSONValue)

    /// Decodes one text frame. Nil if it isn't a JSON object with a known shape.
    static func parse(_ data: Data) -> LiveEvent? {
        // A plain decoder: the API decoder's snake_case strategy would also rewrite these dictionary keys.
        guard let v = try? JSONDecoder().decode(JSONValue.self, from: data), let type = v["type"]?.string else { return nil }
        func str(_ k: String) -> String? { v[k]?.string }
        func int(_ k: String) -> Int? { v[k]?.int }
        func ids(_ k: String) -> [Int] { v[k]?.array?.compactMap { $0.int } ?? [] }
        switch type {
        case "message":
            guard let m = try? v["message"]?.decode(Message.self) else { return nil }
            return .message(m)
        case "group_message":
            guard let m = try? v["message"]?.decode(GroupMessage.self) else { return nil }
            return .groupMessage(m)
        case "read":
            guard let by = str("by"), let upTo = int("up_to") else { return nil }
            return .read(by: by, upTo: upTo)
        case "opened":
            guard let id = int("id"), let by = str("by") else { return nil }
            return .opened(id: id, by: by)
        case "deleted":
            guard let id = int("id"), let s = str("sender_id"), let r = str("recipient_id") else { return nil }
            return .deleted(id: id, senderId: s, recipientId: r)
        case "flagged":
            guard let id = int("id"), let by = str("by") else { return nil }
            return .flagged(id: id, by: by, reason: str("reason"))
        case "typing":
            guard let from = str("from") else { return nil }
            return .typing(from: from)
        case "presence":
            guard let user = str("user") else { return nil }
            return .presence(user: user, online: v["online"]?.bool ?? false)
        case "contacts_changed": return .contactsChanged
        case "requests_changed": return .requestsChanged(from: str("from"), name: str("name"))
        case "groups_changed": return .groupsChanged
        case "group_deleted":
            guard let gid = str("group_id"), let id = int("id") else { return nil }
            return .groupDeleted(groupId: gid, id: id)
        case "devices_changed": return .devicesChanged
        case "call":
            guard let ev = str("event"), let c = try? v["call"]?.decode(Call.self) else { return nil }
            return .call(event: ev, call: c)
        case "signal":
            guard let callId = str("call_id"), let signal = str("signal") else { return nil }
            return .signal(callId: callId, from: str("from"), signal: signal, data: v["data"])
        case "disappearing":
            return .disappearing(with: str("with"), groupId: str("group_id"), seconds: int("seconds") ?? 0, by: str("by"))
        case "expired":
            return .expired(ids: ids("ids"), with: str("with"))
        case "group_expired":
            guard let gid = str("group_id") else { return nil }
            return .groupExpired(groupId: gid, ids: ids("ids"))
        case "pinned":
            return .pinned(with: str("with"), groupId: str("group_id"), messageId: int("message_id"), by: str("by"))
        case "sos_warning":
            return .sosWarning(wipeAt: HeyTime.parse(str("wipe_at")))
        case "sos_wiped": return .sosWiped
        case "ping": return .ping
        case "pong": return .pong
        case "world_update", "world_snapshot", "world_leave": return .world(type: type, payload: v)
        default: return .unknown(type: type, payload: v)
        }
    }
}

/// What the live connection reports to its owner.
enum LiveSignal {
    /// The socket is open. `reconnected`: it had dropped before (catch up on anything missed).
    case opened(reconnected: Bool)
    /// The socket dropped (it retries by itself while wanted). `rejected`: the server refused the token (check 401).
    case closed(rejected: Bool)
    /// An event.
    case event(LiveEvent)
}

/**
 * The WebSocket to `/api/ws?token=…` (URLSessionWebSocketTask): opens while wanted, reconnects with backoff
 * (1, 2, 4, 8, 15 s — the same as Android), pings every 25 s to keep the Cloudflare tunnel open, and delivers
 * typed events on `signals` (one consumer: AppModel). Thread-safe; all state lives on one serial queue.
 */
final class Live: NSObject, URLSessionWebSocketDelegate, @unchecked Sendable {

    /// Events and connection changes, in order. Iterate once (AppModel does).
    let signals: AsyncStream<LiveSignal>
    private let continuation: AsyncStream<LiveSignal>.Continuation

    private let queue = DispatchQueue(label: "co.peacehaven.hey.live")
    private let delegateQueue: OperationQueue
    private var session: URLSession!
    private let urlProvider: () -> URL?

    private var task: URLSessionWebSocketTask?
    /// Night 2: the URL (with its token) the current socket was opened for — the token no longer travels in the URL
    /// itself, so the replaced-token rule compares against this.
    private var openedWith: URL?
    private var want = false
    private var attempts = 0
    private var retryItem: DispatchWorkItem?
    private var pingTimer: DispatchSourceTimer?
    private var _isOpen = false
    /// Night 2: the one immediate reopen after a replaced-token refusal has been used (reset when a socket opens).
    private var reopenedAtOnce = false

    /// A live connection that asks `url` for the current `wss://…?token=…` each time it connects.
    init(url: @escaping () -> URL?) {
        urlProvider = url
        var cont: AsyncStream<LiveSignal>.Continuation!
        signals = AsyncStream(bufferingPolicy: .unbounded) { cont = $0 }
        continuation = cont
        let dq = OperationQueue()
        dq.maxConcurrentOperationCount = 1
        delegateQueue = dq
        super.init()
        delegateQueue.underlyingQueue = queue
        let cfg = URLSessionConfiguration.default
        cfg.httpCookieStorage = nil
        cfg.urlCache = nil
        cfg.timeoutIntervalForRequest = 30
        session = URLSession(configuration: cfg, delegate: self, delegateQueue: delegateQueue)
    }

    /// True while the socket is open.
    var isOpen: Bool { queue.sync { _isOpen } }

    /// Wants the connection: opens it now if it isn't (no-op when already open or connecting).
    func start() {
        queue.async {
            self.want = true
            if self.task == nil { self.connect() }
        }
    }

    /// No longer wanted: closes it and stops retrying.
    func stop() {
        queue.async {
            self.want = false
            self.retryItem?.cancel()
            self.retryItem = nil
            self.closeCurrent()
            self.attempts = 0
            self.reopenedAtOnce = false
        }
    }

    /// Closes and reopens at once (e.g. the token changed: sockets are per device).
    func restart() {
        queue.async {
            self.closeCurrent()
            self.retryItem?.cancel()
            self.retryItem = nil
            self.want = true
            self.connect()
        }
    }

    /// Sends one JSON text frame if the socket is open (typing, WebRTC signals, Fun Room); dropped otherwise.
    func send(_ value: JSONValue) {
        guard let data = try? JSONEncoder().encode(value), let text = String(data: data, encoding: .utf8) else { return }
        queue.async {
            guard self._isOpen, let t = self.task else { return }
            t.send(.string(text)) { _ in }
        }
    }

    /// Ends the session for good (sign-out of the app process; a new Live is made on sign-in).
    func invalidate() {
        stop()
        queue.async { self.session.invalidateAndCancel() }
    }

    // MARK: - internals (on `queue`)

    private func connect() {
        guard want, task == nil, let url = urlProvider() else { return }
        openedWith = url
        let t: URLSessionWebSocketTask
        if let h = Self.handshake(for: url) {
            t = session.webSocketTask(with: h.url, protocols: h.protocols) // Night 2: the token off the URL
        } else {
            t = session.webSocketTask(with: url)
        }
        t.maximumMessageSize = 8 * 1024 * 1024
        task = t
        t.resume()
        receive(t)
    }

    private func closeCurrent() {
        stopPing()
        if let t = task {
            task = nil
            t.cancel(with: .normalClosure, reason: nil)
        }
        if _isOpen {
            _isOpen = false
            continuation.yield(.closed(rejected: false))
        }
    }

    private func receive(_ t: URLSessionWebSocketTask) {
        t.receive { [weak self] result in
            guard let self else { return }
            self.queue.async {
                guard t === self.task else { return }
                switch result {
                case .success(let message):
                    var data: Data?
                    switch message {
                    case .string(let s): data = Data(s.utf8)
                    case .data(let d): data = d
                    @unknown default: data = nil
                    }
                    if let data, let event = LiveEvent.parse(data) { self.continuation.yield(.event(event)) }
                    self.receive(t)
                case .failure:
                    // Night 2: this callback can come before the delegate's, so it must spot a refusal too.
                    self.dropped(t, rejected: Self.refused(t))
                }
            }
        }
    }

    /**
     * Night 2: the server refused this token — HTTP 401/403 at the handshake (it closes before accepting) or a close
     * with 4401 (session ended) / 4403 (suspended). The socket reports a failure through up to three callbacks in no
     * fixed order and only the first counts, so all of them use this one rule; the receive callback used to report
     * every failure as an ordinary drop, and when it came first the app retried forever with a dead token.
     */
    static func refused(httpStatus: Int, closeCode: Int) -> Bool {
        httpStatus == 401 || httpStatus == 403 || closeCode == 4401 || closeCode == 4403
    }

    private static func refused(_ t: URLSessionTask) -> Bool {
        refused(httpStatus: (t.response as? HTTPURLResponse)?.statusCode ?? 0,
                closeCode: (t as? URLSessionWebSocketTask)?.closeCode.rawValue ?? 0)
    }

    /**
     * Night 2 (server V1: re-registering the identity closes sockets opened with the old token version, 4401): a
     * refusal only says the session ended if the socket was opened with the token in use NOW. One opened with a token
     * that has since been replaced (the sign-in token, before the keys were registered) is just reopened with the
     * current one — never a reason to check the session, let alone sign out.
     */
    /**
     * Night 2 (first audit M3; server `ws.py`): the token goes in `Sec-WebSocket-Protocol: hey.v1, hey.token.<token>`
     * (the server answers `hey.v1` and never echoes the token), not in `?token=`, where it ended up in proxy and
     * server logs. `url` is what `Api.webSocketURL` gives (with `?token=`); nil when it has no token.
     */
    static func handshake(for url: URL) -> (url: URL, protocols: [String])? {
        guard var comps = URLComponents(url: url, resolvingAgainstBaseURL: false),
              let token = comps.queryItems?.first(where: { $0.name == "token" })?.value, !token.isEmpty else { return nil }
        comps.queryItems = comps.queryItems?.filter { $0.name != "token" }
        if comps.queryItems?.isEmpty == true { comps.queryItems = nil }
        guard let bare = comps.url else { return nil }
        return (bare, ["hey.v1", "hey.token.\(token)"])
    }

    static func refusalCounts(refused: Bool, openedWith: URL?, current: URL?) -> Bool {
        refused && openedWith == current
    }

    /// Night 2: at most ONE immediate reopen per run of failures (a refusal for a replaced token); every other drop —
    /// and a second refusal before a socket opened — waits the normal 1, 2, 4, 8, 15 s, so nothing can spin.
    static func reopenAtOnce(refused: Bool, countsAsSessionEnd: Bool, alreadyReopened: Bool) -> Bool {
        refused && !countsAsSessionEnd && !alreadyReopened
    }

    private func dropped(_ t: URLSessionTask, rejected refused: Bool) {
        guard t === task else { return }
        task = nil
        stopPing()
        _isOpen = false
        let rejected = Self.refusalCounts(refused: refused, openedWith: openedWith, current: urlProvider())
        continuation.yield(.closed(rejected: rejected))
        if Self.reopenAtOnce(refused: refused, countsAsSessionEnd: rejected, alreadyReopened: reopenedAtOnce) {
            reopenedAtOnce = true // a replaced token: reopen now with the current one — once; after that, the backoff
            connect()
        } else {
            retryLater()
        }
    }

    private func retryLater() {
        guard want else { return }
        retryItem?.cancel()
        // Night 3 (SEC4, DO5's load test): full random jitter. Every phone used to come back on the same 1-2-4-8-15 s beat
        // after a server restart, so the reconnects (and their catch-up refreshes) arrived as synchronised storms.
        let delay = LiveBackoff.delay(attempts: attempts, unit: Double.random(in: 0..<1))
        attempts += 1
        let item = DispatchWorkItem { [weak self] in
            guard let self, self.want, self.task == nil else { return }
            self.connect()
        }
        retryItem = item
        queue.asyncAfter(deadline: .now() + delay, execute: item)
    }

    private func startPing(_ t: URLSessionWebSocketTask) {
        stopPing()
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + 25, repeating: 25)
        timer.setEventHandler { [weak self, weak t] in
            guard let self, let t, t === self.task else { return }
            t.sendPing { error in
                guard error != nil else { return }
                self.queue.async { self.dropped(t, rejected: false) }
            }
        }
        pingTimer = timer
        timer.resume()
    }

    private func stopPing() {
        pingTimer?.cancel()
        pingTimer = nil
    }

    // MARK: - URLSessionWebSocketDelegate (called on `queue`)

    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask, didOpenWithProtocol protocol: String?) {
        guard webSocketTask === task else { return }
        _isOpen = true
        let reconnected = attempts > 0 || reopenedAtOnce
        attempts = 0
        reopenedAtOnce = false
        startPing(webSocketTask)
        continuation.yield(.opened(reconnected: reconnected))
    }

    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask,
                    didCloseWith closeCode: URLSessionWebSocketTask.CloseCode, reason: Data?) {
        dropped(webSocketTask, rejected: Self.refused(httpStatus: 0, closeCode: closeCode.rawValue)) // 4403 = suspended
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        // A refused handshake (bad token: the server closes before accepting → HTTP 403) lands here.
        dropped(task, rejected: Self.refused(task))
    }
}

/**
 * Night 3 (SEC4, DO5's reconnect-storm load test): the reconnect wait — "full jitter" (AWS architecture blog): a random
 * point in [floor, cap], cap = min(15 s, 2^attempts s). Spreads the phones of a whole server out instead of every one
 * retrying on the same beat. `unit` is a random number in [0, 1) (tests pass fixed ones).
 */
enum LiveBackoff {
    static let maxDelay: TimeInterval = 15
    /// Never a busy loop.
    static let floor: TimeInterval = 0.25

    static func cap(attempts: Int) -> TimeInterval { min(maxDelay, Double(1 << min(max(attempts, 0), 4))) }

    static func delay(attempts: Int, unit: Double) -> TimeInterval {
        let c = cap(attempts: attempts)
        return floor + (c - floor) * min(max(unit, 0), 1)
    }

    /// The wait before the catch-up refresh after a reconnect: a random point in [0, `catchUpSpread`). A restarted
    /// server otherwise gets every phone's full refresh in the same second as the sockets come back.
    static let catchUpSpread: TimeInterval = 3

    static func catchUpDelay(unit: Double) -> TimeInterval { catchUpSpread * min(max(unit, 0), 0.999) }
}
