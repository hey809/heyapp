package co.peacehaven.hey.net

import android.content.Context
import co.peacehaven.hey.security.PrefsStore
import co.peacehaven.hey.security.SessionVault
import co.peacehaven.hey.security.openEncryptedPrefs

/**
 * Night 3 (SEC3): the session token, Keystore-encrypted (rules in [SessionVault]). One place for HeyViewModel and the
 * push service (notify/HeyMessagingService.kt), which both read it.
 */
object SessionStore {
    private const val FILE = "hey.session"

    @Volatile private var vault: SessionVault? = null

    private fun vault(context: Context): SessionVault = vault ?: synchronized(this) {
        vault ?: SessionVault(
            openEncryptedPrefs(context.applicationContext, FILE)?.let { PrefsStore(it) },
            PrefsStore(context.applicationContext.getSharedPreferences("hey", Context.MODE_PRIVATE)),
        ).also { vault = it }
    }

    fun read(context: Context): String? = vault(context).read()
    fun write(context: Context, token: String) = vault(context).write(token)
    fun clear(context: Context) = vault(context).clear()
}
