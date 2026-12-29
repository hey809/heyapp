package co.peacehaven.hey

import co.peacehaven.hey.security.PinCooldown
import co.peacehaven.hey.security.PinVault
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 5 (B4, N5-B4-1): a restart of the phone during a wrong-PIN wait froze the wait.
 *
 * The wait is measured on two clocks (security/PinCooldown.kt). After a restart the time since boot is below the value
 * stored with the last wrong PIN, and the rule then counted "no time passed" on EVERY later reading, so the lock
 * screen said "Try again in 3 s" until the phone had been up for longer than it had been at the wrong PIN: days or
 * weeks on a phone that is rarely restarted. Three wrong digits and a restart (the power menu needs no PIN) locked the
 * owner out of Hey, the PIN pad dead, with "Forgot your PIN?" (delete Hey, lose every message) as the only way back.
 *
 * Now the wait starts again at the boot and runs: the failure was before the boot, so at least the time since boot has
 * really passed. A restart still never shortens the wait, and the clock in Settings still can't skip it.
 */
class PinCooldownRebootN5Test {

    private val day = 86_400_000L
    private val t = 1_700_000_000_000L

    /** Up for two weeks when the PIN was missed. */
    private val upThen = 14 * day

    @Test
    fun `after a restart the wait runs out instead of standing still`() {
        // 3 wrong PINs (a 3 s wait), then a restart. One minute after boot, ten minutes later by the wall clock.
        assertEquals(0L, PinCooldown.remainingMs(failed = 3, lastFailureAt = t, now = t + 600_000, lastFailureElapsed = upThen, nowElapsed = 60_000))
        // and it counts down on the way there
        assertEquals(3_000L, PinCooldown.remainingMs(failed = 3, lastFailureAt = t, now = t + 600_000, lastFailureElapsed = upThen, nowElapsed = 0))
        assertEquals(2_000L, PinCooldown.remainingMs(failed = 3, lastFailureAt = t, now = t + 600_000, lastFailureElapsed = upThen, nowElapsed = 1_000))
        assertEquals(1L, PinCooldown.remainingMs(failed = 3, lastFailureAt = t, now = t + 600_000, lastFailureElapsed = upThen, nowElapsed = 2_999))
    }

    @Test
    fun `the longest wait is over one hour after the restart, not two weeks`() {
        val hour = PinCooldown.MAX_MS
        assertEquals(hour, PinCooldown.durationMs(9))
        assertEquals(hour / 2, PinCooldown.remainingMs(failed = 9, lastFailureAt = t, now = t + day, lastFailureElapsed = upThen, nowElapsed = hour / 2))
        assertEquals(0L, PinCooldown.remainingMs(failed = 9, lastFailureAt = t, now = t + day, lastFailureElapsed = upThen, nowElapsed = hour))
    }

    @Test
    fun `a restart never shortens the wait and the clock in Settings still can't skip it`() {
        val hour = PinCooldown.MAX_MS
        // Restarted right after the 9th miss, then the date set a year ahead: only the 10 s since boot count.
        assertEquals(hour - 10_000, PinCooldown.remainingMs(failed = 9, lastFailureAt = t, now = t + 365 * day, lastFailureElapsed = upThen, nowElapsed = 10_000))
        // Restarted and the date set BACK: no time passed by the wall clock, so none counts.
        assertEquals(hour, PinCooldown.remainingMs(failed = 9, lastFailureAt = t, now = t - day, lastFailureElapsed = upThen, nowElapsed = 10_000))
        // Restarting again and again gains nothing: each boot starts from zero.
        assertEquals(hour - 1_000, PinCooldown.remainingMs(failed = 9, lastFailureAt = t, now = t + 365 * day, lastFailureElapsed = upThen, nowElapsed = 1_000))
    }

    @Test
    fun `rebooted is told apart from the clocks simply moving on`() {
        assertTrue(PinCooldown.rebooted(lastFailureElapsed = upThen, nowElapsed = 60_000))
        assertFalse(PinCooldown.rebooted(lastFailureElapsed = upThen, nowElapsed = upThen))
        assertFalse(PinCooldown.rebooted(lastFailureElapsed = upThen, nowElapsed = upThen + 5_000))
        // Nothing stored (a failure from before the second clock was kept), or no reading now: not a restart.
        assertFalse(PinCooldown.rebooted(lastFailureElapsed = -1, nowElapsed = 60_000))
        assertFalse(PinCooldown.rebooted(lastFailureElapsed = upThen, nowElapsed = -1))
    }

    // ---- the same through the vault, as the lock screen uses it ------------------------------------------------------

    private var seed = 1
    private val random: (Int) -> ByteArray = { n -> ByteArray(n) { (seed++ and 0xff).toByte() } }

    private fun vaultWithMisses(misses: Int): Triple<PinVault, PinVaultTest.MemStore, PinVaultTest.MemStore> {
        val secure = PinVaultTest.MemStore(); val plain = PinVaultTest.MemStore()
        val v = PinVault(secure, plain, random)
        assertTrue(v.setPin("2468"))
        var wall = t; var up = upThen
        repeat(misses) {
            // far enough apart that each try is past the wait of the one before
            wall += 2 * PinCooldown.MAX_MS; up += 2 * PinCooldown.MAX_MS
            assertFalse(v.checkPin("0000", wall, up))
        }
        return Triple(v, secure, plain)
    }

    @Test
    fun `the right PIN opens Hey after a restart once the wait since boot is over`() {
        val (v, secure, _) = vaultWithMisses(3)
        val failedAt = secure.getLong(PinVault.FAILED_AT, 0L)
        assertEquals(3, v.failedAttempts)
        // The phone restarts. Two seconds after boot the 3 s wait is still on, and the right PIN is refused unchecked.
        assertEquals(1_000L, v.cooldownRemainingMs(failedAt + 600_000, 2_000))
        assertFalse(v.checkPin("2468", failedAt + 600_000, 2_000))
        assertEquals("a refusal during the wait is not a miss", 3, v.failedAttempts)
        // A minute after boot it is over, and the PIN works. (It never did before: the wait stood at 3 s.)
        assertEquals(0L, v.cooldownRemainingMs(failedAt + 660_000, 60_000))
        assertTrue(v.checkPin("2468", failedAt + 660_000, 60_000))
        assertEquals(0, v.failedAttempts)
    }

    @Test
    fun `once a restart is seen the wait does not come back when the uptime passes the old value`() {
        val (v, secure, _) = vaultWithMisses(9) // one hour
        val failedAt = secure.getLong(PinVault.FAILED_AT, 0L)
        val upAtMiss = secure.getLong(PinVault.FAILED_AT_ELAPSED, -1L)
        assertTrue(upAtMiss > 0)
        val hour = PinCooldown.MAX_MS
        // Seen ten minutes after the boot: fifty minutes left.
        assertEquals(hour - 600_000, v.cooldownRemainingMs(failedAt + 30 * day, 600_000))
        // The phone then stays up for longer than it had been up at the miss. Still over, not "an hour again".
        assertEquals(0L, v.cooldownRemainingMs(failedAt + 60 * day, upAtMiss + 1_000))
        assertTrue(v.checkPin("2468", failedAt + 60 * day, upAtMiss + 1_000))
    }

    @Test
    fun `a second restart during the wait starts it again from that boot`() {
        val (v, secure, _) = vaultWithMisses(9)
        val failedAt = secure.getLong(PinVault.FAILED_AT, 0L)
        val hour = PinCooldown.MAX_MS
        assertEquals(hour - 600_000, v.cooldownRemainingMs(failedAt + day, 600_000)) // first boot, ten minutes in
        assertEquals(hour - 5_000, v.cooldownRemainingMs(failedAt + day, 5_000))     // restarted again: five seconds in
        assertFalse(v.checkPin("2468", failedAt + day, 5_000))
    }
}
