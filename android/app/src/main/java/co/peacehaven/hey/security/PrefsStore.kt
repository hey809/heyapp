package co.peacehaven.hey.security

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/** [LockStore] over a SharedPreferences. Getters never throw: an entry that can't be decrypted counts as missing. */
internal class PrefsStore(private val p: SharedPreferences) : LockStore {
    override fun getString(key: String): String? = runCatching { p.getString(key, null) }.getOrNull()
    override fun getInt(key: String, default: Int): Int = runCatching { p.getInt(key, default) }.getOrDefault(default)
    override fun getLong(key: String, default: Long): Long = runCatching { p.getLong(key, default) }.getOrDefault(default)
    override fun getBoolean(key: String, default: Boolean): Boolean = runCatching { p.getBoolean(key, default) }.getOrDefault(default)
    override fun contains(key: String): Boolean = runCatching { p.contains(key) }.getOrDefault(false)

    override fun edit(block: LockEdit.() -> Unit): Boolean = runCatching {
        val e = p.edit()
        object : LockEdit {
            override fun putString(key: String, value: String) { e.putString(key, value) }
            override fun putInt(key: String, value: Int) { e.putInt(key, value) }
            override fun putLong(key: String, value: Long) { e.putLong(key, value) }
            override fun putBoolean(key: String, value: Boolean) { e.putBoolean(key, value) }
            override fun remove(key: String) { e.remove(key) }
        }.block()
        // commit(): the miss count and its time must be on disk before the app can be killed to skip the pause.
        e.commit()
    }.getOrDefault(false)
}

/**
 * Night 3 (SEC3): opens a Keystore-encrypted SharedPreferences file, or null if the Keystore can't open it right now
 * (tried twice). Never deletes an unreadable file: the caller decides what an unreadable store means.
 */
internal fun openEncryptedPrefs(context: Context, file: String): SharedPreferences? {
    repeat(2) {
        try {
            val master = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
            return EncryptedSharedPreferences.create(
                context, file, master,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        } catch (_: Exception) {
            // once more (a Keystore busy at boot), then give up for this start
        }
    }
    return null
}
