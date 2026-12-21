package co.peacehaven.hey.crypto

/**
 * Night 2, SECURITY-AUDIT.md N2-M3 — the conversation a message was written for, sealed inside it (PROTOCOL.md §2.1,
 * same as iPhone): `"to"` = the recipient's user id in a one-to-one chat, `"g"` = the group id in a group.
 *
 * Nothing sealed used to say where a message belonged, so a hostile server could move Alice's message from the family
 * group into her one-to-one chat with Bob (or between chats) and it opened cleanly. Now a message whose sealed context
 * disagrees with where the server filed it does not open.
 *
 * Night 3 (SEC3, SEC2 finding S6, same rule as iPhone): the context is REQUIRED. A message with neither "to" nor "g"
 * does not open, whoever sent it and whenever it was sealed: Hey has not launched, so no real message predates the
 * field, and accepting context-less messages let a server move such a message into any chat (PROTOCOL.md §2.1 now
 * says "required"). Hey for web must write the fields before it can be read by the apps (request to its owner).
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/SealedContextTest.kt, in run-unit.sh).
 */
object SealedContext {
    /**
     * Does a message whose sealed context is [to] / [g] belong where the server filed it — a one-to-one message to
     * [recipientId] ([groupId] null), or a message in group [groupId]? Sealing: HeyViewModel.sendSealed sets `to`,
     * sendGroupSealed sets `g` (Plain.copy).
     */
    fun matches(to: String?, g: String?, recipientId: String?, groupId: String?): Boolean =
        if (groupId != null) to == null && g == groupId
        else g == null && to != null && to == recipientId

    /**
     * Night 2 (security verification pass, same as iPhone) — once a sending DEVICE has sealed a chat context, it
     * always does: a message from it WITHOUT one, sealed at or after [firstWithContext] (the earliest sealed send time
     * at which this phone saw that device include "to"/"g"), was stripped by a server that wants the old, unchecked
     * behaviour back. Treated as tampered. A device never seen sending a context (an older app) is accepted as before,
     * and so are its messages from before its first one with context.
     */
    fun contextlessIsTampered(sentAt: Long, firstWithContext: Long?): Boolean =
        firstWithContext != null && sentAt >= firstWithContext

    /** The new "first send time with context" for a device after a message with context sealed at [sentAt]. */
    fun firstWithContext(existing: Long?, sentAt: Long): Long = if (existing == null) sentAt else minOf(existing, sentAt)
}
