import Foundation
import CryptoKit
import LocalAuthentication

/**
 * The app PIN, stored as a salted hash — the same scheme as Android's security/AppLock.kt:
 * `out = SHA-256(salt || pin)`, then 5000 × `out = SHA-256(out || salt)`; 16-byte random salt; both kept as hex.
 * Here they live in the Keychain (service `co.peacehaven.hey.lock`), not in plain preferences.
 * Face ID / Touch ID come from the phone (LocalAuthentication). Thread-safe enough for main-actor use.
 */
final class AppLock {

    private struct Stored: Codable {
        var salt: String
        var hash: String
        var failed: Int = 0
        /// Night 2: when the last wrong PIN was typed (seconds since 1970); nil before 8.2 and after a right one.
        var failedAt: Double? = nil
        /// Night 2 (V5): the phone's uptime then (`ProcessInfo.systemUptime`), which the clock setting can't move.
        var failedUptime: Double? = nil
    }

    private let keychain: SecretStore
    private let defaults: UserDefaults
    private var cache: Stored?
    private var loaded = false

    /// The lock over the Keychain items of `service`; settings (Face ID on/off, timing) in `defaults`. `store`: tests.
    init(service: String = "co.peacehaven.hey.lock", defaults: UserDefaults = .standard, store: SecretStore? = nil) {
        keychain = store ?? KeychainSecretStore(service: service)
        self.defaults = defaults
    }

    /// Night 2: the PIN item can't be read yet (the phone hasn't been unlocked since it started). Nothing is cached
    /// then: it used to be remembered as "no PIN" for the life of the process.
    var unavailable: Bool { _ = stored; return !loaded }

    private var stored: Stored? {
        get {
            if !loaded {
                switch keychain.read("pin") {
                case .unavailable: return nil // ask again next time
                case .missing: cache = nil
                case .value(let d): cache = try? JSONDecoder().decode(Stored.self, from: d)
                }
                loaded = true
            }
            return cache
        }
        set {
            cache = newValue
            loaded = true
            if let v = newValue, let d = try? JSONEncoder().encode(v) { keychain.set(d, for: "pin") } else { keychain.remove("pin") }
        }
    }

    /// A PIN has been chosen.
    var hasPin: Bool { stored != nil }

    /// Unlock with Face ID / Touch ID when available (default on).
    var biometrics: Bool {
        get { defaults.object(forKey: "lock.biometrics") as? Bool ?? true }
        set { defaults.set(newValue, forKey: "lock.biometrics") }
    }

    /// Seconds in the background before Hey locks again. 0 = immediately (default 60, like Android).
    var lockAfterSeconds: Int {
        get { defaults.object(forKey: "lock.after") as? Int ?? 60 }
        set { defaults.set(newValue, forKey: "lock.after") }
    }

    /// Wrong PINs in a row (drives the cool-down on the lock screen).
    var failedAttempts: Int { stored?.failed ?? 0 }

    /// Chooses (or changes) the PIN.
    func setPin(_ pin: String) {
        let salt = HeyCrypto.random(16)
        stored = Stored(salt: HeyCrypto.hex(salt), hash: HeyCrypto.hex(Self.hash(pin: pin, salt: salt)), failed: 0)
    }

    /// Seconds before another PIN may be tried (0 = now). See `cooldown(failed:lastFailedAt:now:)`.
    func cooldownRemaining(now: Date = Date()) -> TimeInterval {
        guard let s = stored else { return 0 }
        return Self.cooldown(failed: s.failed, lastFailedAt: s.failedAt.map { Date(timeIntervalSince1970: $0) }, now: now,
                             failedUptime: s.failedUptime, uptimeNow: ProcessInfo.processInfo.systemUptime)
    }

    /**
     * Night 2: the wait after wrong PINs, measured from the last failure — escalating (SECURITY-AUDIT N2-L4): misses
     * 1–2 cost nothing, then 3 s, 6 s, 30 s, 1 min, 5 min, 15 min, and an hour for every miss from the 9th. (It was
     * 3 s × (misses − 2), at most 30 s: about 2,900 guesses a day, so a 4-digit PIN fell in under four days.) Kept with
     * the failure count in the Keychain and enforced by `checkPin`, so closing Hey doesn't clear it. A clock turned
     * back never makes it longer than the rule.
     */
    static func cooldown(failed: Int, lastFailedAt: Date?, now: Date, failedUptime: Double? = nil, uptimeNow: Double? = nil) -> TimeInterval {
        guard failed >= 3, let at = lastFailedAt else { return 0 }
        let schedule: [TimeInterval] = [3, 6, 30, 60, 300, 900]
        let wait = failed - 3 < schedule.count ? schedule[failed - 3] : 3600
        // Night 2 (V5): the time passed is the SMALLER of the wall clock's and the uptime's, so setting the clock
        // forward skips nothing. Uptime lower than stored = the phone restarted since: the full wait again.
        var elapsed = now.timeIntervalSince(at)
        if let then = failedUptime, let up = uptimeNow { elapsed = min(elapsed, up >= then ? up - then : 0) }
        return max(0, min(wait, wait - elapsed))
    }

    /// True when `pin` is the PIN; counts failures. During the cool-down nothing is checked or counted (false).
    @discardableResult
    func checkPin(_ pin: String, now: Date = Date()) -> Bool {
        guard var s = stored, let salt = HeyCrypto.unhex(s.salt) else { return false }
        if cooldownRemaining(now: now) > 0 { return false }
        let ok = HeyCrypto.hex(Self.hash(pin: pin, salt: salt)) == s.hash
        s.failed = ok ? 0 : s.failed + 1
        s.failedAt = ok ? nil : now.timeIntervalSince1970
        s.failedUptime = ok ? nil : ProcessInfo.processInfo.systemUptime
        stored = s
        return ok
    }

    /// Forgets the PIN.
    func clear() { stored = nil }

    /// `SHA-256(salt || pin)`, then 5000 × `SHA-256(out || salt)`.
    static func hash(pin: String, salt: Bytes) -> Bytes {
        var out = Bytes(SHA256.hash(data: Data(salt + Bytes(pin.utf8))))
        for _ in 0..<5000 { out = Bytes(SHA256.hash(data: Data(out + salt))) }
        return out
    }

    /// Face ID / Touch ID can be used on this phone right now.
    static var biometricsAvailable: Bool {
        var error: NSError?
        return LAContext().canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error)
    }

    /// "Face ID", "Touch ID" or "Optic ID" for labels.
    static var biometryName: String {
        let ctx = LAContext()
        _ = ctx.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil)
        switch ctx.biometryType {
        case .faceID: return "Face ID"
        case .touchID: return "Touch ID"
        default:
            if #available(iOS 17.0, *), ctx.biometryType == .opticID { return "Optic ID" }
            return "Face ID"
        }
    }

    /// Shows the system Face ID / Touch ID prompt. True on success; false when cancelled or failed ("Use PIN").
    static func authenticateWithBiometrics(reason: String = "Unlock Hey") async -> Bool {
        let ctx = LAContext()
        ctx.localizedFallbackTitle = "Use PIN"
        guard ctx.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil) else { return false }
        do {
            return try await ctx.evaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, localizedReason: reason)
        } catch {
            return false
        }
    }
}
