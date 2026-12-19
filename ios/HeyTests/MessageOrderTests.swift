import XCTest
@testable import Hey

/**
 * 8.1, after SECURITY-AUDIT.md M1 — the order of a conversation (Hey/Core/MessageOrder.swift).
 *
 * The attack: the server says when each message arrived (`created_at`). If that decides the order, a hostile server
 * can move "yes" and "no" around a question without breaking a single signature. The time sealed inside the message
 * (`sent_at`, and `deliver_at` for a scheduled one) is signed by the sender, so once a message is open its sealed time
 * decides where it goes. Same cases as Android's MessageOrderTest.
 * Run on Linux by tools/linux-harness/test.sh, and by Xcode with the rest of HeyTests.
 */
final class MessageOrderTests: XCTestCase {

    /// One message as the ordering sees it: server id, server time, and what was sealed inside it (nil = not open).
    private struct M { let id: Int; let server: Int64; var sentAt: Int64? = nil; var deliverAt: Int64? = nil }

    private func order(_ ms: M...) -> [Int] {
        MessageOrder.sorted(ms, id: { $0.id }) { m in MessageOrder.key(sentAt: m.sentAt, deliverAt: m.deliverAt) { m.server } }.map(\.id)
    }

    func testSealedTimeBeatsServerTime() {
        // Question, then "no", then "yes". The server swaps the arrival times of the two answers.
        let question = M(id: 1, server: 1_000, sentAt: 1_000)
        let no = M(id: 2, server: 3_000, sentAt: 2_000)
        let yes = M(id: 3, server: 2_000, sentAt: 3_000)
        XCTAssertEqual(order(yes, question, no), [1, 2, 3])
    }

    func testServerCannotMoveAnAnswerAboveTheQuestion() {
        let question = M(id: 5, server: 5_000, sentAt: 5_000)
        let answer = M(id: 6, server: 1, sentAt: 6_000) // the server claims the answer came first
        XCTAssertEqual(order(answer, question), [5, 6])
    }

    func testAnUnopenedMessageFallsBackToServerTime() {
        let a = M(id: 1, server: 1_000, sentAt: 1_000)
        let unopened = M(id: 2, server: 1_500) // not opened yet, or failed to open
        let b = M(id: 3, server: 3_000, sentAt: 2_000)
        XCTAssertEqual(order(b, unopened, a), [1, 2, 3])
        XCTAssertEqual(MessageOrder.key(sentAt: nil, deliverAt: nil) { 1_500 }, 1_500)
    }

    func testASealedTimeOfZeroCountsAsUnopened() {
        // Plain.sentAt is 0 when the field is missing: that is "no sealed time", not "the start of 1970".
        XCTAssertEqual(MessageOrder.key(sentAt: 0, deliverAt: nil) { 4_000 }, 4_000)
    }

    func testAScheduledMessageKeepsItsDeliveryPosition() {
        // Written at 1 000, scheduled for 10 000, delivered at 10 000; a normal message sent at 5 000 in between.
        let scheduled = M(id: 1, server: 10_000, sentAt: 1_000, deliverAt: 10_000)
        let between = M(id: 2, server: 5_000, sentAt: 5_000)
        XCTAssertEqual(order(scheduled, between), [2, 1])
    }

    func testAScheduledMessageSentNowGoesWhereItWasDelivered() {
        // "Send now" at 3 000: earlier than planned, so the server's time is used — inside the window the sender sealed.
        XCTAssertEqual(MessageOrder.key(sentAt: 1_000, deliverAt: 10_000) { 3_000 }, 3_000)
    }

    func testTheServerCanOnlyPlaceAScheduledMessageInsideTheWindowTheSenderSealed() {
        XCTAssertEqual(MessageOrder.key(sentAt: 1_000, deliverAt: 10_000) { 999_999 }, 10_000) // never after it was due
        XCTAssertEqual(MessageOrder.key(sentAt: 1_000, deliverAt: 10_000) { 5 }, 1_000)        // never before it was written
    }

    func testADeliveryTimeBeforeTheSentTimeIsIgnored() {
        XCTAssertEqual(MessageOrder.key(sentAt: 1_000, deliverAt: 500) { 700 }, 1_000)
    }

    func testWithoutASealedDeliveryTimeTheServerCannotClaimAMessageWasScheduled() {
        // A late server time alone moves nothing: only the sender can say "deliver this later".
        XCTAssertEqual(MessageOrder.key(sentAt: 2_000, deliverAt: nil) { 900_000 }, 2_000)
    }

    func testTiesAreBrokenByServerIdAndStayStable() {
        let a = M(id: 7, server: 9_000, sentAt: 4_000)
        let b = M(id: 3, server: 1_000, sentAt: 4_000)
        let c = M(id: 5, server: 4_000) // unopened, same key
        XCTAssertEqual(order(a, b, c), [3, 5, 7])
        XCTAssertEqual(order(c, a, b), [3, 5, 7])
    }

    func testEmptyAndSingleLists() {
        XCTAssertEqual(order(), [])
        XCTAssertEqual(order(M(id: 1, server: 1)), [1])
    }

    /// The scheduled field round-trips through the sealed plaintext as `deliver_at`, and is left out when absent.
    func testDeliverAtIsSealedAsDeliverAtAndOmittedWhenAbsent() throws {
        let enc = Plain.encoder, dec = Plain.decoder
        let plain = Plain(t: "text", text: "hi", sentAt: 1_000, deliverAt: 10_000)
        let data = try enc.encode(plain)
        XCTAssertTrue(String(decoding: data, as: UTF8.self).contains("\"deliver_at\":10000"))
        XCTAssertEqual(try dec.decode(Plain.self, from: data).deliverAt, 10_000)
        let plainData = try enc.encode(Plain(t: "text", text: "hi", sentAt: 1_000))
        XCTAssertFalse(String(decoding: plainData, as: UTF8.self).contains("deliver_at"))
    }

    /// Server dates become milliseconds for the comparison, the unit `sent_at` is sealed in.
    func testServerDatesAreComparedInMilliseconds() {
        XCTAssertEqual(MessageOrder.millis(Date(timeIntervalSince1970: 1_700_000_000.123)), 1_700_000_000_123)
    }
}
