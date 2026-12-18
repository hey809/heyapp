import XCTest
@testable import Hey

/**
 * 8.1, after SECURITY-AUDIT.md B1 (the server relabelling a view-once photo). Two rules that do not trust the server:
 *  - an attachment is fetched and KEPT as an ordinary picture or file only when the kind SEALED inside the message
 *    says so (`SealedKind.mayShowAsImage` / `mayKeepFile`) — a view-once photo is never written to the phone;
 *  - this phone keeps its own record of the view-once photos it has opened (`KeyStore.viewOnceOpened`), so a server
 *    that resets `opened` cannot show one twice. Per account: it lives and dies with the account's keys.
 * Run on Linux by tools/linux-harness/test.sh, and by Xcode with the rest of HeyTests.
 */
final class ViewOnceTests: XCTestCase {

    private func file(_ kind: String?) -> Plain { Plain(t: "file", kind: kind) }

    // MARK: - what may be fetched and kept

    func testAnImageSealedAsAnImageIsShownAndKept() {
        XCTAssertTrue(SealedKind.mayShowAsImage(file("image"), serverKind: "image"))
        XCTAssertTrue(SealedKind.mayKeepFile(file("image"), serverKind: "image"))
    }

    /// The B1 attack itself: the server says "image", the sealed message says "viewonce".
    func testAViewOncePhotoRelabelledAsAnImageIsNeitherShownNorKept() {
        XCTAssertFalse(SealedKind.mayShowAsImage(file("viewonce"), serverKind: "image"))
        XCTAssertFalse(SealedKind.mayKeepFile(file("viewonce"), serverKind: "image"))
    }

    /// The same photo relabelled as a document or a video must not reach the disk through the file path either.
    func testAViewOncePhotoRelabelledAsAFileOrVideoIsNotKept() {
        for server in ["file", "video", "audio"] {
            XCTAssertFalse(SealedKind.mayKeepFile(file("viewonce"), serverKind: server), server)
            XCTAssertFalse(SealedKind.mayShowAsImage(file("viewonce"), serverKind: server), server)
        }
    }

    /// A sealed kind this version doesn't know is "file" — except that it never comes out weaker than the server's
    /// "viewonce" (SealedKind.effective), so it is not kept either.
    func testAnUnknownSealedKindUnderAViewOnceLabelIsNotKept() {
        XCTAssertFalse(SealedKind.mayKeepFile(file("hologram"), serverKind: "viewonce"))
        XCTAssertFalse(SealedKind.mayShowAsImage(file("hologram"), serverKind: "viewonce"))
        XCTAssertTrue(SealedKind.mayKeepFile(file("hologram"), serverKind: "file"))
    }

    func testOrdinaryFilesAreKeptButNotShownAsPictures() {
        for kind in ["video", "audio", "file"] {
            XCTAssertTrue(SealedKind.mayKeepFile(file(kind), serverKind: kind), kind)
            XCTAssertFalse(SealedKind.mayShowAsImage(file(kind), serverKind: kind), kind)
        }
    }

    func testATextMessageIsNeverAnAttachment() {
        let text = Plain(t: "text", text: "hi")
        XCTAssertFalse(SealedKind.mayShowAsImage(text, serverKind: "image"))
        XCTAssertFalse(SealedKind.mayKeepFile(text, serverKind: "file"))
    }

    // MARK: - this phone's own record of opened view-once photos

    func testAViewOnceOpenedHereStaysOpenedWhateverTheServerSays() throws {
        let store = MemorySecretStore()
        let keys = KeyStore(store: store)
        try keys.ensureKeys(userId: "bob")
        XCTAssertFalse(keys.viewOnceOpened(41))
        keys.markViewOnceOpened(41)
        XCTAssertTrue(keys.viewOnceOpened(41))
        XCTAssertFalse(keys.viewOnceOpened(42))
        // a new launch reads it back from the store
        XCTAssertTrue(KeyStore(store: store).viewOnceOpened(41))
    }

    /// Signing out and back in as the same person must not undo it — that would hand the attack straight back.
    func testTheRecordSurvivesTheSameAccountComingBack() throws {
        let store = MemorySecretStore()
        let keys = KeyStore(store: store)
        try keys.ensureKeys(userId: "bob")
        keys.markViewOnceOpened(7)
        try KeyStore(store: store).ensureKeys(userId: "bob")
        XCTAssertTrue(KeyStore(store: store).viewOnceOpened(7))
    }

    /// Per account: another account on this phone starts with an empty record (its keys start over too).
    func testAnotherAccountStartsWithAnEmptyRecord() throws {
        let store = MemorySecretStore()
        let keys = KeyStore(store: store)
        try keys.ensureKeys(userId: "bob")
        keys.markViewOnceOpened(7)
        try keys.ensureKeys(userId: "carol")
        XCTAssertFalse(keys.viewOnceOpened(7))
        XCTAssertFalse(KeyStore(store: store).viewOnceOpened(7))
    }

    func testWipingTheKeysWipesTheRecord() throws {
        let store = MemorySecretStore()
        let keys = KeyStore(store: store)
        try keys.ensureKeys(userId: "bob")
        keys.markViewOnceOpened(7)
        keys.wipe()
        XCTAssertFalse(keys.viewOnceOpened(7))
        XCTAssertFalse(KeyStore(store: store).viewOnceOpened(7))
    }

    /// Before this phone has keys there is no account to record against, and nothing could have been opened.
    func testNothingIsRecordedWithoutKeys() {
        let keys = KeyStore(store: MemorySecretStore())
        keys.markViewOnceOpened(7)
        XCTAssertFalse(keys.viewOnceOpened(7))
    }

    /// The record is bounded: the newest ids are kept when it is full.
    func testTheRecordKeepsTheNewestWhenFull() throws {
        let keys = KeyStore(store: MemorySecretStore(), viewOnceLimit: 20)
        try keys.ensureKeys(userId: "bob")
        for id in 1...30 { keys.markViewOnceOpened(id) }
        XCTAssertFalse(keys.viewOnceOpened(10), "the oldest go first")
        XCTAssertTrue(keys.viewOnceOpened(11))
        XCTAssertTrue(keys.viewOnceOpened(30))
        XCTAssertEqual(KeyStore.defaultViewOnceLimit, 5000)
    }
}
