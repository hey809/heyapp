package co.peacehaven.hey.links

import java.net.IDN
import java.util.Locale

/*
 * On-device link checks (FEATURES-5.1 §9). Pure Kotlin + java.net.IDN, no network: the server is only asked when the
 * person taps "Reveal real destination". Same rules as Hey for web.
 */

enum class Verdict(val label: String) {
    SAFE("Looks safe"),
    CAUTION("Be careful"),
    DANGER("Dangerous"),
}

/**
 * What the checks found. [host] is the host as written (lower case, Unicode where it was Unicode), [unicodeHost] /
 * [asciiHost] its two spellings (equal for a plain ASCII host). [canOpen] is false for schemes that are never opened.
 */
class LinkReport(
    val url: String,
    val scheme: String,
    val host: String,
    val unicodeHost: String,
    val asciiHost: String,
    val verdict: Verdict,
    val reasons: List<String>,
    val canOpen: Boolean,
    val shortener: Boolean,
) {
    /** The URL to hand to a browser: a bare "www." link gets https. */
    val openUrl: String get() = if (scheme.isEmpty()) "https://$url" else url
}

/** One link found inside a message: characters [start] until [end] of the text. */
class LinkSpan(val start: Int, val end: Int, val url: String)

object LinkAnalyser {

    private val NEVER_OPEN = setOf("javascript", "data", "file", "vbscript")

    private val SHORTENERS = setOf(
        "bit.ly", "tinyurl.com", "t.co", "goo.gl", "cutt.ly", "is.gd", "rb.gy", "shorturl.at", "ow.ly", "buff.ly",
        "t.ly", "tiny.cc", "s.id", "v.gd", "bl.ink", "short.io", "rebrand.ly", "lnkd.in", "shorte.st", "adf.ly",
        "bitly.com", "tiny.one", "rotf.lol", "qr.ae", "trib.al", "soo.gd", "clck.ru", "u.to",
    )

    private val RISKY_TLDS = setOf("zip", "mov", "xyz", "top", "click", "country", "gq", "tk", "ml", "cf", "ga")

    private val DOWNLOADS = setOf("apk", "exe", "msi", "scr", "bat", "js", "vbs", "jar")

    /** Brand → the registrable domains that really belong to it. */
    private val BRANDS: Map<String, Set<String>> = mapOf(
        "paypal" to setOf("paypal.com", "paypal.me", "paypalobjects.com"),
        "google" to setOf(
            "google.com", "google.co.in", "googleusercontent.com", "googleapis.com", "googlesyndication.com", "googlevideo.com",
            "gstatic.com", "doubleclick.net", "youtube.com", "g.co", "goo.gl", "googleblog.com",
        ),
        "apple" to setOf("apple.com", "icloud.com", "apple.co"),
        "microsoft" to setOf("microsoft.com", "live.com", "office.com", "outlook.com", "microsoftonline.com", "msn.com"),
        "whatsapp" to setOf("whatsapp.com", "whatsapp.net", "wa.me"),
        "meta" to setOf("meta.com", "facebook.com", "fb.com", "fb.me"),
        "facebook" to setOf("facebook.com", "fb.com", "fb.me", "fbcdn.net"),
        "instagram" to setOf("instagram.com", "cdninstagram.com", "instagr.am"),
        "amazon" to setOf("amazon.com", "amazon.in", "amazon.co.uk", "amazonaws.com", "amazonpay.in", "amzn.to", "media-amazon.com", "a2z.com"),
        "netflix" to setOf("netflix.com", "nflxext.com", "nflxvideo.net"),
        "sbi" to setOf("sbi.co.in", "onlinesbi.sbi", "onlinesbi.com", "sbicard.com", "sbi"),
        "hdfc" to setOf("hdfcbank.com", "hdfc.com", "hdfclife.com", "hdfcbank.net"),
        "icici" to setOf("icicibank.com", "icici.com", "icicidirect.com", "icicilombard.com"),
        "axis" to setOf("axisbank.com", "axisbank.co.in", "axis.bank.in"),
        "kotak" to setOf("kotak.com", "kotaksecurities.com", "kotak811.com"),
        "paytm" to setOf("paytm.com", "paytm.in", "paytmbank.com", "paytmmall.com"),
        "phonepe" to setOf("phonepe.com"),
    )

    /** Brands with a site under many country endings (google.de, amazon.fr): brand.<anything> is theirs. */
    private val MANY_ENDINGS = setOf("google", "amazon")

    /** Short brand names that are also ordinary words or word parts: only a whole label / hyphen part counts. */
    private val EXACT_ONLY = setOf("meta", "apple", "axis", "sbi", "kotak", "icici", "hdfc")

    /** Second-level suffixes under which the registrable domain is three labels long. */
    private val TWO_LEVEL = setOf(
        "co.in", "net.in", "org.in", "gov.in", "ac.in", "edu.in", "res.in", "firm.in", "gen.in", "ind.in", "bank.in",
        "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "org.au", "co.jp", "co.nz", "com.br", "com.sg",
        "com.my", "co.za", "com.mx", "com.tr", "com.cn", "com.hk", "co.id", "com.pk", "com.bd", "com.np", "co.kr",
    )

    /** Characters that look like Latin letters (Cyrillic, Greek, digits used as letters) → the letter they imitate. */
    private val LOOKALIKE: Map<Char, Char> = mapOf(
        'а' to 'a', 'е' to 'e', 'о' to 'o', 'р' to 'p', 'с' to 'c', 'у' to 'y', 'х' to 'x', 'і' to 'i', 'ј' to 'j',
        'ѕ' to 's', 'ԁ' to 'd', 'һ' to 'h', 'ԛ' to 'q', 'ԝ' to 'w', 'ӏ' to 'l', 'в' to 'b', 'к' to 'k', 'м' to 'm',
        'н' to 'h', 'т' to 't', 'ο' to 'o', 'α' to 'a', 'ε' to 'e', 'ι' to 'i', 'κ' to 'k', 'ν' to 'v', 'ρ' to 'p',
        'τ' to 't', 'υ' to 'u', 'χ' to 'x', 'ɡ' to 'g', 'ⅼ' to 'l', 'ı' to 'i',
        '0' to 'o', '1' to 'l', '3' to 'e', '4' to 'a', '5' to 's', '7' to 't', '8' to 'b', '$' to 's', '@' to 'a',
    )

    /** Night 5 (B3): what a website name may be made of once it is in its ASCII spelling (see [analyse]). */
    private val HOST_NAME = Regex("^[a-z0-9._-]+$")
    private val HOST_BRACKETED = Regex("^\\[[0-9a-f:.]+]$")

    private val LINK = Regex("""(?i)\b(?:https?://|www\.|(?:javascript|data|file|vbscript):)[^\s<>"'`]+""")
    private const val TRAILING = ".,;:!?)]}>'\"’”…"

    /** Every link in [text], in order. Trailing punctuation that ends a sentence isn't part of the link. */
    fun findLinks(text: String): List<LinkSpan> = LINK.findAll(text).mapNotNull { m ->
        var end = m.range.last + 1
        while (end > m.range.first && text[end - 1] in TRAILING) {
            // keep a closing bracket that has its opening one inside the link (wikipedia_(disambiguation))
            val c = text[end - 1]
            if (c == ')' && text.substring(m.range.first, end - 1).count { it == '(' } > text.substring(m.range.first, end - 1).count { it == ')' }) break
            end--
        }
        val url = text.substring(m.range.first, end)
        if (url.length < 5 || url.endsWith("://")) null else LinkSpan(m.range.first, end, url)
    }.toList()

    fun analyse(raw: String): LinkReport {
        val url = raw.trim()
        val reasons = ArrayList<String>()
        var danger = false
        var caution = false
        fun bad(r: String) { danger = true; reasons.add(r) }
        fun careful(r: String) { caution = true; reasons.add(r) }

        val schemeMatch = Regex("^([A-Za-z][A-Za-z0-9+.-]*):").find(url)
        val scheme = schemeMatch?.groupValues?.get(1)?.lowercase(Locale.ROOT) ?: ""
        if (scheme in NEVER_OPEN) {
            reasons.add("This is a “$scheme:” link. It runs or opens something on your phone instead of a web page, so Hey never opens it.")
            return LinkReport(url, scheme, "", "", "", Verdict.DANGER, reasons, canOpen = false, shortener = false)
        }
        if (scheme.isNotEmpty() && scheme != "http" && scheme != "https") {
            reasons.add("This isn't a web link (“$scheme:”), so Hey doesn't open it.")
            return LinkReport(url, scheme, "", "", "", Verdict.DANGER, reasons, canOpen = false, shortener = false)
        }

        val rest = if (scheme.isEmpty()) url else url.substringAfter("://", url.substringAfter(':'))
        // Night 5 (B3, N5-B3-1): a browser reads "\" as "/" in a web address, so the website name ends at the first of
        // / \ ? #. Ending it only at "/" read https://evil.example\.paypal.com as a paypal.com address ("Looks safe").
        val authority = rest.substringBefore('/').substringBefore('\\').substringBefore('?').substringBefore('#')
        val backslashTrick = rest.substringBefore('/').substringBefore('?').substringBefore('#').contains('\\')
        val path = rest.removePrefix(authority)
        val hasUserInfo = authority.contains('@')
        val hostPort = authority.substringAfterLast('@')
        val host = (if (hostPort.startsWith("[")) hostPort.substringBefore(']') + "]" else hostPort.substringBeforeLast(':').takeIf { hostPort.count { it == ':' } == 1 } ?: hostPort)
            .trimEnd('.').lowercase(Locale.ROOT)

        if (host.isEmpty()) {
            reasons.add("This link has no website name in it.")
            return LinkReport(url, scheme, "", "", "", Verdict.DANGER, reasons, canOpen = false, shortener = false)
        }

        val unicodeHost = runCatching { IDN.toUnicode(host, IDN.ALLOW_UNASSIGNED) }.getOrDefault(host).lowercase(Locale.ROOT)
        val asciiHost = runCatching { IDN.toASCII(unicodeHost, IDN.ALLOW_UNASSIGNED) }.getOrDefault(host).lowercase(Locale.ROOT)

        // Night 5 (B3, N5-B3-1): a real website name is letters, digits, dots and hyphens (underscores are tolerated), or
        // an address in [brackets]. Anything else (a second colon, a percent sign, a space, a hidden direction mark) is
        // read differently by a browser than it looks here, or not at all, so the checks below would judge the wrong name.
        if (!HOST_NAME.matches(asciiHost) && !HOST_BRACKETED.matches(asciiHost)) {
            reasons.add("Its website name has characters that a website name can't have, which is a way to hide where a link goes. Hey doesn't open it.")
            return LinkReport(url, scheme, host, unicodeHost, asciiHost, Verdict.DANGER, reasons, canOpen = false, shortener = false)
        }
        if (backslashTrick) bad("It has a backslash (\\) where a web address has a slash. A browser reads it as a slash, so the link really goes to $unicodeHost.")

        if (scheme == "http") careful("It isn't encrypted (http, not https): others on the network can see or change the page.")
        if (hasUserInfo) bad("It has an “@” before the website name. Everything before the @ is a disguise; the link really goes to $unicodeHost.")
        val ip = isIpHost(asciiHost)
        if (ip) careful("It goes to a bare number address ($host) instead of a website name.")

        val labels = asciiHost.split('.').filter { it.isNotEmpty() }
        val uLabels = unicodeHost.split('.').filter { it.isNotEmpty() }
        val registrable = if (ip) asciiHost else registrable(labels)
        val tld = if (ip) "" else labels.lastOrNull().orEmpty()

        // look-alike letters
        val punycode = labels.any { it.startsWith("xn--") }
        val mixed = uLabels.any { mixedScripts(it) }
        val nonLatin = unicodeHost.any { it.code > 0x7F }
        if (mixed) bad("Its name mixes letters from different alphabets, a common trick to imitate a real website.")
        else if (punycode || nonLatin) careful("Its name uses non-Latin letters (shown as $asciiHost underneath). Check it is the site you expect.")

        // brand names inside someone else's domain
        if (!ip) {
            val hit = brandImitated(unicodeHost, registrable)
            if (hit != null) {
                val (brand, ownName) = hit
                if (ownName) careful("It's called “$brand” but isn't one of $brand's known websites.")
                else bad("It mentions “$brand” but the website is $registrable, which doesn't belong to $brand.")
            }
        }

        val shortener = asciiHost in SHORTENERS || registrable in SHORTENERS
        if (shortener) careful("It's a short link: the real destination is hidden.")
        if (tld in RISKY_TLDS) careful("It ends in “.$tld”, a kind of address often used by scams.")
        if (labels.size > 5) careful("Its name has an unusual number of parts (${labels.size}).")
        if (url.length > 200 || asciiHost.length > 60) careful("It's unusually long, which can hide where it really goes.")

        val file = path.substringBefore('?').substringBefore('#').substringAfterLast('/')
        val ext = file.substringAfterLast('.', "").lowercase(Locale.ROOT)
        if (ext in DOWNLOADS) {
            if (ext == "apk" || ext == "exe" || ext == "msi" || ext == "scr" || ext == "bat" || ext == "vbs") {
                bad("It downloads a program (.$ext) that could take over your phone or computer.")
            } else {
                careful("It downloads a file that can run code (.$ext).")
            }
        }

        val verdict = when {
            danger -> Verdict.DANGER
            caution -> Verdict.CAUTION
            else -> Verdict.SAFE
        }
        if (verdict == Verdict.SAFE) reasons.add("Nothing unusual: an encrypted link to $unicodeHost.")
        return LinkReport(url, scheme, host, unicodeHost, asciiHost, verdict, reasons, canOpen = true, shortener = shortener)
    }

    /** eTLD+1, approximately: the last two labels, or three under a known second-level suffix (co.in, co.uk…). */
    fun registrable(labels: List<String>): String {
        if (labels.size <= 2) return labels.joinToString(".")
        val lastTwo = labels.takeLast(2).joinToString(".")
        return if (lastTwo in TWO_LEVEL) labels.takeLast(3).joinToString(".") else lastTwo
    }

    private fun isIpHost(h: String): Boolean {
        if (h.startsWith("[")) return true
        if (Regex("""^\d{1,3}(\.\d{1,3}){3}$""").matches(h)) return true
        if (Regex("""^(0x[0-9a-f]+|\d{8,10})$""").matches(h)) return true // 3232235777, 0xC0A80001
        return false
    }

    /** More than one script among the letters of one label (digits and hyphens don't count). */
    private fun mixedScripts(label: String): Boolean {
        val scripts = HashSet<Character.UnicodeScript>()
        var i = 0
        while (i < label.length) {
            val cp = label.codePointAt(i)
            i += Character.charCount(cp)
            if (!Character.isLetter(cp)) continue
            val s = Character.UnicodeScript.of(cp)
            if (s != Character.UnicodeScript.COMMON && s != Character.UnicodeScript.INHERITED) scripts.add(s)
        }
        return scripts.size > 1
    }

    /** [s] with look-alike characters replaced by the Latin letters they imitate ("pаypa1" → "paypal"). */
    fun skeleton(s: String): String {
        val b = StringBuilder(s.length)
        for (c in s.lowercase(Locale.ROOT)) b.append(LOOKALIKE[c] ?: c)
        return b.toString().replace("rn", "m").replace("vv", "w")
    }

    /**
     * The brand a host uses without being one of its domains, or null. The flag is true when the site's own name is just
     * the brand under an unknown ending (axis.com, paypal.co): suspicious, not proof.
     */
    private fun brandImitated(unicodeHost: String, registrable: String): Pair<String, Boolean>? {
        val parts = unicodeHost.split('.', '-', '_').filter { it.isNotEmpty() }
        val regLabel = registrable.substringBefore('.')
        val ascii = unicodeHost.all { it.code < 0x80 }
        for ((brand, official) in BRANDS) {
            if (registrable in official) continue
            if (ascii && regLabel == brand) {
                if (brand in MANY_ENDINGS) continue // google.de, amazon.fr: their own site
                return brand to true
            }
            val hit = parts.any { p ->
                val raw = p
                val sk = skeleton(p)
                when {
                    raw == brand -> true
                    sk == brand -> true // g00gle, pаypal (Cyrillic а), rnicrosoft
                    brand in EXACT_ONLY -> false
                    else -> sk.contains(brand)
                }
            }
            if (hit) return brand to false
        }
        return null
    }
}
