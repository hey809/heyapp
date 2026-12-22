import XCTest
@testable import Hey

/**
 * Day 4 (D4): the rules behind My connections (Hey/UI/Screens/People/ConnectionIndex.swift): A to Z sections with
 * "#" last, accent-blind letters and search, no duplicates, never me. Run on Linux by `tools/linux-harness/test.sh`.
 */
final class MyConnectionsTests: XCTestCase {

    private func c(_ id: String, _ name: String, username: String? = nil, company: String = "", title: String = "") -> Contact {
        Contact(id: id, name: name, username: username, headline: "", company: company, title: title, verified: false,
                hasAvatar: false, online: false, lastSeen: nil, connectedAt: nil, via: "search", pairAlias: nil)
    }

    func testLetterFoldsAccentsAndCase() {
        XCTAssertEqual(ConnectionIndex.letter(for: "Émile"), "E")
        XCTAssertEqual(ConnectionIndex.letter(for: "zara"), "Z")
        XCTAssertEqual(ConnectionIndex.letter(for: "  ana"), "A")
    }

    func testLetterPutsEverythingElseUnderHash() {
        XCTAssertEqual(ConnectionIndex.letter(for: ""), "#")
        XCTAssertEqual(ConnectionIndex.letter(for: "42 Studio"), "#")
        XCTAssertEqual(ConnectionIndex.letter(for: "आरव"), "#")
        XCTAssertEqual(ConnectionIndex.letter(for: "😀 Sam"), "#")
    }

    func testSectionsAreAToZThenHashAndSortedInside() {
        let list = [c("1", "bo"), c("2", "Anil"), c("3", "ana"), c("4", "9lives"), c("5", "Émile"), c("6", "Ben")]
        let s = ConnectionIndex.sections(list)
        XCTAssertEqual(s.map(\.letter), ["A", "B", "E", "#"])
        XCTAssertEqual(s[0].people.map(\.name), ["ana", "Anil"])
        XCTAssertEqual(s[1].people.map(\.name), ["Ben", "bo"])
        XCTAssertEqual(s[3].people.map(\.id), ["4"])
    }

    func testSameNamesKeepAStableOrder() {
        let s = ConnectionIndex.sections([c("b", "Sam"), c("a", "Sam")])
        XCTAssertEqual(s.first?.people.map(\.id), ["a", "b"])
    }

    func testSearchMatchesNameUsernameAndWorkIgnoringCaseAccentsAndAt() {
        let p = c("1", "Zoë Park", username: "zoe.p", company: "Acme", title: "Designer")
        XCTAssertTrue(ConnectionIndex.matches(p, query: "zoe"))
        XCTAssertTrue(ConnectionIndex.matches(p, query: "@ZOE.P"))
        XCTAssertTrue(ConnectionIndex.matches(p, query: "acme"))
        XCTAssertTrue(ConnectionIndex.matches(p, query: "design"))
        XCTAssertTrue(ConnectionIndex.matches(p, query: "  "))
        XCTAssertFalse(ConnectionIndex.matches(p, query: "bob"))
    }

    func testSectionsFilterByQuery() {
        let s = ConnectionIndex.sections([c("1", "Ana"), c("2", "Bo")], query: "bo")
        XCTAssertEqual(s.map(\.letter), ["B"])
        XCTAssertTrue(ConnectionIndex.sections([c("1", "Ana")], query: "xyz").isEmpty)
    }

    func testUniqueDropsMeAndDuplicates() {
        let list = [c("me", "Me"), c("1", "Ana"), c("1", "Ana again"), c("2", "Bo")]
        XCTAssertEqual(ConnectionIndex.unique(list, excluding: "me").map(\.id), ["1", "2"])
        XCTAssertEqual(ConnectionIndex.unique(list, excluding: nil).map(\.id), ["me", "1", "2"])
    }

    func testCountAndSubtitle() {
        XCTAssertEqual(ConnectionIndex.countText(1), "1 connection")
        XCTAssertEqual(ConnectionIndex.countText(3), "3 connections")
        XCTAssertEqual(ConnectionIndex.subtitle(c("1", "Ana", username: "ana")), "@ana")
        XCTAssertEqual(ConnectionIndex.subtitle(c("1", "Ana", company: "Acme", title: "CEO")), "CEO · Acme")
        XCTAssertEqual(ConnectionIndex.subtitle(c("1", "Ana")), "On Hey")
    }

    func testIndexRowClampsToTheEnds() {
        XCTAssertEqual(ConnectionIndex.indexRow(atY: -5, rowHeight: 16, count: 27), 0)
        XCTAssertEqual(ConnectionIndex.indexRow(atY: 17, rowHeight: 16, count: 27), 1)
        XCTAssertEqual(ConnectionIndex.indexRow(atY: 9999, rowHeight: 16, count: 27), 26)
        XCTAssertNil(ConnectionIndex.indexRow(atY: 10, rowHeight: 16, count: 0))
    }

    func testNoEmDashInWhatTheScreenSays() {
        for t in [ConnectionIndex.countText(2), ConnectionIndex.subtitle(c("1", "A", company: "X", title: "Y"))] {
            XCTAssertFalse(t.contains("\u{2014}"))
        }
    }
}
