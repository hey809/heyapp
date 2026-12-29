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
     * What is left of the pause, never more than the pause itself.
     *
     * Two clocks, because either alone can be cheated (SECURITY-AUDIT.md V5): the wall clock ([lastFailureAt] →
     * [now]) can be set forward in Settings to skip the wait, and the time since boot ([lastFailureElapsed] →
     * [nowElapsed], SystemClock.elapsedRealtime) restarts at a reboot. The time that has passed is the SMALLER of the
     * two; a wall clock set back counts as none; a reboot since the failure ([nowElapsed] below the stored value)
     * starts the full wait again. [lastFailureElapsed] < 0: not stored (a failure recorded before this rule) — the
     * wall clock alone decides.
     *
     * Night 5 (B4, N5-B4-1): "starts the full wait again" used to mean "no time has passed", on EVERY reading after
     * the reboot, until the phone had been up for longer than it had been at the failure. The wait stood still (the
     * lock screen said "Try again in 3 s" for days) and no PIN was accepted. Now the wait runs from the boot: the
     * failure was before the boot, so at least the time since boot has really passed. That is still never more than
     * the true time, so a reboot cannot shorten the wait. [PinVault] also re-bases the stored value when it sees a
     * reboot, so the count stays right once the uptime passes the old value.
     */
    fun remainingMs(failed: Int, lastFailureAt: Long, now: Long, lastFailureElapsed: Long = -1, nowElapsed: Long = -1): Long {
        val d = durationMs(failed)
        if (d == 0L) return 0L
        val byWall = (now - lastFailureAt).coerceAtLeast(0L)
        val passed = when {
            lastFailureElapsed < 0 || nowElapsed < 0 -> byWall
            nowElapsed < lastFailureElapsed -> minOf(byWall, nowElapsed) // rebooted since: the wait runs again from the boot
            else -> minOf(byWall, nowElapsed - lastFailureElapsed)
        }
        return (d - passed).coerceIn(0L, d)
    }

    /**
     * Night 5 (B4): the phone was restarted since the last wrong PIN: the time since boot now is below the one stored
     * with the failure. False when either reading is missing (below 0).
     */
    fun rebooted(lastFailureElapsed: Long, nowElapsed: Long): Boolean =
        lastFailureElapsed >= 0 && nowElapsed >= 0 && nowElapsed < lastFailureElapsed
}
