package co.peacehaven.hey

import co.peacehaven.hey.verify.CardFinder
import co.peacehaven.hey.verify.FrameMath
import co.peacehaven.hey.verify.IdFrameGate
import co.peacehaven.hey.verify.Luma
import co.peacehaven.hey.verify.LumaBox
import co.peacehaven.hey.verify.NodGuide
import co.peacehaven.hey.verify.Upright
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.random.Random

/**
 * Day 4: the ID photo only takes itself when a card is really in the frame (CardFinder / IdFrameGate), and the nod
 * step's on-screen guidance (NodGuide). Frames are drawn here: no real ID or face is used.
 */
class IdCaptureNodTest {

    // An upright 480×640 picture (portrait phone); the card window as on a 1080×1920-ish preview: 86 % wide, ID-1.
    private val W = 480
    private val H = 640
    private val guide: LumaBox get() {
        val w = (W * 0.86).toInt()
        val h = (w / 1.586).toInt()
        return LumaBox((W - w) / 2, (H - h) / 2, (W - w) / 2 + w, (H - h) / 2 + h)
    }

    /** Picture with a [cw]-wide card of [aspect] centred at ([cx], [cy]); [text] draws rows of letter-like marks. */
    private fun scene(
        cw: Int = (guide.width * 0.95).toInt(), aspect: Double = 1.586, cx: Int = W / 2, cy: Int = H / 2,
        text: Boolean = true, bg: Int = 45, card: Int = 205, noise: Int = 6, seed: Int = 1,
    ): IntArray {
        val r = Random(seed)
        val ch = (cw / aspect).toInt()
        val l = cx - cw / 2
        val t = cy - ch / 2
        val px = IntArray(W * H)
        for (y in 0 until H) for (x in 0 until W) {
            val inCard = x in l until l + cw && y in t until t + ch
            var v = if (inCard) card else bg
            if (inCard && text) {
                // 7 text lines across the card, each made of 4×9 px dark marks 3 px apart, with word gaps.
                val ly = (y - t - ch / 6)
                val line = ly / (ch / 9)
                val inLine = ly >= 0 && line < 7 && ly % (ch / 9) < 9
                val lx = x - l - cw / 10
                if (inLine && lx in 0 until cw * 8 / 10 && lx % 7 < 4 && (lx / 40 + line) % 5 != 0) v = 40
            }
            px[y * W + x] = (v + r.nextInt(-noise, noise + 1)).coerceIn(0, 255)
        }
        return px
    }

    private fun upright(px: IntArray, rotation: Int = 0): Upright {
        // Build the sensor buffer that, turned by [rotation] clockwise, gives [px].
        val sw = if (rotation % 180 != 0) H else W
        val sh = if (rotation % 180 != 0) W else H
        val d = ByteArray(sw * sh)
        val probe = Upright(Luma(ByteArray(sw * sh), sw, sh), rotation)
        check(probe.width == W && probe.height == H)
        // Fill by asking where each upright pixel lives: write through a marker pass.
        for (y in 0 until H) for (x in 0 until W) {
            val (sx, sy) = when (rotation) {
                90 -> y to (sh - 1 - x)
                180 -> (sw - 1 - x) to (sh - 1 - y)
                270 -> (sw - 1 - y) to x
                else -> x to y
            }
            d[sy * sw + sx] = px[y * W + x].toByte()
        }
        return Upright(Luma(d, sw, sh), rotation)
    }

    private fun blur(px: IntArray, radius: Int): IntArray {
        val out = IntArray(px.size)
        for (y in 0 until H) for (x in 0 until W) {
            var s = 0; var n = 0
            for (dy in -radius..radius step 2) for (dx in -radius..radius step 2) {
                val yy = (y + dy).coerceIn(0, H - 1); val xx = (x + dx).coerceIn(0, W - 1)
                s += px[yy * W + xx]; n++
            }
            out[y * W + x] = s / n
        }
        return out
    }

    /** Feeds the same picture [n] times, 66 ms apart (15 fps); returns every hint. */
    private fun run(gate: IdFrameGate, u: Upright, n: Int = 15, start: Long = 0, window: LumaBox = guide): List<IdFrameGate.Hint> =
        (0 until n).map { gate.feed(u, window, start + it * 66L) }

    @Test fun cardWithTextIsFoundAndShaped() {
        val look = CardFinder.find(upright(scene()), guide)
        assertTrue("found", look.found)
        assertEquals(1.586, look.aspect, 0.12)
        assertEquals(0.95, look.fill, 0.06)
        assertTrue("text bands ${look.textBands}", look.textBands >= 3)
    }

    @Test fun takesItselfOnlyAfterHoldingStill() {
        val gate = IdFrameGate()
        val hints = run(gate, upright(scene()))
        assertEquals(IdFrameGate.Hint.STEADYING, hints.first())
        val firstReady = hints.indexOf(IdFrameGate.Hint.READY)
        assertTrue("ready after ~0.7 s, got $hints", firstReady in 10..12)
    }

    @Test fun nothingInTheFrameNeverFires() {
        val empty = IntArray(W * H) { 120 }
        val hints = run(IdFrameGate(), upright(empty), 30)
        assertTrue(hints.all { it == IdFrameGate.Hint.NO_CARD })
    }

    @Test fun sharpRandomTextureIsNotACard() {
        // A busy, sharp scene (a keyboard, a patterned shirt): lots of edges, no card.
        val r = Random(7)
        val busy = IntArray(W * H)
        for (by in 0 until H / 8) for (bx in 0 until W / 8) {
            val v = r.nextInt(30, 230)
            for (y in 0 until 8) for (x in 0 until 8) busy[(by * 8 + y) * W + bx * 8 + x] = v
        }
        val hints = run(IdFrameGate(), upright(busy), 30)
        assertFalse(hints.contains(IdFrameGate.Hint.READY))
        val look = CardFinder.find(upright(busy), guide)
        assertFalse("$look", look.found)
    }

    @Test fun blankCardShapeWithoutWritingDoesNotFire() {
        val hints = run(IdFrameGate(), upright(scene(text = false)), 30)
        assertTrue(hints.all { it == IdFrameGate.Hint.NO_TEXT })
    }

    @Test fun wrongShapeIsNotACard() {
        // A phone (about 2:1) or a square note.
        assertFalse(CardFinder.find(upright(scene(aspect = 2.1, cw = (guide.width * 0.9).toInt())), guide).found)
        assertFalse(CardFinder.find(upright(scene(aspect = 1.0, cw = (guide.width * 0.7).toInt())), guide).found)
    }

    @Test fun smallCardSaysMoveCloser() {
        val hints = run(IdFrameGate(), upright(scene(cw = (guide.width * 0.5).toInt())), 20)
        assertTrue("$hints", hints.all { it == IdFrameGate.Hint.MOVE_CLOSER })
    }

    @Test fun cardBiggerThanTheWindowSaysTooClose() {
        // A smaller window (70 % of the width) so the bigger card still fits in the picture.
        val small = LumaBox(W * 15 / 100, H / 2 - (W * 0.35 / 1.586).toInt(), W * 85 / 100, H / 2 + (W * 0.35 / 1.586).toInt())
        val hints = run(IdFrameGate(), upright(scene(cw = (small.width * 1.2).toInt())), 5, window = small)
        assertTrue("$hints", hints.all { it == IdFrameGate.Hint.TOO_CLOSE })
    }

    @Test fun passportPageShapeIsAccepted() {
        val look = CardFinder.find(upright(scene(aspect = 1.42, cw = (guide.width * 0.85).toInt())), guide)
        assertTrue(look.found)
        assertEquals(1.42, look.aspect, 0.12)
    }

    @Test fun blurredCardDoesNotFire() {
        val hints = run(IdFrameGate(), upright(blur(scene(), 6)), 30)
        assertFalse("$hints", hints.contains(IdFrameGate.Hint.READY))
    }

    @Test fun darkSceneSaysMoreLight() {
        val hints = run(IdFrameGate(), upright(scene(bg = 10, card = 40, noise = 2)), 5)
        assertTrue("$hints", hints.all { it == IdFrameGate.Hint.DARK || it == IdFrameGate.Hint.NO_CARD })
        assertTrue(hints.contains(IdFrameGate.Hint.DARK))
    }

    @Test fun movingCardRestartsTheWait() {
        val gate = IdFrameGate()
        val a = upright(scene(cx = W / 2 - 20))
        val b = upright(scene(cx = W / 2 + 20))
        val hints = (0 until 30).map { gate.feed(if (it % 2 == 0) a else b, guide, it * 66L) }
        assertFalse(hints.contains(IdFrameGate.Hint.READY))
        assertTrue(hints.contains(IdFrameGate.Hint.HOLD_STILL))
    }

    @Test fun slightlyTiltedCardIsStillFound() {
        // About 1.5 degrees: shear the scene.
        val px = scene()
        val out = IntArray(W * H) { 45 }
        for (y in 0 until H) for (x in 0 until W) {
            val sy = y + ((x - W / 2) * 0.026).toInt()
            if (sy in 0 until H) out[y * W + x] = px[sy * W + x]
        }
        assertTrue(CardFinder.find(upright(out), guide).found)
    }

    @Test fun sensorRotationIsHandled() {
        for (rot in listOf(90, 180, 270)) {
            val look = CardFinder.find(upright(scene(), rot), guide)
            assertTrue("rotation $rot", look.found)
            assertEquals(1.586, look.aspect, 0.12)
        }
    }

    @Test fun uprightMatchesFrameMathMapping() {
        // A pixel at upright (x, y) sits inside the sensor box that FrameMath.uprightToSensor gives for it.
        val sw = 640; val sh = 480
        for (rot in listOf(0, 90, 180, 270)) {
            val d = ByteArray(sw * sh)
            val u = Upright(Luma(d, sw, sh), rot)
            val box = FrameMath.uprightToSensor(LumaBox(10, 20, 11, 21), sw, sh, rot)
            d[box.top * sw + box.left] = 99
            assertEquals("rotation $rot", 99, u.at(10, 20))
        }
    }

    // ---- nod ----

    @Test fun nodGoesDownThenBack() {
        val g = NodGuide()
        g.reset(0)
        assertEquals("Nod: lower your chin a little", g.prompt())
        g.feed(face = true, progress = 0.0, pitchDeg = 3.0, done = false, nowMs = 300)
        assertEquals(NodGuide.Phase.FIRST, g.phase)
        // The server's hint is shown as it is (D5 contract); without one, the app's own tip.
        assertEquals("Nod down, then up", g.tip("Nod down, then up", 300))
        assertEquals("Slowly, like a small yes", g.tip(null, 300))
        g.feed(face = true, progress = 0.5, pitchDeg = 9.0, done = false, nowMs = 600)
        assertEquals(NodGuide.Phase.BACK, g.phase)
        assertEquals(1, g.firstWay)
        assertEquals("Now look straight ahead again", g.prompt())
        assertEquals("Look straight", g.tip("Look straight", 700))
        assertEquals("Lift your chin back up", g.tip(null, 700))
        g.feed(face = true, progress = 1.0, pitchDeg = 1.0, done = false, nowMs = 900)
        assertEquals(NodGuide.Phase.DONE, g.phase)
        assertEquals(1f, g.progress)
        assertNull(g.tip(null, 900))
    }

    @Test fun nodUpFirstIsWordedTheOtherWay() {
        val g = NodGuide()
        g.reset(0)
        g.feed(face = true, progress = 0.5, pitchDeg = -8.0, done = false, nowMs = 400)
        assertEquals(-1, g.firstWay)
        assertEquals("Bring your chin back down", g.tip(null, 500))
    }

    @Test fun nodDirectionIsReadFromTheMovementNotTheSign() {
        // The head settled 8 degrees low after the turns, then went UP to +2: that is an upward first half.
        val g = NodGuide()
        g.reset(0)
        g.feed(true, 0.0, 8.0, false, 100)
        g.feed(true, 0.5, 2.0, false, 300)
        assertEquals(-1, g.firstWay)
    }

    @Test fun realProblemsPassThrough() {
        val g = NodGuide()
        g.reset(0)
        assertEquals("Move closer", g.tip("Move closer", 10))
        assertEquals("Bring your face into the oval", g.tip("Bring your face into the oval", 10))
        g.feed(face = true, progress = 0.5, pitchDeg = 8.0, done = false, nowMs = 400)
        assertEquals("More light needed", g.tip("More light needed", 500))
    }

    @Test fun stuckGetsAGentleTip() {
        val g = NodGuide(stuckMs = 8_000)
        g.reset(0)
        g.feed(face = true, progress = 0.0, pitchDeg = 1.0, done = false, nowMs = 1_000)
        assertNotEquals(g.tip(null, 1_000), g.tip(null, 9_000))
        assertTrue(g.tip(null, 9_000)!!.startsWith("Small moves are fine"))
    }

    @Test fun pitchIsSmoothed() {
        val g = NodGuide(window = 3)
        g.reset(0)
        g.feed(true, 0.0, 0.0, false, 0)
        g.feed(true, 0.0, 12.0, false, 1)
        g.feed(true, 0.0, 0.0, false, 2)
        assertEquals(4.0, g.pitch, 1e-9)
        // No face: the meter holds its place instead of jumping to 0.
        g.feed(false, 0.0, 0.0, false, 3)
        assertEquals(4.0, g.pitch, 1e-9)
        assertEquals(1f, NodGuide().apply { feed(true, 0.0, 40.0, false, 0) }.meter())
    }

    @Test fun nodWordsHaveNoEmDash() {
        val g = NodGuide()
        g.reset(0)
        val words = mutableListOf(g.prompt(), g.tip(null, 0), g.tip(null, 99_000))
        g.feed(true, 0.5, 8.0, false, 1); words += listOf(g.prompt(), g.tip(null, 2), g.tip(null, 99_000))
        g.feed(true, 0.5, -8.0, false, 1)
        assertTrue(words.filterNotNull().none { it.contains('\u2014') }) // dash-scan: ok
    }
}
