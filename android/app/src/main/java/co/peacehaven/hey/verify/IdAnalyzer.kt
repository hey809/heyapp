package co.peacehaven.hey.verify

import android.os.SystemClock
import androidx.camera.core.ImageProxy

/**
 * Watches the back camera while an ID is in the card frame: tells the person what to fix (more light, hold still,
 * too blurry) and says when the picture is sharp and steady enough to take by itself. Analysis thread only, except
 * [arm] / [disarm] / [hint].
 */
class IdAnalyzer(private val warmupMs: Long = 1200) {

    private val gate = SharpnessGate()
    private var buf: ByteArray? = null
    @Volatile private var armedAt = 0L
    @Volatile private var armed = false

    @Volatile var hint: SharpnessGate.Hint = SharpnessGate.Hint.NONE
        private set

    @Volatile private var viewW = 0
    @Volatile private var viewH = 0

    /** The size of the preview on screen, so sharpness is measured inside the card window only. */
    fun setView(width: Int, height: Int) { viewW = width; viewH = height }

    /** Auto-capture on again (new side / retake); waits [warmupMs] so the camera can focus first. */
    fun arm() { armedAt = SystemClock.elapsedRealtime(); armed = true; hint = SharpnessGate.Hint.NONE }

    fun disarm() { armed = false }

    /** Returns true once per arming, when the photo should be taken now. */
    fun analyze(image: ImageProxy): Boolean {
        if (!armed) return false
        val l = lumaOf(image, buf).also { buf = it.data }
        val vw = viewW
        val vh = viewH
        val rotation = image.imageInfo.rotationDegrees
        // Exactly the card window when the preview's size is known (same mapping as the crop of the photo).
        val card = if (vw > 0 && vh > 0) FrameMath.cardInSensor(vw, vh, l.width, l.height, rotation) else FrameMath.cardBox(l.width, l.height, rotation)
        if (SystemClock.elapsedRealtime() - armedAt < warmupMs) { gate.reset(); return false }
        val h = gate.feed(l, card)
        hint = h
        if (h == SharpnessGate.Hint.READY) {
            armed = false
            gate.reset()
            return true
        }
        return false
    }
}
