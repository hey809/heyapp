import Foundation

// Day 4: the pure decisions behind the two camera steps of verification, with no camera, Vision or UI in them, so
// HeyTests can drive them with made-up readings (HeyTests/VerifyDecisionTests.swift).
//  - AutoShutter: when the ID photo may be taken by itself. The owner saw it fire with no ID in view: it used to
//    accept any big rectangle (a phone screen, a book, a sheet of paper) that was still and "as sharp as the
//    sharpest view so far". Now it needs a card of the right proportions filling the frame, still for a moment,
//    sharp, and with text on it.
//  - NodTracker / nodValue: the nod step's screen. The server decides the nod (POST /api/verify/face/pose; D5 made it
//    accept small, slow, either-way nods). The app keeps sending the newest frame 3 to 4 times a second and follows
//    the head itself only to show a smooth progress ring and live words (the server's own progress jumps 0, 0.5, 1).

// MARK: - ID card

/// What the ID camera saw in one frame. Coordinates are 0…1 with the origin at the TOP left (view-like).
struct CardReading {
    var at: TimeInterval
    /// Corners top-left, top-right, bottom-right, bottom-left.
    var quad: [CGPoint]?
    /// Bounding box of `quad`.
    var box: CGRect?
    /// `VerifyImages.sharpness` inside the on-screen card frame only.
    var sharpness: Double
    var luma: Double
    /// The frame's width / height in pixels (0.75 for the 3:4 portrait frames of the ID camera).
    var frameAspect: Double = 0.75
    /// The newest text reading inside the card (it runs less often than the rectangle search), or nil.
    var text: CardText?
}

/// Text found inside the card by `VNRecognizeTextRequest`.
struct CardText: Equatable {
    var at: TimeInterval
    /// Lines with at least 2 letters or digits.
    var lines: Int
    /// Letters and digits in those lines.
    var chars: Int

    /// Counts what an ID would show from the recognised strings.
    static func from(_ strings: [String], at: TimeInterval) -> CardText {
        var lines = 0, chars = 0
        for s in strings {
            let n = s.unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) }.count
            if n >= 2 { lines += 1; chars += n }
        }
        return CardText(at: at, lines: lines, chars: chars)
    }
}

enum CardGeometry {
    /// Long side / short side of the quad in PIXELS (normalised x is scaled by the frame's aspect), from the mean of
    /// each pair of opposite sides, so a slightly tilted card still measures right. nil for a degenerate quad.
    static func aspect(_ quad: [CGPoint], frameAspect: Double) -> Double? {
        guard quad.count == 4 else { return nil }
        let p = quad.map { (x: Double($0.x) * frameAspect, y: Double($0.y)) }
        func d(_ a: Int, _ b: Int) -> Double { hypot(p[a].x - p[b].x, p[a].y - p[b].y) }
        let horiz = (d(0, 1) + d(3, 2)) / 2, vert = (d(0, 3) + d(1, 2)) / 2
        let long = max(horiz, vert), short = min(horiz, vert)
        guard short > 0.0001 else { return nil }
        return long / short
    }

    /// The card's real proportions that the on-screen frame was drawn for. The frame is laid out in a 3:4 portrait
    /// picture (IdFlow.target), so its pixel aspect is width / height × 0.75.
    static func expectedAspect(target: CGRect) -> Double {
        guard target.height > 0 else { return 85.6 / 54.0 }
        let a = Double(target.width / target.height) * 0.75
        return a >= 1 ? a : 1 / a
    }

    /// Overlap / union of two rectangles (0 when apart).
    static func iou(_ a: CGRect, _ b: CGRect) -> Double {
        let i = a.intersection(b)
        guard !i.isNull, i.width > 0, i.height > 0 else { return 0 }
        let inter = Double(i.width * i.height)
        let union = Double(a.width * a.height + b.width * b.height) - inter
        return union > 0 ? inter / union : 0
    }
}

/**
 * Decides when to take the ID photo by itself. Every one of these must hold, for long enough:
 *  1. light enough;
 *  2. a four-cornered outline whose proportions match the chosen document (ID-1 cards 85.6 × 54 mm ≈ 1.586, passport
 *     page ≈ 1.42), within `aspectTolerance` (9 %: room for a card held a little tilted), which rules out phone
 *     screens (≈ 2.1), A4 and Letter paper (1.41, 1.29) for a card, monitors and most books;
 *  3. it fills the on-screen frame: about as wide (`minFill`…`maxFill`), centred, overlapping it by `minOverlap`;
 *  4. text on it: the text reader found at least `minTextLines` lines and `minTextChars` letters or digits inside the
 *     card in the last `textFresh` seconds (a blank card, a wallet or a hand doesn't pass);
 *  5. steady: every reading of the last `steadyFor` seconds passed 2 and 3, and the corners moved less than
 *     `maxMove`;
 *  6. sharp: at least `relativeSharp` of the sharpest view of the last 2.5 s and above `minSharpness`.
 * The shutter button always works (IdCaptureView); after `manualHintAfter` seconds the hint says so.
 */
struct AutoShutter {
    static let aspectTolerance = 0.09
    static let minFill = 0.80
    static let maxFill = 1.16
    static let maxCentreOffset = 0.08
    static let minOverlap = 0.65
    static let minTextLines = 2
    static let minTextChars = 10
    static let textFresh: TimeInterval = 1.2
    static let steadyFor: TimeInterval = 0.6
    static let maxMove = 0.02
    static let relativeSharp = 0.85
    static let minSharpness = 5.0
    static let manualHintAfter: TimeInterval = 12

    private var history: [CardReading] = []
    private var firstSeen: TimeInterval?
    private(set) var hint: String = "Place your ID inside the frame"

    /// Feed the latest reading; true when it's time to take the photo. `expectedAspect` defaults to the one the
    /// frame `target` was drawn for.
    mutating func feed(_ r: CardReading?, target: CGRect, expectedAspect: Double? = nil) -> Bool {
        guard let r else { hint = "Starting the camera…"; return false }
        if firstSeen == nil { firstSeen = r.at }
        if history.last?.at != r.at { history.append(r) }
        history.removeAll { r.at - $0.at > 2.5 }
        let expected = expectedAspect ?? CardGeometry.expectedAspect(target: target)
        let (go, text) = decide(r, target: target, expected: expected)
        if !go, r.at - (firstSeen ?? r.at) >= Self.manualHintAfter {
            hint = text + ". Or tap the button to take it"
        } else {
            hint = text
        }
        return go
    }

    /// The card checks for one reading on its own (2 and 3 above): nil when it passes, else what to tell the person.
    static func shapeProblem(_ r: CardReading, target: CGRect, expected: Double) -> String? {
        guard let box = r.box, let quad = r.quad, quad.count == 4 else { return "Place your ID inside the frame" }
        guard let a = CardGeometry.aspect(quad, frameAspect: r.frameAspect),
              abs(a - expected) / expected <= aspectTolerance else { return "Show the whole ID card, flat, inside the frame" }
        if Double(box.width) < Double(target.width) * minFill { return "Move closer" }
        if Double(box.width) > min(0.99, Double(target.width) * maxFill) { return "Move back a little" }
        if abs(Double(box.midX - target.midX)) > maxCentreOffset || abs(Double(box.midY - target.midY)) > maxCentreOffset
            || CardGeometry.iou(box, target) < minOverlap { return "Centre the card in the frame" }
        return nil
    }

    private func decide(_ r: CardReading, target: CGRect, expected: Double) -> (Bool, String) {
        if r.luma < 0.15 { return (false, "More light needed") }
        if let problem = Self.shapeProblem(r, target: target, expected: expected) { return (false, problem) }
        guard let t = r.text, r.at - t.at <= Self.textFresh, t.at <= r.at + 0.01 else {
            return (false, "Hold still, reading the card")
        }
        if t.lines < Self.minTextLines || t.chars < Self.minTextChars {
            return (false, "Make sure the printed side faces the camera")
        }
        // steady: the last `steadyFor` seconds were all card-shaped and in place, and the corners barely moved
        let window = history.filter { r.at - $0.at <= Self.steadyFor + 0.05 }
        guard let oldest = window.first, r.at - oldest.at >= Self.steadyFor - 0.15, window.count >= 3,
              window.allSatisfy({ Self.shapeProblem($0, target: target, expected: expected) == nil }),
              let quad = r.quad else { return (false, "Hold still") }
        // the most any corner of any reading in the window is away from where it is now
        let moved = window.compactMap { w in w.quad.map { zip($0, quad).map { Double(hypot($0.x - $1.x, $0.y - $1.y)) }.max() ?? 1 } }
            .max() ?? 1
        if moved > Self.maxMove { return (false, "Hold still") }
        let best = history.map(\.sharpness).max() ?? 0
        if r.sharpness < best * Self.relativeSharp || r.sharpness < Self.minSharpness { return (false, "Hold still, focusing") }
        return (true, "Hold still")
    }

    mutating func reset() { history = []; firstSeen = nil; hint = "Place your ID inside the frame" }
}

// MARK: - nod

/// 2-D points of one face from the face landmarks, in PIXEL units with y pointing UP (Vision's convention).
struct NodFace {
    var leftEye: CGPoint
    var rightEye: CGPoint
    var nose: CGPoint
    var mouth: CGPoint
}

/**
 * How far the head is tilted down, from the face's own geometry: the nose's position between the eyes and the mouth,
 * measured along the face's own up-down axis (perpendicular to the line through the eyes, pointing to the mouth),
 * divided by the eye-to-mouth distance. The nose sticks out of the face, so tilting the head DOWN moves it towards the
 * mouth in the picture: the value goes UP. About +0.004 per degree for the nose-region centre (depends on the face);
 * only CHANGES from the person's own start value mean anything.
 *  - mirroring (front camera previews, or frames that are flipped left-right) can't change it: the axis is picked
 *    towards the mouth, not by a fixed sign;
 *  - a rolled head or a sideways frame (phone held in landscape) can't either: the axis follows the eyes.
 * nil when the points make no face (eyes on top of each other, mouth on the eye line).
 */
func nodValue(_ f: NodFace) -> Double? {
    let ex = Double(f.rightEye.x - f.leftEye.x), ey = Double(f.rightEye.y - f.leftEye.y)
    let eyeDist = hypot(ex, ey)
    guard eyeDist > 1e-6 else { return nil }
    let mid = (x: Double(f.leftEye.x + f.rightEye.x) / 2, y: Double(f.leftEye.y + f.rightEye.y) / 2)
    // the perpendicular to the eye line, turned to point at the mouth
    var ax = -ey / eyeDist, ay = ex / eyeDist
    let mx = Double(f.mouth.x) - mid.x, my = Double(f.mouth.y) - mid.y
    var mouthAlong = mx * ax + my * ay
    if mouthAlong < 0 { ax = -ax; ay = -ay; mouthAlong = -mouthAlong }
    guard mouthAlong > eyeDist * 0.2 else { return nil }
    let nx = Double(f.nose.x) - mid.x, ny = Double(f.nose.y) - mid.y
    return (nx * ax + ny * ay) / mouthAlong
}

/**
 * Follows the head through a nod on the phone, frame by frame (about 12 a second), for the SCREEN only: a smooth
 * progress ring inside each half and live words. It never chooses, holds back or drops a frame: the app keeps sending
 * the newest frame 3 to 4 times a second, and the server, which measures the pitch itself, decides (D5 contract,
 * team/d4/D5-report.md: any there-and-back move of about 6 degrees, either way first, then halfway back).
 *  - smoothing: the median of the last 3 values, so one bad landmark frame can't jump the ring;
 *  - start value: the median of the first `settleSamples` smoothed values; while the head is still it follows slow
 *    drift (people relax after the turns);
 *  - first half: the biggest move away from the start value, either way (`way`), shown against `minDown`;
 *  - second half (once the server's `progress` reaches 0.5, `serverAcceptedDown()`): how far back it has come.
 */
struct NodTracker {
    enum Stage: Equatable { case settling, waiting, goingDown, down, done }
    enum Event: Equatable { case downFrame, backFrame }

    static let settleSamples = 4
    /// About 5 degrees of the nose-between-eyes-and-mouth value (`nodValue`): a little under the server's 6.
    static let minDown = 0.02
    static let backShare = 0.4
    static let drift = 0.05
    static let lostAfter: TimeInterval = 0.6
    static let slowAfter: TimeInterval = 10

    private(set) var stage: Stage = .settling
    private(set) var base: Double?
    private(set) var peak = 0.0
    /// The head came back before the server said it saw the first half (a quick nod).
    private(set) var cameBack = false
    /// The server's progress reached 0.5: it saw the first half.
    private(set) var serverDown = false
    /// A "back" was seen locally in the second half.
    private(set) var backSeen = false
    /// The way the head went first on the phone's reading: +1 chin down, -1 chin up, 0 not yet (words only).
    private(set) var way = 0
    private var raw: [Double] = []
    private var settle: [Double] = []
    private var lastFace: TimeInterval?
    private var startedAt: TimeInterval?
    private(set) var smoothed: Double?

    /// The newest smoothed change from the start value (+ = down), or nil before it is known.
    var delta: Double? {
        guard let base, let smoothed else { return nil }
        return smoothed - base
    }

    /// One frame's value (`nodValue`, nil = no face). Returns what this frame showed, if anything (for tests and
    /// haptics; never used to pick frames).
    mutating func feed(at t: TimeInterval, value: Double?) -> Event? {
        if startedAt == nil { startedAt = t }
        guard let v = value, v.isFinite else { return nil }
        lastFace = t
        raw.append(v)
        if raw.count > 3 { raw.removeFirst(raw.count - 3) }
        let s = raw.sorted()[raw.count / 2]
        smoothed = s
        switch stage {
        case .settling:
            settle.append(s)
            if settle.count >= Self.settleSamples {
                base = settle.sorted()[settle.count / 2]
                stage = .waiting
            }
            return nil
        case .waiting:
            guard let b = base else { return nil }
            let d = s - b
            if abs(d) >= Self.minDown {
                way = d >= 0 ? 1 : -1
                stage = .goingDown
                peak = abs(d)
                cameBack = false
                return .downFrame
            }
            if abs(d) < Self.minDown / 2 { base = b + Self.drift * d }
            return nil
        case .goingDown:
            guard let b = base else { return nil }
            let d = (s - b) * Double(way)
            if !cameBack && d >= peak + 0.003 { peak = d; return .downFrame }
            if !cameBack && d <= peak * Self.backShare { cameBack = true; return .backFrame }
            return nil
        case .down:
            guard let b = base else { return nil }
            let d = (s - b) * Double(way == 0 ? 1 : way)
            if d > peak { peak = d }
            if !backSeen && d <= peak * Self.backShare { backSeen = true; return .backFrame }
            return nil
        case .done:
            return nil
        }
    }

    /// The server's progress for the nod reached 0.5 (it saw the first half).
    mutating func serverAcceptedDown() {
        guard !serverDown else { return }
        serverDown = true
        if stage != .done {
            if way == 0, let d = delta, abs(d) >= Self.minDown / 2 { way = d >= 0 ? 1 : -1 }
            peak = max(peak, abs(delta ?? 0), Self.minDown)
            backSeen = false
            stage = .down
        }
    }

    /// The server finished the step.
    mutating func finished() { stage = .done }

    /// 0…1 for the progress ring: up to 0.45 in the first half, 0.5 once the server saw it, up to 0.95 coming back
    /// (1 only when the server says the step is done).
    var progress: Double {
        guard let d = delta else { return stage == .done ? 1 : (serverDown ? 0.5 : 0) }
        func clamp(_ x: Double) -> Double { min(1, max(0, x)) }
        switch stage {
        case .settling: return 0
        case .waiting: return 0.45 * clamp(abs(d) / Self.minDown)
        case .goingDown: return cameBack ? 0.45 : 0.45 * clamp(max(d * Double(way), peak) / Self.minDown)
        case .down:
            let m = d * Double(way == 0 ? 1 : way)
            return 0.5 + 0.45 * clamp((peak - m) / max(peak * (1 - Self.backShare), 1e-6))
        case .done: return 1
        }
    }

    /// What to tell the person right now (at time `now`).
    func hint(now: TimeInterval) -> String {
        if let seen = lastFace, now - seen > Self.lostAfter { return "Keep your face in the oval" }
        if lastFace == nil { return "Bring your face into the oval" }
        let slow = now - (startedAt ?? now) >= Self.slowAfter
        switch stage {
        case .settling: return "Look straight at the camera"
        case .waiting, .goingDown:
            if stage == .goingDown && cameBack { return "Good, keep looking at the screen" }
            if stage == .goingDown { return "Good. Now back to the start" }
            return slow ? "Small moves are fine. Slowly tip your head down, then back" : "Nod: chin down, then back up"
        case .down:
            if slow { return "Hold your head level, facing the screen" }
            return way > 0 ? "Good. Now lift your chin back up" : "Good. Now look straight ahead again"
        case .done: return "Done"
        }
    }
}

/// Server hints in the nod step that only repeat the instruction: the app's own live words replace them (the server's
/// "Nod down, then up" after the dip read as "start again"). Same set as Android's NodGuide.GENERIC.
let genericNodHints: Set<String> = ["Nod down, then up", "Nod up, then down", "Look straight", "Nod your head", "Hold still"]

/// What the nod step shows: a real problem from the server ("Move closer", "More light needed", "Only one face
/// please", "Bring your face into the oval") as it is, otherwise the app's own live words.
func nodShownHint(server: String?, local: String) -> String {
    if let h = server?.trimmingCharacters(in: .whitespaces), !h.isEmpty, !genericNodHints.contains(h) { return h }
    return local
}

/// A step ran out of time: a kind word saying what to do differently (it used to be "Let's try that again" for all).
func stepTimeoutReason(_ step: String?) -> String {
    switch step {
    case "nod": return "We didn't catch the nod. Try again: a small, slow nod is fine."
    case "turn_left", "turn_right": return "We didn't catch the turn. Try again: turn slowly until the ring fills."
    default: return "Let's try that again"
    }
}

/// Day 4: the line under an ID answer when the server found no portrait on the card (D5's PORTRAIT_REASON, "We
/// couldn't see the photo on your ID…", a retry that costs no attempt). Same words and test as Android's
/// `idResultHint`. nil for every other answer.
func idPortraitHint(_ reason: String?) -> String? {
    let r = (reason ?? "").lowercased()
    return r.contains("photo on your id") || r.contains("portrait") ? "Make sure the photo on your ID is visible" : nil
}
