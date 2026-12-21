package co.peacehaven.hey.notify

import android.content.Context
import co.peacehaven.hey.net.Api
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull

/**
 * 8.0 wave 3 — FCM pushes, for when Hey is not open (the server only pushes to devices with no live connection).
 *
 * Every push is turned into one of the notifications Hey already has (HeyNotifications) — there is no second
 * notification path. What each push does is decided by plain, unit-tested code ([Push.decide]); this class only
 * acts on it:
 * - `message`  → the content-free "Hey · New message" notification;
 * - `call`     → the ringing call notification with Answer / Decline (its taps go through MainActivity → Tap);
 * - `call_end` → that call's notification is taken down.
 *
 * Declared in AndroidManifest.xml (not exported). Firebase only calls it when [HeyPush] started Firebase, which needs
 * all four values in the build; without them it is never used.
 */
class HeyMessagingService : FirebaseMessagingService() {

    /**
     * A new token (first start, reinstall, or Firebase rotating it). Signed in: the server gets it now. Not signed in:
     * nothing — HeyViewModel registers the current token after the next sign-in. Firebase calls this on a background
     * thread, so the short blocking request is fine here, and it cannot be cut off by the service going away.
     */
    override fun onNewToken(token: String) {
        val (server, session) = session(this) ?: return
        runBlocking { withTimeoutOrNull(REGISTER_TIMEOUT_MS) { runCatching { Api(server, session).registerPush(token) } } }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        // Signed out on this phone: show nothing, even if the server still has this phone's token.
        session(this) ?: return
        HeyNotifications.createChannels(this) // idempotent; the process may have been started just for this push
        when (val action = Push.decide(message.data)) {
            // Title "Hey": a push never carries who sent a message, and the body is always "New message".
            is PushAction.ShowMessage -> HeyNotifications.showMessageNotification(this, "Hey", chatId = null)
            is PushAction.IncomingCall -> HeyNotifications.showCallNotification(this, action.callerName, action.callId, action.video)
            is PushAction.EndCall ->
                if (Push.shouldDismiss(HeyNotifications.ringingCallId, action.callId)) HeyNotifications.cancelCallNotification(this)
            is PushAction.Ignore -> Unit
        }
    }

    private companion object {
        const val REGISTER_TIMEOUT_MS = 10_000L

        /** The server address and session token, from the same store HeyViewModel uses ("hey"); null when signed out. */
        fun session(context: Context): Pair<String, String>? {
            val prefs = context.getSharedPreferences("hey", Context.MODE_PRIVATE)
            val server = prefs.getString("server", null)?.trim()?.takeIf { it.isNotEmpty() } ?: return null
            // Night 3 (SEC3): the token is in the Keystore-encrypted store now (net/SessionStore.kt).
            val token = co.peacehaven.hey.net.SessionStore.read(context)?.takeIf { it.isNotEmpty() } ?: return null
            return server to token
        }
    }
}
