import XCTest
import UIKit
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
@testable import Hey

/// Night 3 (SEC4, iPhone security testing): the thief-with-the-phone and local-data fixes. Platform-independent, so they
/// run on Linux too (tools/linux-harness/test.sh).
final class SecurityNight3Tests: XCTestCase {

    private func scratchDefaults() -> UserDefaults {
        let name = "hey.tests.n3.\(UUID().uuidString)"
        let d = UserDefaults(suiteName: name)!
        d.removePersistentDomain(forName: name)
        return d
    }

    // ---- Face ID: a face added by whoever knows the phone's passcode must not open Hey ----

    func testFaceIdOpensHeyOnlyWithTheEnrolmentThePinAccepted() {
        let store = MemorySecretStore()
        var enrolment: Data? = Data([1, 1, 1])
        let lock = AppLock(defaults: scratchDefaults(), store: store)
        lock.domainState = { enrolment }
        lock.setPin("2468")
        XCTAssertTrue(lock.biometricsTrusted(), "the enrolment at PIN setup is trusted")

        enrolment = Data([2, 2, 2]) // the thief adds their face in iOS Settings
        XCTAssertFalse(lock.biometricsTrusted(), "a changed enrolment never unlocks Hey")
        // (the Linux harness's CryptoKit is a stand-in whose hash can't tell PINs apart: there, skip the wrong PIN)
        if AppLock.hash(pin: "0000", salt: [1]) != AppLock.hash(pin: "2468", salt: [1]) {
            XCTAssertFalse(lock.checkPin("0000"))
            XCTAssertFalse(lock.biometricsTrusted(), "a wrong PIN accepts nothing")
        }
        XCTAssertTrue(lock.checkPin("2468"))
        XCTAssertTrue(lock.biometricsTrusted(), "the right PIN accepts the new enrolment")

        // kept across launches (it lives with the PIN in the Keychain)
        let again = AppLock(defaults: scratchDefaults(), store: store)
        again.domainState = { enrolment }
        XCTAssertTrue(again.biometricsTrusted())
        XCTAssertEqual(again.trustedBiometrics, Data([2, 2, 2]).base64EncodedString())

        enrolment = nil // biometrics removed from the phone
        XCTAssertFalse(again.biometricsTrusted())
    }

    func testAPinStoredBeforeNight3AsksForThePinOnceBeforeFaceId() throws {
        let store = MemorySecretStore()
        let salt = HeyCrypto.random(16)
        let legacy: [String: Any] = ["salt": HeyCrypto.hex(salt), "hash": HeyCrypto.hex(AppLock.hash(pin: "1357", salt: salt)), "failed": 0]
        store.set(try JSONSerialization.data(withJSONObject: legacy), for: "pin")
        let lock = AppLock(defaults: scratchDefaults(), store: store)
        lock.domainState = { Data([7]) }
        XCTAssertTrue(lock.hasPin, "the old item still reads")
        XCTAssertFalse(lock.biometricsTrusted(), "no recorded enrolment: the PIN first")
        XCTAssertTrue(lock.checkPin("1357"))
        XCTAssertTrue(lock.biometricsTrusted())
    }

    func testSwitchingFaceIdOnWhileUnlockedTrustsTheCurrentEnrolment() {
        var enrolment = Data([1])
        let lock = AppLock(defaults: scratchDefaults(), store: MemorySecretStore())
        lock.domainState = { enrolment }
        lock.setPin("1111")
        enrolment = Data([9])
        XCTAssertFalse(lock.biometricsTrusted())
        lock.trustCurrentBiometrics()
        XCTAssertTrue(lock.biometricsTrusted())
        XCTAssertEqual(lock.failedAttempts, 0)
        XCTAssertTrue(lock.checkPin("1111"), "the PIN itself is untouched")
    }

    // ---- when Hey locks again: the clock setting can't keep it open ----

    func testSettingTheClockBackDoesNotKeepHeyUnlocked() {
        let t0 = Date(timeIntervalSince1970: 1_800_000_000)
        func lock(now: Date, up: Double, after: Int = 60, pin: Bool = true, upThen: Double? = 1_000) -> Bool {
            LockTiming.shouldLock(hasPin: pin, backgroundedAt: t0, backgroundedUptime: upThen, now: now, uptimeNow: up, after: after)
        }
        XCTAssertFalse(lock(now: t0.addingTimeInterval(30), up: 1_030), "back within the minute: no lock")
        XCTAssertTrue(lock(now: t0.addingTimeInterval(61), up: 1_061))
        // the bug: two hours away, the thief sets the date back to a few seconds after Hey went away
        XCTAssertTrue(lock(now: t0.addingTimeInterval(5), up: 1_000 + 7_200), "the uptime says two hours: lock")
        XCTAssertTrue(lock(now: t0.addingTimeInterval(-86_400), up: 1_010, after: 0), "Immediately is immediate")
        XCTAssertTrue(lock(now: t0.addingTimeInterval(1), up: 5), "uptime went back = the phone restarted: lock")
        XCTAssertTrue(lock(now: t0.addingTimeInterval(120), up: 1_001), "the wall clock alone can still say long enough")
        XCTAssertFalse(lock(now: t0.addingTimeInterval(9_999), up: 99_999, pin: false), "no PIN, nothing to lock")
        XCTAssertFalse(LockTiming.shouldLock(hasPin: true, backgroundedAt: nil, backgroundedUptime: nil, now: t0,
                                             uptimeNow: 0, after: 0), "never left: nothing to decide")
    }

    // ---- the key store learns and writes nothing before the first unlock ----

    func testNothingIsLearntOrWrittenWhileTheKeychainCantBeReadYet() throws {
        let store = ReadLockedStore()
        let first = KeyStore(store: store)
        _ = try first.ensureKeys(userId: "me")
        XCTAssertEqual(first.observe(userId: "alice", pk: "alice-key-1"), .first)
        first.setContextSince(device: "alice", sentAt: 1_000)
        first.flush()

        // a new process, started by a VoIP push before the first unlock: reads fail; (in the race) a write may land
        store.readable = false
        let ks = KeyStore(store: store)
        XCTAssertEqual(ks.observe(userId: "alice", pk: "server-key"), .unknown, "an empty table must not say 'first seen' (or 'same')")
        ks.setContextSince(device: "alice", sentAt: 5_000)
        XCTAssertFalse(ks.markVerified(userId: "alice", pk: "server-key", proof: .scannedInPerson))
        ks.flush()

        store.readable = true // the phone is unlocked
        XCTAssertEqual(ks.line("alice")?.pk, "alice-key-1", "the real table was not replaced")
        XCTAssertEqual(ks.contextSince(device: "alice"), 1_000, "nor the context times")
        XCTAssertEqual(ks.observe(userId: "alice", pk: "server-key"), .changed, "the changed key is flagged now")
    }

    // ---- decrypted files: protection, expiry of disappearing messages, temporary copies ----

    private var savedRoot: URL!
    private var savedTmp: URL!
    private var scratch: URL!

    override func setUp() {
        super.setUp()
        savedRoot = MediaStore.root
        savedTmp = MediaStore.temporaryDirectory
        scratch = FileManager.default.temporaryDirectory.appendingPathComponent("hey-n3-\(UUID().uuidString)", isDirectory: true)
        try? FileManager.default.createDirectory(at: scratch.appendingPathComponent("tmp"), withIntermediateDirectories: true)
        MediaStore.root = scratch
        MediaStore.temporaryDirectory = scratch.appendingPathComponent("tmp")
        MediaStore.wipe() // also drops the in-memory expiry index of whatever ran before
    }

    override func tearDown() {
        MediaStore.wipe() // the scratch folder (and the in-memory index)
        MediaStore.root = savedRoot
        MediaStore.temporaryDirectory = savedTmp
        try? FileManager.default.removeItem(at: scratch)
        super.tearDown()
    }

    func testDecryptedFilesAreProtectedUnlessOpen() {
        XCTAssertEqual(MediaStore.protection.rawValue, FileProtectionType.completeUnlessOpen.rawValue, "not 'until first unlock': a locked phone gives nothing up")
    }

    func testADisappearingFileIsDeletedAtItsExpiryEvenIfTheMessageNeverComesBack() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let gone = try XCTUnwrap(MediaStore.write(Data("secret photo".utf8), attachmentId: "aa", name: "p.jpg",
                                                  expiresAt: now.addingTimeInterval(60)))
        let stays = try XCTUnwrap(MediaStore.write(Data("later".utf8), attachmentId: "bb", name: "v.mp4",
                                                   expiresAt: now.addingTimeInterval(3_600)))
        let kept = try XCTUnwrap(MediaStore.write(Data("ordinary".utf8), attachmentId: "cc", name: "f.pdf"))

        MediaStore.sweepExpired(now: now.addingTimeInterval(30))
        XCTAssertTrue(FileManager.default.fileExists(atPath: gone.path), "not yet")

        // Hey was closed when it expired; the server deleted the message, so nothing would ever sweep it from a thread
        MediaStore.sweepExpired(now: now.addingTimeInterval(61))
        XCTAssertFalse(FileManager.default.fileExists(atPath: gone.path), "the decrypted copy is gone")
        XCTAssertTrue(FileManager.default.fileExists(atPath: stays.path))
        XCTAssertTrue(FileManager.default.fileExists(atPath: kept.path), "files without a timer are untouched")
        XCTAssertNil(MediaStore.expiry(attachmentId: "aa"))
        XCTAssertNotNil(MediaStore.expiry(attachmentId: "bb"))
    }

    func testAnExpiredCopyIsNeverReadBackAndTheEarliestExpiryWins() {
        let now = Date()
        MediaStore.write(Data("x".utf8), attachmentId: "dd", name: "a.jpg", expiresAt: now.addingTimeInterval(100))
        MediaStore.noteExpiry(attachmentId: "dd", at: now.addingTimeInterval(500)) // a later time changes nothing
        MediaStore.noteExpiry(attachmentId: "dd", at: nil)
        XCTAssertEqual(MediaStore.expiry(attachmentId: "dd")?.timeIntervalSince1970 ?? 0,
                       now.addingTimeInterval(100).timeIntervalSince1970, accuracy: 0.01)
        XCTAssertNotNil(MediaStore.read(attachmentId: "dd", name: "a.jpg", now: now))
        XCTAssertNil(MediaStore.read(attachmentId: "dd", name: "a.jpg", now: now.addingTimeInterval(101)), "past it: refused")
        XCTAssertFalse(FileManager.default.fileExists(atPath: MediaStore.url(attachmentId: "dd", name: "a.jpg").path),
                       "and deleted on the spot")
    }

    func testRemovingAndWipingForgetTheExpiriesToo() {
        MediaStore.write(Data("x".utf8), attachmentId: "ee", name: "a", expiresAt: Date().addingTimeInterval(100))
        MediaStore.remove(attachmentId: "ee")
        XCTAssertNil(MediaStore.expiry(attachmentId: "ee"))
        MediaStore.write(Data("y".utf8), attachmentId: "ff", name: "b", expiresAt: Date().addingTimeInterval(100))
        MediaStore.wipe()
        XCTAssertNil(MediaStore.expiry(attachmentId: "ff"))
    }

    func testOnlyHeysOwnTemporaryCopiesAreSwept() throws {
        let u = UUID().uuidString
        for n in ["hey-\(u).m4a", "hey-cam-\(u).mov", "hey-pick-\(u).mov", "hey-video-\(u).mp4", "hey-play-\(u).mp4"] {
            XCTAssertTrue(MediaStore.isTemporaryCopy(n), n)
        }
        for n in ["hey-tests.Ab12Cd", "hey-typecheck.x", "hey-\(u)", "other-\(u).mp4", "hey-cam-notauuid.mov", "hey-n3-\(u)"] {
            XCTAssertFalse(MediaStore.isTemporaryCopy(n), n)
        }
        let tmp = MediaStore.temporaryDirectory
        let ours = tmp.appendingPathComponent("hey-play-\(u).mp4"), theirs = tmp.appendingPathComponent("notes.txt")
        try Data("decrypted video".utf8).write(to: ours)
        try Data("x".utf8).write(to: theirs)
        MediaStore.housekeeping()
        XCTAssertFalse(FileManager.default.fileExists(atPath: ours.path), "a decrypted copy a crash left behind")
        XCTAssertTrue(FileManager.default.fileExists(atPath: theirs.path))
    }

    // ---- the clipboard: this phone only, and not for ever ----

    func testACopiedMessageStaysOnThisPhoneAndExpires() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let o = SecureClipboard.options(now: now)
        XCTAssertEqual(o[.localOnly] as? Bool, true, "never to the Mac / iPad through Universal Clipboard")
        let exp = try XCTUnwrap(o[.expirationDate] as? Date)
        XCTAssertEqual(exp.timeIntervalSince(now), SecureClipboard.lifetime, accuracy: 0.001)
        XCTAssertLessThanOrEqual(SecureClipboard.lifetime, 600)

        let board = UIPasteboard.withUniqueName()
        SecureClipboard.copy("meet at 6", pasteboard: board)
        XCTAssertEqual(board.string, "meet at 6")
        SecureClipboard.clearIfOurs(pasteboard: board)
        XCTAssertNil(board.string, "a sign-out takes Hey's copy back")

        SecureClipboard.copy("again", pasteboard: board)
        board.string = "the person's own later copy"
        SecureClipboard.clearIfOurs(pasteboard: board)
        XCTAssertEqual(board.string, "the person's own later copy", "never what someone else put there")
    }

    // ---- Settings ▸ Server ▸ Change: the session token never goes to an unchecked address ----

    func testANewServerAddressIsCheckedWithoutTheSessionToken() async throws {
        StubServer.reset()
        let a = Api(base: "https://hey.real", token: "session-token", protocolClasses: [StubServer.self])
        StubServer.answer = { _ in (200, Data(#"{"ok":true,"app":"hey"}"#.utf8)) }
        _ = try await a.health(at: "https://typo.example")
        XCTAssertNil(StubServer.lastAuthorization, "the check carries no bearer token")
        XCTAssertEqual(StubServer.lastPath, "/api/health")
        XCTAssertEqual(a.base, "https://hey.real", "and moves nothing until it passed")

        StubServer.answer = { _ in (200, Data(#"{"ok":false}"#.utf8)) }
        do { _ = try await a.health(at: "https://not-hey.example"); XCTFail("not a Hey server") } catch {}
        StubServer.reset()
    }

    func testReleaseBuildsRefusePlainHttpServers() {
        XCTAssertNotNil(Api.insecureAddressProblem("http://10.0.0.5:8000", debug: false))
        XCTAssertNotNil(Api.insecureAddressProblem("HTTP://hey.example", debug: false))
        XCTAssertNil(Api.insecureAddressProblem("https://hey.example", debug: false))
        XCTAssertNil(Api.insecureAddressProblem("http://127.0.0.1:8000", debug: true), "a debug build (CI) may use the laptop")
    }
}

/// A secret store whose READS can fail like a Keychain before the first unlock, while a write may still land (the
/// window between a write being queued and the phone being unlocked).
final class ReadLockedStore: SecretStore {
    private let inner = MemorySecretStore()
    var readable = true
    func data(_ account: String) -> Data? { readable ? inner.data(account) : nil }
    func read(_ account: String) -> SecretRead { readable ? inner.read(account) : .unavailable }
    @discardableResult func set(_ data: Data, for account: String) -> Bool { inner.set(data, for: account) }
    func remove(_ account: String) { inner.remove(account) }
    func removeAll() { inner.removeAll() }
}
