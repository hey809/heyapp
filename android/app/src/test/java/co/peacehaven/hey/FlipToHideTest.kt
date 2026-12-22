package co.peacehaven.hey

import co.peacehaven.hey.security.FaceDownTracker
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.cos
import kotlin.math.sin

/** Day 4: the face-down maths behind flip to hide (security/FaceDown.kt). */
class FlipToHideTest {
    private val g = 9.81f
    private val ms = 1_000_000L

    /** A gravity sample for the screen tilted [deg] away from flat face down (0 = flat face down, 180 = face up). */
    private fun tilt(deg: Double, size: Float = g): FloatArray {
        val r = Math.toRadians(deg)
        return floatArrayOf(0f, (size * sin(r)).toFloat(), (-size * cos(r)).toFloat())
    }

    /** Feeds [samples] every [stepMs] from [startMs] and returns how many times it fired. */
    private fun FaceDownTracker.run(samples: List<FloatArray>, startMs: Long = 0, stepMs: Long = 60): Int {
        var fired = 0
        samples.forEachIndexed { i, s -> if (feed(s[0], s[1], s[2], (startMs + i * stepMs) * ms)) fired++ }
        return fired
    }

    @Test fun flatFaceDownFiresOnceAfterTheHold() {
        val t = FaceDownTracker()
        // 0..360 ms: not yet
        assertEquals(0, t.run(List(7) { tilt(0.0) }))
        // 420 ms: fires
        assertTrue(t.feed(0f, 0f, -g, 420 * ms))
        // staying down: never again
        assertEquals(0, t.run(List(30) { tilt(0.0) }, startMs = 480))
    }

    @Test fun faceUpNeverFires() {
        assertEquals(0, FaceDownTracker().run(List(50) { tilt(180.0) }))
    }

    @Test fun standingUprightOrOnItsSideNeverFires() {
        assertEquals(0, FaceDownTracker().run(List(50) { tilt(90.0) }))
        assertEquals(0, FaceDownTracker().run(List(50) { floatArrayOf(g, 0f, 0f) }))
    }

    @Test fun tiltedFaceDownStillCounts() {
        // On a camera bump, a cushion or a lap: 25° off flat.
        assertEquals(1, FaceDownTracker().run(List(12) { tilt(25.0) }))
        assertEquals(0, FaceDownTracker().run(List(12) { tilt(35.0) })) // 35° off is not "face down" to start with
    }

    @Test fun jitterAtTheEdgeDoesNotRestartTheHold() {
        // D2's iOS case: set down a little crooked, swinging between 25° and 45° off flat. 45° is outside the entry
        // cone (0.87 g) but inside the stay cone (0.6 g), so the count goes on.
        val wobble = List(12) { i -> tilt(if (i % 2 == 0) 25.0 else 45.0) }
        assertEquals(1, FaceDownTracker().run(wobble))
    }

    @Test fun handShakeOnTheRawAccelerometerStillFires() {
        // The old bug: raw accelerometer, face down in a hand, z wobbling ±1.5 m/s² around -9.8. Every sample that rose
        // above -8.5 restarted the 400 ms, so it never fired. Smoothed and angle-based, it fires.
        val shake = List(20) { i -> floatArrayOf(0.6f * ((i % 3) - 1), 0.8f, -9.8f + if (i % 2 == 0) 1.6f else -1.4f) }
        assertEquals(1, FaceDownTracker(smooth = true).run(shake))
    }

    @Test fun briefFaceDownDoesNotFire() {
        // Turned over and straight back (a quick glance at the back of the phone): 200 ms face down.
        val samples = List(4) { tilt(0.0) } + List(10) { tilt(180.0) }
        assertEquals(0, FaceDownTracker().run(samples))
    }

    @Test fun turningBackUpBreaksTheHold() {
        val samples = List(5) { tilt(0.0) } + List(2) { tilt(90.0) } + List(5) { tilt(0.0) }
        assertEquals(0, FaceDownTracker().run(samples)) // two 300 ms spells, neither long enough
    }

    @Test fun firesAgainOnlyAfterTurningBackUp() {
        val t = FaceDownTracker()
        assertEquals(1, t.run(List(10) { tilt(0.0) }))
        // Lifted to 60° off (not yet back up) and down again: no second fire.
        assertEquals(0, t.run(List(3) { tilt(60.0) } + List(10) { tilt(0.0) }, startMs = 600))
        // Turned face up, then face down again: a second fire.
        assertEquals(1, t.run(List(3) { tilt(180.0) } + List(10) { tilt(0.0) }, startMs = 1500))
    }

    @Test fun swingingAndFreeFallAreIgnoredNotCounted() {
        // Not ~1 g: thrown, dropped or swung hard. Ignored, so it neither fires nor resets a hold in progress.
        assertNull(FaceDownTracker.cosDown(0f, 0f, -2f))
        assertNull(FaceDownTracker.cosDown(0f, 0f, -25f))
        assertNull(FaceDownTracker.cosDown(Float.NaN, 0f, -9.8f))
        assertNotNull(FaceDownTracker.cosDown(0f, 0f, -9.8f))
        assertEquals(0, FaceDownTracker().run(List(20) { tilt(0.0, size = 2f) }))
        val t = FaceDownTracker()
        val samples = List(4) { tilt(0.0) } + List(2) { tilt(0.0, size = 25f) } + List(2) { tilt(0.0) }
        assertEquals(1, t.run(samples)) // 0..420 ms with two odd samples in the middle: still one hold
    }

    @Test fun aClockThatStepsBackStartsTheHoldAgain() {
        val t = FaceDownTracker()
        assertFalse(t.feed(0f, 0f, -g, 1000 * ms))
        assertFalse(t.feed(0f, 0f, -g, 100 * ms)) // stepped back: new start at 100 ms
        assertFalse(t.feed(0f, 0f, -g, 400 * ms))
        assertTrue(t.feed(0f, 0f, -g, 500 * ms))
    }

    @Test fun aGapInTheReadingsStartsTheCountAgain() {
        val t = FaceDownTracker()
        assertFalse(t.feed(0f, 0f, -g, 0))
        assertFalse(t.feed(0f, 0f, -g, 300 * ms))
        assertFalse(t.feed(0f, 0f, -g, 1500 * ms)) // 1.2 s with nothing: start again at 1500
        assertFalse(t.feed(0f, 0f, -g, 1800 * ms))
        assertTrue(t.feed(0f, 0f, -g, 1900 * ms))
    }

    @Test fun resetForgetsEverything() {
        val t = FaceDownTracker()
        assertEquals(1, t.run(List(10) { tilt(0.0) }))
        t.reset()
        assertEquals(1, t.run(List(10) { tilt(0.0) }, startMs = 5000))
    }
}
