package co.peacehaven.hey.net

/**
 * 8.0 wave 3 — this phone's own record of the view-once photos it has opened.
 *
 * Why it exists: `opened` comes from the server. A hostile or compromised server can send a photo back with
 * `opened = false` and its attachment id, and without this the photo could be viewed a second time — the one thing
 * "view once" promises cannot happen. The phone now remembers, by message id, every view-once photo it has shown,
 * and any message the server sends with a remembered id is treated as opened with nothing to fetch, whatever the
 * server says about it (its `opened`, its attachment id, or its label: the match is by id, so relabelling the
 * message as an ordinary photo does not get round it either).
 *
 * Where it lives: `crypto/KeyStore.kt`, in the same encrypted store as the account's keys, so it has their lifecycle.
 * A plain sign-out leaves it (otherwise signing out and back in would bring the attack back); signing in with a
 * DIFFERENT account on this phone clears it with the keys; the emergency wipe clears it with the keys.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/ViewOnceRecordTest.kt, in run-unit.sh).
 * iOS keeps the same record.
 */
object ViewOnceRecord {

    /** At most this many ids are kept; the oldest go first. ~5,000 ids is ~60 KB stored. */
    const val CAP = 5000

    /** The stored form back into ids, oldest first. Nothing stored → empty. A damaged entry is skipped, not fatal. */
    fun decode(stored: String?, cap: Int = CAP): List<Long> {
        if (stored.isNullOrBlank()) return emptyList()
        val ids = stored.split(',').mapNotNull { it.trim().toLongOrNull() }
        return if (ids.size > cap) ids.takeLast(cap) else ids
    }

    /** Ids into their stored form: comma-separated, oldest first. */
    fun encode(ids: List<Long>): String = ids.joinToString(",")

    /** [ids] with [id] added as the newest (moved to the end if it was already there), trimmed to [cap]. */
    fun add(ids: List<Long>, id: Long, cap: Int = CAP): List<Long> {
        val next = ids.filter { it != id } + id
        return if (next.size > cap) next.takeLast(cap) else next
    }

    /**
     * Whether the stored record is the signed-in account's. The store belongs to whoever owns the keys; just after
     * a sign-in, before the keys are set up, it can still be another account's, and must not be applied then.
     */
    fun belongsTo(owner: String?, signedIn: String?): Boolean = owner != null && signedIn != null && owner == signedIn

    /** [m] as this phone must treat it: opened, with no attachment to fetch, if its id is in the record. */
    fun apply(m: Message, opened: Set<Long>): Message =
        if (m.id in opened && (!m.opened || m.attachmentId != null)) m.copy(opened = true, attachmentId = null) else m

    /** [apply] over a list; with an empty record the list is returned as it is. */
    fun applyAll(list: List<Message>, opened: Set<Long>): List<Message> =
        if (opened.isEmpty() || list.none { it.id in opened }) list else list.map { apply(it, opened) }

    /** [apply] to a chat-list row's last message. */
    fun applyConversation(c: Conversation, opened: Set<Long>): Conversation {
        val last = c.lastMessage ?: return c
        val fixed = apply(last, opened)
        return if (fixed === last) c else c.copy(lastMessage = fixed)
    }
}
