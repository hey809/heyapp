package co.peacehaven.hey.net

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
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/MessageOrderTest.kt, in run-unit.sh).
 * iOS keeps the same rule (Hey/Core/MessageOrder.swift).
 */
object MessageOrder {

    /**
     * The time [sentAt]/[deliverAt] (sealed, milliseconds; null or 0 = not open) place a message at. [serverMs] (the
     * server's `created_at`, or its `deliver_at` for one still waiting to go) is only read when it is needed.
     */
    fun key(sentAt: Long?, deliverAt: Long?, serverMs: () -> Long): Long {
        val sent = sentAt?.takeIf { it > 0 } ?: return serverMs()
        val due = deliverAt?.takeIf { it > sent } ?: return sent
        return serverMs().coerceIn(sent, due)
    }

    /** [list] in conversation order: by [key], then by server [id]. Each key is worked out once. */
    fun <T> sorted(list: List<T>, id: (T) -> Long, key: (T) -> Long): List<T> {
        if (list.size < 2) return list
        return list.map { Keyed(key(it), id(it), it) }.sortedWith(byKey).map { it.item }
    }

    private class Keyed<T>(val key: Long, val id: Long, val item: T)

    private val byKey: Comparator<Keyed<*>> = compareBy<Keyed<*>>({ it.key }, { it.id })
}
