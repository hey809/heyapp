package co.peacehaven.hey.security

import android.content.Context
import java.security.MessageDigest
import java.security.SecureRandom

/** App PIN, stored as a salted hash. Fingerprint / face unlock come from the phone (BiometricPrompt). */
class AppLock(context: Context) {
    private val prefs = context.getSharedPreferences("hey.lock", Context.MODE_PRIVATE)

    val hasPin: Boolean get() = prefs.contains("hash")
    var biometrics: Boolean
        get() = prefs.getBoolean("biometrics", true)
        set(value) = prefs.edit().putBoolean("biometrics", value).apply()

    /** Seconds in the background before the app locks again. 0 = immediately. */
    var lockAfterSeconds: Int
        get() = prefs.getInt("lockAfter", 60)
        set(value) = prefs.edit().putInt("lockAfter", value).apply()

    fun setPin(pin: String) {
        val salt = ByteArray(16).also { SecureRandom().nextBytes(it) }
        prefs.edit().putString("salt", hex(salt)).putString("hash", hex(hash(pin, salt))).putInt("failed", 0).remove("failedAt").remove("failedAtElapsed").apply()
    }

    /**
     * True when [pin] is the PIN. Night 2: refused without even checking while a cool-down is running
     * ([cooldownRemainingMs]) — the pause used to live only in the lock screen's state, so killing the app skipped
     * it. A refusal during the cool-down is not counted as another wrong PIN.
     */
    fun checkPin(pin: String, now: Long = System.currentTimeMillis(), nowElapsed: Long = android.os.SystemClock.elapsedRealtime()): Boolean {
        if (cooldownRemainingMs(now, nowElapsed) > 0) return false
        val salt = prefs.getString("salt", null)?.let { unhex(it) } ?: return false
        val ok = hex(hash(pin, salt)) == prefs.getString("hash", "")
        // commit(): the count and the time must be on disk before the app can be killed to skip the pause.
        if (ok) prefs.edit().putInt("failed", 0).remove("failedAt").remove("failedAtElapsed").commit()
        else prefs.edit().putInt("failed", failedAttempts + 1).putLong("failedAt", now).putLong("failedAtElapsed", nowElapsed).commit()
        return ok
    }

    val failedAttempts: Int get() = prefs.getInt("failed", 0)

    /**
     * Night 2: milliseconds left before the next PIN attempt is allowed; 0 = go ahead. Survives the app being killed
     * (security/PinCooldown.kt: the iPhone schedule, 3 s up to 1 h).
     */
    fun cooldownRemainingMs(now: Long = System.currentTimeMillis(), nowElapsed: Long = android.os.SystemClock.elapsedRealtime()): Long =
        PinCooldown.remainingMs(failedAttempts, prefs.getLong("failedAt", 0L), now, prefs.getLong("failedAtElapsed", -1L), nowElapsed)

    fun clear() = prefs.edit().clear().apply()

    private fun hash(pin: String, salt: ByteArray): ByteArray {
        val md = MessageDigest.getInstance("SHA-256")
        var out = md.digest(salt + pin.toByteArray())
        repeat(5000) { out = md.digest(out + salt) } // slow down guessing a little
        return out
    }

    private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
    private fun unhex(s: String) = ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
}
