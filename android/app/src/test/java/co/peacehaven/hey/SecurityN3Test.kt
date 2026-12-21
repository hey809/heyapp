package co.peacehaven.hey

import co.peacehaven.hey.media.UriGuard
import co.peacehaven.hey.notify.Tap
import co.peacehaven.hey.security.BioKeyState
import co.peacehaven.hey.security.BiometricRule
import co.peacehaven.hey.security.LockTimer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 3 (SEC3) — Android app security fixes, each with the attack it stops:
 * - the relock timer can't be stopped by setting the clock back (security/LockRules.kt LockTimer);
 * - a fingerprint added to the phone doesn't open Hey without Hey's PIN (BiometricRule);
 * - another app can't drive Hey through notification extras (notify/Tap.kt PROOF);
 * - a URI handed back by another app can't make Hey read its own private files (media/UriGuard.kt).
 */
class SecurityN3Test {

    // ---- relock timer --------------------------------------------------------------------------------------------

    @Test
    fun `locks after the chosen time in the background`() {
        assertFalse(LockTimer.shouldLock(hasPin = true, backgroundedAt = 1_000, now = 60_999, lockAfterSeconds = 60))
        assertTrue(LockTimer.shouldLock(hasPin = true, backgroundedAt = 1_000, now = 61_000, lockAfterSeconds = 60))
        assertTrue("Immediately", LockTimer.shouldLock(hasPin = true, backgroundedAt = 1_000, now = 1_000, lockAfterSeconds = 0))
    }

    @Test
    fun `no PIN or never backgrounded - no lock`() {
        assertFalse(LockTimer.shouldLock(hasPin = false, backgroundedAt = 1_000, now = 999_999, lockAfterSeconds = 0))
        assertFalse(LockTimer.shouldLock(hasPin = true, backgroundedAt = 0, now = 999_999, lockAfterSeconds = 0))
    }

    @Test
    fun `a clock that went backwards locks instead of never locking`() {
        // Repro of the old bug: with the wall clock, "now - backgroundedAt" went negative after setting the date back
        // an hour, and the comparison `>= lockAfter` was false forever. Time since boot can't be set; if it ever went
        // back, Hey locks.
        val backgrounded = 1_700_000_000_000L
        val clockSetBackAnHour = backgrounded - 3_600_000L + 120_000L
        assertTrue(LockTimer.shouldLock(hasPin = true, backgroundedAt = backgrounded, now = clockSetBackAnHour, lockAfterSeconds = 60))
    }

    // ---- fingerprint / face --------------------------------------------------------------------------------------

    @Test
    fun `a fingerprint success unlocks only with a valid key`() {
        assertTrue(BiometricRule.allow(BioKeyState.VALID))
        assertFalse("a biometric was added since the PIN", BiometricRule.allow(BioKeyState.INVALIDATED))
        assertFalse("no key yet: PIN once", BiometricRule.allow(BioKeyState.MISSING))
        assertTrue("a Keystore that can't make the key keeps the old behaviour", BiometricRule.allow(BioKeyState.UNSUPPORTED))
    }

    @Test
    fun `the refusal says what to do`() {
        assertTrue(BiometricRule.refusedMessage(BioKeyState.INVALIDATED).contains("changed"))
        assertTrue(BiometricRule.refusedMessage(BioKeyState.INVALIDATED).contains("PIN"))
        assertTrue(BiometricRule.refusedMessage(BioKeyState.MISSING).contains("PIN"))
    }

    // ---- notification taps ---------------------------------------------------------------------------------------

    private val secret = "0123456789abcdef0123456789abcdef"

    @Test
    fun `a tap from Hey's own notification carries the secret`() {
        val extras = mapOf(Tap.DECLINE_CALL to "call-1", Tap.PROOF to secret)
        assertTrue(Tap.proven(extras, secret))
        assertEquals(Tap.Decline("call-1"), Tap.of(extras))
    }

    @Test
    fun `another app's intent with the same extras but no or a wrong secret is not a tap`() {
        assertFalse(Tap.proven(mapOf(Tap.DECLINE_CALL to "call-1"), secret))
        assertFalse(Tap.proven(mapOf(Tap.OPEN_CHAT to "u_1", Tap.PROOF to ""), secret))
        assertFalse(Tap.proven(mapOf(Tap.OPEN_CHAT to "u_1", Tap.PROOF to "0123456789abcdef0123456789abcdee"), secret))
        assertFalse(Tap.proven(mapOf(Tap.OPEN_CHAT to "u_1", Tap.PROOF to secret.take(16)), secret))
    }

    @Test
    fun `no secret on this phone proves nothing`() {
        assertFalse(Tap.proven(mapOf(Tap.PROOF to ""), ""))
        assertFalse(Tap.proven(mapOf(Tap.PROOF to "x"), null))
    }

    @Test
    fun `the proof extra is not mistaken for an action`() {
        assertEquals(null, Tap.of(mapOf(Tap.PROOF to secret)))
        assertNotEquals(Tap.PROOF, Tap.OPEN_CHAT)
    }

    // ---- URIs from other apps ------------------------------------------------------------------------------------

    private val pkg = "co.peacehaven.hey"

    @Test
    fun `the photo picker, Files and a cropper's own output are read`() {
        assertTrue(UriGuard.isForeignContent("content", "media", pkg))
        assertTrue(UriGuard.isForeignContent("content", "com.android.providers.media.photopicker", pkg))
        assertTrue(UriGuard.isForeignContent("content", "com.android.providers.downloads.documents", pkg))
        assertTrue(UriGuard.isForeignContent("content", "com.example.cropper.fileprovider", pkg))
        assertTrue("another user's media", UriGuard.isForeignContent("content", "10@media", pkg))
    }

    @Test
    fun `Hey's own files are refused - the confused-deputy repro`() {
        // What a malicious "crop" app returns to Profile.kt's crop launcher to have Hey upload a private file.
        assertFalse(UriGuard.isForeignContent("file", null, pkg)) // file:///data/data/co.peacehaven.hey/shared_prefs/hey.xml
        assertFalse(UriGuard.isForeignContent("FILE", "", pkg))
        assertFalse(UriGuard.isForeignContent("content", "co.peacehaven.hey.files", pkg)) // decrypted chat media
        assertFalse(UriGuard.isForeignContent("content", "CO.PEACEHAVEN.HEY.FILES", pkg))
        assertFalse(UriGuard.isForeignContent("content", "co.peacehaven.hey", pkg))
        assertFalse(UriGuard.isForeignContent("content", "co.peacehaven.hey.androidx-startup", pkg))
        assertFalse(UriGuard.isForeignContent("content", "0@co.peacehaven.hey.files", pkg))
    }

    @Test
    fun `other schemes and missing authorities are refused`() {
        assertFalse(UriGuard.isForeignContent("android.resource", "co.peacehaven.hey", pkg))
        assertFalse(UriGuard.isForeignContent("http", "example.com", pkg))
        assertFalse(UriGuard.isForeignContent(null, "media", pkg))
        assertFalse(UriGuard.isForeignContent("content", null, pkg))
        assertFalse(UriGuard.isForeignContent("content", "  ", pkg))
    }

    @Test
    fun `a look-alike package is someone else`() {
        assertTrue(UriGuard.isForeignContent("content", "co.peacehaven.heyfiles", pkg))
    }
}
