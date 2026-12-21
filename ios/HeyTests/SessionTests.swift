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
    /// with the failure count in the Keychain, `checkPin` refuses (without counting) while it runs, and it escalates
    /// (SECURITY-AUDIT N2-L4): 3 s, 6 s, 30 s, 1 min, 5 min, 15 min, then an hour per miss.
    func testThePinCooldownEscalatesAndIsMeasuredFromTheLastFailure() {
        let t0 = Date(timeIntervalSince1970: 1_800_000_000)
        func wait(_ failed: Int) -> TimeInterval { AppLock.cooldown(failed: failed, lastFailedAt: t0, now: t0) }
        XCTAssertEqual(wait(0), 0)
        XCTAssertEqual(wait(1), 0)
        XCTAssertEqual(wait(2), 0, "two wrong PINs cost nothing")
        XCTAssertEqual([3, 4, 5, 6, 7, 8].map(wait), [3, 6, 30, 60, 300, 900])
        XCTAssertEqual(wait(9), 3600)
        XCTAssertEqual(wait(50), 3600, "an hour for every miss from the ninth")
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(10)), 20)
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(30)), 0)
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: nil, now: t0), 0, "a count stored before 8.2 has no time")
        XCTAssertEqual(AppLock.cooldown(failed: 9, lastFailedAt: t0, now: t0.addingTimeInterval(-86_400)), 3600,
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

    // ---- links opened from other apps (SECURITY-AUDIT N2-H2) ----

    func testAnOpenedLinkCanNeverLinkADeviceAndAnInviteOnlyAsks() throws {
        XCTAssertEqual(DeepLink.action(for: "hey://link/abcdef0123456789"), .ignored, "devices are linked only from Hey's camera")
        XCTAssertEqual(DeepLink.action(for: "hey://invite/HEY-ABCD-EFGH-JKLM"), .invite(alias: "HEY-ABCD-EFGH-JKLM"))
        let pk = HeyCrypto.b64(try HeyCrypto.signKeypair().pk)
        XCTAssertEqual(DeepLink.action(for: "hey://invite/HEY-ABCD-EFGH-JKLM/\(pk)"), .invite(alias: "HEY-ABCD-EFGH-JKLM"))
        XCTAssertEqual(DeepLink.action(for: "hey://verify/u-123/\(pk)"), .verify(userId: "u-123"))
        XCTAssertEqual(DeepLink.action(for: "https://example.com"), .ignored)
        XCTAssertEqual(DeepLink.action(for: "hey://verify/u-123/short"), .ignored, "a bad key is not a verify code")
    }

    // ---- decrypted-file caches follow the sealed file, not the server's id (SECURITY-AUDIT N2-M2) ----

    /// The caches were keyed by the server's `attachment_id`, looked up BEFORE the sealed hash was checked: a server
    /// that pointed a new message at an old attachment id made it show someone else's photo or play their voice note.
    /// The key is now derived from the sealed `hash` and `key`, so a hit can only be the very file that was sealed.
    func testTheCacheKeyComesFromTheSealedFileAndNotTheServer() throws {
        let a = try HeyCrypto.encryptFile(Bytes("photo A".utf8))
        let b = try HeyCrypto.encryptFile(Bytes("photo B".utf8))
        func plain(_ c: FileCipher) -> Plain {
            E2ee.filePlain(kind: "image", cipher: c, name: "photo.jpg", mime: "image/jpeg", size: 7, durationMs: 0,
                           caption: nil, voice: nil)
        }
        let idA = try XCTUnwrap(E2ee.fileCacheId(plain(a)))
        XCTAssertEqual(idA, E2ee.fileCacheId(cipher: a), "the sender's own copy and the receiver's agree")
        XCTAssertNotEqual(idA, E2ee.fileCacheId(plain(b)))
        var noHash = plain(a); noHash.hash = nil
        XCTAssertNil(E2ee.fileCacheId(noHash), "nothing to tie a cached copy to: no cache")
        var otherKey = plain(a); otherKey.key = plain(b).key
        XCTAssertNotEqual(E2ee.fileCacheId(otherKey), idA, "the key is part of it too")
        XCTAssertTrue(idA.allSatisfy { $0.isLetter || $0.isNumber }, "safe as a file name")
    }

    // ---- group messages are sealed only to the members Hey shows (SECURITY-AUDIT N2-M5) ----

    func testAGroupMessageIsNeverSealedToSomeoneMissingFromTheMemberList() {
        func vb(_ id: String) -> VerifiedBundle { VerifiedBundle(userId: id, identityPk: nil, devices: []) }
        let fromServer = [vb("me"), vb("alice"), vb("bob"), vb("server-spy")]
        let shown: Set<String> = ["me", "alice", "bob"]
        XCTAssertEqual(E2ee.onlyMembers(fromServer, members: shown, me: "me").map(\.userId), ["me", "alice", "bob"])
        XCTAssertEqual(E2ee.onlyMembers([vb("alice"), vb("me")], members: ["alice"], me: "me").map(\.userId), ["alice", "me"],
                       "my own devices always get a copy")
    }

    // ---- the sealed chat context (SECURITY-AUDIT N2-M3, PROTOCOL §2.1 "to" / "g") ----

    func testAMessageSealedForOneChatIsRefusedInAnother() {
        let base = Plain(t: "text", text: "I love you", sentAt: 1)
        let toBob = ChatContext.direct(recipientId: "bob").sealed(into: base)
        let inFamily = ChatContext.group("family").sealed(into: base)
        XCTAssertEqual(toBob.to, "bob"); XCTAssertNil(toBob.g)
        XCTAssertEqual(inFamily.g, "family"); XCTAssertNil(inFamily.to)

        XCTAssertTrue(ChatContext.agrees(toBob, with: .direct(recipientId: "bob")))
        XCTAssertFalse(ChatContext.agrees(toBob, with: .direct(recipientId: "carol")), "moved to another 1:1 chat")
        XCTAssertFalse(ChatContext.agrees(toBob, with: .group("family")), "a 1:1 message moved into a group")
        XCTAssertTrue(ChatContext.agrees(inFamily, with: .group("family")))
        XCTAssertFalse(ChatContext.agrees(inFamily, with: .group("work")), "moved between groups")
        XCTAssertFalse(ChatContext.agrees(inFamily, with: .direct(recipientId: "bob")), "a group message moved into a 1:1 chat")

        // a client from before night 2 seals neither: accepted anywhere, as before
        XCTAssertTrue(ChatContext.agrees(base, with: .direct(recipientId: "bob")))
        XCTAssertTrue(ChatContext.agrees(base, with: .group("family")))
    }

    func testTheContextFieldsAreOptionalOnTheWire() throws {
        let old = Plain(t: "text", text: "hi", sentAt: 5)
        let oldJson = String(decoding: try Plain.encoder.encode(old), as: UTF8.self)
        XCTAssertFalse(oldJson.contains("\"to\""), oldJson)
        XCTAssertFalse(oldJson.contains("\"g\""), oldJson)
        let sealed = ChatContext.group("g-1").sealed(into: old)
        let json = String(decoding: try Plain.encoder.encode(sealed), as: UTF8.self)
        XCTAssertTrue(json.contains("\"g\":\"g-1\""), json)
        let back = try XCTUnwrap(Plain.decode(Bytes(Data(#"{"v":1,"t":"text","text":"x","sent_at":1,"to":"u9"}"#.utf8))))
        XCTAssertEqual(back.to, "u9")
        XCTAssertNil(back.g)
    }

    // ---- read receipts only for a chat the person can actually see (Android: net/Visibility.kt) ----

    /// "The chat is open somewhere" stayed true under the PIN screen, under another screen, behind the app-switcher
    /// cover and in the background: coming back to a locked Hey sent read receipts while only the PIN pad showed.
    func testAChatIsReadOnlyWhenItIsOnTopOnScreenAndUnlocked() {
        XCTAssertTrue(ChatVisibility.showing(onTop: true, inForeground: true, appOpen: true))
        XCTAssertFalse(ChatVisibility.showing(onTop: true, inForeground: true, appOpen: false), "under the lock screen")
        XCTAssertFalse(ChatVisibility.showing(onTop: true, inForeground: false, appOpen: true), "in the background / app switcher")
        XCTAssertFalse(ChatVisibility.showing(onTop: false, inForeground: true, appOpen: true), "under its profile or another screen")
    }

    // ---- picked files are read at most to the send limit (Android: media/Capped.kt) ----

    func testAPickedFileIsReadOnlyUpToTheLimit() throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("hey-capped-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: url) }
        let bytes = Data((0..<200_000).map { UInt8($0 % 251) })
        try bytes.write(to: url)
        XCTAssertEqual(try CappedRead.read(url, max: 200_000), bytes, "exactly the limit is fine")
        XCTAssertNil(try CappedRead.read(url, max: 199_999), "one byte over is refused, without reading the rest")
        XCTAssertEqual(try CappedRead.read(url, max: 10_000_000), bytes)
        let empty = url.appendingPathExtension("empty")
        defer { try? FileManager.default.removeItem(at: empty) }
        try Data().write(to: empty)
        XCTAssertEqual(try CappedRead.read(empty, max: 10), Data())
    }

    func testTheLiveSocketStaysOpenInTheBackgroundOnlyForACall() {
        XCTAssertFalse(LiveRule.keepOpenInBackground(callActive: false, callPending: false),
                       "after the call: closed, so the server sends pushes again")
        XCTAssertTrue(LiveRule.keepOpenInBackground(callActive: true, callPending: false))
        XCTAssertTrue(LiveRule.keepOpenInBackground(callActive: false, callPending: true), "a pushed call still loading")
    }

    // ---- the first key registration replaces the token: nothing may use the old one meanwhile (N2-H1) ----

    /// The server now stops accepting the sign-in token once this phone's keys are registered. A request sent while
    /// `POST /api/keys/device` was on its way went with the old token, got a 401, and signed the person out.
    func testARequestDuringTheTokenChangeWaitsAndGoesWithTheNewToken() async throws {
        let a = api(token: "old")
        StubServer.answer = { _ in (200, Data("[]".utf8)) }
        let epoch = a.sessionEpoch
        a.beginTokenChange()
        let waiting = Task { try await a.conversations() }
        try await Task.sleep(nanoseconds: 200_000_000)
        XCTAssertNil(StubServer.lastAuthorization, "held until the new token is in place")
        XCTAssertTrue(a.replaceToken("new", ifSession: epoch))
        a.endTokenChange()
        _ = try await waiting.value
        XCTAssertEqual(StubServer.lastAuthorization, "Bearer new")
    }

    func testTheRegistrationItselfIsNotHeld() async throws {
        let a = api(token: "old")
        StubServer.answer = { _ in (400, Data(#"{"detail":"bad keys"}"#.utf8)) }
        a.beginTokenChange()
        defer { a.endTokenChange() }
        let body = DeviceKeysIn(kind: "phone", name: "x", signPk: "a", spkId: 1, spkPk: "b", spkSig: "c", cert: "d")
        do { _ = try await a.registerDevice(body); XCTFail("expected the 400") } catch let e as ApiError {
            XCTAssertEqual(e.code, 400)
        }
        XCTAssertEqual(StubServer.lastAuthorization, "Bearer old", "it is the old token that registers")
    }

    /// A request already on its way with the old token when the token changed: its 401 is retried once with the new one.
    func testAnOldToken401IsRetriedWithTheNewToken() async throws {
        let a = api(token: "old")
        let epoch = a.sessionEpoch
        StubServer.answer = { req in
            if req.value(forHTTPHeaderField: "Authorization") == "Bearer old" {
                a.replaceToken("new", ifSession: epoch) // the registration finished while this was on its way
                return (401, Data(#"{"detail":"Not signed in"}"#.utf8))
            }
            return (200, Data("[]".utf8))
        }
        let list = try await a.conversations()
        XCTAssertTrue(list.isEmpty)
        XCTAssertEqual(StubServer.lastAuthorization, "Bearer new")
    }

    func testAGenuine401IsStillA401() async throws {
        let a = api(token: "t1")
        StubServer.answer = { _ in (401, Data(#"{"detail":"Not signed in"}"#.utf8)) }
        do { _ = try await a.me(); XCTFail("expected a 401") } catch let e as ApiError { XCTAssertTrue(e.isUnauthorized) }
    }

    // ---- per-device context rule (V-pass item 3; Android does the same) ----

    /// Once a sending device has been seen sealing `to` / `g`, a message from it WITHOUT them, sealed at or after that
    /// time, can't be genuine: the server can't strip a sealed field, so it would be a message with no context passed
    /// off as new. Devices never seen sending a context are still accepted (clients from before night 2).
    func testAContextLessMessageFromADeviceThatSendsContextIsRefused() {
        let withCtx = ChatContext.direct(recipientId: "bob").sealed(into: Plain(t: "text", text: "a", sentAt: 1_000))
        let noCtx = { (t: Int64) in Plain(t: "text", text: "b", sentAt: t) }
        // never seen with a context: accepted, nothing to remember
        XCTAssertEqual(ChatContext.judge(noCtx(5_000), filed: .direct(recipientId: "bob"), deviceSince: nil),
                       .init(shown: true, since: nil))
        // first context seen: shown, and the time is remembered
        XCTAssertEqual(ChatContext.judge(withCtx, filed: .direct(recipientId: "bob"), deviceSince: nil),
                       .init(shown: true, since: 1_000))
        // an earlier context lowers the remembered time
        XCTAssertEqual(ChatContext.judge(withCtx, filed: .direct(recipientId: "bob"), deviceSince: 3_000),
                       .init(shown: true, since: 1_000))
        // a context-less message from before that time: an old client's message, shown
        XCTAssertEqual(ChatContext.judge(noCtx(999), filed: .group("family"), deviceSince: 1_000), .init(shown: true, since: 1_000))
        // at or after it: refused
        XCTAssertEqual(ChatContext.judge(noCtx(1_000), filed: .group("family"), deviceSince: 1_000), .init(shown: false, since: 1_000))
        XCTAssertEqual(ChatContext.judge(noCtx(9_000), filed: .direct(recipientId: "bob"), deviceSince: 1_000), .init(shown: false, since: 1_000))
        // a context for another chat: refused, but the device still counts as one that sends contexts
        XCTAssertEqual(ChatContext.judge(withCtx, filed: .direct(recipientId: "carol"), deviceSince: nil), .init(shown: false, since: 1_000))
    }

    func testTheDeviceContextTimesAreKeptWithTheKeysAndForgottenWithThem() throws {
        let store = MemorySecretStore()
        let ks = KeyStore(store: store)
        _ = try ks.ensureKeys(userId: "me")
        XCTAssertNil(ks.contextSince(device: "dev-a"))
        ks.setContextSince(device: "dev-a", sentAt: 2_000)
        ks.setContextSince(device: "dev-a", sentAt: 5_000)
        XCTAssertEqual(ks.contextSince(device: "dev-a"), 2_000, "the EARLIEST time is kept: a later one changes nothing")
        ks.setContextSince(device: "dev-a", sentAt: 1_500)
        XCTAssertEqual(ks.contextSince(device: "dev-a"), 1_500, "an earlier one lowers it")
        ks.flush() // written in the background (never on the main thread)
        XCTAssertEqual(KeyStore(store: store).contextSince(device: "dev-a"), 1_500, "kept across starts")
        ks.wipe()
        XCTAssertNil(KeyStore(store: store).contextSince(device: "dev-a"))
    }

    // ---- the PIN wait can't be skipped by moving the clock forward (V5) ----

    func testMovingTheClockForwardDoesNotShortenThePinWait() {
        let t0 = Date(timeIntervalSince1970: 1_800_000_000)
        // 5 misses → 30 s. The wall clock says an hour passed, the phone's uptime says 10 s: 20 s left.
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(3600),
                                        failedUptime: 100, uptimeNow: 110), 20)
        // both agree: as before
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(10),
                                        failedUptime: 100, uptimeNow: 110), 20)
        // uptime went backwards: the phone restarted — the full wait again
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(3600),
                                        failedUptime: 5_000, uptimeNow: 40), 30)
        // no uptime stored (a failure from before this version): wall clock only, as before
        XCTAssertEqual(AppLock.cooldown(failed: 5, lastFailedAt: t0, now: t0.addingTimeInterval(10),
                                        failedUptime: nil, uptimeNow: 110), 20)
    }

    /// Server V1: sockets opened with a token that the key registration has since replaced are closed with 4401. That
    /// is not the session ending — the socket is reopened with the current token.
    func testARefusalOfASocketOpenedWithAReplacedTokenIsNotASessionEnd() {
        let old = URL(string: "wss://hey.test/api/ws?token=sign-in")!
        let new = URL(string: "wss://hey.test/api/ws?token=device")!
        XCTAssertTrue(Live.refusalCounts(refused: true, openedWith: new, current: new), "the current token refused: check the session")
        XCTAssertFalse(Live.refusalCounts(refused: true, openedWith: old, current: new), "a replaced token: just reconnect")
        XCTAssertFalse(Live.refusalCounts(refused: false, openedWith: new, current: new))
        XCTAssertFalse(Live.refusalCounts(refused: true, openedWith: new, current: nil), "signed out meanwhile: nothing to check")
    }

    /// CI-regression check (69be4c7): an immediate reopen must never repeat without backoff.
    func testAnImmediateReopenHappensAtMostOnceBeforeASocketOpens() {
        XCTAssertTrue(Live.reopenAtOnce(refused: true, countsAsSessionEnd: false, alreadyReopened: false))
        XCTAssertFalse(Live.reopenAtOnce(refused: true, countsAsSessionEnd: false, alreadyReopened: true), "the second: backoff")
        XCTAssertFalse(Live.reopenAtOnce(refused: true, countsAsSessionEnd: true, alreadyReopened: false), "a real refusal: backoff")
        XCTAssertFalse(Live.reopenAtOnce(refused: false, countsAsSessionEnd: false, alreadyReopened: false), "an ordinary drop: backoff")
    }

    // ---- idempotent sends (wave 3; Android net/SendAttempt.kt) ----

    func testASendKeepsItsIdAcrossRetriesAndGetsANewOneOnlyFor409() {
        var n = 0
        let a = SendAttempt(makeId: { n += 1; return "id\(n)aaaa" })
        XCTAssertEqual(a.clientId, "id1aaaa")
        XCTAssertEqual(a.afterFailure(code: 400, keysOutdated: true), .refreshKeys)
        XCTAssertEqual(a.clientId, "id1aaaa", "nothing was stored: same id")
        XCTAssertEqual(a.afterFailure(code: 0, keysOutdated: false), .sameId)
        XCTAssertEqual(a.clientId, "id1aaaa", "the first may have landed: the server answers a repeat with it")
        XCTAssertEqual(a.afterFailure(code: 0, keysOutdated: false), .giveUp, "only once")
        XCTAssertEqual(a.afterFailure(code: 409, keysOutdated: false), .newId)
        XCTAssertEqual(a.clientId, "id2aaaa")
        XCTAssertEqual(a.afterFailure(code: 409, keysOutdated: false), .giveUp)
        XCTAssertEqual(SendAttempt().afterFailure(code: 500, keysOutdated: false), .giveUp)
        let id = SendAttempt.uuid()
        XCTAssertEqual(id.count, 32)
        XCTAssertTrue(id.allSatisfy { $0.isHexDigit }, "within the server's 8-64 [A-Za-z0-9_-]")
    }

    func testTheClientIdTravelsWithTheSendAndIsLeftOutWhenNil() throws {
        let withId = String(decoding: try Api.encoder.encode(MessageIn(to: "u", kind: "text", attachmentId: nil, envelopes: [],
                                                                       deliverAt: nil, clientId: "abc12345")), as: UTF8.self)
        XCTAssertTrue(withId.contains("\"client_id\":\"abc12345\""), withId)
        let without = String(decoding: try Api.encoder.encode(GroupMessageIn(kind: "text", attachmentId: nil, envelopes: [], deliverAt: nil)), as: UTF8.self)
        XCTAssertFalse(without.contains("client_id"), without)
    }

    // ---- the socket token goes in the subprotocol, not the URL (first audit M3) ----

    func testTheSocketTokenTravelsAsASubprotocolAndNotInTheURL() throws {
        let api = Api(base: "https://hey.test", token: "eyJh.bGc.iOi-J_IUz")
        let url = try XCTUnwrap(api.webSocketURL())
        let h = try XCTUnwrap(Live.handshake(for: url))
        XCTAssertEqual(h.url.absoluteString, "wss://hey.test/api/ws")
        XCTAssertFalse(h.url.absoluteString.contains("token"))
        XCTAssertEqual(h.protocols, ["hey.v1", "hey.token.eyJh.bGc.iOi-J_IUz"])
        XCTAssertNil(Live.handshake(for: URL(string: "wss://hey.test/api/ws")!), "no token: nothing to put anywhere")
    }

    // ---- the in-app pop-up (Android notify/IncomingToast.kt) ----

    func testTheInAppPopUpNamesTheSenderOnlyWhenAllowed() {
        XCTAssertEqual(IncomingToast.text(count: 1, name: "Meera", isGroup: false, showNames: true), "New message from Meera")
        XCTAssertEqual(IncomingToast.text(count: 3, name: "Meera", isGroup: false, showNames: true), "3 new messages from Meera")
        XCTAssertEqual(IncomingToast.text(count: 1, name: "Family", isGroup: true, showNames: true), "New message in Family")
        XCTAssertEqual(IncomingToast.text(count: 1, name: "Meera", isGroup: false, showNames: false), "New message",
                       "the default setting puts no names on the screen")
        XCTAssertEqual(IncomingToast.text(count: 2, name: nil, isGroup: false, showNames: true), "2 new messages", "mixed senders")
        XCTAssertFalse(IncomingToast.shown(listShowing: true))
        XCTAssertTrue(IncomingToast.shown(listShowing: false))
    }

    // ---- my number on the profile (moved from ProfileScreens.swift to be tested) ----

    func testMyNumberIsShownWithItsCountryCodeSetApart() {
        let codes = ["+91", "+1", "+44", "+971"]
        XCTAssertEqual(displayPhone("+919000000002", dialCodes: codes), "+91 90000 00002")
        XCTAssertEqual(displayPhone("+447700900123", dialCodes: codes), "+44 7700900123")
        XCTAssertEqual(displayPhone("+971501234567", dialCodes: codes), "+971 501234567", "the longest code that fits")
        XCTAssertEqual(displayPhone("+15551234567", dialCodes: codes), "+1 5551234567")
        XCTAssertEqual(displayPhone("+919000000002", dialCodes: []), "+919000000002", "no country list yet: as it is")
        XCTAssertEqual(displayPhone("9000000002", dialCodes: codes), "9000000002", "not +digits: as it is")
        XCTAssertEqual(displayPhone("+91", dialCodes: codes), "+91", "a code alone is not split off")
        XCTAssertEqual(displayPhone("+91 9000", dialCodes: codes), "+91 9000", "not plain digits: as it is")
    }

    func testAReadReceiptIsSentOnlyWhenTheNewestReadMessageMovesForward() {
        XCTAssertTrue(ReadMark.shouldSend(newest: 5, lastSent: nil))
        XCTAssertTrue(ReadMark.shouldSend(newest: 6, lastSent: 5))
        XCTAssertFalse(ReadMark.shouldSend(newest: 5, lastSent: 5), "never twice for the same message")
        XCTAssertFalse(ReadMark.shouldSend(newest: 4, lastSent: 5), "never backwards")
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
