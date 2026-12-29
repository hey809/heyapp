package co.peacehaven.hey

import co.peacehaven.hey.verify.ViewOnceBlock
import co.peacehaven.hey.verify.ViewOnceChecks
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 5 (B4, N5-B4-2): the view-once photo stayed on screen on the word of a frame that could be any age.
 *
 * The viewer drew the photo while the LAST analysed camera frame had passed. Nothing asked when that frame was. So
 * whenever frames stopped coming, the last "pass" stood for as long as the screen stayed up, with no check running:
 *  - back from Home or Recents: the camera had been stopped, and the photo was drawn at once on the verdict from
 *    before leaving, until the camera had started again and delivered a frame (about a second, every time, as often
 *    as wanted, with no face in front of the phone and another camera pointed at it);
 *  - split screen or a floating window on Android 10 and later: Hey stays resumed while the app beside it takes the
 *    camera (the focused app wins it), so the frames stop for good and the photo stays.
 *
 * Now a pass only counts while it is fresh ([ViewOnceChecks.checksLive]): a frame was analysed, after the last time
 * Hey came back to the front, and no longer than [ViewOnceChecks.STALE_MS] ago. Otherwise the photo is hidden (not
 * destroyed) until a new frame passes.
 */
class ViewOnceLiveN5Test {

    private val now = 5_000_000L

    private fun shows(lastFrameAt: Long, at: Long = now, passing: Boolean = true, block: ViewOnceBlock? = null, ready: Boolean = true, front: Boolean = true) =
        ViewOnceChecks.mayShowNow(block, passing, ready, front, lastFrameAt, at)

    @Test
    fun `no frame analysed yet means the photo is not shown`() {
        assertFalse(ViewOnceChecks.checksLive(lastFrameAtMs = 0, nowMs = now))
        assertFalse(shows(lastFrameAt = 0))
    }

    @Test
    fun `a pass counts only while it is fresh`() {
        assertTrue(shows(lastFrameAt = now))
        assertTrue(shows(lastFrameAt = now - 100))
        assertTrue(shows(lastFrameAt = now - ViewOnceChecks.STALE_MS))
        assertFalse("one millisecond too old", shows(lastFrameAt = now - ViewOnceChecks.STALE_MS - 1))
        assertFalse("the camera was taken by the app beside Hey a minute ago", shows(lastFrameAt = now - 60_000))
    }

    @Test
    fun `back from Home the old pass does not put the photo on screen`() {
        // The viewer was passing, left for ten seconds and came back: the screen forgets the frame time on resume (0).
        assertFalse(shows(lastFrameAt = 0, at = now + 10_000))
        // Even a quick round trip inside the stale window shows nothing until a NEW frame has been analysed.
        assertFalse(shows(lastFrameAt = 0, at = now + 300))
        assertTrue(shows(lastFrameAt = now + 900, at = now + 1_000))
    }

    @Test
    fun `the screen's clock tick may be a little older than the newest frame`() {
        // The tick is refreshed a few times a second, frames arrive in between: a frame "from the future" is fresh.
        assertTrue(ViewOnceChecks.checksLive(lastFrameAtMs = now + 200, nowMs = now))
    }

    @Test
    fun `freshness is one more condition and replaces none`() {
        assertFalse(shows(lastFrameAt = now, passing = false))
        assertFalse(shows(lastFrameAt = now, ready = false))
        assertFalse(shows(lastFrameAt = now, front = false))
        for (b in ViewOnceBlock.entries) assertFalse(shows(lastFrameAt = now, block = b))
    }

    @Test
    fun `the stale limit is short enough to matter and long enough for a slow phone`() {
        // A frame takes 0.1 to 0.4 s to analyse on the phones Hey supports: two seconds is several frames missed in
        // a row, never one slow frame.
        assertTrue(ViewOnceChecks.STALE_MS in 1_000L..3_000L)
    }
}
