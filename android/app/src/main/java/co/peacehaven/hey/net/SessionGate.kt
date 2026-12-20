package co.peacehaven.hey.net

import java.util.concurrent.CancellationException // = kotlinx.coroutines.CancellationException (a typealias)

/**
 * Night 2 (the iPhone's Api.endSession, ported) — a reply belongs to the session that asked.
 *
 * Sign-out cleared the view model's state, but requests already in flight (refreshAll starts seven) still finished
 * afterwards and wrote the OLD account's chat list, requests and calls back into it — shown to whoever signs in
 * next — and a late 401 from one of them put "Your session ended" on the sign-in screen. [Api] takes a ticket
 * ([current]) when a request starts and calls [check] when the reply is in; [end] (sign-out) makes every older
 * ticket's reply a [CancellationException], which launchSafe passes through silently.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/SessionAndLockTest.kt, in run-unit.sh).
 */
class SessionGate {
    @Volatile private var generation = 0

    val current: Int get() = generation

    @Synchronized
    fun end() { generation++ }

    /**
     * Night 2 (server N2-H1: the sign-in token dies the moment this phone registers its keys, which replaces it): a
     * 401 for a request that went out with [sentWith] while the token is now [current] refuses a token this phone has
     * ALREADY replaced — not the session. Treating it as "signed out elsewhere" signed the person out right after
     * sign-up whenever a screen fetched something while POST /api/keys/device was in flight. Such a reply is dropped;
     * startApp reloads everything with the new token.
     */
    fun replacedTokenRefused(code: Int, sentWith: String?, current: String?): Boolean =
        code == 401 && sentWith != null && current != null && sentWith != current

    /** Throws [CancellationException] when the session that took [ticket] has ended since. */
    fun check(ticket: Int) {
        if (ticket != generation) throw CancellationException("The session that made this request has ended")
    }
}
