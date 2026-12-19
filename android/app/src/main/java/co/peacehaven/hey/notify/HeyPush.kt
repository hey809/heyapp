package co.peacehaven.hey.notify

import android.content.Context
import android.util.Log
import co.peacehaven.hey.BuildConfig
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging

/**
 * 8.0 wave 3 — starting Firebase Cloud Messaging, by hand.
 *
 * There is no google-services.json and no google-services Gradle plugin. The four values come from BuildConfig
 * (app/build.gradle.kts reads `hey.firebase.*` from local.properties or gradle.properties) and are handed to
 * Firebase as [FirebaseOptions]. Firebase's own start-up provider is removed in AndroidManifest.xml, so nothing
 * touches Firebase unless [start] decides to.
 *
 * - **No values** (a fresh checkout, or before the owner has a Firebase project): push is off. Nothing is
 *   initialised, nothing is logged, and every other function here does nothing. Messages and calls still arrive
 *   while Hey is open, over the WebSocket, exactly as before.
 * - **Some values, not a usable set**: push is off, and ONE line says which value is wrong (see [PushConfig]).
 * - **All four**: Firebase starts; the token goes to the server once signed in (HeyViewModel.registerPush).
 *
 * [start] runs from [HeyApplication.onCreate] — that is, before anything else in the process, including when FCM
 * starts a killed app just to deliver a push to [HeyMessagingService].
 */
object HeyPush {

    private const val TAG = "HeyPush"

    /** True once Firebase was started by [start]. Everything else checks this first. */
    @Volatile
    var started: Boolean = false
        private set

    fun status(): PushConfig.Status = PushConfig.status(
        BuildConfig.FIREBASE_PROJECT_ID, BuildConfig.FIREBASE_APP_ID, BuildConfig.FIREBASE_API_KEY, BuildConfig.FIREBASE_SENDER_ID,
    )

    /** Starts Firebase if this build has the values. Safe to call more than once. Never throws. */
    fun start(context: Context): Boolean {
        if (started) return true
        val config = when (val s = status()) {
            PushConfig.Status.Off -> return false
            is PushConfig.Status.Invalid -> { Log.w(TAG, "Push is off: ${s.reason}. See PLAYSTORE.md, \"Push notifications (Firebase)\"."); return false }
            is PushConfig.Status.On -> s.config
        }
        return try {
            if (FirebaseApp.getApps(context).isEmpty()) {
                val options = FirebaseOptions.Builder()
                    .setProjectId(config.projectId)
                    .setApplicationId(config.appId)
                    .setApiKey(config.apiKey)
                    .setGcmSenderId(config.senderId)
                    .build()
                FirebaseApp.initializeApp(context.applicationContext, options)
            }
            started = true
            true
        } catch (e: Exception) {
            Log.w(TAG, "Push is off: Firebase did not start (${e.javaClass.simpleName}).")
            false
        }
    }

    /** Asks Firebase for this phone's token and hands it to [onToken] (on the main thread). Nothing when push is off. */
    fun token(onToken: (String) -> Unit) {
        if (!started) return
        try {
            FirebaseMessaging.getInstance().token.addOnSuccessListener { t -> if (!t.isNullOrBlank()) onToken(t) }
        } catch (e: Exception) {
            Log.w(TAG, "Couldn't get the push token (${e.javaClass.simpleName}).")
        }
    }
}
