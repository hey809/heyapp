import XCTest
import Security
#if canImport(FoundationNetworking)
import FoundationNetworking // Linux harness: URLProtocol lives here
#endif
@testable import Hey

/// Night 2 (iOS core): what a sign-out must do to the network layer, and the local stores' launch rules. These run on
/// Linux too (tools/linux-harness/test.sh), with a URLProtocol stand-in for the server.
final class SessionTests: XCTestCase {

    override func setUp() {
        super.setUp()
        StubServer.reset()
    }

    private func api(token: String?) -> Api {
        Api(base: "https://hey.test", token: token, protocolClasses: [StubServer.self])
    }

    // ---- sign-out revokes the session on the server ----

    /// The bug: `signOut` cleared `api.token` and only THEN (in a Task) built the logout request, so it went without a
    /// bearer, got a 401, and the token was never revoked. This shows why a token-less logout is useless …
    func testALogoutBuiltAfterTheTokenWasClearedCarriesNoBearer() async throws {
        let a = api(token: "old-token")
        StubServer.answer = { _ in (401, Data(#"{"detail":"Not signed in"}"#.utf8)) }
        a.endSession()
        do { try await a.logout(); XCTFail("expected the server to refuse") } catch {}
        XCTAssertNil(StubServer.lastAuthorization)
    }

    /// … and that `logout(token:)` carries the token it is given, whatever `api.token` is by then.
    func testLogoutWithAnExplicitTokenCarriesItAfterTheSessionEnded() async throws {
        let a = api(token: "old-token")
        let token = try XCTUnwrap(a.token)
        a.endSession()
        XCTAssertNil(a.token)
        try await a.logout(token: token)
        XCTAssertEqual(StubServer.lastAuthorization, "Bearer old-token")
        XCTAssertEqual(StubServer.lastPath, "/api/auth/logout")
        XCTAssertEqual(StubServer.lastMethod, "POST")
    }

    // ---- answers that belong to a session that has ended are dropped ----

    /// The bug: a request in flight when the person signed out still delivered its answer, and the caller wrote it into
    /// the app's state — the old account's chat list sat there for whoever signed in next. Now it is a cancellation.
    func testAnAnswerThatArrivesAfterSignOutIsACancellation() async throws {
        let a = api(token: "t1")
        StubServer.answer = { _ in
            a.endSession() // the person signs out while the request is on its way
            return (200, Data("[]".utf8))
        }
        do {
            let list = try await a.conversations()
            XCTFail("an old session's answer was delivered: \(list)")
        } catch is CancellationError {
            // expected
        }
    }

    func testAFailureThatArrivesAfterSignOutIsACancellationToo() async throws {
        let a = api(token: "t1")
        StubServer.answer = { _ in
            a.endSession()
            return (401, Data(#"{"detail":"Not signed in"}"#.utf8))
        }
        do {
            _ = try await a.me()
            XCTFail("expected a cancellation")
        } catch is CancellationError {
            // expected: no "Your session ended" toast on the sign-in screen for a request of the session that just left
        }
    }

    func testRequestsOfTheCurrentSessionAreUnaffected() async throws {
        let a = api(token: "t1")
        a.endSession()
        a.token = "t2" // signed in again
        StubServer.answer = { _ in (200, Data("[]".utf8)) }
        let list = try await a.conversations()
        XCTAssertTrue(list.isEmpty)
        XCTAssertEqual(StubServer.lastAuthorization, "Bearer t2")
    }

    /// The device registration (§4.1) replaces the token when the server answers. If the person signed out while it
    /// was on its way, the new token must not bring the old session back.
    func testAReplacementTokenIsRefusedOnceTheSessionEnded() {
        let a = api(token: "t1")
        let epoch = a.sessionEpoch
        XCTAssertTrue(a.replaceToken("t2", ifSession: epoch))
        XCTAssertEqual(a.token, "t2")
        a.endSession()
        XCTAssertFalse(a.replaceToken("t3", ifSession: epoch))
        XCTAssertNil(a.token, "a signed-out client stays signed out")
    }

    // ---- the fresh-install wipe ----

    private func scratchDefaults() -> UserDefaults {
        let name = "hey.tests.\(UUID().uuidString)"
        let d = UserDefaults(suiteName: name)!
        d.removePersistentDomain(forName: name)
        return d
    }

    func testAFreshInstallWipesTheKeychainOnceAndRemembersIt() {
        let d = scratchDefaults()
        var wiped: [String] = []
        KeyStore.wipeIfFreshInstall(defaults: d, services: ["a", "b"], removeAll: { wiped.append($0) })
        XCTAssertEqual(wiped, ["a", "b"])
        XCTAssertTrue(d.bool(forKey: "hey.installed"))
        KeyStore.wipeIfFreshInstall(defaults: d, services: ["a", "b"], removeAll: { wiped.append($0) })
        XCTAssertEqual(wiped, ["a", "b"], "only the first launch after an install")
    }

    /// Before the first unlock after a restart (a VoIP push can start Hey then), iOS can't read the app's preferences
    /// file: every `bool(forKey:)` is false, so the "installed" marker looks missing. That launch must not take Hey for
    /// a fresh install and erase this phone's identity keys — nor write the marker into preferences it can't read.
    func testNothingIsWipedWhileTheProtectedDataIsUnavailable() {
        let d = scratchDefaults()
        var wiped: [String] = []
        KeyStore.wipeIfFreshInstall(defaults: d, services: ["a"], protectedDataAvailable: false, removeAll: { wiped.append($0) })
        XCTAssertEqual(wiped, [])
        XCTAssertFalse(d.bool(forKey: "hey.installed"), "decided at a launch that can read it")
        KeyStore.wipeIfFreshInstall(defaults: d, services: ["a"], protectedDataAvailable: true, removeAll: { wiped.append($0) })
        XCTAssertEqual(wiped, ["a"])
    }

    // ---- the PIN cool-down ----

    /// The lock screen waited 3 s × (failures − 2), up to 30 s, after the third wrong PIN — but only in the screen's own
    /// state, so closing and reopening Hey cleared it and a guesser could try a PIN per relaunch. The rule now lives
    /// with the failure count in the Keychain, and `checkPin` refuses (without counting) while it runs.
    func testThePinCooldownFollowsTheLockScreensScheduleAndIsMeasuredFromTheLastFailure() {
        let t0 = Date(timeIntervalSince1970: 1_800_000_000)
        XCTAssertEqual(AppLock.cooldown(failed: 0, lastFailedAt: t0, now: t0), 0)
        XCTAssertEqual(AppLock.cooldown(failed: 2, lastFailedAt: t0, now: t0), 0, "two wrong PINs cost nothing")
        XCTAssertEqual(AppLock.cooldown(failed: 3, lastFailedAt: t0, now: t0), 3)
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0), 9)
        XCTAssertEqual(AppLock.cooldown(failed: 50, lastFailedAt: t0, now: t0), 30, "capped at 30 s")
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(4)), 5)
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(9)), 0)
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: nil, now: t0), 0, "a count stored before 8.2 has no time")
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(-3600)), 9,
                       "a clock turned back never makes the wait longer than the rule")
    }

    // ---- the live connection notices a refused token whichever callback comes first ----

    /// A revoked token is refused at the handshake (HTTP 403: the server closes before accepting) or closed with
    /// 4401 / 4403. Only two of the socket's three failure callbacks looked; when the receive callback came first the
    /// drop counted as an ordinary one, so the app retried every 15 s and never learnt the session had ended.
    func testEveryWayTheServerRefusesTheTokenCountsAsRefused() {
        XCTAssertTrue(Live.refused(httpStatus: 403, closeCode: 0))
        XCTAssertTrue(Live.refused(httpStatus: 401, closeCode: 0))
        XCTAssertTrue(Live.refused(httpStatus: 101, closeCode: 4401))
        XCTAssertTrue(Live.refused(httpStatus: 101, closeCode: 4403))
        XCTAssertFalse(Live.refused(httpStatus: 101, closeCode: 1006), "a dropped connection is not a refusal")
        XCTAssertFalse(Live.refused(httpStatus: 0, closeCode: 0), "no answer at all (offline)")
        XCTAssertFalse(Live.refused(httpStatus: 502, closeCode: 0), "the tunnel is up, the server isn't")
    }

    // ---- a profile photo that couldn't be fetched is asked for again ----

    /// Every failed download used to be remembered as "no photo" for the rest of the process, so opening Hey offline
    /// (or through one 502) left every avatar blank until it was closed. Only the server's own "No photo." (404 — also
    /// its answer for a photo hidden from me) is final now.
    func testOnlyTheServersNoPhotoIsRememberedAsNoPhoto() {
        XCTAssertTrue(AvatarMiss.isFinal(ApiError("No photo.", code: 404)))
        XCTAssertFalse(AvatarMiss.isFinal(ApiError("Can't reach the server.", code: 0)))
        XCTAssertFalse(AvatarMiss.isFinal(ApiError("Something went wrong (error 502). Try again.", code: 502)))
        XCTAssertFalse(AvatarMiss.isFinal(ApiError("Your session ended.", code: 401)))
        XCTAssertFalse(AvatarMiss.isFinal(CancellationError()))
    }

    // ---- a start before the first unlock after a restart ----

    func testAKeychainThatCantBeReadYetIsNotNothingStored() {
        XCTAssertEqual(SecretRead.from(status: errSecInteractionNotAllowed, data: nil), .unavailable)
        XCTAssertEqual(SecretRead.from(status: errSecItemNotFound, data: nil), .missing)
        XCTAssertEqual(SecretRead.from(status: errSecSuccess, data: Data([1])), .value(Data([1])))
        XCTAssertEqual(SecretRead.from(status: -34018, data: nil), .missing, "other refusals behave as before")
    }

    /// The keys were read as "none" while the phone was still locked, that was cached for the life of the process, and
    /// signing in again then made new identity keys over the real ones. Now nothing is cached until a read works, and
    /// no keys are made meanwhile.
    func testKeysUnreadableAtStartAreReadOnceThePhoneIsUnlockedAndNeverReplaced() throws {
        let store = LockableStore()
        let first = KeyStore(store: store)
        XCTAssertTrue(try first.ensureKeys(userId: "u1"))
        let realPk = try XCTUnwrap(first.identity()?.pk)

        store.locked = true // a new process, started before the first unlock
        let ks = KeyStore(store: store)
        XCTAssertTrue(ks.unavailable)
        XCTAssertNil(ks.owner)
        XCTAssertThrowsError(try ks.ensureKeys(userId: "u1"), "no new keys over ones that are only unreadable")

        store.locked = false // the phone is unlocked
        XCTAssertFalse(ks.unavailable)
        XCTAssertEqual(ks.owner, "u1")
        XCTAssertEqual(ks.identity()?.pk, realPk)
        XCTAssertFalse(try ks.ensureKeys(userId: "u1"), "the real keys are kept")
    }

    func testAPinUnreadableAtStartIsNotRememberedAsNoPin() throws {
        let store = LockableStore()
        let d = scratchDefaults()
        AppLock(defaults: d, store: store).setPin("1357")

        store.locked = true
        let lock = AppLock(defaults: d, store: store)
        XCTAssertTrue(lock.unavailable)
        XCTAssertFalse(lock.hasPin)

        store.locked = false
        XCTAssertFalse(lock.unavailable)
        XCTAssertTrue(lock.hasPin, "read again once readable, not cached as no PIN")
    }
}

/// A server stand-in for `Api`'s URLSession: records the last request and answers with `answer`.
final class StubServer: URLProtocol {
    nonisolated(unsafe) static var answer: (URLRequest) -> (Int, Data) = { _ in (200, Data("{}".utf8)) }
    nonisolated(unsafe) static var lastAuthorization: String?
    nonisolated(unsafe) static var lastPath: String?
    nonisolated(unsafe) static var lastMethod: String?

    static func reset() {
        answer = { _ in (200, Data("{}".utf8)) }
        lastAuthorization = nil
        lastPath = nil
        lastMethod = nil
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        Self.lastAuthorization = request.value(forHTTPHeaderField: "Authorization")
        Self.lastPath = request.url?.path
        Self.lastMethod = request.httpMethod
        let (status, body) = Self.answer(request)
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1",
                                       headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: body)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

/// A secret store that refuses every read while `locked` (the Keychain before the first unlock).
final class LockableStore: SecretStore {
    private let inner = MemorySecretStore()
    var locked = false
    func data(_ account: String) -> Data? { locked ? nil : inner.data(account) }
    func read(_ account: String) -> SecretRead { locked ? .unavailable : inner.read(account) }
    @discardableResult func set(_ data: Data, for account: String) -> Bool { locked ? false : inner.set(data, for: account) }
    func remove(_ account: String) { if !locked { inner.remove(account) } }
    func removeAll() { if !locked { inner.removeAll() } }
}
