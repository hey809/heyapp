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
        prefs.edit().putString("salt", hex(salt)).putString("hash", hex(hash(pin, salt))).putInt("failed", 0).apply()
    }

    fun checkPin(pin: String): Boolean {
        val salt = prefs.getString("salt", null)?.let { unhex(it) } ?: return false
        val ok = hex(hash(pin, salt)) == prefs.getString("hash", "")
        prefs.edit().putInt("failed", if (ok) 0 else failedAttempts + 1).apply()
        return ok
    }

    val failedAttempts: Int get() = prefs.getInt("failed", 0)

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
