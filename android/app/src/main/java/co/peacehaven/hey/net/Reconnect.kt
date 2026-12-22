package co.peacehaven.hey.net

/**
 * Night 3 (SEC3, DO5's load test) — how the live connection comes back after a drop, without a stampede.
 *
 * DO5 dropped 600 phones at once: they reconnected in lock-step (1 s, 2 s, 4 s … with no randomness) and each fired
 * the 8 catch-up GETs of `refreshAll` the moment its socket opened — more than 70 s before the server was clear.
 *
 * - **Full jitter:** the wait before reconnect attempt n is a uniform random time in [0, backoff(n)], where backoff is
 *   the old 1 s · 2ⁿ capped at 15 s. Phones that dropped together spread over the whole window.
 * - **Catch-up only when needed, and spread:** after a reconnect the catch-up runs only if no full refresh has STARTED
 *   since the connection dropped (one that did already covers the gap — nothing is skipped that could have been
 *   missed), and it waits a random [0, [CATCH_UP_SPREAD_MS]] first. Only one catch-up is ever pending.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/ServerDistrustTest.kt, Reconnect section).
 */
object Reconnect {
    const val BASE_MS = 1_000L
    const val CAP_MS = 15_000L
    const val CATCH_UP_SPREAD_MS = 3_000L

    /** The upper bound of the wait before attempt [attempts] (0 = the first retry). */
    fun backoffMs(attempts: Int): Long = minOf(CAP_MS, BASE_MS * (1L shl attempts.coerceIn(0, 4)))

    /**
     * The wait before attempt [attempts]: uniform in [0, backoffMs]. [random] gives a value in [0, bound] inclusive
     * (HeyViewModel passes kotlin.random); anything it returns outside that is clamped.
     */
    fun delayMs(attempts: Int, random: (bound: Long) -> Long): Long {
        val b = backoffMs(attempts)
        return random(b).coerceIn(0L, b)
    }

    /** A catch-up is needed after a reconnect unless a full refresh started at or after the drop. */
    fun catchUpNeeded(lastRefreshStartedAt: Long, droppedAt: Long): Boolean = droppedAt <= 0L || lastRefreshStartedAt < droppedAt

    /** The random wait before that catch-up. */
    fun catchUpDelayMs(random: (bound: Long) -> Long): Long = random(CATCH_UP_SPREAD_MS).coerceIn(0L, CATCH_UP_SPREAD_MS)
}
