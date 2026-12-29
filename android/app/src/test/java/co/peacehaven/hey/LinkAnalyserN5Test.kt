package co.peacehaven.hey

import co.peacehaven.hey.links.LinkAnalyser
import co.peacehaven.hey.links.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 5 (B3, N5-B3-1): the link check must name the website the BROWSER will open.
 *
 * A browser reads "\" as "/" in a web address (the WHATWG URL rules every browser follows), so in
 * `https://evil.example\.paypal.com/login` the website is evil.example and the rest is a path. LinkAnalyser ended the
 * website name only at "/", "?" or "#", so it read the name as "evil.example\.paypal.com", found paypal.com at the end
 * and said "Looks safe". The same for a name that holds characters no website name can have.
 */
class LinkAnalyserN5Test {

    @Test
    fun `a backslash ends the website name, as it does in a browser`() {
        val r = LinkAnalyser.analyse("https://evil.example\\.paypal.com/login")
        assertEquals("evil.example", r.host)
        assertEquals("evil.example", r.asciiHost)
        assertEquals(Verdict.DANGER, r.verdict)
        assertTrue(r.reasons.toString(), r.reasons.any { it.contains("backslash") })
    }

    @Test
    fun `the same trick on a bare www link`() {
        val r = LinkAnalyser.analyse("www.evil.example\\.paypal.com")
        assertEquals("www.evil.example", r.host)
        assertEquals(Verdict.DANGER, r.verdict)
    }

    @Test
    fun `backslash then an at sign does not make the real site look like the disguise`() {
        // A browser goes to evil.example here. The old reading said "the link really goes to paypal.com".
        val r = LinkAnalyser.analyse("https://evil.example\\@paypal.com/")
        assertEquals("evil.example", r.host)
        assertEquals(Verdict.DANGER, r.verdict)
        assertFalse(r.reasons.toString(), r.reasons.any { it.contains("really goes to paypal.com") })
    }

    @Test
    fun `a backslash in the place of the two slashes is not a link Hey opens`() {
        val r = LinkAnalyser.analyse("https:\\\\evil.example\\.paypal.com")
        assertEquals(Verdict.DANGER, r.verdict)
        assertFalse(r.canOpen)
    }

    @Test
    fun `a backslash later in the path is not the trick`() {
        val r = LinkAnalyser.analyse("https://example.com/a\\b")
        assertEquals("example.com", r.host)
        assertEquals(Verdict.SAFE, r.verdict)
    }

    @Test
    fun `a website name with characters no website name has is never called safe`() {
        // Two colons: a browser refuses it. The old reading took paypal.com from the end and said "Looks safe".
        assertEquals(Verdict.DANGER, LinkAnalyser.analyse("https://evil.example:80:.paypal.com/").verdict)
        // Percent signs in the name: a browser decodes them first, so the name on screen is not the name it opens.
        assertEquals(Verdict.DANGER, LinkAnalyser.analyse("https://example.com%2eevil.example/").verdict)
        // A hidden "right to left" mark inside the name.
        assertEquals(Verdict.DANGER, LinkAnalyser.analyse("https://exa\u202Emple.com/").verdict)
        assertEquals(Verdict.DANGER, LinkAnalyser.analyse("https://exam ple.com/").verdict)
    }

    @Test
    fun `ordinary names, ports, underscores and addresses are untouched`() {
        assertEquals(Verdict.SAFE, LinkAnalyser.analyse("https://example.com:8443/path").verdict)
        assertEquals("example.com", LinkAnalyser.analyse("https://example.com:8443/path").host)
        assertEquals(Verdict.SAFE, LinkAnalyser.analyse("https://my_site.example.com/").verdict)
        assertEquals(Verdict.SAFE, LinkAnalyser.analyse("https://EXAMPLE.com./").verdict)
        assertEquals(Verdict.CAUTION, LinkAnalyser.analyse("https://[2001:db8::1]:8443/").verdict)
        assertEquals(Verdict.CAUTION, LinkAnalyser.analyse("https://192.168.1.10:8000/login").verdict)
        assertEquals(Verdict.CAUTION, LinkAnalyser.analyse("https://пример.рф/").verdict)
        assertNotEquals(Verdict.DANGER, LinkAnalyser.analyse("https://medium.com/@someone/a-post-1234").verdict)
    }
}
