package co.peacehaven.hey.verify

/**
 * Day 4: the on-screen side of the "nod your head" step. The SERVER still decides (POST /api/verify/face/pose: it
 * measures the head's pitch against the "look straight" frames and moves `progress` 0 → 0.5 when it saw the head go
 * one way, → 1 when it came back). This only turns its answers into clear words and a live tilt meter:
 *   - two halves, each with its own instruction: "Lower your chin a little" → "Now look straight ahead again";
 *     the second half's words follow the way the head actually went first (down, or up if the server accepts that);
 *   - the server's pitch (degrees, > 0 = chin down) smoothed with a moving average, so the meter doesn't jitter;
 *   - the server's hint is always shown as it is (D5 contract, same as iOS); when it has none, a half-specific tip,
 *     and after [stuckMs] with no progress a gentle one ("Small moves are fine…").
 * It never chooses or drops frames: every frame is sent, the server measures the pitch itself.
 * No Android types: unit-tested in IdCaptureNodTest.
 */
class NodGuide(private val window: Int = 3, private val stuckMs: Long = 8_000) {
    enum class Phase { FIRST, BACK, DONE }

    var phase = Phase.FIRST
        private set
    /** Smoothed pitch in degrees (> 0 = chin down), from the server's answers. */
    var pitch = 0.0
        private set
    /** The way the head went in the first half: +1 down, -1 up, 0 not known yet. */
    var firstWay = 0
        private set

    private val recent = ArrayDeque<Double>()
    private var phaseSince = -1L
    // Lowest / highest pitch seen in the first half; the "look straight" baseline (0) counts, as on the server.
    private var lo = 0.0
    private var hi = 0.0

    fun reset(nowMs: Long = 0L) {
        phase = Phase.FIRST; pitch = 0.0; firstWay = 0; recent.clear(); phaseSince = nowMs; lo = 0.0; hi = 0.0
    }

    /** One /face/pose answer for the nod step. */
    fun feed(face: Boolean, progress: Double, pitchDeg: Double, done: Boolean, nowMs: Long) {
        if (phaseSince < 0) phaseSince = nowMs
        if (face && phase == Phase.FIRST) { lo = minOf(lo, pitchDeg); hi = maxOf(hi, pitchDeg) }
        if (face) {
            recent.addLast(pitchDeg)
            while (recent.size > window) recent.removeFirst()
            pitch = recent.average()
        }
        val next = when {
            done || progress >= 1.0 -> Phase.DONE
            progress >= 0.5 -> Phase.BACK
            else -> Phase.FIRST
        }
        if (next != phase) {
            if (phase == Phase.FIRST && next != Phase.FIRST) {
                // Which way the head went: further from the lowest pitch seen (down) or from the highest (up), the
                // same test the server makes, so a head that settled a little low or high is still read right.
                val p = if (face) pitchDeg else pitch
                firstWay = if (p - lo >= hi - p) 1 else -1
            }
            phase = next
            phaseSince = nowMs
        }
    }

    /** 0..1 through the nod, for the ring (the server's own progress steps are 0, 0.5, 1). */
    val progress: Float get() = when (phase) { Phase.FIRST -> 0f; Phase.BACK -> 0.5f; Phase.DONE -> 1f }

    /** The big line on screen. */
    fun prompt(): String = when (phase) {
        Phase.FIRST -> "Nod: lower your chin a little"
        Phase.BACK -> "Now look straight ahead again"
        Phase.DONE -> "Done"
    }

    /** The small line under it: the server's hint as it is, or else a tip (gentler when the person seems stuck). */
    fun tip(serverHint: String?, nowMs: Long): String? {
        val h = serverHint?.trim()?.takeIf { it.isNotEmpty() }
        if (h != null) return h
        if (phase == Phase.DONE) return null
        val stuck = phaseSince >= 0 && nowMs - phaseSince >= stuckMs
        return when (phase) {
            Phase.FIRST -> if (stuck) "Small moves are fine. Slowly tip your head down, then back." else "Slowly, like a small yes"
            Phase.BACK -> if (stuck) "Hold your head level, facing the screen" else if (firstWay < 0) "Bring your chin back down" else "Lift your chin back up"
            Phase.DONE -> null
        }
    }

    /** Where to draw the meter's dot: -1 (chin up) .. 1 (chin down), full scale at [fullDeg] degrees. */
    fun meter(fullDeg: Double = 15.0): Float = (pitch / fullDeg).coerceIn(-1.0, 1.0).toFloat()
}
