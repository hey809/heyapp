package co.peacehaven.hey.security

import kotlin.math.sqrt

/**
 * Flip to hide, the maths only (no Android types, so FlipToHideTest runs it on the JVM).
 *
 * Feed it gravity samples (x, y, z in m/s², phone axes: z comes out of the screen) with their time in nanoseconds.
 * [feed] returns true exactly once per flip: when the screen has pointed at the floor for [holdNanos] without a break.
 * It fires again only after the phone has clearly been turned back up ([REARM]).
 *
 * Day 4: the first version fired on raw accelerometer z < -8.5 m/s² for 400 ms, and ONE sample above -8.5 started the
 * 400 ms again. Held in a hand, the raw accelerometer also carries the hand's own movement (1 to 2 m/s² of shake), so a
 * phone turned face down in the hand kept resetting and never fired; a phone resting on its camera bump or on a sofa
 * cushion sat close to the line too. Now:
 *  - the angle is used, not raw z: cos = z / |g|, so the reading doesn't depend on how hard the hand moves;
 *  - entering "face down" needs the screen within about 30° of straight down ([DOWN_ENTER], 0.87 g along the
 *    screen), but once there it stays face down until it is more than about 53° off ([DOWN_STAY], 0.6 g), so a phone
 *    set down a little crooked doesn't keep restarting the timer (the same numbers as iOS, FlipToHide.swift);
 *  - times are the sensor's own monotonic clock (SensorEvent.timestamp), and a gap of more than [GAP_MS] between
 *    samples starts the count again (the sensor was paused: nothing says the phone stayed down meanwhile);
 *  - samples whose size is nowhere near 1 g (the phone is being swung or thrown, [MIN_G]..[MAX_G]) are skipped: they
 *    neither count towards the hold nor reset it;
 *  - with [smooth] (plain accelerometer, no fused gravity sensor on this phone) a low-pass filter takes the hand's
 *    movement out first.
 */
class FaceDownTracker(
    private val holdNanos: Long = HOLD_MS * 1_000_000L,
    private val smooth: Boolean = false,
) {
    private var downSince = NONE
    private var fired = false
    private var gx = 0f
    private var gy = 0f
    private var gz = 0f
    private var primed = false
    private var lastT = NONE

    /** True while the phone is (still) counted as face down. */
    var isDown = false
        private set

    fun reset() {
        downSince = NONE; fired = false; isDown = false; primed = false; lastT = NONE
    }

    fun feed(x: Float, y: Float, z: Float, tNanos: Long): Boolean {
        val (sx, sy, sz) = if (smooth) lowPass(x, y, z) else Triple(x, y, z)
        val gap = lastT != NONE && tNanos - lastT > GAP_MS * 1_000_000L
        lastT = tNanos
        val c = cosDown(sx, sy, sz) ?: return false // not a usable gravity reading: ignore this sample
        isDown = if (isDown) c <= DOWN_STAY else c <= DOWN_ENTER
        if (!isDown) {
            downSince = NONE
            if (c >= REARM) fired = false
            return false
        }
        // A gap in the readings, or a clock that stepped back on some sensors: start the count again.
        if (downSince == NONE || gap || tNanos < downSince) downSince = tNanos
        if (!fired && tNanos - downSince >= holdNanos) {
            fired = true
            return true
        }
        return false
    }

    private fun lowPass(x: Float, y: Float, z: Float): Triple<Float, Float, Float> {
        if (!primed) { gx = x; gy = y; gz = z; primed = true } else {
            gx = ALPHA * gx + (1 - ALPHA) * x
            gy = ALPHA * gy + (1 - ALPHA) * y
            gz = ALPHA * gz + (1 - ALPHA) * z
        }
        return Triple(gx, gy, gz)
    }

    companion object {
        const val HOLD_MS = 400L
        /** cos of the angle between the screen's outward direction and "up": -1 is flat face down. */
        const val DOWN_ENTER = -0.87f // about 30° from flat face down (iOS: 0.87 g)
        const val DOWN_STAY = -0.60f  // about 53° (iOS: 0.6 g)
        const val REARM = -0.30f      // turned well back up (more than about 72° from face down)
        /** Readings further apart than this restart the hold (iOS: 1 s). */
        const val GAP_MS = 1_000L
        const val MIN_G = 6.0f
        const val MAX_G = 14.0f
        /** Low-pass weight for the raw accelerometer at about 15 samples a second (time constant about 0.25 s). */
        const val ALPHA = 0.8f
        private const val NONE = Long.MIN_VALUE

        /** z / |g|, or null when |g| is not close enough to 1 g to say which way is down. */
        fun cosDown(x: Float, y: Float, z: Float): Float? {
            val g = sqrt(x * x + y * y + z * z)
            if (g.isNaN() || g < MIN_G || g > MAX_G) return null
            return z / g
        }
    }
}
