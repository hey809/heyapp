import Foundation

/**
 * 8.1, after SECURITY-AUDIT.md M1 — where a message goes in a conversation.
 *
 * Why it exists: the server says when each message arrived (`created_at`). If that decides the order, a hostile server
 * can move "yes" and "no" around a question without breaking any signature. The sender seals `sent_at` (and, for a
 * scheduled message, `deliver_at`) inside the message (PROTOCOL.md §2.1), so once a message is open its sealed time
 * decides where it goes.
 *
 * The rule, for one message:
 *  - not open yet, failed to open, deleted, or a server-written system line (no sealed `sent_at`) → the server's time;
 *  - open, not scheduled → its sealed `sent_at`, whatever the server says;
 *  - open and scheduled (5.1 §7: written now, delivered later; the sender sealed `deliver_at`) → the server's delivery
 *    time, but held inside the window the sender sealed: never before it was written, never after it was due. So it
 *    sits where it was delivered (and "Send now" puts it where it was actually sent), and a server cannot use it to
 *    move the message anywhere the sender did not allow.
 * Ties go to the server's id, so the order is total and stable.
 *
 * A late server time on its own never moves an open message: only a sealed `deliver_at` can say "this came later".
 * Foundation only, unit-tested (HeyTests/MessageOrderTests.swift, run on Linux by tools/linux-harness/test.sh).
 * Android keeps the same rule (net/MessageOrder.kt).
 */
enum MessageOrder {

    /// The time `sentAt`/`deliverAt` (sealed, milliseconds; nil or 0 = not open) place a message at. `server` (the
    /// server's `created_at`, or its `deliver_at` for one still waiting to go, in ms) is only read when it is needed.
    static func key(sentAt: Int64?, deliverAt: Int64?, server: () -> Int64) -> Int64 {
        guard let sent = sentAt, sent > 0 else { return server() }
        guard let due = deliverAt, due > sent else { return sent }
        return min(max(server(), sent), due)
    }

    /// `list` in conversation order: by `key`, then by server `id`. Each key is worked out once.
    static func sorted<T>(_ list: [T], id: (T) -> Int, key: (T) -> Int64) -> [T] {
        guard list.count > 1 else { return list }
        let keyed: [Keyed<T>] = list.map { Keyed(key: key($0), id: id($0), item: $0) }
        return keyed.sorted(by: Keyed.before).map { $0.item }
    }

    private struct Keyed<T> {
        let key: Int64
        let id: Int
        let item: T

        static func before(_ a: Keyed<T>, _ b: Keyed<T>) -> Bool {
            if a.key != b.key { return a.key < b.key }
            return a.id < b.id
        }
    }

    /// A server date in the unit `sent_at` is sealed in: milliseconds since 1970.
    static func millis(_ date: Date) -> Int64 { Int64((date.timeIntervalSince1970 * 1000).rounded()) }
}
