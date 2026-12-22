package co.peacehaven.hey.verify

import android.os.SystemClock
import androidx.camera.core.ImageProxy

/**
 * Watches the back camera on the ID screen: tells the person what to fix ("Hold your ID inside the frame",
 * "Move closer", "Hold still", more light, sharper) and says when to take the photo by itself. Day 4: that now needs
 * a real card in the window ([IdFrameGate] / [CardFinder]: four straight edges, card-shaped, big enough, writing on
 * it, sharp, steady for 0.7 s), not just a sharp, steady picture of anything. Analysis thread only, except
 * [arm] / [disarm] / [hint] / [steady] / [setView].
 */
class IdAnalyzer(private val warmupMs: Long = 800) {

    private val gate = IdFrameGate()
    private var buf: ByteArray? = null
    @Volatile private var armedAt = 0L
    @Volatile private var armed = false

    @Volatile var hint: IdFrameGate.Hint = IdFrameGate.Hint.NONE
        private set

    /** 0..1 while a good card is being held still, 1 when the photo is about to be taken. */
    @Volatile var steady: Float = 0f
        private set

    @Volatile private var viewW = 0
    @Volatile private var viewH = 0

    /** The size of the preview on screen, so the card is looked for in the window the person sees. */
    fun setView(width: Int, height: Int) { viewW = width; viewH = height }

    /** Auto-capture on again (new side / retake); waits [warmupMs] so the camera can focus first. */
    fun arm() { armedAt = SystemClock.elapsedRealtime(); armed = true; hint = IdFrameGate.Hint.NONE; steady = 0f }

    fun disarm() { armed = false; steady = 0f }

    /** Returns true once per arming, when the photo should be taken now. */
    fun analyze(image: ImageProxy): Boolean {
        if (!armed) return false
        val l = lumaOf(image, buf).also { buf = it.data }
        val u = Upright(l, image.imageInfo.rotationDegrees)
        val vw = viewW
        val vh = viewH
        // The on-screen window in the upright picture (same mapping as the crop of the photo), or a centred
        // estimate until the preview's size is known.
        val window = if (vw > 0 && vh > 0) {
            FrameMath.viewToUpright(FrameMath.cardInView(vw.toFloat(), vh.toFloat()), vw.toFloat(), vh.toFloat(), u.width, u.height)
        } else {
            FrameMath.cardBox(u.width, u.height, 0)
        }
        val now = SystemClock.elapsedRealtime()
        if (now - armedAt < warmupMs) { gate.reset(); return false }
        val h = gate.feed(u, window, now)
        hint = h
        steady = gate.steady.toFloat()
        if (h == IdFrameGate.Hint.READY) {
            armed = false
            gate.reset()
            return true
        }
        return false
    }
}
