import Foundation
import CoreMotion

/**
 * Flip to hide (FEATURES-5.1 §6): the phone lying face down for 400 ms while Hey is in the foreground calls `onFlip`.
 * Android uses accelerometer z < −8.5 m/s²; on iPhone gravity z ≈ +1 g when the screen faces the table, so the test is
 * gravity.z > 0.87 g (the same angle, about 30° from flat). Runs only while started (AppModel starts it when the setting
 * is on and Hey is active, and stops it in the background: iOS gives no motion to a suspended app anyway).
 *
 * Day 4: the decision is `FlipRule` (pure, unit tested in HeyTests/FlipDetectorTests). What changed against the old
 * inline check:
 *  - hysteresis: face down starts above 0.87 g but only ends below 0.6 g, so a phone set down a little crooked or
 *    on a soft sofa no longer restarts its 400 ms on every wobble across 0.87 (it never fired on some surfaces);
 *  - a monotonic clock (system uptime), not `Date()`, which jumps when the clock is set;
 *  - a gap of more than a second between samples (Hey was paused, the sensor stalled) starts the count again, so a
 *    phone that was face down long ago can't fire on the first sample after a resume;
 *  - `start()` again after a `stop()` always really restarts (the "already running" guard trusted
 *    `isDeviceMotionActive`, which can still read true for a moment after `stopDeviceMotionUpdates()`).
 */
final class FlipDetector {
    private let motion = CMMotionManager()
    private let onFlip: () -> Void
    private var rule = FlipRule()
    private var running = false

    /// A detector that calls `onFlip` on the main queue.
    init(onFlip: @escaping () -> Void) { self.onFlip = onFlip }

    /// The phone has the sensor.
    var available: Bool { motion.isDeviceMotionAvailable }

    /// Starts listening (no-op if already running).
    func start() {
        guard motion.isDeviceMotionAvailable, !running else { return }
        running = true
        rule.reset()
        motion.deviceMotionUpdateInterval = FlipRule.interval
        motion.startDeviceMotionUpdates(to: .main) { [weak self] data, _ in
            guard let self, self.running, let g = data?.gravity else { return }
            if self.rule.feed(z: g.z, at: ProcessInfo.processInfo.systemUptime) { self.onFlip() }
        }
    }

    /// Stops listening.
    func stop() {
        running = false
        motion.stopDeviceMotionUpdates()
        rule.reset()
    }
}

/**
 * Day 4: the face-down decision, apart from CoreMotion so it can be tested. Feed it gravity z (in g, device frame:
 * −1 lying face up, +1 lying face down) with a monotonic time; it answers true once per flip, when the phone has been
 * face down for `hold` seconds. It must come face up (below `leave`) before it can fire again.
 */
struct FlipRule {
    /// How often CoreMotion reports (10 a second: four samples inside the 400 ms hold).
    static let interval: TimeInterval = 0.1
    /// Face down begins above this (0.87 g ≈ 30° from flat; Android's −8.5 m/s²).
    var enter = 0.87
    /// ... and ends only below this, so a wobble around `enter` doesn't restart the count.
    var leave = 0.6
    /// How long it must stay face down.
    var hold: TimeInterval = 0.4
    /// A longer gap between two samples starts the count again.
    var maxGap: TimeInterval = 1.0

    private(set) var downSince: TimeInterval?
    private(set) var fired = false
    private var last: TimeInterval?

    /// The phone counts as face down right now (between samples: after the last one).
    var isDown: Bool { downSince != nil || fired }

    /// One sample. True = hide now (once per flip).
    mutating func feed(z: Double, at t: TimeInterval) -> Bool {
        if let l = last, t < l || t - l > maxGap { downSince = nil }
        last = t
        let down = z.isFinite && (isDown ? z > leave : z > enter)
        guard down else { downSince = nil; fired = false; return false }
        guard !fired else { return false }
        let since = downSince ?? t
        downSince = since
        if t - since >= hold - 1e-6 { fired = true; return true } // 1 µs: 2.4 − 2.0 is 0.39999… in Double
        return false
    }

    /// Day 4 (parity with Android): a flip hides Hey only when no call is ringing or running, so a phone laid face
    /// down on speaker keeps its call controls.
    static func hides(inCall: Bool) -> Bool { !inCall }

    /// Forgets everything (start, stop).
    mutating func reset() { downSince = nil; fired = false; last = nil }
}
