import Foundation
import CoreMotion

/**
 * Flip to hide (FEATURES-5.1 §6): the phone lying face down for 400 ms while Hey is in the foreground calls `onFlip`.
 * Android uses accelerometer z < −8.5 m/s²; on iPhone gravity z ≈ +1 g when the screen faces the table, so the test is
 * gravity.z > 0.87 g (the same angle). Runs only while started (AppModel starts it when the setting is on and Hey is active).
 */
final class FlipDetector {
    private let motion = CMMotionManager()
    private let onFlip: () -> Void
    private var downSince: Date?
    private var fired = false

    /// A detector that calls `onFlip` on the main queue.
    init(onFlip: @escaping () -> Void) { self.onFlip = onFlip }

    /// The phone has the sensor.
    var available: Bool { motion.isDeviceMotionAvailable }

    /// Starts listening (no-op if already running).
    func start() {
        guard motion.isDeviceMotionAvailable, !motion.isDeviceMotionActive else { return }
        downSince = nil
        fired = false
        motion.deviceMotionUpdateInterval = 0.1
        motion.startDeviceMotionUpdates(to: .main) { [weak self] data, _ in
            guard let self, let g = data?.gravity else { return }
            if g.z > 0.87 {
                if self.downSince == nil { self.downSince = Date() }
                if !self.fired, let since = self.downSince, Date().timeIntervalSince(since) >= 0.4 {
                    self.fired = true
                    self.onFlip()
                }
            } else {
                self.downSince = nil
                self.fired = false
            }
        }
    }

    /// Stops listening.
    func stop() {
        if motion.isDeviceMotionActive { motion.stopDeviceMotionUpdates() }
        downSince = nil
        fired = false
    }
}
