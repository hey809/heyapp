package co.peacehaven.hey

import android.app.PictureInPictureParams
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.util.Rational
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.ViewModelProvider
import co.peacehaven.hey.notify.Tap
import co.peacehaven.hey.ui.HeyApp
import co.peacehaven.hey.ui.theme.HeyTheme

// FragmentActivity (not plain ComponentActivity) because the fingerprint / face prompt needs one.
class MainActivity : FragmentActivity() {

    private lateinit var vm: HeyViewModel

    /** True while the activity is in picture-in-picture mode (call screen reads this). */
    var isInPipMode by mutableStateOf(false)
        private set

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Light status-bar icons from the first frame: every screen starts with an Ink bar under the status bar.
        // Screens with a light top (onboarding forms) switch to dark icons themselves via StatusBarIcons.
        enableEdgeToEdge(statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT))
        vm = ViewModelProvider(this)[HeyViewModel::class.java]
        setContent {
            HeyTheme { HeyApp(vm) }
        }
        handleNotification(intent)
    }

    /**
     * 8.0: a notification tapped while Hey was already running. The activity is launched SINGLE_TOP, so the
     * intent arrives here instead of through onCreate.
     */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleNotification(intent)
    }

    /**
     * Turns the extras HeyNotifications puts on its intents into one decision ([Tap]) and hands it to the view
     * model. The extras are consumed, so coming back to Hey later doesn't act on the same tap again.
     */
    private fun handleNotification(intent: Intent?) {
        // This activity is exported (it is the launcher), so any app can send it an intent: reading the extras of
        // one with unparcelable contents throws, and a crash on launch is not an acceptable answer to that.
        val extras = runCatching { intent?.extras }.getOrNull() ?: return
        val keys = listOf(Tap.OPEN_CHAT, Tap.OPEN_GROUP, Tap.ANSWER_CALL, Tap.DECLINE_CALL, Tap.INCOMING_CALL)
        val map = keys.associateWith { runCatching { extras.getString(it) }.getOrNull() }
        if (map.values.all { it.isNullOrBlank() }) return
        keys.forEach { intent?.removeExtra(it) }  // `intent` is nullable; the early return above was on `extras`
        Tap.of(map)?.let { vm.onNotificationTap(it) }
    }

    // Online while Hey is on screen; offline (and no live connection) when it's in the background.
    override fun onStart() {
        super.onStart()
        vm.onForeground()
    }

    override fun onStop() {
        vm.onBackground()
        super.onStop()
    }

    // Flip to hide (5.1 §6) listens only while Hey is in the foreground.
    override fun onResume() {
        super.onResume()
        // The 12/24-hour setting can change while Hey is in the background.
        co.peacehaven.hey.net.Clock24.enabled = android.text.format.DateFormat.is24HourFormat(this)
        vm.onResumed()
    }

    override fun onPause() {
        vm.onPaused()
        super.onPause()
    }

    // ---- Picture-in-Picture for video calls ----

    override fun onUserLeaveHint() {
        super.onUserLeaveHint()
        // Auto-enter PiP when the user presses Home during a video call (API 26+)
        enterPipIfVideoCall()
    }

    fun enterPipIfVideoCall() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val call = vm.activeCall ?: return
        if (!call.isVideo || call.status != "connected") return
        try {
            val params = PictureInPictureParams.Builder()
                .setAspectRatio(Rational(9, 16))
                .build()
            enterPictureInPictureMode(params)
        } catch (_: Exception) {
            // PiP not supported on this device
        }
    }

    override fun onPictureInPictureModeChanged(isInPictureInPictureMode: Boolean, newConfig: Configuration) {
        super.onPictureInPictureModeChanged(isInPictureInPictureMode, newConfig)
        isInPipMode = isInPictureInPictureMode
    }
}
