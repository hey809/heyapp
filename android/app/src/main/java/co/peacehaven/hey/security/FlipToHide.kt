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
 * Flip to hide (FEATURES-5.1 §6): the phone lying face down — accelerometer z below −8.5 m/s² for 400 ms — while Hey is
 * on screen. [onFlip] runs once per flip (the phone has to be turned face up again before it can fire again).
 */
class FlipDetector(context: Context, private val onFlip: () -> Unit) : SensorEventListener {
    private val sensors = context.getSystemService(Context.SENSOR_SERVICE) as? SensorManager
    private var downSince = 0L
    private var fired = false
    private var listening = false

    /** True if this phone has an accelerometer. */
    val available: Boolean get() = sensors?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) != null

    fun start() {
        if (listening) return
        val sm = sensors ?: return
        val acc = sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) ?: return
        downSince = 0L
        fired = false
        listening = sm.registerListener(this, acc, SensorManager.SENSOR_DELAY_UI)
    }

    fun stop() {
        if (!listening) return
        sensors?.unregisterListener(this)
        listening = false
    }

    override fun onSensorChanged(event: SensorEvent) {
        if (event.values.size < 3) return
        val z = event.values[2]
        val now = SystemClock.elapsedRealtime()
        when {
            z < FACE_DOWN_Z -> {
                if (downSince == 0L) downSince = now
                if (!fired && now - downSince >= HOLD_MS) {
                    fired = true
                    onFlip()
                }
            }
            z > 0f -> { downSince = 0L; fired = false }
            else -> downSince = 0L
        }
    }

    override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) = Unit

    companion object {
        const val FACE_DOWN_Z = -8.5f
        const val HOLD_MS = 400L
    }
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

    /** Opens [packageName] (or the home screen when it's null or gone). Returns false if nothing could be opened. */
    fun launch(context: Context, packageName: String?): Boolean {
        val pm = context.packageManager
        val app = packageName?.let { runCatching { pm.getLaunchIntentForPackage(it) }.getOrNull() }
        val intent = (app ?: Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { context.startActivity(intent) }.isSuccess
    }
}
