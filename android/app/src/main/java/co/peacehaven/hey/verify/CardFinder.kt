package co.peacehaven.hey.verify

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/*
 * Day 4: "is there really an ID card in the frame?" for the ID photo's auto-capture. Plain maths on the luma plane,
 * no Android types, so it is unit-tested with drawn frames (IdCaptureNodTest).
 *
 * The photo used to take itself as soon as the middle of the frame was sharp and steady, so a desk, a keyboard or a
 * shirt was enough. Now it needs, inside and around the on-screen card window:
 *   1. four straight edges (two across, two up and down), each with the SAME brightness step along most of its
 *      length (a card against what is behind it; text and patterns flip sign all the time, so they don't count);
 *   2. the rectangle they make is card-shaped: 1.30 to 1.85 wide per high (ID-1 cards are 1.586, a passport's photo
 *      page about 1.42);
 *   3. it fills a good part of the window (not a small card far away, not a card bigger than the window);
 *   4. writing on it: fine vertical strokes in at least two separate bands from top to bottom;
 *   5. sharp (variance of the Laplacian inside the card) and bright enough;
 *   6. all of the above for a short time in a row with the rectangle not moving (IdFrameGate).
 * A heuristic, not a reader: the server still reads and checks the ID. The shutter button always works too.
 */

/** A luma plane seen the way the person sees it: [at] (x, y) in the upright picture, mapped into the sensor buffer. */
class Upright(val luma: Luma, rotationDegrees: Int) {
    private val r = ((rotationDegrees % 360) + 360) % 360
    val width: Int = if (r % 180 != 0) luma.height else luma.width
    val height: Int = if (r % 180 != 0) luma.width else luma.height

    /** Same mapping as [FrameMath.uprightToSensor], for one pixel. */
    fun at(x: Int, y: Int): Int = when (r) {
        90 -> luma.at(y, luma.height - 1 - x)
        180 -> luma.at(luma.width - 1 - x, luma.height - 1 - y)
        270 -> luma.at(luma.width - 1 - y, x)
        else -> luma.at(x, y)
    }
}

/** What [CardFinder.find] saw. [box] in upright pixels; [fill] = card width / window width. */
data class CardLook(
    val found: Boolean,
    val box: LumaBox? = null,
    val fill: Double = 0.0,
    val aspect: Double = 0.0,
    /** The weakest of the four edges: share of its length with a steady brightness step (0..1). */
    val edges: Double = 0.0,
    /** Bands (of [CardFinder.TEXT_BANDS]) from top to bottom of the card with writing-like strokes. */
    val textBands: Int = 0,
    val brightness: Double = 0.0,
)

object CardFinder {
    const val MIN_ASPECT = 1.30
    const val MAX_ASPECT = 1.85
    /** An edge must show the same brightness step along at least this share of its length. */
    const val MIN_EDGE = 0.7
    /** ... and its steps must agree: |sum of steps| / sum of |steps| along it. */
    const val MIN_AGREE = 0.75
    /** Brightness step (0-255, over two grid steps) that counts as an edge or a stroke. */
    const val EDGE_STEP = 14
    const val STROKE_STEP = 20
    const val TEXT_BANDS = 6
    /** A band "has writing" when this share of its points sit on a stroke. */
    const val TEXT_BAND_MIN = 0.04

    /**
     * Looks for a card around the on-screen card window [guide] (upright pixels). The search reaches 12 % of the
     * window's width past its sides and 30 % of its height above and below, so a card a little bigger than the window
     * is still seen (and reported as too close).
     */
    fun find(u: Upright, guide: LumaBox): CardLook {
        val gw = guide.width
        val gh = guide.height
        if (gw < 40 || gh < 25) return CardLook(false)
        val s = max(1, gw / 160)
        val pad = 3 * s
        val left = max(pad, guide.left - (gw * 0.12).roundToInt())
        val right = min(u.width - pad, guide.right + (gw * 0.12).roundToInt())
        val top = max(pad, guide.top - (gh * 0.30).roundToInt())
        val bottom = min(u.height - pad, guide.bottom + (gh * 0.30).roundToInt())
        val cols = (right - left) / s
        val rows = (bottom - top) / s
        if (cols < 20 || rows < 12) return CardLook(false)
        // Signed brightness steps on a grid: gy across (top / bottom edges), gx up and down (side edges, strokes).
        val gy = IntArray(rows * cols)
        val gx = IntArray(rows * cols)
        var sum = 0L
        for (i in 0 until rows) {
            val y = top + i * s
            for (j in 0 until cols) {
                val x = left + j * s
                gy[i * cols + j] = u.at(x, y + s) - u.at(x, y - s)
                gx[i * cols + j] = u.at(x + s, y) - u.at(x - s, y)
                sum += u.at(x, y)
            }
        }
        val brightness = sum.toDouble() / (rows * cols)
        fun rowOf(y: Int) = ((y - top) / s).coerceIn(0, rows - 1)
        fun colOf(x: Int) = ((x - left) / s).coerceIn(0, cols - 1)
        val cx = guide.left + gw / 2
        val cy = guide.top + gh / 2
        val tilt = 2 // grid steps either side, so a card held a few degrees off level still makes one edge

        /** Share of columns j0..j1 where row i (± tilt) has a step of the dominant sign. */
        fun rowCover(i: Int, j0: Int, j1: Int): Double {
            var pos = 0
            var neg = 0
            var n = 0
            var total = 0L
            var magnitude = 0L
            for (j in j0..j1) {
                var best = 0
                for (k in max(0, i - tilt)..min(rows - 1, i + tilt)) {
                    val v = gy[k * cols + j]
                    if (abs(v) > abs(best)) best = v
                }
                if (best >= EDGE_STEP) pos++ else if (best <= -EDGE_STEP) neg++
                total += best
                magnitude += abs(best)
                n++
            }
            // A real edge is one brightness step all along, so the steps also add up instead of cancelling out (a grid
            // of patches, a keyboard or a pattern has steps up and down of every size).
            if (n == 0 || magnitude == 0L || abs(total).toDouble() / magnitude < MIN_AGREE) return 0.0
            return max(pos, neg).toDouble() / n
        }

        fun colCover(j: Int, i0: Int, i1: Int): Double {
            var pos = 0
            var neg = 0
            var n = 0
            var total = 0L
            var magnitude = 0L
            for (i in i0..i1) {
                var best = 0
                for (k in max(0, j - tilt)..min(cols - 1, j + tilt)) {
                    val v = gx[i * cols + k]
                    if (abs(v) > abs(best)) best = v
                }
                if (best >= EDGE_STEP) pos++ else if (best <= -EDGE_STEP) neg++
                total += best
                magnitude += abs(best)
                n++
            }
            // A real edge is one brightness step all along, so the steps also add up instead of cancelling out (a grid
            // of patches, a keyboard or a pattern has steps up and down of every size).
            if (n == 0 || magnitude == 0L || abs(total).toDouble() / magnitude < MIN_AGREE) return 0.0
            return max(pos, neg).toDouble() / n
        }

        /** Up to 3 strongest local peaks of [cover] over [a]..[b] that reach [MIN_EDGE]. */
        fun peaks(a: Int, b: Int, cover: (Int) -> Double): List<Pair<Int, Double>> {
            if (b < a) return emptyList()
            val c = DoubleArray(b - a + 1) { cover(a + it) }
            val out = ArrayList<Pair<Int, Double>>()
            for (k in c.indices) {
                if (c[k] < MIN_EDGE) continue
                val l = if (k > 0) c[k - 1] else -1.0
                val r = if (k < c.size - 1) c[k + 1] else -1.0
                if (c[k] >= l && c[k] > r) out += (a + k) to c[k]
            }
            return out.sortedByDescending { it.second }.take(3)
        }

        // Top and bottom edges, measured across the middle of the window.
        val midJ0 = colOf(cx - (gw * 0.22).toInt())
        val midJ1 = colOf(cx + (gw * 0.22).toInt())
        val tops = peaks(0, rowOf(cy - (gh * 0.12).toInt())) { rowCover(it, midJ0, midJ1) }
        val bottoms = peaks(rowOf(cy + (gh * 0.12).toInt()), rows - 1) { rowCover(it, midJ0, midJ1) }
        var best: CardLook? = null
        var bestScore = -1.0
        for ((ti, tc) in tops) for ((bi, bc) in bottoms) {
            if (bi - ti < 6) continue
            // Side edges, measured over the middle 60 % of the rows between them.
            val span = bi - ti
            val i0 = ti + (span * 0.2).toInt()
            val i1 = bi - (span * 0.2).toInt()
            val lefts = peaks(0, colOf(cx - (gw * 0.20).toInt())) { colCover(it, i0, i1) }
            val rights = peaks(colOf(cx + (gw * 0.20).toInt()), cols - 1) { colCover(it, i0, i1) }
            for ((li, lc) in lefts) for ((ri, rc) in rights) {
                val w = (ri - li).toDouble()
                val aspect = w / span
                if (aspect < MIN_ASPECT || aspect > MAX_ASPECT) continue
                // The edges across must run along the card's own width too (not just across the middle).
                val tc2 = rowCover(ti, li + (w * 0.1).toInt(), ri - (w * 0.1).toInt())
                val bc2 = rowCover(bi, li + (w * 0.1).toInt(), ri - (w * 0.1).toInt())
                val score = minOf(tc, bc, lc, rc, tc2, bc2)
                if (score < MIN_EDGE || score <= bestScore) continue
                val box = LumaBox(left + li * s, top + ti * s, left + ri * s, top + bi * s)
                bestScore = score
                best = CardLook(
                    found = true, box = box, fill = box.width.toDouble() / gw, aspect = aspect, edges = score,
                    textBands = textBands(gx, cols, li, ti, ri, bi), brightness = brightness,
                )
            }
        }
        return best ?: CardLook(false, brightness = brightness)
    }

    /** Bands with writing inside the card (grid li..ri × ti..bi, 10 % in from each edge, so the edges don't count). */
    private fun textBands(gx: IntArray, cols: Int, li: Int, ti: Int, ri: Int, bi: Int): Int {
        val w = ri - li
        val h = bi - ti
        val j0 = li + max(1, w / 10)
        val j1 = ri - max(1, w / 10)
        val i0 = ti + max(1, h / 10)
        val i1 = bi - max(1, h / 10)
        if (j1 <= j0 || i1 <= i0) return 0
        var bands = 0
        for (b in 0 until TEXT_BANDS) {
            val a = i0 + (i1 - i0) * b / TEXT_BANDS
            val z = i0 + (i1 - i0) * (b + 1) / TEXT_BANDS
            var hit = 0
            var n = 0
            for (i in a until max(a + 1, z)) for (j in j0 until j1) {
                if (abs(gx[i * cols + j]) >= STROKE_STEP) hit++
                n++
            }
            if (n > 0 && hit.toDouble() / n >= TEXT_BAND_MIN) bands++
        }
        return bands
    }

    /** Mean brightness (0-255) inside [box], every [step]th pixel. */
    fun mean(u: Upright, box: LumaBox, step: Int = 4): Double {
        var sum = 0L
        var n = 0
        var y = max(0, box.top)
        while (y < min(box.bottom, u.height)) {
            var x = max(0, box.left)
            while (x < min(box.right, u.width)) { sum += u.at(x, y); n++; x += step }
            y += step
        }
        return if (n == 0) 0.0 else sum.toDouble() / n
    }

    /** Variance of the 4-neighbour Laplacian inside [box] (upright pixels) on a grid of [step]: low = blurred. */
    fun sharpness(u: Upright, box: LumaBox, step: Int = 2): Double {
        val x0 = max(box.left, step)
        val y0 = max(box.top, step)
        val x1 = min(box.right, u.width - step)
        val y1 = min(box.bottom, u.height - step)
        var sum = 0.0
        var sumSq = 0.0
        var n = 0
        var y = y0
        while (y < y1) {
            var x = x0
            while (x < x1) {
                val v = (u.at(x - step, y) + u.at(x + step, y) + u.at(x, y - step) + u.at(x, y + step) - 4 * u.at(x, y)).toDouble()
                sum += v; sumSq += v * v; n++
                x += step
            }
            y += step
        }
        if (n < 2) return 0.0
        val mean = sum / n
        return max(0.0, sumSq / n - mean * mean)
    }
}

/**
 * Decides when the ID photo takes itself, from one analysed frame at a time: a card is found ([CardFinder]), it is
 * the right size, has writing, is sharp and bright, and has stayed put for [steadyMs] (and at least [steadyFrames]
 * frames). Each frame returns what to tell the person. Not thread-safe: feed it from the one analysis thread.
 */
class IdFrameGate(
    private val minFill: Double = 0.62,
    private val maxFill: Double = 1.10,
    private val minTextBands: Int = 2,
    private val sharpThreshold: Double = 90.0,
    private val minLuma: Double = 55.0,
    /** The card may move this share of the window's width between frames and still count as held still. */
    private val maxShift: Double = 0.03,
    private val steadyMs: Long = 700,
    private val steadyFrames: Int = 4,
) {
    enum class Hint { NONE, NO_CARD, MOVE_CLOSER, TOO_CLOSE, DARK, NO_TEXT, BLURRY, HOLD_STILL, STEADYING, READY }

    private var lastBox: LumaBox? = null
    private var since = -1L
    private var frames = 0

    /** 0..1 while the card is held still (STEADYING), for the frame's colour; 1 at READY. */
    var steady = 0.0
        private set
    var last: CardLook = CardLook(false)
        private set

    fun reset() { lastBox = null; since = -1L; frames = 0; steady = 0.0 }

    private fun miss(h: Hint): Hint { lastBox = null; since = -1L; frames = 0; steady = 0.0; return h }

    fun feed(u: Upright, guide: LumaBox, nowMs: Long): Hint {
        val look = CardFinder.find(u, guide)
        last = look
        if (!look.found || look.box == null) return miss(if (look.brightness in 1.0..minLuma) Hint.DARK else Hint.NO_CARD)
        val box = look.box
        if (look.fill < minFill) return miss(Hint.MOVE_CLOSER)
        if (look.fill > maxFill) return miss(Hint.TOO_CLOSE)
        if (CardFinder.mean(u, box) < minLuma) return miss(Hint.DARK)
        if (look.textBands < minTextBands) return miss(Hint.NO_TEXT)
        val prev = lastBox
        lastBox = box
        val limit = guide.width * maxShift
        val moved = prev != null && maxOf(
            abs(prev.left - box.left), abs(prev.right - box.right), abs(prev.top - box.top), abs(prev.bottom - box.bottom),
        ) > limit
        if (moved) { since = -1L; frames = 0; steady = 0.0; return Hint.HOLD_STILL }
        if (CardFinder.sharpness(u, box) < sharpThreshold) { since = -1L; frames = 0; steady = 0.0; return Hint.BLURRY }
        if (since < 0) since = nowMs
        frames++
        val held = nowMs - since
        steady = (held.toDouble() / steadyMs).coerceIn(0.0, 1.0)
        return if (held >= steadyMs && frames >= steadyFrames) { steady = 1.0; Hint.READY } else Hint.STEADYING
    }
}
