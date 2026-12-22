package co.peacehaven.hey.security

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ResolveInfo
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Build
import android.os.SystemClock
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.core.graphics.drawable.toBitmap

/**
 * Flip to hide (FEATURES-5.1 §6): the phone turned face down while Hey is on screen (any screen: HeyViewModel arms it
 * on every resume while the setting is on, and disarms it on pause). [onFlip] runs once per flip; the phone has to be
 * turned back up before it can fire again. The maths is in [FaceDownTracker] (FaceDown.kt, unit-tested).
 *
 * Day 4: the fused gravity sensor is used when the phone has one (it has the hand's movement taken out already); the
 * raw accelerometer, smoothed, is the fallback. Samples come at SENSOR_DELAY_UI (about 15 a second), with no batching
 * delay, on the main thread.
 */
class FlipDetector(context: Context, private val onFlip: () -> Unit) : SensorEventListener {
    private val sensors = context.getSystemService(Context.SENSOR_SERVICE) as? SensorManager
    private var tracker = FaceDownTracker()
    private var listening = false

    private fun sensor(): Pair<Sensor, Boolean>? {
        val sm = sensors ?: return null
        sm.getDefaultSensor(Sensor.TYPE_GRAVITY)?.let { return it to false }
        sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)?.let { return it to true }
        return null
    }

    /** True if this phone has a gravity sensor or an accelerometer. */
    val available: Boolean get() = sensor() != null

    /** True while the sensor is registered (Hey on screen and the setting on). */
    val isListening: Boolean get() = listening

    fun start() {
        if (listening) return
        val sm = sensors ?: return
        val (s, raw) = sensor() ?: return
        tracker = FaceDownTracker(smooth = raw)
        listening = runCatching { sm.registerListener(this, s, SensorManager.SENSOR_DELAY_UI) }.getOrDefault(false)
    }

    fun stop() {
        if (!listening) return
        runCatching { sensors?.unregisterListener(this) }
        listening = false
    }

    override fun onSensorChanged(event: SensorEvent) {
        if (!listening || event.values.size < 3) return
        val t = if (event.timestamp > 0L) event.timestamp else SystemClock.elapsedRealtimeNanos()
        if (tracker.feed(event.values[0], event.values[1], event.values[2], t)) onFlip()
    }

    override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) = Unit
}

/** An app the person can pick as the decoy (anything with a launcher icon). */
class DecoyApp(val packageName: String, val label: String, val icon: ImageBitmap?)

object Decoy {
    /** Launchable apps on this phone (needs the MAIN/LAUNCHER `<queries>` entry in the manifest), Hey left out. Slow: call off the main thread. */
    fun apps(context: Context): List<DecoyApp> {
        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val found: List<ResolveInfo> = if (Build.VERSION.SDK_INT >= 33) {
            pm.queryIntentActivities(intent, PackageManager.ResolveInfoFlags.of(0L))
        } else {
            @Suppress("DEPRECATION")
            pm.queryIntentActivities(intent, 0)
        }
        val size = (40 * context.resources.displayMetrics.density).toInt().coerceAtLeast(32)
        val seen = HashSet<String>()
        return found
            .mapNotNull { ri ->
                val info = ri.activityInfo ?: return@mapNotNull null
                val pkg: String = info.packageName ?: return@mapNotNull null
                if (pkg == context.packageName || !seen.add(pkg)) return@mapNotNull null
                val label = runCatching { ri.loadLabel(pm).toString() }.getOrDefault(pkg)
                val icon = runCatching { ri.loadIcon(pm).toBitmap(size, size).asImageBitmap() }.getOrNull()
                DecoyApp(pkg, label, icon)
            }
            .sortedBy { it.label.lowercase() }
    }

    /** Opens [packageName] (or the home screen when it's null, gone or won't start). Returns false if nothing could be opened. */
    fun launch(context: Context, packageName: String?): Boolean {
        val pm = context.packageManager
        val app = packageName?.let { runCatching { pm.getLaunchIntentForPackage(it) }.getOrNull() }
        if (app != null && runCatching { context.startActivity(app.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }.isSuccess) return true
        // Day 4: the decoy app could not be started (uninstalled, disabled): the home screen, rather than staying on Hey.
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { context.startActivity(home) }.isSuccess
    }
}
