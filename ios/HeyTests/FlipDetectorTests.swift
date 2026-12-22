import XCTest
@testable import Hey

/**
 * Day 4: flip to hide's face-down rule (`FlipRule`, Hey/Core/Security/FlipDetector.swift). Gravity z in g, device
 * frame: −1 lying face up on a table, +1 lying face down. Samples every 0.1 s like CoreMotion's.
 */
final class FlipDetectorTests: XCTestCase {

    /// Feeds `z` every 0.1 s from `from` for `seconds`; returns the times it fired.
    private func run(_ rule: inout FlipRule, z: Double, from: TimeInterval, seconds: TimeInterval) -> [TimeInterval] {
        var fired: [TimeInterval] = []
        var t = from
        while t < from + seconds - 1e-9 {
            if rule.feed(z: z, at: t) { fired.append(t) }
            t += 0.1
        }
        return fired
    }

    func testFaceDownForHalfASecondFiresOnce() {
        var rule = FlipRule()
        let fired = run(&rule, z: 0.98, from: 100, seconds: 3)
        XCTAssertEqual(fired.count, 1)
        XCTAssertEqual(fired.first ?? 0, 100.4, accuracy: 0.01)
    }

    func testFaceUpOrInTheHandNeverFires() {
        var rule = FlipRule()
        XCTAssertTrue(run(&rule, z: -1, from: 0, seconds: 5).isEmpty)          // on the table, face up
        XCTAssertTrue(run(&rule, z: -0.6, from: 5, seconds: 5).isEmpty)        // held up to read
        XCTAssertTrue(run(&rule, z: 0, from: 10, seconds: 5).isEmpty)          // standing on its edge
        XCTAssertTrue(run(&rule, z: 0.8, from: 15, seconds: 5).isEmpty)        // tipped past vertical, not face down
    }

    func testABriefTurnUnderTheHoldDoesNotFire() {
        var rule = FlipRule()
        XCTAssertTrue(run(&rule, z: 1, from: 0, seconds: 0.3).isEmpty)
        XCTAssertTrue(run(&rule, z: -1, from: 0.3, seconds: 1).isEmpty)
        XCTAssertTrue(run(&rule, z: 1, from: 1.3, seconds: 0.3).isEmpty)
    }

    func testAWobbleAroundTheThresholdStillCountsAsFaceDown() {
        // A phone on a soft sofa: 0.92, 0.82, 0.92, 0.82 ... The old check restarted on every 0.82 and never fired.
        var rule = FlipRule()
        var fired = 0
        for i in 0..<20 {
            if rule.feed(z: i % 2 == 0 ? 0.92 : 0.82, at: Double(i) * 0.1) { fired += 1 }
        }
        XCTAssertEqual(fired, 1)
    }

    func testItMustComeFaceUpBeforeFiringAgain() {
        var rule = FlipRule()
        XCTAssertEqual(run(&rule, z: 1, from: 0, seconds: 2).count, 1)
        XCTAssertEqual(run(&rule, z: 0.7, from: 2, seconds: 2).count, 0)       // still above `leave`: same flip
        XCTAssertEqual(run(&rule, z: -1, from: 4, seconds: 1).count, 0)        // picked up
        XCTAssertEqual(run(&rule, z: 1, from: 5, seconds: 2).count, 1)         // put down again: fires again
    }

    func testAGapInTheSamplesStartsTheCountAgain() {
        var rule = FlipRule()
        XCTAssertFalse(rule.feed(z: 1, at: 0))
        XCTAssertFalse(rule.feed(z: 1, at: 0.1))
        // Hey was paused for 5 s: the first sample after it must not count the time away as face down.
        XCTAssertFalse(rule.feed(z: 1, at: 5.1))
        XCTAssertFalse(rule.feed(z: 1, at: 5.3))
        XCTAssertTrue(rule.feed(z: 1, at: 5.5))
    }

    func testAClockGoingBackwardsDoesNotFire() {
        var rule = FlipRule()
        XCTAssertFalse(rule.feed(z: 1, at: 10))
        XCTAssertFalse(rule.feed(z: 1, at: 2))
        XCTAssertFalse(rule.feed(z: 1, at: 2.2))
        XCTAssertTrue(rule.feed(z: 1, at: 2.4))
    }

    func testBadSamplesCountAsNotFaceDown() {
        var rule = FlipRule()
        XCTAssertFalse(rule.feed(z: 1, at: 0))
        XCTAssertFalse(rule.feed(z: .nan, at: 0.2))
        XCTAssertFalse(rule.feed(z: 1, at: 0.4))
        XCTAssertFalse(rule.feed(z: .infinity, at: 0.6))
        XCTAssertFalse(rule.isDown)
    }

    func testResetForgetsAFlipInProgress() {
        var rule = FlipRule()
        _ = run(&rule, z: 1, from: 0, seconds: 0.3)
        XCTAssertTrue(rule.isDown)
        rule.reset()
        XCTAssertFalse(rule.isDown)
        XCTAssertTrue(run(&rule, z: 1, from: 0.3, seconds: 0.3).isEmpty)
        XCTAssertEqual(run(&rule, z: 1, from: 0.6, seconds: 0.5).count, 1)
    }

    func testAFlipDoesNotHideDuringACall() {
        // Parity with Android: a phone laid face down on speaker keeps its call controls.
        XCTAssertFalse(FlipRule.hides(inCall: true))
        XCTAssertTrue(FlipRule.hides(inCall: false))
    }

    func testTheThresholdIsTheSameAngleAsAndroid() {
        // Android: accelerometer z < −8.5 m/s² (its z sign is the other way round), 8.5 / 9.81 ≈ 0.87 g.
        XCTAssertEqual(FlipRule().enter, 8.5 / 9.81, accuracy: 0.01)
        XCTAssertEqual(FlipRule().hold, 0.4, accuracy: 0.001)
        XCTAssertLessThan(FlipRule().leave, FlipRule().enter)
    }
}
