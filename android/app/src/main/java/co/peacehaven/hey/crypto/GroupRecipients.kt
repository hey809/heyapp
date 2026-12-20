package co.peacehaven.hey.crypto

/**
 * Night 2, SECURITY-AUDIT.md N2-M5 — who a group message is sealed for.
 *
 * It was every bundle `GET /api/groups/{id}/keys` returned. A hostile server could add its own account to that answer
 * and not to `/members`: every phone then encrypted every group message to an extra reader nobody could see. Now only
 * users in the member list — the one the group's info screen shows — get an envelope (and this account, for its own
 * other devices). Signed membership, which would stop a server adding a VISIBLE member, is a protocol item.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/GroupRecipientsTest.kt, in run-unit.sh).
 */
object GroupRecipients {
    /** The user ids of [bundleUsers] that may receive a copy: listed members, and [me]. */
    fun allowed(bundleUsers: List<String>, members: Set<String>, me: String?): Set<String> =
        bundleUsers.filter { it in members || it == me }.toSet()
}
