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

/**
 * Night 3 (the iPhone's PinStrength, ios/Hey/UI/Lock/LockViews.swift — same rules, same list): PINs that are among
 * the first few anyone tries — every digit the same (1111), a straight run up or down (1234, 9876, 7890), a repeated
 * pair (1212, 121212), and a few well-known patterns (2580: straight down the keypad). Only ever a word under the
 * dots while choosing a PIN: the choice stays the person's. Pure.
 */
object PinStrength {
    const val HINT = "Easy to guess. Another PIN would be safer."

    private val COMMON = setOf("2580", "0852", "1122", "1004", "1010", "112233", "123123", "147258", "159753", "0000")

    fun isEasy(pin: String, min: Int = 4): Boolean {
        if (pin.length < min || !pin.all { it in '0'..'9' }) return false
        if (pin in COMMON) return true
        val d = pin.map { it - '0' }
        if (d.toSet().size == 1) return true
        val steps = d.zipWithNext { a, b -> (b - a + 10) % 10 }.toSet()
        if (steps.size == 1 && (steps.first() == 1 || steps.first() == 9)) return true
        if (d.size % 2 == 0 && d.chunked(2).all { it == d.take(2) }) return true
        return false
    }
}
