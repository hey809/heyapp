package co.peacehaven.hey.ui

/**
 * Night 2: the PIN cool-down as the screens say it — the iPhone's `PinCooldown.message` / `duration`
 * (ios/Hey/UI/Lock/LockViews.swift), word for word. The schedule itself is security/PinCooldown.kt (android-core),
 * read through `AppLock.cooldownRemainingMs`; the wording here already handles minutes and hours.
 *
 * Used by every screen that asks for the PIN: the lock screen, Change PIN, Delete account, Wipe now.
 */
object PinWait {
    /** "Wrong PIN. Wait 30 s and try again." right after a miss; "Too many wrong PINs. Wait …" otherwise. */
    fun message(remainingMs: Long, wrong: Boolean): String =
        (if (wrong) "Wrong PIN. " else "Too many wrong PINs. ") + "Wait ${duration(remainingMs)} and try again."

    /** "45 s", "4 min", "4 min 10 s", "1 h", "1 h 5 min" — rounded up to the second, never "0 s". */
    fun duration(remainingMs: Long): String {
        val n = maxOf(1L, (remainingMs + 999) / 1000)
        if (n < 60) return "$n s"
        if (n < 3600) {
            val s = n % 60
            return if (s == 0L) "${n / 60} min" else "${n / 60} min $s s"
        }
        val m = (n % 3600) / 60
        return if (m == 0L) "${n / 3600} h" else "${n / 3600} h $m min"
    }
}
