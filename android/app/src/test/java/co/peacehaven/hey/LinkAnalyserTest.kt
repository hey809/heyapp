package co.peacehaven.hey

import co.peacehaven.hey.links.LinkAnalyser
import co.peacehaven.hey.links.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** FEATURES-5.1 §9: the on-device link checks, the same rules as Hey for web. */
class LinkAnalyserTest {

    private fun verdict(url: String): Verdict = LinkAnalyser.analyse(url).verdict

    private val cases: List<Pair<String, Verdict>> = listOf(
        // ordinary, encrypted links
        "https://www.google.com/search?q=hey" to Verdict.SAFE,
        "https://mail.google.com/mail/u/0/" to Verdict.SAFE,
        "https://www.google.de/" to Verdict.SAFE,
        "https://www.amazon.in/dp/B0C1234567" to Verdict.SAFE,
        "https://web.whatsapp.com/" to Verdict.SAFE,
        "https://wa.me/919876543210" to Verdict.SAFE,
        "https://www.icicibank.com/personal-banking" to Verdict.SAFE,
        "https://onlinesbi.sbi/" to Verdict.SAFE,
        "https://en.wikipedia.org/wiki/Meta_(disambiguation)" to Verdict.SAFE,
        "https://medium.com/@someone/a-post-1234" to Verdict.SAFE,
        "https://metamask.io/download/" to Verdict.SAFE,
        "https://www.pineapple-recipes.com/" to Verdict.SAFE,
        "www.netflix.com/browse" to Verdict.SAFE,
        // be careful
        "http://example.com/" to Verdict.CAUTION,
        "https://bit.ly/3xYz12" to Verdict.CAUTION,
        "https://tinyurl.com/abcd123" to Verdict.CAUTION,
        "https://t.co/AbCdEf" to Verdict.CAUTION,
        "https://192.168.1.10/login" to Verdict.CAUTION,
        "https://free-prizes.xyz/claim" to Verdict.CAUTION,
        "https://invoice.zip/" to Verdict.CAUTION,
        "https://a.b.c.d.e.example.com/" to Verdict.CAUTION,
        "https://cdn.example.com/lib/app.js" to Verdict.CAUTION,
        "https://axis.com/" to Verdict.CAUTION,
        "https://пример.рф/" to Verdict.CAUTION, // all-Cyrillic name, no brand: shown with its punycode too
        // dangerous
        "javascript:alert(document.cookie)" to Verdict.DANGER,
        "data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==" to Verdict.DANGER,
        "file:///sdcard/Download/x.html" to Verdict.DANGER,
        "https://paypal-account-verify.com/login" to Verdict.DANGER,
        "https://secure-paypal.support/" to Verdict.DANGER,
        "https://accounts.google.com.evil-login.ru/" to Verdict.DANGER,
        "https://g00gle.com/" to Verdict.DANGER,
        "https://www.xn--pple-43d.com/" to Verdict.DANGER, // "аpple" with a Cyrillic а
        "https://xn--80ak6aa92e.com/" to Verdict.DANGER, // "аррӏе": every letter Cyrillic, imitating apple
        "https://hdfc-netbanking-kyc.in/update" to Verdict.DANGER,
        "https://sbi-yono.top/kyc" to Verdict.DANGER,
        "https://www.google.com@phish.example/login" to Verdict.DANGER,
        "https://example.com/files/update.apk" to Verdict.DANGER,
        "https://example.com/setup.exe?x=1" to Verdict.DANGER,
        "http://phonepe-cashback.click/" to Verdict.DANGER,
    )

    @Test
    fun verdicts_for_known_urls() {
        assertTrue(cases.size >= 25)
        val wrong = cases.filter { (url, want) -> verdict(url) != want }
            .map { (url, want) -> "$url: wanted $want, got ${verdict(url)} ${LinkAnalyser.analyse(url).reasons}" }
        assertTrue(wrong.joinToString("\n"), wrong.isEmpty())
    }

    @Test
    fun never_opens_script_links() {
        assertFalse(LinkAnalyser.analyse("javascript:void(0)").canOpen)
        assertFalse(LinkAnalyser.analyse("JavaScript:alert(1)").canOpen)
        assertFalse(LinkAnalyser.analyse("data:text/html,hi").canOpen)
        assertTrue(LinkAnalyser.analyse("https://example.com").canOpen)
    }

    @Test
    fun shows_both_spellings_of_an_international_name() {
        val r = LinkAnalyser.analyse("https://xn--pple-43d.com/")
        assertEquals("xn--pple-43d.com", r.asciiHost)
        assertEquals("аpple.com", r.unicodeHost)
    }

    @Test
    fun shorteners_hide_the_destination() {
        assertTrue(LinkAnalyser.analyse("https://bit.ly/abc").shortener)
        assertFalse(LinkAnalyser.analyse("https://example.com/abc").shortener)
    }

    @Test
    fun finds_links_in_text_without_trailing_punctuation() {
        val text = "See https://example.com/a, then www.test.org. Or (https://en.wikipedia.org/wiki/Meta_(disambiguation))! javascript:alert(1)"
        val urls = LinkAnalyser.findLinks(text).map { it.url }
        assertEquals(
            listOf("https://example.com/a", "www.test.org", "https://en.wikipedia.org/wiki/Meta_(disambiguation)", "javascript:alert(1)"),
            urls,
        )
        assertEquals("https://www.test.org", LinkAnalyser.analyse("www.test.org").openUrl)
    }

    @Test
    fun skeleton_maps_lookalikes() {
        assertEquals("paypal", LinkAnalyser.skeleton("pаypa1"))
        assertEquals("microsoft", LinkAnalyser.skeleton("rnicrosoft"))
    }
}
