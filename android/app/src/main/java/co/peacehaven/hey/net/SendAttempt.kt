package co.peacehaven.hey.net

/**
 * Night 2, wave 3 (server 18d6c40) — idempotent sends. One [SendAttempt] per outgoing message: it holds the message's
 * `client_id` (made once, a UUID without dashes) and says what to do after a failed try.
 *
 * The bug it closes: a send whose answer was lost (timeout after the server had stored it) came back as "Can't reach
 * the server", the text went back to the composer, and sending it again stored it twice. Now the same id goes with
 * every retry of the same message, and the server answers a repeat with the message it already has.
 *
 * - keys out of date (400 "Missing a device") → refresh the keys and try again, same id (nothing was stored), once;
 * - the network failed (no answer at all) → try again with the same id, once — if the first one did land, the server
 *   returns it instead of storing a second;
 * - 409 on the id (it was used for something else, or is over 24 h old) → a new id, once;
 * - anything else → give up (the caller shows it and the text goes back to the composer).
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/SendAttemptTest.kt, in run-unit.sh).
 */
class SendAttempt(private val newId: () -> String = ::uuid) {

    enum class Next { GIVE_UP, SAME_ID, REFRESH_KEYS, NEW_ID }

    var clientId: String = newId()
        private set

    private var keysRetried = false
    private var networkRetried = false
    private var conflictRetried = false

    /** After a try failed with HTTP [code] (0 = no answer at all); [keysOutdated]: the server's "Missing a device". */
    fun afterFailure(code: Int, keysOutdated: Boolean): Next = when {
        keysOutdated && !keysRetried -> { keysRetried = true; Next.REFRESH_KEYS }
        code == 0 && !networkRetried -> { networkRetried = true; Next.SAME_ID }
        code == 409 && !conflictRetried -> { conflictRetried = true; clientId = newId(); Next.NEW_ID }
        else -> Next.GIVE_UP
    }

    companion object {
        fun uuid(): String = java.util.UUID.randomUUID().toString().replace("-", "")
    }
}
