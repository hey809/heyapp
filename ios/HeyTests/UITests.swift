import XCTest
@testable import Hey

/**
 * Tests for the pure rules behind the screens (Hey/UI, Hey/App) — the part of the UI that can be checked without a
 * simulator. 8.1: the sign-up step counter and when to explain notifications. Run on Linux by
 * `tools/linux-harness/test.sh` (with `Hey/App/AppTypes.swift`) and by Xcode with the rest of HeyTests.
 */
final class UITests: XCTestCase {

    // MARK: - SignUpStep (the "Step 2 of 3" line above a sign-up heading)

    func testSignUpStepNumbersTheThreeStepsOfMakingAnAccount() {
        XCTAssertEqual(SignUpStep.number(of: .phone), 1)
        XCTAssertEqual(SignUpStep.number(of: .verify), 2)
        XCTAssertEqual(SignUpStep.number(of: .profile), 3)
    }

    func testSignUpStepLabelsReadAsSentences() {
        XCTAssertEqual(SignUpStep.label(for: .phone), "Step 1 of 3")
        XCTAssertEqual(SignUpStep.label(for: .verify), "Step 2 of 3")
        XCTAssertEqual(SignUpStep.label(for: .profile), "Step 3 of 3")
    }

    /// The address and the Log in / Create account choice come before the account is being made, and the face and ID
    /// checks are optional and labelled "STEP 1 OF 2 · OPTIONAL" by the verification flow itself. None is numbered.
    func testSignUpStepNumbersNothingOutsideThoseThree() {
        for stage in [Stage.server, .welcome, .face, .idPhoto, .verifyResult, .app] {
            XCTAssertNil(SignUpStep.number(of: stage), "\(stage) should not be numbered")
            XCTAssertNil(SignUpStep.label(for: stage), "\(stage) should not be labelled")
        }
    }

    /// The last numbered step must be the total, or the counter would promise a step that never comes.
    func testSignUpStepTotalMatchesTheLastStep() {
        let numbers = [Stage.phone, .verify, .profile].compactMap { SignUpStep.number(of: $0) }
        XCTAssertEqual(numbers, Array(1...SignUpStep.total))
    }

    // MARK: - KindLabel ("What the server sees": the server's label, in words)

    func testKindLabelsAreWords() {
        XCTAssertEqual(KindLabel.words("text"), "Text message")
        XCTAssertEqual(KindLabel.words("image"), "Photo")
        XCTAssertEqual(KindLabel.words("viewonce"), "View-once photo")
        XCTAssertEqual(KindLabel.words("video"), "Video")
        XCTAssertEqual(KindLabel.words("audio"), "Voice note")
        XCTAssertEqual(KindLabel.words("file"), "Document")
    }

    /// The label is the server's, so an unexpected one is shown as it is, never hidden or guessed at.
    func testAnUnknownLabelIsShownAsItIs() {
        XCTAssertEqual(KindLabel.words("hologram"), "“hologram”")
        XCTAssertEqual(KindLabel.words(""), "(none)")
    }

    /// The relabel notice names what the SEALED label said, in words, and says which one Hey used.
    func testTheTamperNoticeSaysWhichLabelHeyUsed() {
        let line = KindLabel.tamperNotice(sealed: "viewonce")
        XCTAssertTrue(line.hasPrefix("The server changed how this message was labelled."), line)
        XCTAssertTrue(line.contains("Hey used the label sealed inside the message"), line)
        XCTAssertTrue(line.contains("View-once photo"), line)
    }

    // MARK: - PushPrimer (explain notifications before iOS asks)

    private let now = Date(timeIntervalSince1970: 1_800_000_000)

    func testPushPrimerIsOfferedWhenIOSHasNeverAsked() {
        XCTAssertTrue(PushPrimer.shouldOffer(undetermined: true, laterCount: 0, lastLaterAt: nil, now: now))
    }

    /// Once iOS has an answer — yes or no — Hey's own screen has nothing left to explain; asking again is iOS's call.
    func testPushPrimerIsNeverOfferedOnceIOSHasAnAnswer() {
        XCTAssertFalse(PushPrimer.shouldOffer(undetermined: false, laterCount: 0, lastLaterAt: nil, now: now))
    }

    func testPushPrimerWaitsThreeDaysAfterNotNow() {
        let justNow = now.addingTimeInterval(-60)
        let threeDaysAgo = now.addingTimeInterval(-PushPrimer.waitAfterLater)
        XCTAssertFalse(PushPrimer.shouldOffer(undetermined: true, laterCount: 1, lastLaterAt: justNow, now: now))
        XCTAssertTrue(PushPrimer.shouldOffer(undetermined: true, laterCount: 1, lastLaterAt: threeDaysAgo, now: now))
    }

    func testPushPrimerStopsAfterTheThirdNotNow() {
        let longAgo = now.addingTimeInterval(-30 * 86_400)
        XCTAssertTrue(PushPrimer.shouldOffer(undetermined: true, laterCount: PushPrimer.maxLater - 1, lastLaterAt: longAgo, now: now))
        XCTAssertFalse(PushPrimer.shouldOffer(undetermined: true, laterCount: PushPrimer.maxLater, lastLaterAt: longAgo, now: now))
    }
}
