package co.peacehaven.hey.crypto

/**
 * Night 2, SECURITY-AUDIT.md N2-M3 — the conversation a message was written for, sealed inside it (PROTOCOL.md §2.1,
 * same as iPhone): `"to"` = the recipient's user id in a one-to-one chat, `"g"` = the group id in a group.
 *
 * Nothing sealed used to say where a message belonged, so a hostile server could move Alice's message from the family
 * group into her one-to-one chat with Bob (or between chats) and it opened cleanly. Now a message whose sealed context
 * disagrees with where the server filed it does not open. Backward compatible: a message with neither field (an
 * older app) is accepted; old apps ignore the new fields.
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
        if (groupId != null) to == null && (g == null || g == groupId)
        else g == null && (to == null || to == recipientId)
}
