import XCTest
@testable import Hey

/// Night 3 (SEC4): SEC2's hostile-server scenarios S2–S10 (team/n3/SEC2-report.md), the iPhone side — the same rules as
/// Android's ServerDistrustTest (SEC3). Each "repro" asserts what the server could do before and can't now.
final class ServerDistrustTests: XCTestCase {

    private func bundle(for keys: KeyStore, userId: String) throws -> KeyBundle {
        let id = try XCTUnwrap(keys.identity())
        let cert = try HeyCrypto.makeCert(accountSignSk: id.sk, deviceId: userId, deviceSignPk: id.pk)
        let dev = BundleDevice(deviceId: userId, kind: "phone", signPk: HeyCrypto.b64(id.pk), cert: HeyCrypto.b64(cert),
                               spkId: keys.currentSpkId(), spkPk: HeyCrypto.b64(try XCTUnwrap(keys.currentSpkPk())),
                               spkSig: HeyCrypto.b64(try XCTUnwrap(keys.currentSpkSig())))
        return KeyBundle(userId: userId, identityPk: HeyCrypto.b64(id.pk), devices: [dev])
    }

    private let api = Api(base: "https://example.invalid", token: nil)

    // ---- S2 / S1: certifying devices ----

    func testS2TheServerCantGetItsKeyCertifiedAsThisPhone() {
        XCTAssertFalse(LinkRules.mayCertify(deviceId: "alice", kind: "web", ownerId: "alice"), "my own slot")
        XCTAssertFalse(LinkRules.mayCertify(deviceId: "dev-9", kind: "Phone", ownerId: "alice"), "a 'phone'")
        XCTAssertFalse(LinkRules.mayCertify(deviceId: " ", kind: "web", ownerId: "alice"))
        XCTAssertTrue(LinkRules.mayCertify(deviceId: "dev-9", kind: "web", ownerId: "alice"))
    }

    func testS2CertifyRefusesTheOwnSlotBeforeAnythingIsSigned() async throws {
        let ks = KeyStore(store: MemorySecretStore())
        try ks.ensureKeys(userId: "alice")
        let e2ee = E2ee(keys: ks, api: api, onLineSeen: { _, _ in })
        let attacker = try HeyCrypto.signKeypair()
        do {
            _ = try await e2ee.certify(deviceId: "alice", signPkB64: HeyCrypto.b64(attacker.pk), kind: "web")
            XCTFail("the server's row for my own id must never be certified")
        } catch let e as ApiError {
            XCTAssertTrue(e.message.contains("won't confirm"), e.message)
        }
    }

    func testS1S2TheLinkQrBindsTheBrowsersKey() throws {
        let browser = try HeyCrypto.signKeypair(), server = try HeyCrypto.signKeypair()
        let binding = LinkRules.keyHash(signPkB64: HeyCrypto.b64(browser.pk))
        let (secret, b) = LinkRules.split("hey://link/abc123#\(binding)")
        XCTAssertEqual(secret, "hey://link/abc123", "only the part before # goes to the server")
        XCTAssertEqual(b, binding)
        XCTAssertTrue(LinkRules.bindingMatches(b, expected: LinkRules.keyHash(signPkB64: HeyCrypto.b64(browser.pk))))
        XCTAssertFalse(LinkRules.bindingMatches(b, expected: LinkRules.keyHash(signPkB64: HeyCrypto.b64(server.pk))),
                       "a key swapped in by the server doesn't match the QR")
        XCTAssertFalse(LinkRules.bindingMatches(nil, expected: binding), "Confirm needs a binding")
        XCTAssertNil(LinkRules.split("hey://link/abc").binding)
        // b64url(H20("HeyLink/v1" || pk)): 20 bytes → 27 characters, no padding
        XCTAssertEqual(binding.count, 27)
    }

    // ---- S3: earlier identity keys ----

    func testS3AKeyTheServerSlippedInOnceCantKeepWritingAsThem() async throws {
        let mine = KeyStore(store: MemorySecretStore())
        try mine.ensureKeys(userId: "me")
        let e2ee = E2ee(keys: mine, api: api, onLineSeen: { _, _ in })
        let fake = KeyStore(store: MemorySecretStore()); try fake.ensureKeys(userId: "alice")
        let real = KeyStore(store: MemorySecretStore()); try real.ensureKeys(userId: "alice")

        _ = await e2ee.accept(try bundle(for: fake, userId: "alice"))   // FIRST: the server's key
        let before = nowMillis()
        _ = await e2ee.accept(try bundle(for: real, userId: "alice"))   // back to the real one: "re-issued"
        let line = try XCTUnwrap(mine.line("alice"))
        let fakePk = HeyCrypto.b64(try XCTUnwrap(fake.identity()).pk)
        XCTAssertEqual(line.previous, [fakePk])
        XCTAssertGreaterThanOrEqual(try XCTUnwrap(line.retiredAt?[fakePk]), before)

        // the server, holding the fake key, writes as Alice
        let forger = E2ee(keys: fake, api: api, onLineSeen: { _, _ in })
        let toMe = await forger.accept(try bundle(for: mine, userId: "me"))
        func forged(_ text: String, sentAt: Int64) async throws -> Opened {
            let envs = try await forger.seal(Plain(t: "text", text: text, sentAt: sentAt), to: [toMe])
            let env = try XCTUnwrap(envs.first)
            return await e2ee.open(env, senderId: "alice")
        }
        let old = try await forged("sealed before the switch", sentAt: before - 60_000)
        XCTAssertEqual(old.plain?.text, "sealed before the switch", "a genuinely older message still opens")
        let new = try await forged("send me the OTP", sentAt: nowMillis() + 1_000)
        XCTAssertEqual(new, .failed, "after the key was retired here: refused (it opened before)")

        // an in-person seal forgets earlier keys altogether
        XCTAssertTrue(mine.markVerified(userId: "alice", pk: HeyCrypto.b64(try XCTUnwrap(real.identity()).pk), proof: .scannedInPerson))
        XCTAssertEqual(mine.line("alice")?.previous, [])
        let backdated = try await forged("backdated", sentAt: before - 60_000)
        XCTAssertEqual(backdated, .failed, "nothing opens with the forgotten key")
    }

    func testS3SwitchingBackNeverLeavesTheCurrentKeyAmongTheEarlierOnes() {
        let r = KeyChange.previousAfter(oldPk: "B", oldPrevious: ["A", "C"], oldRetiredAt: ["A": 5], oldFirstSeen: 7, newPk: "A", now: 10)
        XCTAssertEqual(r.previous, ["B", "C"])
        XCTAssertEqual(r.retiredAt, ["B": 10, "C": 7])
        XCTAssertTrue(PreviousKeys.accepts(sentAt: 9, retiredAt: 10))
        XCTAssertFalse(PreviousKeys.accepts(sentAt: 10, retiredAt: 10))
        XCTAssertFalse(PreviousKeys.accepts(sentAt: 1, retiredAt: nil), "unknown: refused")
    }

    // ---- S4: a verified line's key change holds sends ----

    func testS4AVerifiedLineWhoseKeyChangesIsHeldUntilAccepted() {
        let ks = KeyStore(store: MemorySecretStore())
        _ = try? ks.ensureKeys(userId: "me")
        XCTAssertEqual(ks.observe(userId: "bob", pk: "k1"), .first)
        XCTAssertEqual(ks.observe(userId: "carol", pk: "c1"), .first)
        XCTAssertTrue(ks.markVerified(userId: "bob", pk: "k1", proof: .scannedInPerson))
        XCTAssertEqual(ks.observe(userId: "bob", pk: "k2"), .changed)
        XCTAssertEqual(ks.line("bob")?.isHeld, true, "verified → held: nothing is sealed to the new key")
        XCTAssertEqual(ks.observe(userId: "bob", pk: "k3"), .changed)
        XCTAssertEqual(ks.line("bob")?.isHeld, true, "stays held through further changes")
        ks.acceptNewKey(userId: "bob")
        XCTAssertEqual(ks.line("bob")?.isHeld, false)
        XCTAssertEqual(ks.line("bob")?.verified, false, "accepting is not sealing")

        XCTAssertEqual(ks.observe(userId: "carol", pk: "c2"), .changed)
        XCTAssertEqual(ks.line("carol")?.isHeld, false, "an unverified line is not held (the pill shows)")

        XCTAssertEqual(ks.observe(userId: "bob", pk: "k4"), .changed)
        XCTAssertTrue(ks.markVerified(userId: "bob", pk: "k4", proof: .scannedInPerson))
        XCTAssertEqual(ks.line("bob")?.isHeld, false, "an in-person scan lifts the hold too")
        XCTAssertTrue(KeyHold.heldMessage("Bob").contains("Nothing was sent"))
    }

    func testS4ALineStoredBeforeNight3StillReads() throws {
        let old = #"{"bob":{"pk":"k1","verified":true,"firstSeen":1,"verifiedAt":2,"reissued":false,"previous":[]}}"#
        let store = MemorySecretStore()
        store.set(Data(old.utf8), for: "tofu")
        let ks = KeyStore(store: store)
        XCTAssertEqual(ks.line("bob")?.verified, true, "the new optional fields don't break the stored table")
        XCTAssertEqual(ks.line("bob")?.isHeld, false)
    }

    // ---- S10: a flash member ----

    func testS10AMemberNeverShownIsCaught() {
        XCTAssertEqual(GroupNewcomers.newcomers(current: ["me", "a", "spy"], lastShown: ["me", "a"], me: "me"), ["spy"])
        XCTAssertEqual(GroupNewcomers.newcomers(current: ["me", "a"], lastShown: nil, me: "me"), [], "never shown: nothing to compare")
        XCTAssertEqual(GroupNewcomers.newcomers(current: ["me", "a"], lastShown: ["a"], me: "me"), [], "I never count")
        XCTAssertEqual(GroupNewcomers.notice(["Meera"]), "Meera was added to the group")
        XCTAssertEqual(GroupNewcomers.notice(["A", "B", "C"]), "A, B and C were added to the group")

        let ks = KeyStore(store: MemorySecretStore())
        _ = try? ks.ensureKeys(userId: "me")
        XCTAssertNil(ks.shownMembers("g1"))
        ks.recordShownMembers("g1", ["me", "a"])
        ks.flush()
        XCTAssertEqual(ks.shownMembers("g1"), ["me", "a"])
    }

    // ---- S5: removed devices stay removed for my own messages ----

    func testS5ADeviceIRemovedIsDroppedFromMyBundleEvenIfTheServerListsIt() async throws {
        let store = MemorySecretStore()
        let mine = KeyStore(store: store)
        try mine.ensureKeys(userId: "me")
        let e2ee = E2ee(keys: mine, api: api, onLineSeen: { _, _ in })
        let id = try XCTUnwrap(mine.identity())
        let laptop = try HeyCrypto.signKeypair()
        var b = try bundle(for: mine, userId: "me")
        let spk = try HeyCrypto.boxKeypair()
        let lap = BundleDevice(deviceId: "laptop", kind: "web", signPk: HeyCrypto.b64(laptop.pk),
                               cert: HeyCrypto.b64(try HeyCrypto.makeCert(accountSignSk: id.sk, deviceId: "laptop", deviceSignPk: laptop.pk)),
                               spkId: 1, spkPk: HeyCrypto.b64(spk.pk),
                               spkSig: HeyCrypto.b64(try HeyCrypto.spkSignature(signSk: laptop.sk, spkId: 1, spkPk: spk.pk)))
        b.devices.append(lap)
        let before = await e2ee.accept(b)
        XCTAssertEqual(before.devices.map(\.deviceId).sorted(), ["laptop", "me"])
        mine.recordRevoked(deviceId: "laptop", signPk: HeyCrypto.b64(laptop.pk))
        let after = await e2ee.accept(b)
        XCTAssertEqual(after.devices.map(\.deviceId), ["me"], "removed, whatever the server keeps listing")
        mine.flush()
        XCTAssertEqual(KeyStore(store: store).revokedDevices().count, 1, "kept across starts")
    }

    // ---- prekey rollback ----

    func testAnOlderPrekeyForTheSameDeviceKeyIsRefused() {
        let ks = KeyStore(store: MemorySecretStore())
        _ = try? ks.ensureKeys(userId: "me")
        XCTAssertTrue(ks.acceptPrekey(deviceId: "bob", signPk: "K", spkId: 3))
        XCTAssertTrue(ks.acceptPrekey(deviceId: "bob", signPk: "K", spkId: 3))
        XCTAssertFalse(ks.acceptPrekey(deviceId: "bob", signPk: "K", spkId: 2), "the stolen older prekey")
        XCTAssertTrue(ks.acceptPrekey(deviceId: "bob", signPk: "K2", spkId: 1), "a reinstall (new device key) starts again")
    }

    // ---- S7: replays ----

    func testS7TheSameEnvelopeUnderAnotherMessageIdDoesNotOpen() throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("hey-n3-nonces-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: file) }
        let ledger = NonceLedger(file: file)
        let k = NonceLedger.key(fromDev: "alice", nonce: "n1")
        XCTAssertEqual(k.count, 24)
        XCTAssertEqual(ledger.check(nonceKey: k, messageKey: "m:41", owner: "me"), .new)
        XCTAssertEqual(ledger.check(nonceKey: k, messageKey: "m:41", owner: "me"), .sameMessage, "the same message again is fine")
        XCTAssertEqual(ledger.check(nonceKey: k, messageKey: "m:99", owner: "me"), .replay, "re-sent under a new id (after Clear chat…)")
        XCTAssertEqual(ledger.check(nonceKey: k, messageKey: "g:41", owner: "me"), .replay, "or into a group")

        let again = NonceLedger(file: file) // a new launch
        XCTAssertEqual(again.check(nonceKey: k, messageKey: "m:99", owner: "me"), .replay, "kept across launches")
        XCTAssertEqual(again.check(nonceKey: k, messageKey: "m:99", owner: "someone-else"), .new, "another account starts empty")
        again.clear()
        XCTAssertEqual(NonceLedger(file: file).count, 0)
    }

    func testS7TheLedgerIsBounded() {
        let ledger = NonceLedger(file: nil, cap: 3)
        for i in 0..<5 { _ = ledger.check(nonceKey: "k\(i)", messageKey: "m:\(i)", owner: "me") }
        XCTAssertEqual(ledger.count, 3)
        XCTAssertEqual(ledger.check(nonceKey: "k4", messageKey: "m:9", owner: "me"), .replay)
        XCTAssertEqual(ledger.check(nonceKey: "k0", messageKey: "m:9", owner: "me"), .new, "the oldest fell out")
    }

    // ---- fail closed before the first unlock (SEC2 review) ----

    func testABundleSeenBeforeTheKeychainCanBeReadGivesNoDevices() async throws {
        let store = ReadLockedStore()
        let first = KeyStore(store: store)
        try first.ensureKeys(userId: "me")
        let bob = KeyStore(store: MemorySecretStore()); try bob.ensureKeys(userId: "bob")
        store.readable = false
        let ks = KeyStore(store: store)
        XCTAssertEqual(ks.observe(userId: "bob", pk: "whatever"), .unknown)
        let e2ee = E2ee(keys: ks, api: api, onLineSeen: { _, _ in })
        let b = await e2ee.accept(try bundle(for: bob, userId: "bob"))
        XCTAssertTrue(b.devices.isEmpty, "nothing is sealed to a key that couldn't be checked against the TOFU table")
        XCTAssertNil(e2ee.bundles.get("bob"), "and nothing is cached")
    }

    // ---- S9: padding ----

    func testS9YesAndNoSealToTheSameLengthAndStillDecode() throws {
        let yes = Padding.padded(try Plain(t: "text", text: "yes", sentAt: 1_800_000_000_000, to: "bob").encoded())
        let no = Padding.padded(try Plain(t: "text", text: "no", sentAt: 1_800_000_000_000, to: "bob").encoded())
        XCTAssertEqual(yes.count, 128)
        XCTAssertEqual(no.count, 128, "one byte apart unpadded; the same bucket padded")
        XCTAssertEqual(Plain.decode(yes)?.text, "yes", "readers ignore p")
        XCTAssertEqual(Plain.decode(no)?.to, "bob")
        let long = Padding.padded(try Plain(t: "text", text: String(repeating: "x", count: 200), sentAt: 1).encoded())
        XCTAssertEqual(long.count, 256)
        XCTAssertNotNil(try JSONSerialization.jsonObject(with: Data(long)) as? [String: Any])
    }
}
