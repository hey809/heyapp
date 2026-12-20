import Foundation

/**
 * Night 2, wave 3 (server 18d6c40; Android `net/SendAttempt.kt`) — idempotent sends. One per outgoing message: it holds
 * the message's `client_id` (made once, a UUID without dashes) and says what to do after a failed try.
 *
 * The bug it closes: a send whose answer was lost (a timeout after the server had stored it) came back as "Can't reach
 * the server", and sending it again stored it twice. Now the same id goes with every retry of the same message, and
 * the server answers a repeat with the message it already has.
 * - keys out of date (400 "Missing a device") → refresh the keys and try again, same id (nothing was stored), once;
 * - no answer at all (code 0) → wait `networkRetryDelay`, try again with the same id, once;
 * - 409 on the id (used for something else, or older than 24 h) → a new id, once;
 * - anything else → give up (the caller shows it; the text goes back to the composer).
 */
final class SendAttempt {
    enum Next: Equatable { case giveUp, sameId, refreshKeys, newId }

    /// Seconds before the one retry after a network failure.
    static let networkRetryDelay: UInt64 = 1_500_000_000

    private let makeId: () -> String
    private(set) var clientId: String
    private var keysRetried = false
    private var networkRetried = false
    private var conflictRetried = false

    init(makeId: @escaping () -> String = SendAttempt.uuid) {
        self.makeId = makeId
        clientId = makeId()
    }

    /// After a try failed with HTTP `code` (0 = no answer at all); `keysOutdated`: the server's "Missing a device".
    func afterFailure(code: Int, keysOutdated: Bool) -> Next {
        if keysOutdated && !keysRetried { keysRetried = true; return .refreshKeys }
        if code == 0 && !networkRetried { networkRetried = true; return .sameId }
        if code == 409 && !conflictRetried { conflictRetried = true; clientId = makeId(); return .newId }
        return .giveUp
    }

    /// 32 hex characters: within the server's 8–64 `[A-Za-z0-9_-]`.
    static func uuid() -> String { UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased() }
}
