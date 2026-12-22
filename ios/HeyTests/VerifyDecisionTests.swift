import XCTest
@testable import Hey

/// Day 4: the pure decisions behind the ID auto-shutter and the nod step (Hey/Media/VerifyDecisions.swift).
final class VerifyDecisionTests: XCTestCase {
    /// U+2014, built from its number so a dash scan of this file finds nothing.
    private let emDash = String(UnicodeScalar(0x2014)!)

    // MARK: ID card helpers

    /// The ID-1 frame IdFlow draws: 86 % of a 3:4 portrait frame's width.
    private let idAspect = 85.6 / 54.0
    private var target: CGRect {
        let h = 0.86 * 0.75 / idAspect
        return CGRect(x: 0.07, y: 0.5 - h / 2, width: 0.86, height: h)
    }

    /// A card-like reading: a quad with the given pixel aspect, `width` of the frame wide, centred at (cx, cy).
    private func reading(at t: TimeInterval, aspect: Double? = nil, width: Double = 0.84, cx: Double = 0.5, cy: Double = 0.5,
                         jitter: Double = 0, sharp: Double = 50, luma: Double = 0.5,
                         text: CardText? = CardText(at: 0, lines: 4, chars: 40), noCard: Bool = false) -> CardReading {
        if noCard { return CardReading(at: t, quad: nil, box: nil, sharpness: sharp, luma: luma, frameAspect: 0.75, text: nil) }
        let a = aspect ?? idAspect
        // pixel aspect = (w * 0.75) / h  →  h = w * 0.75 / a  (normalised)
        let h = width * 0.75 / a
        let x0 = cx - width / 2 + jitter, y0 = cy - h / 2 + jitter
        let quad = [CGPoint(x: x0, y: y0), CGPoint(x: x0 + width, y: y0), CGPoint(x: x0 + width, y: y0 + h), CGPoint(x: x0, y: y0 + h)]
        var tx = text
        tx?.at = t
        return CardReading(at: t, quad: quad, box: CGRect(x: x0, y: y0, width: width, height: h), sharpness: sharp, luma: luma,
                           frameAspect: 0.75, text: tx)
    }

    /// Feeds readings every 0.15 s from `start` for `seconds`; returns the first time it fired (nil = never).
    private func run(_ s: inout AutoShutter, from start: TimeInterval = 0, seconds: Double,
                     make: (TimeInterval, Int) -> CardReading?) -> TimeInterval? {
        var t = start, k = 0
        while t <= start + seconds + 1e-9 {
            if s.feed(make(t, k), target: target) { return t }
            t += 0.15; k += 1
        }
        return nil
    }

    func testExpectedAspectFromTheFrame() {
        XCTAssertEqual(CardGeometry.expectedAspect(target: target), idAspect, accuracy: 0.001)
        let pass = 125.0 / 88.0
        let h = 0.86 * 0.75 / pass
        XCTAssertEqual(CardGeometry.expectedAspect(target: CGRect(x: 0.07, y: 0.2, width: 0.86, height: h)), pass, accuracy: 0.001)
    }

    func testAspectIsMeasuredInPixels() {
        let r = reading(at: 0)
        XCTAssertEqual(CardGeometry.aspect(r.quad!, frameAspect: 0.75)!, idAspect, accuracy: 0.001)
        // the same normalised quad in a square frame is a different shape
        XCTAssertGreaterThan(abs(CardGeometry.aspect(r.quad!, frameAspect: 1)! - idAspect), 0.1)
        XCTAssertNil(CardGeometry.aspect([.zero, .zero, .zero, .zero], frameAspect: 0.75))
    }

    func testRealCardHeldStillFires() {
        var s = AutoShutter()
        let fired = run(&s, seconds: 3) { t, _ in self.reading(at: t) }
        XCTAssertNotNil(fired)
        XCTAssertGreaterThanOrEqual(fired!, AutoShutter.steadyFor - 0.15)
    }

    func testNothingInFrameNeverFires() {
        var s = AutoShutter()
        XCTAssertNil(run(&s, seconds: 4) { t, _ in self.reading(at: t, noCard: true) })
        XCTAssertEqual(s.hint, "Place your ID inside the frame")
        XCTAssertNil(run(&s, from: 5, seconds: 1) { _, _ in nil })
        XCTAssertEqual(s.hint, "Starting the camera…")
    }

    func testPhoneScreenOrPaperIsNotACard() {
        for wrong in [2.16, 1.414, 1.29, 1.0] {   // phone screen 19.5:9, A4, Letter, square
            var s = AutoShutter()
            XCTAssertNil(run(&s, seconds: 3) { t, _ in self.reading(at: t, aspect: wrong, width: 0.84) }, "aspect \(wrong)")
            XCTAssertEqual(s.hint, "Show the whole ID card, flat, inside the frame", "aspect \(wrong)")
        }
        // a little perspective is fine
        var s = AutoShutter()
        XCTAssertNotNil(run(&s, seconds: 3) { t, _ in self.reading(at: t, aspect: self.idAspect * 1.07) })
    }

    func testBlankCardWithoutTextNeverFires() {
        var s = AutoShutter()
        XCTAssertNil(run(&s, seconds: 3) { t, _ in self.reading(at: t, text: CardText(at: 0, lines: 1, chars: 4)) })
        XCTAssertEqual(s.hint, "Make sure the printed side faces the camera")
        var s2 = AutoShutter()
        XCTAssertNil(run(&s2, seconds: 3) { t, _ in self.reading(at: t, text: nil) })
        XCTAssertEqual(s2.hint, "Hold still, reading the card")
    }

    func testStaleTextDoesNotCount() {
        var s = AutoShutter()
        let old = CardText(at: 0, lines: 5, chars: 60)
        XCTAssertNil(run(&s, from: 5, seconds: 2) { t, _ in
            var r = self.reading(at: t)
            r.text = old            // read 5 s ago, nothing since
            return r
        })
    }

    func testTooSmallTooBigOffCentre() {
        var s = AutoShutter()
        XCTAssertNil(run(&s, seconds: 2) { t, _ in self.reading(at: t, width: 0.5) })
        XCTAssertEqual(s.hint, "Move closer")
        s.reset()
        XCTAssertNil(run(&s, seconds: 2) { t, _ in self.reading(at: t, width: 0.995) })
        XCTAssertEqual(s.hint, "Move back a little")
        s.reset()
        XCTAssertNil(run(&s, seconds: 2) { t, _ in self.reading(at: t, cy: 0.62) })
        XCTAssertEqual(s.hint, "Centre the card in the frame")
    }

    func testMovingCardWaits() {
        var s = AutoShutter()
        XCTAssertNil(run(&s, seconds: 2) { t, k in self.reading(at: t, jitter: k % 2 == 0 ? 0.03 : -0.03) })
        XCTAssertEqual(s.hint, "Hold still")
    }

    func testAGapInTheCardRestartsTheSteadyTime() {
        var s = AutoShutter()
        // card at 0…0.3, gone at 0.45, back from 0.6: must not fire before 0.6 + steadyFor - 0.15
        let fired = run(&s, seconds: 3) { t, k in k == 3 ? self.reading(at: t, noCard: true) : self.reading(at: t) }
        XCTAssertNotNil(fired)
        XCTAssertGreaterThanOrEqual(fired!, 0.6 + AutoShutter.steadyFor - 0.15 - 1e-9)
    }

    func testBlurryAndDarkWait() {
        var s = AutoShutter()
        XCTAssertNil(run(&s, seconds: 2) { t, _ in self.reading(at: t, sharp: 1) })
        XCTAssertEqual(s.hint, "Hold still, focusing")
        s.reset()
        XCTAssertNil(run(&s, seconds: 2) { t, _ in self.reading(at: t, luma: 0.05) })
        XCTAssertEqual(s.hint, "More light needed")
        // much less sharp than a moment ago (focus hunting): wait
        s.reset()
        XCTAssertNil(run(&s, seconds: 0.9) { t, k in self.reading(at: t, sharp: k < 3 ? 100 : 40) })
    }

    func testManualShutterTipAfterAWhile() {
        var s = AutoShutter()
        _ = run(&s, seconds: AutoShutter.manualHintAfter + 0.5) { t, _ in self.reading(at: t, noCard: true) }
        XCTAssertTrue(s.hint.hasSuffix("Or tap the button to take it"), s.hint)
    }

    func testCardTextCountsLettersAndDigits() {
        let t = CardText.from(["GOVERNMENT OF INDIA", "DOB: 01/01/1990", "-", "1234 5678 9012", "a"], at: 3)
        XCTAssertEqual(t.lines, 3)
        XCTAssertEqual(t.chars, 17 + 11 + 12)
        XCTAssertEqual(t.at, 3)
    }

    func testNoEmDashInShutterHints() {
        var s = AutoShutter()
        var hints: Set<String> = []
        let makers: [(TimeInterval) -> CardReading] = [{ self.reading(at: $0, noCard: true) }, { self.reading(at: $0, width: 0.4) },
                                                     { self.reading(at: $0, sharp: 0) }, { self.reading(at: $0, text: nil) },
                                                     { self.reading(at: $0) }]
        for make in makers {
            s.reset()
            _ = run(&s, seconds: 13) { t, _ in make(t) }
            hints.insert(s.hint)
        }
        for h in hints { XCTAssertFalse(h.contains(emDash), h) }
    }

    // MARK: nod geometry

    private func face(noseDrop: Double, roll: Double = 0, mirror: Bool = false) -> NodFace {
        // y up; eyes at y 100, mouth at y 40, nose between. roll rotates everything about the eye centre.
        func p(_ x: Double, _ y: Double) -> CGPoint {
            let c = cos(roll), s = sin(roll)
            let rx = x * c - (y - 100) * s, ry = x * s + (y - 100) * c + 100
            return CGPoint(x: mirror ? -rx : rx, y: ry)
        }
        return NodFace(leftEye: p(-30, 100), rightEye: p(30, 100), nose: p(0, 70 - noseDrop), mouth: p(0, 40))
    }

    func testNodValueGoesUpWhenTheChinGoesDown() {
        let level = nodValue(face(noseDrop: 0))!
        let down = nodValue(face(noseDrop: 6))!
        let up = nodValue(face(noseDrop: -6))!
        XCTAssertEqual(level, 0.5, accuracy: 1e-9)
        XCTAssertGreaterThan(down, level)
        XCTAssertLessThan(up, level)
    }

    func testNodValueIgnoresMirroringAndRoll() {
        let base = nodValue(face(noseDrop: 6))!
        XCTAssertEqual(nodValue(face(noseDrop: 6, mirror: true))!, base, accuracy: 1e-9)
        XCTAssertEqual(nodValue(face(noseDrop: 6, roll: 0.4))!, base, accuracy: 1e-9)
        // phone held sideways: the whole face turned 90 degrees in the frame
        XCTAssertEqual(nodValue(face(noseDrop: 6, roll: .pi / 2))!, base, accuracy: 1e-9)
        XCTAssertEqual(nodValue(face(noseDrop: 6, roll: .pi / 2, mirror: true))!, base, accuracy: 1e-9)
    }

    func testNodValueRejectsNonsense() {
        XCTAssertNil(nodValue(NodFace(leftEye: .zero, rightEye: .zero, nose: .zero, mouth: CGPoint(x: 0, y: -10))))
        XCTAssertNil(nodValue(NodFace(leftEye: CGPoint(x: -30, y: 0), rightEye: CGPoint(x: 30, y: 0), nose: .zero, mouth: CGPoint(x: 5, y: 1))))
    }

    // MARK: nod tracker

    /// Feeds a value curve at 12 frames a second; returns the events with their times.
    @discardableResult
    private func feed(_ n: inout NodTracker, from t0: TimeInterval = 0, seconds: Double, noise: Double = 0,
                      _ curve: (TimeInterval) -> Double?) -> [(TimeInterval, NodTracker.Event)] {
        var out: [(TimeInterval, NodTracker.Event)] = []
        var t = t0, k = 0
        while t <= t0 + seconds + 1e-9 {
            let jitter = noise == 0 ? 0 : (k % 2 == 0 ? noise : -noise)
            if let e = n.feed(at: t, value: curve(t).map { $0 + jitter }) { out.append((t, e)) }
            t += 1.0 / 12; k += 1
        }
        return out
    }

    /// A nod of `depth` starting at `start`, taking `duration` (down and back), on a 0.5 start value.
    private func nod(_ t: TimeInterval, depth: Double, start: Double = 1, duration: Double = 1) -> Double {
        guard t >= start, t <= start + duration else { return 0.5 }
        return 0.5 + depth * sin(.pi * (t - start) / duration)
    }

    func testSmallSlowNodGivesDownThenBack() {
        var n = NodTracker()
        let ev = feed(&n, seconds: 1.6) { self.nod($0, depth: 0.03, duration: 2) }   // halfway: 1 s down
        XCTAssertEqual(ev.first?.1, .downFrame)
        XCTAssertEqual(n.stage, .goingDown)
        XCTAssertGreaterThan(n.progress, 0.3)
        n.serverAcceptedDown()
        XCTAssertEqual(n.stage, .down)
        XCTAssertEqual(n.progress, 0.5, accuracy: 0.06)
        XCTAssertEqual(n.hint(now: 1.6), "Good. Now lift your chin back up")
        let back = feed(&n, from: 1.7, seconds: 1.5) { self.nod($0, depth: 0.03, duration: 2) }
        XCTAssertEqual(back.map(\.1), [.backFrame])   // once, not on every frame
        XCTAssertGreaterThan(n.progress, 0.9)
        n.finished()
        XCTAssertEqual(n.stage, .done)
        XCTAssertEqual(n.progress, 1)
    }

    func testQuickNodIsCaughtBeforeTheServerAnswers() {
        var n = NodTracker()
        // a 0.5 s nod: down and back before any server answer comes back
        let ev = feed(&n, seconds: 2) { self.nod($0, depth: 0.05, duration: 0.5) }
        XCTAssertEqual(ev.first?.1, .downFrame)
        XCTAssertEqual(ev.last?.1, .backFrame)
        XCTAssertTrue(n.cameBack)
        XCTAssertEqual(n.progress, 0.45, accuracy: 1e-9)   // the ring waits for the server
        n.serverAcceptedDown()
        XCTAssertEqual(n.stage, .down)
        XCTAssertGreaterThan(n.progress, 0.9)                 // already back
    }

    func testDeeperFramesReplaceTheDownFrame() {
        var n = NodTracker()
        let ev = feed(&n, seconds: 1.5) { self.nod($0, depth: 0.08, duration: 1) }
        let downs = ev.filter { $0.1 == .downFrame }
        XCTAssertGreaterThan(downs.count, 1)
        XCTAssertGreaterThan(n.peak, 0.07)
    }

    func testNoiseAloneIsNotANod() {
        var n = NodTracker()
        let ev = feed(&n, seconds: 5, noise: 0.008) { _ in 0.5 }
        XCTAssertTrue(ev.isEmpty)
        XCTAssertEqual(n.stage, .waiting)
        // one wild landmark frame is not a nod either (median of 3)
        var m = NodTracker()
        let spike = feed(&m, seconds: 3) { t in abs(t - 1.5) < 0.04 ? 0.7 : 0.5 }
        XCTAssertTrue(spike.isEmpty)
    }

    func testDriftWhileStillIsFollowed() {
        var n = NodTracker()
        // the head sinks very slowly by 0.03 over 20 s (relaxing): not a nod
        let ev = feed(&n, seconds: 20) { 0.5 + 0.03 * $0 / 20 }
        XCTAssertTrue(ev.isEmpty, "\(ev)")
    }

    func testHintsAndKindTimeout() {
        var n = NodTracker()
        XCTAssertEqual(n.hint(now: 0), "Bring your face into the oval")
        feed(&n, seconds: 0.5) { _ in 0.5 }
        XCTAssertEqual(n.hint(now: 0.5), "Nod: chin down, then back up")
        feed(&n, from: 0.6, seconds: 10) { _ in 0.5 }
        XCTAssertEqual(n.hint(now: 10.6), "Small moves are fine. Slowly tip your head down, then back")
        XCTAssertEqual(n.hint(now: 12), "Keep your face in the oval")   // no face for > 0.6 s
        XCTAssertEqual(stepTimeoutReason("nod"), "We didn't catch the nod. Try again: a small, slow nod is fine.")
        XCTAssertEqual(stepTimeoutReason("front"), "Let's try that again")
        for h in [n.hint(now: 0), stepTimeoutReason("nod"), stepTimeoutReason("turn_left")] { XCTAssertFalse(h.contains(emDash)) }
    }

    func testFaceDisappearingDoesNotBreakTheNod() {
        var n = NodTracker()
        feed(&n, seconds: 1) { _ in 0.5 }
        feed(&n, from: 1.05, seconds: 0.3) { _ in nil }
        let ev = feed(&n, from: 1.4, seconds: 1.5) { self.nod($0, depth: 0.04, start: 1.5, duration: 1) }
        XCTAssertEqual(ev.first?.1, .downFrame)
    }

    func testChinUpFirstCountsToo() {
        // D5's server takes either way first; the screen follows the way the head went
        var n = NodTracker()
        let ev = feed(&n, seconds: 1.6) { 1 - self.nod($0, depth: 0.04, duration: 2) }   // chin up
        XCTAssertEqual(ev.first?.1, .downFrame)
        XCTAssertEqual(n.way, -1)
        XCTAssertGreaterThan(n.progress, 0.3)
        n.serverAcceptedDown()
        XCTAssertEqual(n.hint(now: 1.6), "Good. Now look straight ahead again")
        let back = feed(&n, from: 1.7, seconds: 1.5) { 1 - self.nod($0, depth: 0.04, duration: 2) }
        XCTAssertEqual(back.map(\.1), [.backFrame])
    }

    func testServerAheadOfThePhone() {
        // the server saw the first half before the phone did (landmarks lagging): the ring still shows half
        var n = NodTracker()
        feed(&n, seconds: 0.5) { _ in 0.5 }
        n.serverAcceptedDown()
        XCTAssertEqual(n.stage, .down)
        XCTAssertGreaterThanOrEqual(n.progress, 0.5)
        n.finished()
        XCTAssertEqual(n.progress, 1)
    }

    func testNoPortraitOnTheIdGetsItsOwnLine() {
        XCTAssertEqual(idPortraitHint("We couldn't see the photo on your ID. Take the photo again with the whole card in view and no glare."),
                       "Make sure the photo on your ID is visible")
        XCTAssertEqual(idPortraitHint("No portrait found"), "Make sure the photo on your ID is visible")
        XCTAssertNil(idPortraitHint("Face doesn't match your ID. The photo on the ID must be of you."))
        XCTAssertNil(idPortraitHint(nil))
    }

    func testServerHintsInTheNodStep() {
        XCTAssertEqual(nodShownHint(server: "Nod down, then up", local: "Good. Now back up"), "Good. Now back up")
        XCTAssertEqual(nodShownHint(server: "Look straight", local: "Good. Now back up"), "Good. Now back up")
        XCTAssertEqual(nodShownHint(server: nil, local: "Nod: chin down, then back up"), "Nod: chin down, then back up")
        XCTAssertEqual(nodShownHint(server: "Move closer", local: "Good. Now back up"), "Move closer")
        XCTAssertEqual(nodShownHint(server: "More light needed", local: "x"), "More light needed")
    }
}
