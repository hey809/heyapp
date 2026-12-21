package co.peacehaven.hey.security

import android.content.Context
import android.content.SharedPreferences
import java.security.SecureRandom

/**
 * App PIN, stored as a salted hash. Fingerprint / face unlock come from the phone (BiometricPrompt).
 *
 * Night 3 (SEC3): the hash and the miss counter are in a Keystore-encrypted store, and a store that can't be read
 * keeps Hey locked — the rules, and why, are in [PinVault]. Only the settings that are not secret stay in the plain
 * "hey.lock" file.
 */
class AppLock(context: Context) {
    private val prefs = context.getSharedPreferences("hey.lock", Context.MODE_PRIVATE)
    private val vault = PinVault(openSecure(context)?.let { PrefsStore(it) }, PrefsStore(prefs)) { n ->
        ByteArray(n).also { SecureRandom().nextBytes(it) }
    }

    val hasPin: Boolean get() = vault.hasPin

    /**
     * A PIN was chosen but can no longer be checked on this phone (its encrypted store is unreadable): nothing unlocks
     * Hey; "Forgot your PIN?" is the way back. The lock screen may say so (request to the UI owner).
     */
    val pinUnreadable: Boolean get() = vault.storeLost

    var biometrics: Boolean
        get() = prefs.getBoolean("biometrics", true)
        set(value) = prefs.edit().putBoolean("biometrics", value).apply()

    /** Seconds in the background before the app locks again. 0 = immediately. */
    var lockAfterSeconds: Int
        get() = prefs.getInt("lockAfter", 60)
        set(value) = prefs.edit().putInt("lockAfter", value).apply()

    fun setPin(pin: String) {
        vault.setPin(pin)
    }

    /**
     * True when [pin] is the PIN. Night 2: refused without even checking while a cool-down is running
     * ([cooldownRemainingMs]) — the pause used to live only in the lock screen's state, so killing the app skipped
     * it. A refusal during the cool-down is not counted as another wrong PIN.
     */
    fun checkPin(pin: String, now: Long = System.currentTimeMillis(), nowElapsed: Long = android.os.SystemClock.elapsedRealtime()): Boolean =
        vault.checkPin(pin, now, nowElapsed)

    val failedAttempts: Int get() = vault.failedAttempts

    /**
     * Night 2: milliseconds left before the next PIN attempt is allowed; 0 = go ahead. Survives the app being killed
     * (security/PinCooldown.kt: the iPhone schedule, 3 s up to 1 h).
     */
    fun cooldownRemainingMs(now: Long = System.currentTimeMillis(), nowElapsed: Long = android.os.SystemClock.elapsedRealtime()): Long =
        vault.cooldownRemainingMs(now, nowElapsed)

    private companion object {
        const val SECURE_FILE = "hey.lock.secure"

        /**
         * The encrypted store, or null if the Keystore can't open it right now. Unlike crypto/KeyStore.kt this NEVER
         * deletes an unreadable file and starts again: that would turn "can't read the PIN" into "no PIN" (PinVault).
         */
        fun openSecure(context: Context): SharedPreferences? = openEncryptedPrefs(context, SECURE_FILE)
    }
}
