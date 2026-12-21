package co.peacehaven.hey.security

/**
 * Night 3 (SEC3): when Hey locks again after being in the background.
 *
 * It was measured on the wall clock (System.currentTimeMillis), so someone holding the phone with Hey in the
 * background could set the date BACK in Settings and Hey never locked again ("now - backgroundedAt" stayed negative).
 * Now it is measured on the time since boot (SystemClock.elapsedRealtime), which the person can't change and which
 * keeps counting while the screen is off. A reboot ends the process, so the view model starts locked anyway.
 *
 * Plain Kotlin, unit-tested (app/src/test/.../LockRulesTest.kt).
 */
object LockTimer {
    /** [backgroundedAt] ≤ 0: Hey was not in the background (first start, or already handled). */
    fun shouldLock(hasPin: Boolean, backgroundedAt: Long, now: Long, lockAfterSeconds: Int): Boolean {
        if (!hasPin || backgroundedAt <= 0L) return false
        val away = now - backgroundedAt
        // A clock that went backwards can't happen with elapsedRealtime; if it ever does, lock rather than trust it.
        if (away < 0L) return true
        return away >= lockAfterSeconds.coerceAtLeast(0) * 1000L
    }
}

/**
 * Night 3 (SEC3): may a fingerprint / face success unlock Hey?
 *
 * Before, any Class 3 success did. So a thief who knows (or watched) the PHONE's screen-lock PIN — the most common
 * way phones are taken over — could add their own fingerprint in Settings and walk past Hey's own lock with it.
 * Hey's PIN was never needed.
 *
 * Now a success counts only while Hey's biometric key ([BiometricKey], Android Keystore) is valid. That key is made
 * after the person enters Hey's PIN, and the phone itself destroys it the moment a fingerprint or face is ADDED
 * (setInvalidatedByBiometricEnrollment). After that, Hey asks for its PIN once; the PIN makes a new key, and
 * fingerprints work again — the new one included, because the person who knows Hey's PIN accepted it.
 */
enum class BioKeyState {
    /** The key is there and the enrolled fingerprints / faces have not changed since it was made. */
    VALID,

    /** No key yet: biometrics were turned on before this rule existed, or no biometric was enrolled when the PIN was entered. */
    MISSING,

    /** A fingerprint or face was added (or all were removed) since the key was made. */
    INVALIDATED,

    /** This phone can't make such a key at all (an old or odd Keystore). See [BiometricRule.allow]. */
    UNSUPPORTED,
}

object BiometricRule {
    /**
     * [UNSUPPORTED] keeps the old behaviour (a Class 3 success unlocks) rather than taking fingerprint unlock away on
     * phones whose Keystore can't make the key; it is recorded only when making the key failed with biometrics
     * enrolled, which an attacker can't bring about. [MISSING] and [INVALIDATED] need the PIN once.
     */
    fun allow(state: BioKeyState): Boolean = state == BioKeyState.VALID || state == BioKeyState.UNSUPPORTED

    /** What the lock screen says when a fingerprint / face success is refused. Same idea as the iPhone. */
    fun refusedMessage(state: BioKeyState): String = when (state) {
        BioKeyState.INVALIDATED -> "The fingerprints or faces on this phone changed. Enter your PIN once to use them with Hey again."
        else -> "Enter your PIN once to turn on fingerprint and face unlock for Hey."
    }
}
