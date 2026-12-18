import Foundation

/*
 * On-device link checks (FEATURES-5.1 §9). Pure Swift + Foundation, no network: the server is only asked when the
 * person taps "Reveal real destination" (AppModel.resolveLink). A port of Android's links/LinkAnalyser.kt — the same
 * rules as Hey for web; HeyTests/LinkAnalyserTests.swift runs the same cases.
 */

/// How risky a link looks.
enum Verdict: String, CaseIterable {
    case safe, caution, danger

    /// "Looks safe" / "Be careful" / "Dangerous".
    var label: String {
        switch self {
        case .safe: return "Looks safe"
        case .caution: return "Be careful"
        case .danger: return "Dangerous"
        }
    }
}

/**
 * What the checks found. `host` is the host as written (lower case), `unicodeHost` / `asciiHost` its two spellings
 * (equal for a plain ASCII host). `canOpen` is false for schemes that are never opened.
 */
struct LinkReport: Equatable {
    let url: String
    let scheme: String
    let host: String
    let unicodeHost: String
    let asciiHost: String
    let verdict: Verdict
    let reasons: [String]
    let canOpen: Bool
    let shortener: Bool

    /// The URL to hand to a browser: a bare "www." link gets https.
    var openUrl: String { scheme.isEmpty ? "https://\(url)" : url }
}

/// One link found inside a message: UTF-16 offsets `start` until `end` of the text (NSString / NSRange units).
struct LinkSpan: Equatable {
    let start: Int
    let end: Int
    let url: String

    /// The span as a `Range<String.Index>` of `text` (the text it was found in).
    func range(in text: String) -> Range<String.Index>? {
        Range(NSRange(location: start, length: end - start), in: text)
    }
}

enum LinkAnalyser {

    private static let neverOpen: Set<String> = ["javascript", "data", "file", "vbscript"]

    private static let shorteners: Set<String> = [
        "bit.ly", "tinyurl.com", "t.co", "goo.gl", "cutt.ly", "is.gd", "rb.gy", "shorturl.at", "ow.ly", "buff.ly",
        "t.ly", "tiny.cc", "s.id", "v.gd", "bl.ink", "short.io", "rebrand.ly", "lnkd.in", "shorte.st", "adf.ly",
        "bitly.com", "tiny.one", "rotf.lol", "qr.ae", "trib.al", "soo.gd", "clck.ru", "u.to",
    ]

    private static let riskyTlds: Set<String> = ["zip", "mov", "xyz", "top", "click", "country", "gq", "tk", "ml", "cf", "ga"]

    private static let downloads: Set<String> = ["apk", "exe", "msi", "scr", "bat", "js", "vbs", "jar"]
    private static let programs: Set<String> = ["apk", "exe", "msi", "scr", "bat", "vbs"]

    /// Brand → the registrable domains that really belong to it. Order matters (first hit wins), as in Kotlin's mapOf.
    private static let brands: [(String, Set<String>)] = [
        ("paypal", ["paypal.com", "paypal.me", "paypalobjects.com"]),
        ("google", [
            "google.com", "google.co.in", "googleusercontent.com", "googleapis.com", "googlesyndication.com", "googlevideo.com",
            "gstatic.com", "doubleclick.net", "youtube.com", "g.co", "goo.gl", "googleblog.com",
        ]),
        ("apple", ["apple.com", "icloud.com", "apple.co"]),
        ("microsoft", ["microsoft.com", "live.com", "office.com", "outlook.com", "microsoftonline.com", "msn.com"]),
        ("whatsapp", ["whatsapp.com", "whatsapp.net", "wa.me"]),
        ("meta", ["meta.com", "facebook.com", "fb.com", "fb.me"]),
        ("facebook", ["facebook.com", "fb.com", "fb.me", "fbcdn.net"]),
        ("instagram", ["instagram.com", "cdninstagram.com", "instagr.am"]),
        ("amazon", ["amazon.com", "amazon.in", "amazon.co.uk", "amazonaws.com", "amazonpay.in", "amzn.to", "media-amazon.com", "a2z.com"]),
        ("netflix", ["netflix.com", "nflxext.com", "nflxvideo.net"]),
        ("sbi", ["sbi.co.in", "onlinesbi.sbi", "onlinesbi.com", "sbicard.com", "sbi"]),
        ("hdfc", ["hdfcbank.com", "hdfc.com", "hdfclife.com", "hdfcbank.net"]),
        ("icici", ["icicibank.com", "icici.com", "icicidirect.com", "icicilombard.com"]),
        ("axis", ["axisbank.com", "axisbank.co.in", "axis.bank.in"]),
        ("kotak", ["kotak.com", "kotaksecurities.com", "kotak811.com"]),
        ("paytm", ["paytm.com", "paytm.in", "paytmbank.com", "paytmmall.com"]),
        ("phonepe", ["phonepe.com"]),
    ]

    /// Brands with a site under many country endings (google.de, amazon.fr): brand.<anything> is theirs.
    private static let manyEndings: Set<String> = ["google", "amazon"]

    /// Short brand names that are also ordinary words or word parts: only a whole label / hyphen part counts.
    private static let exactOnly: Set<String> = ["meta", "apple", "axis", "sbi", "kotak", "icici", "hdfc"]

    /// Second-level suffixes under which the registrable domain is three labels long.
    private static let twoLevel: Set<String> = [
        "co.in", "net.in", "org.in", "gov.in", "ac.in", "edu.in", "res.in", "firm.in", "gen.in", "ind.in", "bank.in",
        "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "org.au", "co.jp", "co.nz", "com.br", "com.sg",
        "com.my", "co.za", "com.mx", "com.tr", "com.cn", "com.hk", "co.id", "com.pk", "com.bd", "com.np", "co.kr",
    ]

    /// Characters that look like Latin letters (Cyrillic, Greek, digits used as letters) → the letter they imitate.
    private static let lookalike: [Unicode.Scalar: Unicode.Scalar] = [
        "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j",
        "ѕ": "s", "ԁ": "d", "һ": "h", "ԛ": "q", "ԝ": "w", "ӏ": "l", "в": "b", "к": "k", "м": "m",
        "н": "h", "т": "t", "ο": "o", "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ρ": "p",
        "τ": "t", "υ": "u", "χ": "x", "ɡ": "g", "ⅼ": "l", "ı": "i",
        "0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "$": "s", "@": "a",
    ]

    private static let linkRe = try! NSRegularExpression(
        pattern: #"(?i)\b(?:https?://|www\.|(?:javascript|data|file|vbscript):)[^\s<>"'`]+"#
    )
    private static let trailing: Set<unichar> = Set(".,;:!?)]}>'\"\u{2019}\u{201D}\u{2026}".utf16)
    private static let schemeRe = try! NSRegularExpression(pattern: "^([A-Za-z][A-Za-z0-9+.-]*):")
    private static let ipv4Re = try! NSRegularExpression(pattern: #"^\d{1,3}(\.\d{1,3}){3}$"#)
    private static let numericHostRe = try! NSRegularExpression(pattern: #"^(0x[0-9a-f]+|\d{8,10})$"#)

    private static func matches(_ re: NSRegularExpression, _ s: String) -> Bool {
        re.firstMatch(in: s, range: NSRange(location: 0, length: (s as NSString).length)) != nil
    }

    /// Every link in `text`, in order. Trailing punctuation that ends a sentence isn't part of the link.
    static func findLinks(_ text: String) -> [LinkSpan] {
        let ns = text as NSString
        var out: [LinkSpan] = []
        for m in linkRe.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
            let start = m.range.location
            var end = m.range.location + m.range.length
            while end > start, trailing.contains(ns.character(at: end - 1)) {
                // keep a closing bracket that has its opening one inside the link (wikipedia_(disambiguation))
                if ns.character(at: end - 1) == 0x29 { // ")"
                    let inner = ns.substring(with: NSRange(location: start, length: end - 1 - start))
                    let opens = inner.filter { $0 == "(" }.count
                    let closes = inner.filter { $0 == ")" }.count
                    if opens > closes { break }
                }
                end -= 1
            }
            let url = ns.substring(with: NSRange(location: start, length: end - start))
            if (url as NSString).length < 5 || url.hasSuffix("://") { continue }
            out.append(LinkSpan(start: start, end: end, url: url))
        }
        return out
    }

    // Kotlin-style string helpers (first / last occurrence, "missing" = whole string unless stated).
    private static func before(_ s: String, _ c: Character) -> String {
        s.firstIndex(of: c).map { String(s[s.startIndex..<$0]) } ?? s
    }
    private static func afterLast(_ s: String, _ c: Character, missing: String? = nil) -> String {
        s.lastIndex(of: c).map { String(s[s.index(after: $0)...]) } ?? (missing ?? s)
    }
    private static func beforeLast(_ s: String, _ c: Character) -> String {
        s.lastIndex(of: c).map { String(s[s.startIndex..<$0]) } ?? s
    }

    /// Checks one link and explains the verdict in plain sentences.
    static func analyse(_ raw: String) -> LinkReport {
        let url = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        var reasons: [String] = []
        var danger = false
        var caution = false
        func bad(_ r: String) { danger = true; reasons.append(r) }
        func careful(_ r: String) { caution = true; reasons.append(r) }

        let ns = url as NSString
        var scheme = ""
        if let m = schemeRe.firstMatch(in: url, range: NSRange(location: 0, length: ns.length)) {
            scheme = ns.substring(with: m.range(at: 1)).lowercased()
        }
        if neverOpen.contains(scheme) {
            reasons.append("This is a “\(scheme):” link. It runs or opens something on your phone instead of a web page, so Hey never opens it.")
            return LinkReport(url: url, scheme: scheme, host: "", unicodeHost: "", asciiHost: "", verdict: .danger, reasons: reasons, canOpen: false, shortener: false)
        }
        if !scheme.isEmpty && scheme != "http" && scheme != "https" {
            reasons.append("This isn't a web link (“\(scheme):”), so Hey doesn't open it.")
            return LinkReport(url: url, scheme: scheme, host: "", unicodeHost: "", asciiHost: "", verdict: .danger, reasons: reasons, canOpen: false, shortener: false)
        }

        let rest: String
        if scheme.isEmpty {
            rest = url
        } else if let r = url.range(of: "://") {
            rest = String(url[r.upperBound...])
        } else if let colon = url.firstIndex(of: ":") {
            rest = String(url[url.index(after: colon)...])
        } else {
            rest = url
        }
        let authority = before(before(before(rest, "/"), "?"), "#")
        let path = String(rest.dropFirst(authority.count))
        let hasUserInfo = authority.contains("@")
        let hostPort = afterLast(authority, "@")
        var hostRaw: String
        if hostPort.hasPrefix("[") {
            hostRaw = before(hostPort, "]") + "]"
        } else if hostPort.filter({ $0 == ":" }).count == 1 {
            hostRaw = beforeLast(hostPort, ":")
        } else {
            hostRaw = hostPort
        }
        while hostRaw.hasSuffix(".") { hostRaw.removeLast() }
        let host = hostRaw.lowercased()

        if host.isEmpty {
            reasons.append("This link has no website name in it.")
            return LinkReport(url: url, scheme: scheme, host: "", unicodeHost: "", asciiHost: "", verdict: .danger, reasons: reasons, canOpen: false, shortener: false)
        }

        let unicodeHost = Punycode.toUnicode(host).lowercased()
        let asciiHost = (Punycode.toASCII(unicodeHost) ?? host).lowercased()

        if scheme == "http" { careful("It isn't encrypted (http, not https): others on the network can see or change the page.") }
        if hasUserInfo { bad("It has an “@” before the website name. Everything before the @ is a disguise; the link really goes to \(unicodeHost).") }
        let ip = isIpHost(asciiHost)
        if ip { careful("It goes to a bare number address (\(host)) instead of a website name.") }

        let labels = asciiHost.split(separator: ".").map(String.init).filter { !$0.isEmpty }
        let uLabels = unicodeHost.split(separator: ".").map(String.init).filter { !$0.isEmpty }
        let reg = ip ? asciiHost : registrable(labels)
        let tld = ip ? "" : (labels.last ?? "")

        // look-alike letters
        let punycode = labels.contains { $0.hasPrefix("xn--") }
        let mixed = uLabels.contains { mixedScripts($0) }
        let nonLatin = unicodeHost.unicodeScalars.contains { $0.value > 0x7F }
        if mixed { bad("Its name mixes letters from different alphabets, a common trick to imitate a real website.") }
        else if punycode || nonLatin { careful("Its name uses non-Latin letters (shown as \(asciiHost) underneath). Check it is the site you expect.") }

        // brand names inside someone else's domain
        if !ip, let hit = brandImitated(unicodeHost: unicodeHost, registrable: reg) {
            if hit.ownName { careful("It's called “\(hit.brand)” but isn't one of \(hit.brand)'s known websites.") }
            else { bad("It mentions “\(hit.brand)” but the website is \(reg), which doesn't belong to \(hit.brand).") }
        }

        let shortener = shorteners.contains(asciiHost) || shorteners.contains(reg)
        if shortener { careful("It's a short link: the real destination is hidden.") }
        if riskyTlds.contains(tld) { careful("It ends in “.\(tld)”, a kind of address often used by scams.") }
        if labels.count > 5 { careful("Its name has an unusual number of parts (\(labels.count)).") }
        if ns.length > 200 || asciiHost.utf16.count > 60 { careful("It's unusually long, which can hide where it really goes.") }

        let file = afterLast(before(before(path, "?"), "#"), "/")
        let ext = afterLast(file, ".", missing: "").lowercased()
        if downloads.contains(ext) {
            if programs.contains(ext) { bad("It downloads a program (.\(ext)) that could take over your phone or computer.") }
            else { careful("It downloads a file that can run code (.\(ext)).") }
        }

        let verdict: Verdict = danger ? .danger : (caution ? .caution : .safe)
        if verdict == .safe { reasons.append("Nothing unusual: an encrypted link to \(unicodeHost).") }
        return LinkReport(url: url, scheme: scheme, host: host, unicodeHost: unicodeHost, asciiHost: asciiHost,
                          verdict: verdict, reasons: reasons, canOpen: true, shortener: shortener)
    }

    /// eTLD+1, approximately: the last two labels, or three under a known second-level suffix (co.in, co.uk…).
    static func registrable(_ labels: [String]) -> String {
        if labels.count <= 2 { return labels.joined(separator: ".") }
        let lastTwo = labels.suffix(2).joined(separator: ".")
        return twoLevel.contains(lastTwo) ? labels.suffix(3).joined(separator: ".") : lastTwo
    }

    private static func isIpHost(_ h: String) -> Bool {
        if h.hasPrefix("[") { return true }
        if matches(ipv4Re, h) { return true }
        if matches(numericHostRe, h) { return true } // 3232235777, 0xC0A80001
        return false
    }

    /// The writing system of a letter, by Unicode block (enough to tell Latin from its look-alikes). Nil = Common.
    private static func script(_ s: Unicode.Scalar) -> String? {
        switch s.value {
        case 0x41...0x5A, 0x61...0x7A, 0xAA, 0xBA, 0xC0...0x24F, 0x250...0x2AF, 0x1D00...0x1D7F, 0x1E00...0x1EFF,
             0x2C60...0x2C7F, 0xA720...0xA7FF, 0xAB30...0xAB6F, 0xFF21...0xFF3A, 0xFF41...0xFF5A, 0x2071, 0x207F, 0x2090...0x209C:
            return "Latin"
        case 0x370...0x3FF, 0x1F00...0x1FFF: return "Greek"
        case 0x400...0x52F, 0x1C80...0x1C8F, 0x2DE0...0x2DFF, 0xA640...0xA69F: return "Cyrillic"
        case 0x530...0x58F: return "Armenian"
        case 0x590...0x5FF, 0xFB1D...0xFB4F: return "Hebrew"
        case 0x600...0x6FF, 0x750...0x77F, 0x8A0...0x8FF, 0xFB50...0xFDFF, 0xFE70...0xFEFF: return "Arabic"
        case 0x900...0x97F: return "Devanagari"
        case 0x980...0x9FF: return "Bengali"
        case 0xA00...0xA7F: return "Gurmukhi"
        case 0xA80...0xAFF: return "Gujarati"
        case 0xB00...0xB7F: return "Oriya"
        case 0xB80...0xBFF: return "Tamil"
        case 0xC00...0xC7F: return "Telugu"
        case 0xC80...0xCFF: return "Kannada"
        case 0xD00...0xD7F: return "Malayalam"
        case 0xD80...0xDFF: return "Sinhala"
        case 0xE00...0xE7F: return "Thai"
        case 0xE80...0xEFF: return "Lao"
        case 0xF00...0xFFF: return "Tibetan"
        case 0x10A0...0x10FF, 0x2D00...0x2D2F: return "Georgian"
        case 0x1100...0x11FF, 0x3130...0x318F, 0xAC00...0xD7AF: return "Hangul"
        case 0x1200...0x139F: return "Ethiopic"
        case 0x3040...0x309F: return "Hiragana"
        case 0x30A0...0x30FF, 0x31F0...0x31FF, 0xFF66...0xFF9D: return "Katakana"
        case 0x2E80...0x2FDF, 0x3005, 0x3007, 0x3021...0x3029, 0x3400...0x4DBF, 0x4E00...0x9FFF, 0xF900...0xFAFF, 0x20000...0x2FA1F:
            return "Han"
        default:
            // Some other alphabet: count it as its own script, by 128-code-point block.
            return "Other-\(s.value >> 7)"
        }
    }

    private static func isLetter(_ s: Unicode.Scalar) -> Bool {
        switch s.properties.generalCategory {
        case .uppercaseLetter, .lowercaseLetter, .titlecaseLetter, .modifierLetter, .otherLetter: return true
        default: return false
        }
    }

    /// More than one script among the letters of one label (digits and hyphens don't count).
    private static func mixedScripts(_ label: String) -> Bool {
        var scripts = Set<String>()
        for s in label.unicodeScalars where isLetter(s) {
            if let sc = script(s) { scripts.insert(sc) }
        }
        return scripts.count > 1
    }

    /// `s` with look-alike characters replaced by the Latin letters they imitate ("pаypa1" → "paypal").
    static func skeleton(_ s: String) -> String {
        var out = String.UnicodeScalarView()
        for c in s.lowercased().unicodeScalars { out.append(lookalike[c] ?? c) }
        return String(out).replacingOccurrences(of: "rn", with: "m").replacingOccurrences(of: "vv", with: "w")
    }

    /**
     * The brand a host uses without being one of its domains, or nil. `ownName` is true when the site's own name is just
     * the brand under an unknown ending (axis.com, paypal.co): suspicious, not proof.
     */
    private static func brandImitated(unicodeHost: String, registrable: String) -> (brand: String, ownName: Bool)? {
        let parts = unicodeHost.split(whereSeparator: { $0 == "." || $0 == "-" || $0 == "_" }).map(String.init).filter { !$0.isEmpty }
        let regLabel = before(registrable, ".")
        let ascii = unicodeHost.unicodeScalars.allSatisfy { $0.value < 0x80 }
        for (brand, official) in brands {
            if official.contains(registrable) { continue }
            if ascii && regLabel == brand {
                if manyEndings.contains(brand) { continue } // google.de, amazon.fr: their own site
                return (brand, true)
            }
            let hit = parts.contains { p in
                let sk = skeleton(p)
                if p == brand { return true }
                if sk == brand { return true } // g00gle, pаypal (Cyrillic а), rnicrosoft
                if exactOnly.contains(brand) { return false }
                return sk.contains(brand)
            }
            if hit { return (brand, false) }
        }
        return nil
    }
}
