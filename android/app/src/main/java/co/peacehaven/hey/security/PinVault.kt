package co.peacehaven.hey.security

import java.security.MessageDigest

/**
 * Night 3 (SEC3, the security team's request from night 2, SECURITY-AUDIT.md N2-L4): where the app-lock PIN's hash and
 * its miss counter live, and what happens when that place can't be read.
 *
 * Until now the salted hash, the miss count and the time of the last miss were in a PLAIN SharedPreferences file
 * ("hey.lock"). Anyone who could copy Hey's private folder — a forensic tool on an unlocked phone, a rooted phone, an
 * unencrypted backup of a rooted phone — got a 4–6 digit PIN under a salted SHA-256 ×5000: a million guesses, seconds
 * on a laptop. And by editing the file they could set the miss count back to 0 and skip the escalating wait.
 *
 * Now:
 * - The hash, the salt and the miss counter go into a store encrypted with a key that lives in the Android Keystore
 *   ([AppLock] opens an EncryptedSharedPreferences, "hey.lock.secure"). A copy of the file is useless without that key,
 *   which never leaves the phone's secure hardware, so the PIN can't be guessed off the phone and the counter can't be
 *   edited.
 * - The plain store keeps only what is not secret (fingerprint on/off, lock-after) and one marker: [PIN_SET].
 * - **Fail closed.** If the marker says a PIN was chosen but the encrypted store can't be opened or holds no hash
 *   (the Keystore lost its key — some OEM updates do this — or someone deleted or damaged the file), Hey stays
 *   locked: no PIN is accepted, and "Forgot your PIN?" (delete Hey, install it again, sign in) is the way back.
 *   That way out is why this is safe now: the UI got it on night 2. The alternative — treating an unreadable store
 *   as "no PIN yet" — would hand the app to whoever deleted the file. Nothing extra is lost by failing closed: the
 *   message keys (crypto/KeyStore.kt) are sealed under the same Keystore key, so a phone that lost it has lost them too.
 * - An existing PIN is moved over on the first start of this version ([migrate]) and erased from the plain file, so
 *   nobody has to choose a PIN again.
 * - If the Keystore can't be used on this phone at all ([secure] null on a phone where no PIN was ever stored), the
 *   PIN is kept as before, in the plain store, rather than leaving the phone without a lock.
 *
 * Plain Kotlin over [LockStore], unit-tested (app/src/test/.../PinVaultTest.kt).
 */
class PinVault(
    private val secure: LockStore?,
    private val plain: LockStore,
    private val randomBytes: (Int) -> ByteArray,
) {

    init { migrate() }

    /** A PIN was chosen on this phone (whether or not its hash can still be read). */
    val hasPin: Boolean
        get() = plain.getBoolean(PIN_SET, false) || plain.contains(HASH) || secure?.contains(HASH) == true

    /**
     * A PIN was chosen but its hash can no longer be read: nothing unlocks Hey, and the lock screen's
     * "Forgot your PIN?" is the way back. See the class comment ("fail closed").
     */
    val storeLost: Boolean get() = hasPin && where() == null

    /** The store that holds the hash now: the encrypted one, the plain one (legacy / no Keystore), or none. */
    private fun where(): LockStore? = when {
        // Readable, not just present: an entry the Keystore can no longer decrypt reads as null.
        secure?.getString(HASH) != null -> secure
        plain.getString(HASH) != null -> plain
        else -> null
    }

    /**
     * Moves a PIN stored by an earlier version from the plain store into the encrypted one, then erases it from the
     * plain store. A crash half-way leaves the PIN in both, and the next start finishes the move.
     */
    private fun migrate() {
        val s = secure ?: return
        val salt = plain.getString(SALT) ?: return
        val hash = plain.getString(HASH) ?: return
        val moved = s.edit {
            putString(SALT, salt)
            putString(HASH, hash)
            putInt(FAILED, plain.getInt(FAILED, 0))
            if (plain.contains(FAILED_AT)) putLong(FAILED_AT, plain.getLong(FAILED_AT, 0L)) else remove(FAILED_AT)
            if (plain.contains(FAILED_AT_ELAPSED)) putLong(FAILED_AT_ELAPSED, plain.getLong(FAILED_AT_ELAPSED, -1L)) else remove(FAILED_AT_ELAPSED)
        }
        // Only once the encrypted copy is on disk, and only if it reads back the same.
        if (moved && s.getString(HASH) == hash && s.getString(SALT) == salt) {
            plain.edit { putBoolean(PIN_SET, true); LEGACY_KEYS.forEach { remove(it) } }
        }
    }

    /** Chooses (or changes) the PIN. Clears the miss count. False if it could not be written. */
    fun setPin(pin: String): Boolean {
        val salt = randomBytes(16)
        val target = secure ?: plain
        val ok = target.edit {
            putString(SALT, hex(salt))
            putString(HASH, hex(hash(pin, salt)))
            putInt(FAILED, 0)
            remove(FAILED_AT)
            remove(FAILED_AT_ELAPSED)
        }
        if (!ok) return false
        plain.edit {
            putBoolean(PIN_SET, true)
            if (target !== plain) LEGACY_KEYS.forEach { remove(it) }
        }
        return true
    }

    /**
     * True when [pin] is the PIN. Refused without checking while a cool-down runs (not counted as a miss). Always false
     * when the hash can't be read ([storeLost]). The miss count and time are written with a durable commit before the
     * answer, so killing the app can't skip the pause.
     */
    fun checkPin(pin: String, now: Long, nowElapsed: Long): Boolean {
        val store = where() ?: return false
        if (cooldownRemainingMs(now, nowElapsed) > 0) return false
        val salt = store.getString(SALT)?.let { unhex(it) } ?: return false
        val stored = store.getString(HASH)?.let { unhex(it) } ?: return false
        val ok = MessageDigest.isEqual(hash(pin, salt), stored)
        if (ok) store.edit { putInt(FAILED, 0); remove(FAILED_AT); remove(FAILED_AT_ELAPSED) }
        else store.edit { putInt(FAILED, failedAttempts + 1); putLong(FAILED_AT, now); putLong(FAILED_AT_ELAPSED, nowElapsed) }
        return ok
    }

    val failedAttempts: Int get() = where()?.getInt(FAILED, 0) ?: 0

    fun cooldownRemainingMs(now: Long, nowElapsed: Long): Long {
        val store = where() ?: return 0L
        val failed = store.getInt(FAILED, 0)
        var atElapsed = store.getLong(FAILED_AT_ELAPSED, -1L)
        // Night 5 (B4, N5-B4-1): the phone was restarted since the last wrong PIN. The failure was before this boot, so
        // "at boot" (0) is stored in its place, once: the wait then counts from the boot and stays right when the
        // uptime later passes the old value (without this it would start again there). A write that fails changes
        // nothing: PinCooldown gives the same answer from the old value while the uptime is below it.
        if (PinCooldown.durationMs(failed) > 0 && PinCooldown.rebooted(atElapsed, nowElapsed)) {
            if (store.edit { putLong(FAILED_AT_ELAPSED, 0L) }) atElapsed = 0L
        }
        return PinCooldown.remainingMs(failed, store.getLong(FAILED_AT, 0L), now, atElapsed, nowElapsed)
    }

    companion object {
        const val PIN_SET = "pinSet"
        const val SALT = "salt"
        const val HASH = "hash"
        const val FAILED = "failed"
        const val FAILED_AT = "failedAt"
        const val FAILED_AT_ELAPSED = "failedAtElapsed"

        /** What an earlier version kept in the plain store and this one erases from it once moved. */
        val LEGACY_KEYS = listOf(SALT, HASH, FAILED, FAILED_AT, FAILED_AT_ELAPSED)

        /** The same salted, iterated SHA-256 as every earlier version, so a PIN moved over still matches. */
        fun hash(pin: String, salt: ByteArray): ByteArray {
            val md = MessageDigest.getInstance("SHA-256")
            var out = md.digest(salt + pin.toByteArray())
            repeat(5000) { out = md.digest(out + salt) }
            return out
        }

        fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }

        fun unhex(s: String): ByteArray? = runCatching {
            require(s.length % 2 == 0)
            ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
        }.getOrNull()
    }
}

/** The few SharedPreferences calls [PinVault] needs, so its rules run on the JVM. Getters never throw. */
interface LockStore {
    fun getString(key: String): String?
    fun getInt(key: String, default: Int): Int
    fun getLong(key: String, default: Long): Long
    fun getBoolean(key: String, default: Boolean): Boolean
    fun contains(key: String): Boolean

    /** Applies the changes in one durable write (SharedPreferences.commit). False if it failed. */
    fun edit(block: LockEdit.() -> Unit): Boolean
}

interface LockEdit {
    fun putString(key: String, value: String)
    fun putInt(key: String, value: Int)
    fun putLong(key: String, value: Long)
    fun putBoolean(key: String, value: Boolean)
    fun remove(key: String)
}
