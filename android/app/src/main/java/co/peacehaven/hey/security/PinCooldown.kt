package co.peacehaven.hey.security

/**
 * Night 2 (lead's request 4, matching iPhone) — the pause between PIN attempts after too many wrong ones.
 *
 * The pause lived only in the lock screen's Compose state, so killing and reopening Hey skipped it. [AppLock] now
 * stores the failure count and the time of the last failure; this decides how long is left.
 * Policy (SECURITY-AUDIT.md N2-L4), exactly the iPhone's schedule: misses 1–2 → no wait, 3 → 3 s, 4 → 6 s,
 * 5 → 30 s, 6 → 1 min, 7 → 5 min, 8 → 15 min, 9 and on → 1 hour each. A thief with the phone used to get ~2,900
 * guesses a day at a flat 30 s.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/SessionAndLockTest.kt, in run-unit.sh).
 */
object PinCooldown {
    private val SCHEDULE_MS = longArrayOf(0, 0, 0, 3_000, 6_000, 30_000, 60_000, 300_000, 900_000) // index = misses
    const val MAX_MS = 3_600_000L

    /** The whole pause after [failed] wrong PINs in a row. */
    fun durationMs(failed: Int): Long = when {
        failed <= 0 -> 0L
        failed < SCHEDULE_MS.size -> SCHEDULE_MS[failed]
        else -> MAX_MS
    }

    /**
     * What is left of the pause at [now], never more than the pause itself: a clock set back before [lastFailureAt]
     * neither shortens it nor makes it longer (the full pause applies).
     */
    fun remainingMs(failed: Int, lastFailureAt: Long, now: Long): Long {
        val d = durationMs(failed)
        if (d == 0L) return 0L
        if (now < lastFailureAt) return d
        return (lastFailureAt + d - now).coerceAtLeast(0L)
    }
}
