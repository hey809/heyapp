package co.peacehaven.hey.security

/**
 * Night 3 (SEC3): where this phone's session token lives.
 *
 * It was in the plain SharedPreferences file "hey" next to the server address. Anyone who could copy Hey's private
 * folder (a forensic tool, a rooted phone) could then use the account at the server as this phone: its contacts and
 * requests, group lists, presence, and calls. Now it is kept in a Keystore-encrypted store ("hey.session"), so a copy of
 * the file is useless off the phone.
 *
 * - An existing token is moved on first read and erased from the plain file once the encrypted copy is on disk.
 * - If the encrypted store can't be opened, the token is kept (or read) as before, in the plain file: losing it would
 *   only sign the person out, but there is no reason to make a phone with a broken Keystore unusable.
 * - An encrypted store that can't be read is "no token": the person signs in again (the server's side is unchanged).
 *
 * Plain Kotlin over [LockStore], unit-tested (app/src/test/.../PinVaultTest.kt, SessionVault section).
 */
class SessionVault(private val secure: LockStore?, private val plain: LockStore) {

    fun read(): String? {
        val legacy = plain.getString(KEY)?.takeIf { it.isNotEmpty() }
        if (legacy != null) {
            val s = secure ?: return legacy
            if (s.edit { putString(KEY, legacy) } && s.getString(KEY) == legacy) plain.edit { remove(KEY) }
            return legacy
        }
        return secure?.getString(KEY)?.takeIf { it.isNotEmpty() }
    }

    fun write(token: String) {
        val s = secure
        if (s != null && s.edit { putString(KEY, token) } && s.getString(KEY) == token) {
            plain.edit { remove(KEY) }
        } else {
            plain.edit { putString(KEY, token) }
        }
    }

    fun clear() {
        secure?.edit { remove(KEY) }
        plain.edit { remove(KEY) }
    }

    companion object {
        /** The same name as before (HeyPrefs.ACCOUNT_KEYS lists it for the plain file). */
        const val KEY = "token"
    }
}
