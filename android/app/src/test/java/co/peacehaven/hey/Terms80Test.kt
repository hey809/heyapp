package co.peacehaven.hey

import co.peacehaven.hey.net.LegalAcceptIn
import co.peacehaven.hey.net.LegalAcceptOut
import co.peacehaven.hey.net.LegalVersion
import co.peacehaven.hey.net.Me
import co.peacehaven.hey.net.Terms
import co.peacehaven.hey.net.VerifyIn
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 8.0 §A (prod/VERIFY-CONTRACT.md): the real Terms checkbox — what lets Continue through, what version is recorded,
 * and when the "We've updated our Terms" screen stands in front of the app.
 */
class Terms80Test {

    private val json = Json { ignoreUnknownKeys = true; explicitNulls = false; coerceInputValues = true; encodeDefaults = true }

    // ---- the checkbox blocks Continue ------------------------------------------------------------

    @Test
    fun continueNeedsTheTick() {
        // everything else ready, but the box is not ticked
        assertFalse(Terms.canContinue(accepted = false, busy = false, ready = true))
        assertTrue(Terms.canContinue(accepted = true, busy = false, ready = true))
        // the tick alone is not enough
        assertFalse(Terms.canContinue(accepted = true, busy = true, ready = true))
        assertFalse(Terms.canContinue(accepted = true, busy = false, ready = false))
    }

    @Test
    fun theBoxStartsEmpty() {
        // Never pre-ticked, and never remembered: the starting value is a constant, not a stored one.
        assertFalse(Terms.STARTS_TICKED)
    }

    @Test
    fun theReasonTheButtonIsOff() {
        assertEquals("Tick the box to agree to the Terms and Privacy Policy", Terms.blockedReason(accepted = false, ready = true))
        assertNull(Terms.blockedReason(accepted = true, ready = true))
        // when something else is missing too, the field errors already say so: no second complaint
        assertNull(Terms.blockedReason(accepted = false, ready = false))
    }

    // ---- which version is recorded ---------------------------------------------------------------

    @Test
    fun theAcceptedVersionIsWhatTheServerServed() {
        assertEquals("2026-12-16", Terms.versionToSend(LegalVersion(terms = "2026-12-16", privacy = "2026-12-16")))
        // A server with no /api/legal/version (7.3 and older) gets NO field at all: its /auth/verify forbids extras.
        assertNull(Terms.versionToSend(null))
        assertNull(Terms.versionToSend(LegalVersion(terms = "", privacy = "2026-12-16")))
        assertNull(Terms.versionToSend(LegalVersion(terms = "   ", privacy = "")))
    }

    @Test
    fun verifyCarriesTheVersionOnlyWhenThereIsOne() {
        assertEquals(
            """{"phone":"+919876543210","code":"123456","terms_version":"2026-12-16"}""",
            json.encodeToString(VerifyIn("+919876543210", "123456", "2026-12-16")),
        )
        // null is omitted (explicitNulls = false), so a pre-8.0 server still accepts the body
        assertEquals("""{"phone":"+919876543210","code":"123456"}""", json.encodeToString(VerifyIn("+919876543210", "123456")))
    }

    @Test
    fun legalVersionDecodes() {
        val v = json.decodeFromString<LegalVersion>("""{"terms":"2026-12-16","privacy":"2026-12-01"}""")
        assertEquals("2026-12-16", v.terms)
        assertEquals("2026-12-01", v.privacy)
        // a server that answers with nothing useful is the same as no server answer at all
        assertNull(Terms.versionToSend(json.decodeFromString<LegalVersion>("{}")))
    }

    @Test
    fun reAcceptanceGoesToItsOwnEndpoint() {
        // POST /api/legal/accept — the sign-in path runs once, so it can never record a LATER version. Without
        // this an account that was already signed in when the Terms changed would see the screen for ever.
        assertEquals("""{"terms_version":"2026-12-16"}""", json.encodeToString(LegalAcceptIn("2026-12-16")))
        val out = json.decodeFromString<LegalAcceptOut>("""{"ok":true,"terms_current":true,"terms":"2026-12-16"}""")
        assertTrue(out.ok)
        assertTrue(out.termsCurrent)
        assertEquals("2026-12-16", out.terms)
        // a server that answers with less than that is not treated as having recorded anything
        assertFalse(json.decodeFromString<LegalAcceptOut>("{}").termsCurrent)
    }

    // ---- version comparison -----------------------------------------------------------------------

    @Test
    fun versionsDifferOnlyWhenBothAreKnown() {
        assertFalse(Terms.outOfDate(accepted = "2026-12-16", current = "2026-12-16"))
        assertTrue(Terms.outOfDate(accepted = "2026-11-01", current = "2026-12-16"))
        assertTrue(Terms.outOfDate(accepted = null, current = "2026-12-16"))
        assertTrue(Terms.outOfDate(accepted = "", current = "2026-12-16"))
        // nothing to compare against: never nag
        assertFalse(Terms.outOfDate(accepted = "2026-11-01", current = null))
        assertFalse(Terms.outOfDate(accepted = null, current = null))
        // spacing and case are not a new version
        assertFalse(Terms.outOfDate(accepted = " 2026-12-16 ", current = "2026-12-16"))
    }

    // ---- which screen to show ------------------------------------------------------------------------

    @Test
    fun theServerDecidesWhenToAskAgain() {
        // `terms_current` on /api/me: false = the stored version is not the current one.
        assertTrue(Terms.needsReconsent(termsCurrent = false, acceptedNow = null, current = null))
        assertFalse(Terms.needsReconsent(termsCurrent = true, acceptedNow = null, current = null))
        // null = a server that doesn't report it (7.3 and older): never block the app on a guess
        assertFalse(Terms.needsReconsent(termsCurrent = null, acceptedNow = null, current = null))
    }

    @Test
    fun acceptingTheNewTermsClearsTheScreen() {
        // The server said no, but this install has just accepted this very version: don't trap the person behind
        // the screen while /api/me catches up (or on a server that can't record it).
        assertFalse(Terms.needsReconsent(termsCurrent = false, acceptedNow = "2026-12-16", current = "2026-12-16"))
        // accepting an OLDER version does not clear a newer one
        assertTrue(Terms.needsReconsent(termsCurrent = false, acceptedNow = "2026-11-01", current = "2026-12-16"))
        // no current version to compare with: an acceptance in this session still counts
        assertFalse(Terms.needsReconsent(termsCurrent = false, acceptedNow = "2026-12-16", current = null))
    }

    @Test
    fun meCarriesTermsCurrent() {
        assertEquals(false, json.decodeFromString<Me>("""{"id":"u1","phone":"+911","terms_current":false}""").termsCurrent)
        assertEquals(true, json.decodeFromString<Me>("""{"id":"u1","phone":"+911","terms_current":true}""").termsCurrent)
        // a 7.3 server sends no such field
        assertNull(json.decodeFromString<Me>("""{"id":"u1","phone":"+911"}""").termsCurrent)
    }

    // ---- the two links ---------------------------------------------------------------------------------

    @Test
    fun theLinksPointAtTheServersOwnPages() {
        assertEquals("https://quiet-lake-1234.trycloudflare.com/legal/terms", Terms.termsUrl("https://quiet-lake-1234.trycloudflare.com"))
        assertEquals("https://quiet-lake-1234.trycloudflare.com/legal/privacy", Terms.privacyUrl("https://quiet-lake-1234.trycloudflare.com"))
        // what the person typed is cleaned the same way every other call cleans it
        assertEquals("https://hey.example.com/legal/terms", Terms.termsUrl("hey.example.com/some/path"))
        assertEquals("http://192.168.1.5:8000/legal/privacy", Terms.privacyUrl("192.168.1.5:8000"))
        // no address yet: no link to open
        assertNull(Terms.termsUrl(""))
        assertNull(Terms.privacyUrl("   "))
        assertNull(Terms.termsUrl("https://"))
    }
}
