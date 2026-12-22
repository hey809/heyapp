import XCTest
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
@testable import Hey

/// Night 3 (SEC4, lead's wave 3): reconnect back-off with jitter (DO5's storm test) and the sign-in error wording (IU2).
final class Night3CoreTests: XCTestCase {

    func testReconnectWaitsAreSpreadOutButStayWithinTheirCap() {
        XCTAssertEqual(LiveBackoff.cap(attempts: 0), 1)
        XCTAssertEqual(LiveBackoff.cap(attempts: 3), 8)
        XCTAssertEqual(LiveBackoff.cap(attempts: 4), 15)
        XCTAssertEqual(LiveBackoff.cap(attempts: 40), 15, "never longer than 15 s")
        for a in 0..<8 {
            XCTAssertEqual(LiveBackoff.delay(attempts: a, unit: 0), LiveBackoff.floor, "never a busy loop")
            XCTAssertEqual(LiveBackoff.delay(attempts: a, unit: 1), LiveBackoff.cap(attempts: a), accuracy: 1e-9)
        }
        // the storm: 1,000 phones dropped by one restart no longer come back on the same second
        var buckets = [Int: Int]()
        for _ in 0..<1_000 {
            let d = LiveBackoff.delay(attempts: 4, unit: Double.random(in: 0..<1))
            XCTAssertTrue((LiveBackoff.floor...LiveBackoff.maxDelay).contains(d))
            buckets[Int(d), default: 0] += 1
        }
        XCTAssertGreaterThanOrEqual(buckets.count, 12, "spread over the whole window")
        XCTAssertLessThan(buckets.values.max() ?? 0, 200, "no second gets most of them (it used to get all of them)")
        XCTAssertLessThan(LiveBackoff.catchUpDelay(unit: 0.9999), LiveBackoff.catchUpSpread)
        XCTAssertEqual(LiveBackoff.catchUpDelay(unit: 0), 0)
    }

    func testSignInErrorsAreWordedOnceAndRateLimitsSayHowLong() {
        XCTAssertEqual(SignInText.offline, "Can't reach the Hey server. Check your connection and try again.")
        XCTAssertEqual(SignInText.wrongCode, "Wrong code. Check the SMS and try again.")
        XCTAssertEqual(SignInText.rateLimited(retryAfter: nil), "Too many attempts. Try again later.")
        XCTAssertEqual(SignInText.rateLimited(retryAfter: 0), "Too many attempts. Try again later.")
        XCTAssertEqual(SignInText.retryWait(1), "Try again in 1 second.")
        XCTAssertEqual(SignInText.retryWait(30), "Try again in 30 seconds.")
        XCTAssertEqual(SignInText.retryWait(60), "Try again in 1 minute.")
        XCTAssertEqual(SignInText.retryWait(61), "Try again in 2 minutes.")
        XCTAssertEqual(SignInText.retryWait(3_600), "Try again in 1 hour.")
        XCTAssertEqual(SignInText.retryWait(7_000), "Try again in 2 hours.")
        XCTAssertTrue(SignInText.rateLimited(retryAfter: 90).hasPrefix("Too many attempts"), "the screens' prefix check still holds")
    }

    func testANetworkFailureIsMarkedOfflineAndStillRetriedOnce() async {
        let a = Api(base: "https://nowhere.invalid", token: nil, protocolClasses: [FailingProtocol.self])
        do { _ = try await a.health(); XCTFail("no network") } catch let e as ApiError {
            XCTAssertTrue(e.offline)
            XCTAssertEqual(e.code, 0, "SendAttempt's one network retry still keys on code 0")
        } catch { XCTFail("\(error)") }
    }
}

/// A URLProtocol that fails every request like a phone with no connection.
final class FailingProtocol: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() { client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet)) }
    override func stopLoading() {}
}
