package co.peacehaven.hey

import co.peacehaven.hey.net.Live
import co.peacehaven.hey.net.SessionGate
import co.peacehaven.hey.security.PinCooldown
import java.util.concurrent.CancellationException // = kotlinx.coroutines.CancellationException (a typealias)
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * Night 2, from the iPhone fixes (lead's requests 1, 2, 4):
 * - a reply to a request made before sign-out must not land in the next account's state (net/SessionGate.kt);
 * - every way the server refuses the live connection's token counts (net/Live.kt);
 * - the PIN cool-down survives killing the app (security/PinCooldown.kt, stored by AppLock).
 */
class SessionAndLockTest {

    // ---- session generation ----------------------------------------------------------------------------------------

    @Test
    fun `a reply from the session that is still current goes through`() {
        val gate = SessionGate()
        val ticket = gate.current
        gate.check(ticket) // no throw
    }

    @Test
    fun `a reply that arrives after sign-out becomes a cancellation - no data, no late 401`() {
        val gate = SessionGate()
        val ticket = gate.current
        gate.end()
        try {
            gate.check(ticket)
            fail("the old session's reply must not be delivered")
        } catch (e: CancellationException) {
            // launchSafe rethrows cancellations silently: nothing is written, no "Session ended" toast
        }
    }

    @Test
    fun `requests made after sign-out (the next sign-in) are unaffected`() {
        val gate = SessionGate()
        gate.end()
        val ticket = gate.current
        gate.check(ticket)
        gate.end(); gate.end()
        try { gate.check(ticket); fail() } catch (e: CancellationException) { }
    }

    @Test
    fun `a 401 for a token this phone has already replaced (keys registered) is not a sign-out`() {
        val gate = SessionGate()
        assertTrue(gate.replacedTokenRefused(401, sentWith = "sign-in-token", current = "device-token"))
        // the current token refused: a real end of session
        assertFalse(gate.replacedTokenRefused(401, sentWith = "device-token", current = "device-token"))
        // other errors, or no token at all, are not this case
        assertFalse(gate.replacedTokenRefused(403, sentWith = "sign-in-token", current = "device-token"))
        assertFalse(gate.replacedTokenRefused(401, sentWith = null, current = "device-token"))
        assertFalse(gate.replacedTokenRefused(401, sentWith = "sign-in-token", current = null))
    }

    @Test
    fun `setting the clock forward does not skip the wait - time since boot is the smaller (V5)`() {
        val t = 1_000_000L; val e = 50_000L
        // wall clock jumped a day ahead, but only 2 s really passed
        assertEquals(4_000L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t + 86_400_000, lastFailureElapsed = e, nowElapsed = e + 2_000))
        // both clocks agree
        assertEquals(1_000L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t + 5_000, lastFailureElapsed = e, nowElapsed = e + 5_000))
        assertEquals(0L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t + 6_000, lastFailureElapsed = e, nowElapsed = e + 6_000))
    }

    @Test
    fun `a reboot since the failure starts the full wait again (V5)`() {
        val t = 1_000_000L
        // Night 5 (B4, N5-B4-1): the full wait AT the boot, and from there it runs. This line used to expect the full
        // hour 10 s after the boot too, which is the fault: the wait then never moved (PinCooldownRebootN5Test).
        assertEquals(3_600_000L, PinCooldown.remainingMs(failed = 9, lastFailureAt = t, now = t + 3_000_000, lastFailureElapsed = 900_000, nowElapsed = 0))
        assertEquals(3_590_000L, PinCooldown.remainingMs(failed = 9, lastFailureAt = t, now = t + 3_000_000, lastFailureElapsed = 900_000, nowElapsed = 10_000))
    }

    @Test
    fun `a wall clock set back counts as no time passed`() {
        val t = 1_000_000L; val e = 50_000L
        assertEquals(6_000L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t - 60_000, lastFailureElapsed = e, nowElapsed = e + 5_000))
    }

    // ---- live connection refused ------------------------------------------------------------------------------------

    @Test
    fun `token refused - HTTP 401 or 403 on the upgrade, close code 4401 or 4403 after it`() {
        assertTrue(Live.refused(httpCode = 401, closeCode = null))
        assertTrue(Live.refused(httpCode = 403, closeCode = null))
        assertTrue(Live.refused(httpCode = null, closeCode = 4401))
        assertTrue(Live.refused(httpCode = null, closeCode = 4403))
    }

    @Test
    fun `an ordinary drop is not a refusal`() {
        assertFalse(Live.refused(httpCode = null, closeCode = 1000))
        assertFalse(Live.refused(httpCode = null, closeCode = 1006))
        assertFalse(Live.refused(httpCode = 502, closeCode = null))
        assertFalse(Live.refused(httpCode = null, closeCode = null))
    }

    // ---- PIN cool-down ----------------------------------------------------------------------------------------------

    @Test
    fun `no wait for the first three wrong PINs`() {
        assertEquals(0L, PinCooldown.remainingMs(failed = 0, lastFailureAt = 0, now = 1000))
        assertEquals(0L, PinCooldown.remainingMs(failed = 2, lastFailureAt = 1000, now = 1000))
    }

    @Test
    fun `the iPhone's schedule - 3 s, 6 s, 30 s, 1 min, 5 min, 15 min, then 1 h each (N2-L4)`() {
        assertEquals(0L, PinCooldown.durationMs(1))
        assertEquals(0L, PinCooldown.durationMs(2))
        assertEquals(3_000L, PinCooldown.durationMs(3))
        assertEquals(6_000L, PinCooldown.durationMs(4))
        assertEquals(30_000L, PinCooldown.durationMs(5))
        assertEquals(60_000L, PinCooldown.durationMs(6))
        assertEquals(300_000L, PinCooldown.durationMs(7))
        assertEquals(900_000L, PinCooldown.durationMs(8))
        assertEquals(3_600_000L, PinCooldown.durationMs(9))
        assertEquals(3_600_000L, PinCooldown.durationMs(500))
    }

    @Test
    fun `the wait counts from the last failure, so a restarted app is still waiting`() {
        val t = 1_000_000L
        assertEquals(6_000L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t))
        assertEquals(1_000L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t + 5_000))
        assertEquals(0L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t + 6_000))
    }

    @Test
    fun `setting the clock back does not end the wait early`() {
        val t = 1_000_000L
        assertEquals(6_000L, PinCooldown.remainingMs(failed = 4, lastFailureAt = t, now = t - 3_600_000)) // not longer either
    }
}
