package co.peacehaven.hey.verify

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/*
 * Plain maths on camera luma (the Y plane of a YUV_420_888 frame) for the verification screens: brightness, sharpness
 * (variance of the Laplacian), steadiness, and which blink frames to send. No Android types here, so it is unit-testable.
 * Everything only drives on-screen hints and auto-capture: the server makes every decision.
 */

/** A rectangle in luma-plane pixels (right / bottom exclusive). */
data class LumaBox(val left: Int, val top: Int, val right: Int, val bottom: Int) {
    val width: Int get() = right - left
    val height: Int get() = bottom - top
}

/** A rectangle in view (screen) pixels. */
data class ViewRect(val left: Float, val top: Float, val right: Float, val bottom: Float)

/**
 * Read-only view of a luma plane: [data] holds [height] rows of [rowStride] bytes, each starting with [width] pixels
 * ([pixelStride] bytes apart; 1 for the Y plane of YUV_420_888).
 */
class Luma(val data: ByteArray, val width: Int, val height: Int, val rowStride: Int = width, val pixelStride: Int = 1) {
    init {
        require(width > 0 && height > 0) { "empty frame" }
        require(rowStride >= width * pixelStride || height == 1) { "rowStride too small" }
    }

    fun at(x: Int, y: Int): Int = data[y * rowStride + x * pixelStride].toInt() and 0xFF

    /** The whole frame. */
    val all: LumaBox get() = LumaBox(0, 0, width, height)

    /** [box] clipped to the frame. */
    fun clip(box: LumaBox): LumaBox = LumaBox(
        box.left.coerceIn(0, width), box.top.coerceIn(0, height),
        box.right.coerceIn(0, width), box.bottom.coerceIn(0, height),
    )
}

object FrameMath {

    /** Mean luma (0–255) inside [box], sampling every [step]th pixel. */
    fun meanLuma(l: Luma, box: LumaBox = l.all, step: Int = 4): Double {
        val b = l.clip(box)
        var sum = 0L
        var n = 0
        var y = b.top
        while (y < b.bottom) {
            var x = b.left
            while (x < b.right) {
                sum += l.at(x, y); n++
                x += step
            }
            y += step
        }
        return if (n == 0) 0.0 else sum.toDouble() / n
    }

    /**
     * Variance of the 4-neighbour Laplacian inside [box] on a grid of [step] px: high on crisp text and edges,
     * low when the picture is blurred or out of focus. Sampling on a coarser grid keeps it ~1 ms on a 640×480 frame
     * and makes it measure the blur that matters at the photo's final size.
     */
    fun laplacianVariance(l: Luma, box: LumaBox = l.all, step: Int = 2): Double {
        val b = l.clip(box)
        val x0 = max(b.left, step)
        val y0 = max(b.top, step)
        val x1 = min(b.right, l.width - step)
        val y1 = min(b.bottom, l.height - step)
        var sum = 0.0
        var sumSq = 0.0
        var n = 0
        var y = y0
        while (y < y1) {
            var x = x0
            while (x < x1) {
                val v = (l.at(x - step, y) + l.at(x + step, y) + l.at(x, y - step) + l.at(x, y + step) - 4 * l.at(x, y)).toDouble()
                sum += v; sumSq += v * v; n++
                x += step
            }
            y += step
        }
        if (n < 2) return 0.0
        val mean = sum / n
        return max(0.0, sumSq / n - mean * mean)
    }

    /** A [size]×[size] average-pooled thumbnail of [box], for cheap frame-to-frame comparisons. */
    fun thumbnail(l: Luma, box: LumaBox = l.all, size: Int = 24): IntArray {
        val b = l.clip(box)
        val out = IntArray(size * size)
        if (b.width <= 0 || b.height <= 0) return out
        for (ty in 0 until size) {
            val ya = b.top + ty * b.height / size
            val yb = max(ya + 1, b.top + (ty + 1) * b.height / size)
            for (tx in 0 until size) {
                val xa = b.left + tx * b.width / size
                val xb = max(xa + 1, b.left + (tx + 1) * b.width / size)
                var s = 0
                var n = 0
                var y = ya
                while (y < yb) {
                    var x = xa
                    while (x < xb) { s += l.at(x, y); n++; x += 2 }
                    y += 2
                }
                out[ty * size + tx] = if (n == 0) 0 else s / n
            }
        }
        return out
    }

    /** Mean absolute difference of two thumbnails (0–255): small while the phone and the card are held still. */
    fun meanAbsDiff(a: IntArray, b: IntArray): Double {
        if (a.size != b.size || a.isEmpty()) return 255.0
        var s = 0L
        for (i in a.indices) s += abs(a[i] - b[i])
        return s.toDouble() / a.size
    }

    /**
     * The card window of the ID screen, in luma-plane coordinates. On screen the window is [widthFraction] of the
     * preview's width with an ID-1 aspect (1.586:1), centred. The sensor frame is rotated by [rotationDegrees] relative
     * to the screen, so for 90 / 270 the screen's width runs along the plane's height. Approximate (the preview crops
     * to fill), which is fine for a sharpness gate.
     */
    fun cardBox(planeWidth: Int, planeHeight: Int, rotationDegrees: Int, widthFraction: Float = 0.86f, aspect: Float = 1.586f): LumaBox {
        val sideways = rotationDegrees % 180 != 0
        val uprightW = if (sideways) planeHeight else planeWidth
        val uprightH = if (sideways) planeWidth else planeHeight
        val w = (uprightW * widthFraction).roundToInt().coerceAtMost(uprightW)
        val h = (w / aspect).roundToInt().coerceAtMost(uprightH)
        val l = (uprightW - w) / 2
        val t = (uprightH - h) / 2
        // Upright → plane: swap axes when sideways (the box is centred, so the direction of rotation doesn't matter).
        return if (sideways) LumaBox(t, l, t + h, l + w) else LumaBox(l, t, l + w, t + h)
    }

    /** The card window on the ID screen: [widthFraction] of the view's width, ID-1 aspect, centred in the view. */
    fun cardInView(viewW: Float, viewH: Float, widthFraction: Float = 0.86f, aspect: Float = 1.586f): ViewRect {
        val w = viewW * widthFraction
        val h = w / aspect
        val left = (viewW - w) / 2f
        val top = ((viewH - h) / 2f).coerceAtLeast(0f)
        return ViewRect(left, top, left + w, top + h)
    }

    /**
     * A rectangle on screen → the same rectangle in the UPRIGHT camera image ([imgW]×[imgH]) that the preview shows
     * scaled to fill the [viewW]×[viewH] view and centred (PreviewView FILL_CENTER: the overflow is cropped equally
     * on both sides). [margin] grows the result by that fraction of its width / height on every side; the result is
     * clipped to the image.
     */
    fun viewToUpright(rect: ViewRect, viewW: Float, viewH: Float, imgW: Int, imgH: Int, margin: Float = 0f): LumaBox {
        if (viewW <= 0f || viewH <= 0f || imgW <= 0 || imgH <= 0) return LumaBox(0, 0, max(imgW, 0), max(imgH, 0))
        val scale = max(viewW / imgW, viewH / imgH)
        val offX = (imgW * scale - viewW) / 2f
        val offY = (imgH * scale - viewH) / 2f
        var l = (rect.left + offX) / scale
        var t = (rect.top + offY) / scale
        var r = (rect.right + offX) / scale
        var b = (rect.bottom + offY) / scale
        val mx = (r - l) * margin
        val my = (b - t) * margin
        l -= mx; r += mx; t -= my; b += my
        val li = l.roundToInt().coerceIn(0, imgW - 1)
        val ti = t.roundToInt().coerceIn(0, imgH - 1)
        return LumaBox(li, ti, r.roundToInt().coerceIn(li + 1, imgW), b.roundToInt().coerceIn(ti + 1, imgH))
    }

    /**
     * A box in the upright image → the same pixels in the sensor buffer ([sensorW]×[sensorH]) that has to be turned
     * clockwise by [rotationDegrees] to be upright (CameraX `imageInfo.rotationDegrees`).
     */
    fun uprightToSensor(b: LumaBox, sensorW: Int, sensorH: Int, rotationDegrees: Int): LumaBox = when (((rotationDegrees % 360) + 360) % 360) {
        90 -> LumaBox(b.top, sensorH - b.right, b.bottom, sensorH - b.left)
        180 -> LumaBox(sensorW - b.right, sensorH - b.bottom, sensorW - b.left, sensorH - b.top)
        270 -> LumaBox(sensorW - b.bottom, b.left, sensorW - b.top, b.right)
        else -> b
    }

    /** The on-screen card window (plus [margin]) in sensor-buffer pixels: [cardInView] → [viewToUpright] → [uprightToSensor]. */
    fun cardInSensor(viewW: Int, viewH: Int, sensorW: Int, sensorH: Int, rotationDegrees: Int, margin: Float = 0f): LumaBox {
        val sideways = rotationDegrees % 180 != 0
        val upW = if (sideways) sensorH else sensorW
        val upH = if (sideways) sensorW else sensorH
        val up = viewToUpright(cardInView(viewW.toFloat(), viewH.toFloat()), viewW.toFloat(), viewH.toFloat(), upW, upH, margin)
        return uprightToSensor(up, sensorW, sensorH, rotationDegrees)
    }

    /**
     * Blink step: given an "eyes look closed" score per captured frame (higher = more closed, null = no face found),
     * picks [n] frames, in time order, that most likely show both open and closed eyes: the most-closed frame, the
     * most-open one, and the rest spread evenly over the burst. Without scores, evenly spread frames.
     */
    fun pickBlinkFrames(scores: List<Double?>, n: Int = 4): List<Int> {
        val count = scores.size
        if (count <= n) return (0 until count).toList()
        val chosen = linkedSetOf<Int>()
        val known = scores.withIndex().filter { it.value != null }
        if (known.size >= 2) {
            chosen += known.maxBy { it.value!! }.index
            chosen += known.minBy { it.value!! }.index
        }
        // Fill with evenly spaced frames that aren't taken yet.
        var k = 0
        while (chosen.size < n && k < count * 2) {
            val slot = k % n
            val idx = ((slot + 0.5) * count / n).toInt().coerceIn(0, count - 1)
            val near = (0 until count).sortedBy { abs(it - idx) }.firstOrNull { it !in chosen }
            if (near != null) chosen += near
            k++
        }
        return chosen.sorted().take(n)
    }

    /** Scale factor (≤ 1) that brings the longest side of a [w]×[h] image down to [maxSide]. */
    fun scaleToFit(w: Int, h: Int, maxSide: Int): Float {
        val longest = max(w, h)
        return if (longest <= maxSide || longest <= 0) 1f else maxSide.toFloat() / longest
    }

    /** JPEG qualities to try, best first, until a photo fits its byte limit. */
    fun qualitySteps(start: Int): List<Int> = listOf(start, start - 8, start - 16, start - 26, 50).filter { it in 40..100 }.distinct()
}

/**
 * The on-screen words for each server challenge step. The server sends the list and its order (6.0 server: front,
 * turn_left / turn_right in a random order, nod; "blink" from the first contract draft is still understood).
 * Unknown steps fall back to "Look straight".
 */
object Challenge {
    fun prompt(step: String): String = when (step) {
        "front" -> "Look straight"
        "turn_left" -> "Turn your head left"
        "turn_right" -> "Turn your head right"
        "blink" -> "Blink"
        "smile" -> "Smile"
        "nod" -> "Nod your head"
        else -> "Look straight"
    }

    /** Frames to send for a step: 4 for a nod or a blink (to catch the movement), 3 otherwise. Never more than 16 overall. */
    fun framesFor(step: String, steps: Int): Int {
        val wanted = if (step == "blink" || step == "nod") 4 else 3
        val budget = 16 / max(1, steps)
        return wanted.coerceAtMost(budget).coerceAtLeast(2)
    }
}

/**
 * Decides when the ID photo is good to take by itself: sharp ([laplacianVariance] over [sharpThreshold]), bright
 * enough, and steady (thumbnail barely changing) for [steadyFrames] frames in a row. Not thread-safe: feed it from
 * the one analysis thread.
 */
class SharpnessGate(
    private val sharpThreshold: Double = 90.0,
    private val steadyThreshold: Double = 5.0,
    private val steadyFrames: Int = 5,
    private val minLuma: Double = 55.0,
) {
    enum class Hint { NONE, DARK, BLURRY, HOLD_STILL, READY }

    private var last: IntArray? = null
    private var run = 0
    var lastSharpness = 0.0
        private set

    fun reset() { last = null; run = 0 }

    /** One analysed frame; returns what to tell the person. READY = capture now. */
    fun feed(l: Luma, card: LumaBox): Hint {
        val thumb = FrameMath.thumbnail(l, card)
        val prev = last
        last = thumb
        val bright = FrameMath.meanLuma(l, card)
        if (bright < minLuma) { run = 0; return Hint.DARK }
        val sharp = FrameMath.laplacianVariance(l, card)
        lastSharpness = sharp
        val moving = prev != null && FrameMath.meanAbsDiff(prev, thumb) > steadyThreshold
        if (moving) { run = 0; return Hint.HOLD_STILL }
        if (sharp < sharpThreshold) { run = 0; return Hint.BLURRY }
        run++
        return if (run >= steadyFrames) Hint.READY else Hint.NONE
    }
}
