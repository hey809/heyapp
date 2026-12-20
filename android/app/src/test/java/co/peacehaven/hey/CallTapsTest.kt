package co.peacehaven.hey

import co.peacehaven.hey.net.Live
import co.peacehaven.hey.notify.CallTapAct
import co.peacehaven.hey.notify.CallTaps
import co.peacehaven.hey.notify.Tap
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 2 — the Answer / Decline buttons on a call notification (notify/CallTaps.kt), the rule for reading a
 * notification's extras only once (Tap.isFresh), and when the live connection stays open (net/Live.kt).
 *
 * The bug: Hey closes its WebSocket in the background, so a call that rings while Hey is not on screen arrives by
 * push. Its "Answer" tap reached the view model before the call was known there (activeCall was null) and was
 * dropped; "Decline" likewise — the phone then rang again in the app once the catch-up found the call. Both were
 * also dropped outright behind the lock screen.
 */
class CallTapsTest {

    private val t0 = 1_000_000L

    // ---- Answer ---------------------------------------------------------------------------------------------------

    @Test
    fun `answer on a call already ringing in an open app answers at once`() {
        val q = CallTaps()
        assertEquals(CallTapAct.Answer("c1"), q.onTap(Tap.Answer("c1"), ringing = "c1", open = true, now = t0))
        // and it is used up: the same call ringing again is not answered twice
        assertEquals(CallTapAct.Nothing, q.onRinging("c1", open = true, now = t0 + 10))
    }

    @Test
    fun `answer before the call is known here is held until the call turns up`() {
        val q = CallTaps()
        assertEquals(CallTapAct.Nothing, q.onTap(Tap.Answer("c1"), ringing = null, open = true, now = t0))
        assertEquals(CallTapAct.Answer("c1"), q.onRinging("c1", open = true, now = t0 + 2_000))
    }

    @Test
    fun `a held answer is only for its own call`() {
        val q = CallTaps()
        q.onTap(Tap.Answer("c1"), ringing = null, open = true, now = t0)
        assertEquals(CallTapAct.Nothing, q.onRinging("c2", open = true, now = t0 + 1_000))
        assertEquals(CallTapAct.Answer("c1"), q.onRinging("c1", open = true, now = t0 + 1_500))
    }

    @Test
    fun `answer behind the lock screen waits for the unlock`() {
        val q = CallTaps()
        assertEquals(CallTapAct.Nothing, q.onTap(Tap.Answer("c1"), ringing = "c1", open = false, now = t0))
        assertEquals(CallTapAct.Nothing, q.onRinging("c1", open = false, now = t0 + 500))
        assertEquals(CallTapAct.Answer("c1"), q.onOpened(ringing = "c1", now = t0 + 4_000))
        assertEquals(CallTapAct.Nothing, q.onOpened(ringing = "c1", now = t0 + 5_000))
    }

    @Test
    fun `unlocking with no call ringing answers nothing`() {
        val q = CallTaps()
        q.onTap(Tap.Answer("c1"), ringing = null, open = false, now = t0)
        assertEquals(CallTapAct.Nothing, q.onOpened(ringing = null, now = t0 + 1_000))
        assertEquals(CallTapAct.Nothing, q.onOpened(ringing = "c9", now = t0 + 1_000))
    }

    @Test
    fun `a held answer goes stale - an unlock minutes later does not pick up a new ring of the same id`() {
        val q = CallTaps()
        q.onTap(Tap.Answer("c1"), ringing = null, open = false, now = t0)
        assertEquals(CallTapAct.Nothing, q.onOpened(ringing = "c1", now = t0 + CallTaps.HOLD_MS))
        assertEquals(CallTapAct.Nothing, q.onRinging("c1", open = true, now = t0 + CallTaps.HOLD_MS + 1))
    }

    @Test
    fun `a call that ended forgets the held answer`() {
        val q = CallTaps()
        q.onTap(Tap.Answer("c1"), ringing = null, open = false, now = t0)
        q.onCallGone("c1")
        assertEquals(CallTapAct.Nothing, q.onOpened(ringing = "c1", now = t0 + 1_000))
    }

    @Test
    fun `sign-out forgets everything`() {
        val q = CallTaps()
        q.onTap(Tap.Answer("c1"), ringing = null, open = false, now = t0)
        q.onTap(Tap.Decline("c2"), ringing = null, open = false, now = t0)
        q.clear()
        assertEquals(CallTapAct.Nothing, q.onOpened(ringing = "c1", now = t0 + 1))
        assertEquals(CallTapAct.Nothing, q.onRinging("c2", open = true, now = t0 + 1))
    }

    // ---- Decline --------------------------------------------------------------------------------------------------

    @Test
    fun `decline is acted on at once - known call or not, locked or not`() {
        val q = CallTaps()
        assertEquals(CallTapAct.Decline("c1"), q.onTap(Tap.Decline("c1"), ringing = "c1", open = true, now = t0))
        assertEquals(CallTapAct.Decline("c2"), q.onTap(Tap.Decline("c2"), ringing = null, open = true, now = t0))
        assertEquals(CallTapAct.Decline("c3"), q.onTap(Tap.Decline("c3"), ringing = "c3", open = false, now = t0))
    }

    @Test
    fun `a declined call that the catch-up still finds ringing is dropped, not rung again`() {
        val q = CallTaps()
        q.onTap(Tap.Decline("c1"), ringing = null, open = true, now = t0)
        assertEquals(CallTapAct.Decline("c1"), q.onRinging("c1", open = true, now = t0 + 800))
        assertEquals(CallTapAct.Nothing, q.onRinging("c2", open = true, now = t0 + 800))
    }

    @Test
    fun `decline wins over an earlier answer for the same call`() {
        val q = CallTaps()
        q.onTap(Tap.Answer("c1"), ringing = null, open = false, now = t0)
        q.onTap(Tap.Decline("c1"), ringing = null, open = false, now = t0 + 100)
        assertEquals(CallTapAct.Decline("c1"), q.onRinging("c1", open = true, now = t0 + 200))
        assertEquals(CallTapAct.Nothing, q.onOpened(ringing = "c1", now = t0 + 300))
    }

    // ---- the notification body (incoming_call) ------------------------------------------------------------------

    @Test
    fun `tapping the call body takes the notification down only when a different call is the one ringing`() {
        val q = CallTaps()
        assertEquals(CallTapAct.DropNotification, q.onTap(Tap.ShowCall("old"), ringing = "new", open = true, now = t0))
        assertEquals(CallTapAct.Nothing, q.onTap(Tap.ShowCall("c1"), ringing = "c1", open = true, now = t0))
        // not known yet (it came by push and the catch-up is still running): the ringing notification stays up
        assertEquals(CallTapAct.Nothing, q.onTap(Tap.ShowCall("c1"), ringing = null, open = true, now = t0))
    }

    @Test
    fun `a chat tap is not a call tap`() {
        assertEquals(CallTapAct.Nothing, CallTaps().onTap(Tap.OpenChat("u1", group = false), ringing = "c1", open = true, now = t0))
    }

    // ---- reading a notification's extras once --------------------------------------------------------------------

    @Test
    fun `the extras are read on a fresh launch and on a new intent only`() {
        assertTrue(Tap.isFresh(restored = false, fromHistory = false))
        // Activity recreated (process death, or a theme / font-size / language change: configChanges does not cover
        // those) — getIntent() is the ORIGINAL intent again, with the extras removeExtra() took off the old instance.
        assertFalse(Tap.isFresh(restored = true, fromHistory = false))
        // Opened from Recents: the same old intent, replayed.
        assertFalse(Tap.isFresh(restored = false, fromHistory = true))
    }

    // ---- the live connection --------------------------------------------------------------------------------------

    @Test
    fun `the live connection is open while Hey is on screen or a call is running, and only then`() {
        assertTrue(Live.wanted(inForeground = true, inCall = false))
        assertTrue(Live.wanted(inForeground = false, inCall = true))
        // In the background with no call: closed, so the server pushes to this phone instead of thinking it is online.
        assertFalse(Live.wanted(inForeground = false, inCall = false))
    }
}
