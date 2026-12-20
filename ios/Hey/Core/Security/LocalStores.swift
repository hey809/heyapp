import Foundation
import CoreLocation

/// The signed-in session, kept in the Keychain (not in plain preferences): the bearer token and the last `Me`.
final class SessionStore {
    private let keychain = Keychain(service: "co.peacehaven.hey.session")

    /// The bearer token, or nil when signed out.
    var token: String? {
        get { keychain.data("token").flatMap { String(data: $0, encoding: .utf8) } }
        set { if let v = newValue { keychain.set(Data(v.utf8), for: "token") } else { keychain.remove("token") } }
    }

    /// The last account seen (shown at once on start, refreshed from `/api/me`).
    var me: Me? {
        get { keychain.data("me").flatMap { try? Api.decoder.decode(Me.self, from: $0) } }
        set {
            if let v = newValue, let d = try? Api.encoder.encode(v) { keychain.set(d, for: "me") } else { keychain.remove("me") }
        }
    }

    /// Forgets token and account.
    func clear() { keychain.removeAll() }

    /// Night 2: the session can't be read yet (the phone hasn't been unlocked since it started) — not "signed out".
    var unavailable: Bool { keychain.read("token") == .unavailable }
}

/// Non-secret local settings (UserDefaults), one place for every key — the Android `prefs` keys.
enum PrefKey {
    static let server = "server"
    static let countryCode = "cc"
    static let pinnedChats = "pinned"
    static let mutedChats = "muted"
    /// 7.3 A: REMOVED as a setting. The view-once room check protects the SENDER, so the recipient has no switch
    /// for it; `AppModel.init` deletes any value an older build of Hey left behind. Never read this again.
    static let removedRoomCheck = "roomCheck"
    static let blockScreenshots = "blockScreenshots"
    static let notifyMode = "notifyMode"
    static let voiceMask = "voiceMask"
    static let flipHide = "flipHide"
    static let decoyUrl = "decoyUrl"
    static let cleared = "cleared"
    static let sosSeen = "sosSeen"
    static let sosHandled = "sosHandled"
    static let seenCalls = "seenCalls"

    /// Keys kept by an SOS wipe (the server address and country code; the PIN lives in the Keychain).
    static let survivesWipe: Set<String> = [server, countryCode, sosHandled, "hey.installed", "lock.biometrics", "lock.after"]
}

/// A chat locked to a place on this phone (FEATURES-5.1 §8). Never sent to the server.
struct PlaceLock: Codable, Hashable {
    var lat: Double
    var lon: Double
    var radiusM: Int

    /// True when (`lat`, `lon`) is inside the circle (haversine distance).
    func contains(lat: Double, lon: Double) -> Bool {
        let r = 6_371_000.0
        let dLat = (lat - self.lat) * .pi / 180
        let dLon = (lon - self.lon) * .pi / 180
        let a = sin(dLat / 2) * sin(dLat / 2) + cos(self.lat * .pi / 180) * cos(lat * .pi / 180) * sin(dLon / 2) * sin(dLon / 2)
        let d = 2 * r * atan2(sqrt(a), sqrt(1 - a))
        return d <= Double(radiusM)
    }
}

/// Place locks by chat key ("u:<id>" / "g:<id>"), in the Keychain (service `co.peacehaven.hey.places`).
final class PlaceLockStore {
    private let keychain = Keychain(service: "co.peacehaven.hey.places")

    /// Every lock.
    func all() -> [String: PlaceLock] {
        keychain.data("locks").flatMap { try? JSONDecoder().decode([String: PlaceLock].self, from: $0) } ?? [:]
    }

    /// Saves all locks (false if the Keychain refused).
    @discardableResult
    func save(_ locks: [String: PlaceLock]) -> Bool {
        guard let d = try? JSONEncoder().encode(locks) else { return false }
        return keychain.set(d, for: "locks")
    }

    /// Forgets every lock (SOS wipe).
    func wipe() { keychain.removeAll() }
}

/// One-shot location for place locks (when-in-use permission). Main actor.
@MainActor
final class Locator: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var waiters: [CheckedContinuation<CLLocation?, Never>] = []
    private var authWaiters: [CheckedContinuation<Void, Never>] = []

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
    }

    /// Permission was given (when in use or always).
    var allowed: Bool {
        let s = manager.authorizationStatus
        return s == .authorizedWhenInUse || s == .authorizedAlways
    }

    /// Asks for permission if it hasn't been asked yet; returns whether it's allowed now.
    func requestPermission() async -> Bool {
        if manager.authorizationStatus == .notDetermined {
            await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in
                authWaiters.append(c)
                manager.requestWhenInUseAuthorization()
            }
        }
        return allowed
    }

    /// The current position (a cached fix up to `maxAge` seconds old is fine), or nil when unknown / not allowed.
    func current(maxAge: TimeInterval = 60) async -> CLLocation? {
        guard allowed else { return nil }
        if let l = manager.location, -l.timestamp.timeIntervalSinceNow <= maxAge { return l }
        return await withCheckedContinuation { (c: CheckedContinuation<CLLocation?, Never>) in
            waiters.append(c)
            if waiters.count == 1 { manager.requestLocation() }
        }
    }

    private func finish(_ l: CLLocation?) {
        let w = waiters
        waiters = []
        w.forEach { $0.resume(returning: l) }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        let l = locations.last
        Task { @MainActor in self.finish(l) }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        Task { @MainActor in self.finish(nil) }
    }

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        Task { @MainActor in
            guard manager.authorizationStatus != .notDetermined else { return }
            let w = self.authWaiters
            self.authWaiters = []
            w.forEach { $0.resume() }
        }
    }
}

/**
 * Decrypted media on this phone (§2.2): `Caches/files/<attachment id>-<safe name>`, file protection "until first unlock",
 * never backed up (Caches is excluded from backups). View-once photos never come here (memory only).
 */
enum MediaStore {
    /// The folder decrypted files live in.
    static var directory: URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
        let dir = base.appendingPathComponent("files", isDirectory: true)
        if !FileManager.default.fileExists(atPath: dir.path) {
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true,
                                                     attributes: [.protectionKey: FileProtectionType.completeUntilFirstUserAuthentication])
        }
        return dir
    }

    private static let allowedInFileName = Set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._ -")

    /**
     * What every file of attachment `id` starts with. 8.0 bug fix: `remove(attachmentId:)` used to search for the RAW
     * id while `url` wrote the file under a sanitised one, so for any id that isn't plain alphanumeric (base64, a
     * prefix with a slash, a dot) nothing was ever deleted — the decrypted copy of a disappearing, deleted or cleared
     * message stayed on the phone. Both now ask this one function, so they cannot drift apart again.
     */
    static func filePrefix(attachmentId: String) -> String {
        String(attachmentId.map { allowedInFileName.contains($0) && $0 != " " ? $0 : "_" }) + "-"
    }

    /// Where attachment `id` named `name` is (or will be) kept. The name comes from inside the sealed message.
    static func url(attachmentId: String, name: String) -> URL {
        var safe = String(name.map { allowedInFileName.contains($0) ? $0 : "_" })
        if safe.trimmingCharacters(in: .whitespaces).isEmpty { safe = "file" }
        return directory.appendingPathComponent(filePrefix(attachmentId: attachmentId) + safe)
    }

    /// The cached bytes, if present and non-empty.
    static func read(attachmentId: String, name: String) -> Data? {
        guard let d = try? Data(contentsOf: url(attachmentId: attachmentId, name: name)), !d.isEmpty else { return nil }
        return d
    }

    /// Writes decrypted bytes (protected until first unlock).
    @discardableResult
    static func write(_ data: Data, attachmentId: String, name: String) -> URL? {
        let u = url(attachmentId: attachmentId, name: name)
        do {
            try data.write(to: u, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            return u
        } catch {
            return nil
        }
    }

    /// Deletes every decrypted copy of attachment `id` (whatever name the sealed message gave it).
    static func remove(attachmentId: String) {
        let fm = FileManager.default
        let prefix = filePrefix(attachmentId: attachmentId)
        guard let names = try? fm.contentsOfDirectory(atPath: directory.path) else { return }
        for n in names where n.hasPrefix(prefix) { try? fm.removeItem(at: directory.appendingPathComponent(n)) }
    }

    /// Deletes all decrypted media (SOS wipe, sign-in as someone else).
    static func wipe() {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
        try? FileManager.default.removeItem(at: base.appendingPathComponent("files", isDirectory: true))
        try? FileManager.default.removeItem(at: base.appendingPathComponent("voice", isDirectory: true))
    }
}
