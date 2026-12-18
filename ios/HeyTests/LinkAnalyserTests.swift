import XCTest
@testable import Hey

/// FEATURES-5.1 §9: the on-device link checks — a port of Android's LinkAnalyserTest.kt (same cases as Hey for web).
final class LinkAnalyserTests: XCTestCase {

    private func verdict(_ url: String) -> Verdict { LinkAnalyser.analyse(url).verdict }

    private let cases: [(String, Verdict)] = [
        // ordinary, encrypted links
        ("https://www.google.com/search?q=hey", .safe),
        ("https://mail.google.com/mail/u/0/", .safe),
        ("https://www.google.de/", .safe),
        ("https://www.amazon.in/dp/B0C1234567", .safe),
        ("https://web.whatsapp.com/", .safe),
        ("https://wa.me/919876543210", .safe),
        ("https://www.icicibank.com/personal-banking", .safe),
        ("https://onlinesbi.sbi/", .safe),
        ("https://en.wikipedia.org/wiki/Meta_(disambiguation)", .safe),
        ("https://medium.com/@someone/a-post-1234", .safe),
        ("https://metamask.io/download/", .safe),
        ("https://www.pineapple-recipes.com/", .safe),
        ("www.netflix.com/browse", .safe),
        // be careful
        ("http://example.com/", .caution),
        ("https://bit.ly/3xYz12", .caution),
        ("https://tinyurl.com/abcd123", .caution),
        ("https://t.co/AbCdEf", .caution),
        ("https://192.168.1.10/login", .caution),
        ("https://free-prizes.xyz/claim", .caution),
        ("https://invoice.zip/", .caution),
        ("https://a.b.c.d.e.example.com/", .caution),
        ("https://cdn.example.com/lib/app.js", .caution),
        ("https://axis.com/", .caution),
        ("https://пример.рф/", .caution), // all-Cyrillic name, no brand: shown with its punycode too
        // dangerous
        ("javascript:alert(document.cookie)", .danger),
        ("data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==", .danger),
        ("file:///sdcard/Download/x.html", .danger),
        ("https://paypal-account-verify.com/login", .danger),
        ("https://secure-paypal.support/", .danger),
        ("https://accounts.google.com.evil-login.ru/", .danger),
        ("https://g00gle.com/", .danger),
        ("https://www.xn--pple-43d.com/", .danger), // "аpple" with a Cyrillic а
        ("https://xn--80ak6aa92e.com/", .danger), // "аррӏе": every letter Cyrillic, imitating apple
        ("https://hdfc-netbanking-kyc.in/update", .danger),
        ("https://sbi-yono.top/kyc", .danger),
        ("https://www.google.com@phish.example/login", .danger),
        ("https://example.com/files/update.apk", .danger),
        ("https://example.com/setup.exe?x=1", .danger),
        ("http://phonepe-cashback.click/", .danger),
    ]

    func testVerdictsForKnownUrls() {
        XCTAssertGreaterThanOrEqual(cases.count, 25)
        let wrong = cases.filter { verdict($0.0) != $0.1 }.map { url, want in
            "\(url): wanted \(want), got \(verdict(url)) \(LinkAnalyser.analyse(url).reasons)"
        }
        XCTAssertTrue(wrong.isEmpty, wrong.joined(separator: "\n"))
    }

    func testNeverOpensScriptLinks() {
        XCTAssertFalse(LinkAnalyser.analyse("javascript:void(0)").canOpen)
        XCTAssertFalse(LinkAnalyser.analyse("JavaScript:alert(1)").canOpen)
        XCTAssertFalse(LinkAnalyser.analyse("data:text/html,hi").canOpen)
        XCTAssertTrue(LinkAnalyser.analyse("https://example.com").canOpen)
    }

    func testShowsBothSpellingsOfAnInternationalName() {
        let r = LinkAnalyser.analyse("https://xn--pple-43d.com/")
        XCTAssertEqual(r.asciiHost, "xn--pple-43d.com")
        XCTAssertEqual(r.unicodeHost, "аpple.com")
    }

    func testShortenersHideTheDestination() {
        XCTAssertTrue(LinkAnalyser.analyse("https://bit.ly/abc").shortener)
        XCTAssertFalse(LinkAnalyser.analyse("https://example.com/abc").shortener)
    }

    func testFindsLinksInTextWithoutTrailingPunctuation() {
        let text = "See https://example.com/a, then www.test.org. Or (https://en.wikipedia.org/wiki/Meta_(disambiguation))! javascript:alert(1)"
        let urls = LinkAnalyser.findLinks(text).map(\.url)
        XCTAssertEqual(urls, ["https://example.com/a", "www.test.org", "https://en.wikipedia.org/wiki/Meta_(disambiguation)", "javascript:alert(1)"])
        XCTAssertEqual(LinkAnalyser.analyse("www.test.org").openUrl, "https://www.test.org")
        // spans map back into the text
        let first = LinkAnalyser.findLinks(text)[0]
        XCTAssertEqual(first.range(in: text).map { String(text[$0]) }, "https://example.com/a")
    }

    func testSkeletonMapsLookalikes() {
        XCTAssertEqual(LinkAnalyser.skeleton("pаypa1"), "paypal")
        XCTAssertEqual(LinkAnalyser.skeleton("rnicrosoft"), "microsoft")
    }

    func testPunycodeRoundTrips() {
        XCTAssertEqual(Punycode.encode("аррӏе"), "80ak6aa92e")
        XCTAssertEqual(Punycode.encode("пример"), "e1afmkfd")
        XCTAssertEqual(Punycode.encode("münchen"), "mnchen-3ya")
        XCTAssertEqual(Punycode.decode("pple-43d"), "аpple")
        XCTAssertEqual(Punycode.toASCII("пример.рф"), "xn--e1afmkfd.xn--p1ai")
        XCTAssertEqual(Punycode.toUnicode("xn--e1afmkfd.xn--p1ai"), "пример.рф")
        XCTAssertEqual(Punycode.toUnicode("example.com"), "example.com")
    }
}
