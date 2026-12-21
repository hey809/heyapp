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
        applyRecentsPrivacy()
        setContent {
            HeyTheme { HeyApp(vm) }
        }
        // Night 2: only a tap that just happened (Tap.isFresh). A restored activity — process death, or a theme /
        // font-size / language change — gets the ORIGINAL intent back with its extras, and acting on it again pushed
        // the chat a second time or re-sent "Answer"; the same for an old intent replayed from Recents.
        val fromHistory = ((intent?.flags ?: 0) and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0
        if (Tap.isFresh(restored = savedInstanceState != null, fromHistory = fromHistory)) handleNotification(intent)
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
        val proof = runCatching { extras.getString(Tap.PROOF) }.getOrNull()
        (keys + Tap.PROOF).forEach { intent?.removeExtra(it) }  // `intent` is nullable; the early return above was on `extras`
        // Night 3 (SEC3): only Hey's own notifications carry this install's secret. Another app that starts this exported
        // activity with `decline_call` / `open_chat` extras is ignored: Hey just opens, as from the launcher.
        if (!Tap.proven(mapOf(Tap.PROOF to proof), co.peacehaven.hey.notify.HeyNotifications.tapSecret(this))) return
        Tap.of(map)?.let { vm.onNotificationTap(it) }
    }

    // Online while Hey is on screen; offline (and no live connection) when it's in the background.
    override fun onStart() {
        super.onStart()
        vm.onForeground()
    }

    override fun onStop() {
        // Night 2: not when the activity is only being recreated (dark mode, font size, language, display size —
        // configChanges covers rotation only). Hey never left the screen, yet this closed the live connection,
        // started the lock timer — with "Lock after: Immediately" the PIN screen came up over the chat the person was
        // reading — and made onStart reload everything. The view model outlives the recreation, so nothing is missed.
        if (!isChangingConfigurations) vm.onBackground()
        super.onStop()
    }

    // Flip to hide (5.1 §6) listens only while Hey is in the foreground.
    override fun onResume() {
        super.onResume()
        // The 12/24-hour setting can change while Hey is in the background.
        co.peacehaven.hey.net.Clock24.enabled = android.text.format.DateFormat.is24HourFormat(this)
        vm.onResumed()
        uncoverAfterRecents()
    }

    override fun onPause() {
        vm.onPaused()
        applyRecentsPrivacy()
        coverForRecents()
        super.onPause()
    }

    /**
     * Night 2, SECURITY-AUDIT.md N2-L3: with "Block screenshots" on (the default), the Recents thumbnail is not taken
     * either (API 33+) — it showed the chat list, previews and all, to anyone who picked up the phone at the PIN screen.
     * Applied every time Hey leaves the screen, which is when the thumbnail is taken, so a changed setting counts at once.
     */
    private fun applyRecentsPrivacy() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            runCatching { setRecentsScreenshotEnabled(!vm.blockScreenshots) }
        }
    }

    /**
     * Android 8–12 have no setRecentsScreenshotEnabled. FLAG_SECURE also blanks the Recents thumbnail, but the screens
     * set it only on chats, the view-once viewer and the lock screen (ui/HeyApp.kt SecureWindow) — the chat LIST, with
     * its previews, was left in the thumbnail. So with "Block screenshots" on, the flag goes on as Hey leaves the
     * screen (before the thumbnail is taken) and comes off on return unless the screen now showing wants it.
     */
    private var secureForRecents = false

    private fun coverForRecents() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU || !vm.blockScreenshots) return
        val secure = android.view.WindowManager.LayoutParams.FLAG_SECURE
        if ((window.attributes.flags and secure) == 0) {
            window.addFlags(secure)
            secureForRecents = true
        }
    }

    private fun uncoverAfterRecents() {
        if (!secureForRecents) return
        secureForRecents = false
        // The same rule as SecureWindow in ui/HeyApp.kt: keep the flag where that screen asks for it.
        val top = vm.top
        val wanted = vm.locked || top is Screen.ViewOnce || ((top is Screen.Chat || top is Screen.GroupChat) && vm.blockScreenshots)
        if (!wanted) window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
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
