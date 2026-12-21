import Foundation
import CoreLocation
import UIKit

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
 * Decrypted media on this phone (§2.2): `Caches/files/<attachment id>-<safe name>`, never backed up (Caches is excluded
 * from backups). View-once photos never come here (memory only).
 *
 * Night 3 (SEC4): file protection "complete unless open" (it was "until first unlock"). A phone taken while it is on
 * but locked — the usual theft, and the state forensic extraction tools work in — no longer gives up every photo,
 * video, voice note and file anyone sent: those keys are dropped about 10 s after the screen locks. A file being
 * written or played when the phone locks keeps working (that is the "unless open"), and one received while locked can
 * still be written; reading it again waits for the unlock (Hey downloads it again if it must).
 * Also: a disappearing message's file is deleted at its expiry even when Hey is closed then (`noteExpiry`,
 * `sweepExpired`) — before, it stayed here for good once the message had gone from the server.
 */
enum MediaStore {
    /// The protection every decrypted file gets.
    static let protection: FileProtectionType = .completeUnlessOpen

    /// Where the folder lives (`Caches`, or a test folder).
    static var root: URL = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]

    /// The folder decrypted files live in.
    static var directory: URL {
        let dir = root.appendingPathComponent("files", isDirectory: true)
        if !FileManager.default.fileExists(atPath: dir.path) {
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true,
                                                     attributes: [.protectionKey: protection])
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

    /// The cached bytes, if present and non-empty (and not past a recorded expiry).
    static func read(attachmentId: String, name: String, now: Date = Date()) -> Data? {
        if let e = expiry(attachmentId: attachmentId), e <= now { remove(attachmentId: attachmentId); return nil }
        guard let d = try? Data(contentsOf: url(attachmentId: attachmentId, name: name)), !d.isEmpty else { return nil }
        return d
    }

    /// Writes decrypted bytes ("complete unless open"). `expiresAt`: a disappearing message's expiry (`noteExpiry`).
    @discardableResult
    static func write(_ data: Data, attachmentId: String, name: String, expiresAt: Date? = nil) -> URL? {
        let u = url(attachmentId: attachmentId, name: name)
        do {
            try data.write(to: u, options: [.atomic, .completeFileProtectionUnlessOpen])
            noteExpiry(attachmentId: attachmentId, at: expiresAt)
            return u
        } catch {
            return nil
        }
    }

    /// Deletes every decrypted copy of attachment `id` (whatever name the sealed message gave it).
    static func remove(attachmentId: String) {
        let fm = FileManager.default
        let prefix = filePrefix(attachmentId: attachmentId)
        if let names = try? fm.contentsOfDirectory(atPath: directory.path) {
            for n in names where n.hasPrefix(prefix) { try? fm.removeItem(at: directory.appendingPathComponent(n)) }
        }
        updateIndex { $0[prefix] = nil }
    }

    /// Deletes all decrypted media (SOS wipe, sign-in as someone else), and Hey's own temporary copies.
    static func wipe() {
        indexLock.lock()
        try? FileManager.default.removeItem(at: root.appendingPathComponent("files", isDirectory: true))
        try? FileManager.default.removeItem(at: root.appendingPathComponent("voice", isDirectory: true))
        indexCache = nil
        indexLock.unlock()
        sweepTemporary()
    }

    // ---- Night 3 (SEC4): expiry of disappearing messages' files ----

    /// The index: file prefix → expiry (seconds since 1970). In the folder itself, so a wipe takes it too. It holds
    /// file ids and times only (no content), so it is protected "until first unlock": readable while a call runs with
    /// the screen locked, when a received file may be written.
    private static var indexURL: URL { directory.appendingPathComponent(".expiry.json") }
    private static let indexLock = NSLock()
    private static var indexCache: [String: Double]?

    /// The index, or nil when it exists but can't be read now (then nothing is changed: an empty index written over
    /// it would forget every expiry).
    private static func loadIndexLocked() -> [String: Double]? {
        if let c = indexCache { return c }
        let u = indexURL
        guard FileManager.default.fileExists(atPath: u.path) else { indexCache = [:]; return [:] }
        guard let d = try? Data(contentsOf: u) else { return nil }
        let index = (try? JSONDecoder().decode([String: Double].self, from: d)) ?? [:]
        indexCache = index
        return index
    }

    private static func saveIndexLocked(_ index: [String: Double]) {
        indexCache = index
        if index.isEmpty { try? FileManager.default.removeItem(at: indexURL); return }
        if let d = try? JSONEncoder().encode(index) {
            try? d.write(to: indexURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        }
    }

    private static func updateIndex(_ change: (inout [String: Double]) -> Void) {
        indexLock.lock()
        defer { indexLock.unlock() }
        guard var index = loadIndexLocked() else { return }
        let before = index
        change(&index)
        if index != before { saveIndexLocked(index) }
    }

    /// The recorded expiry of attachment `id`'s copy, or nil.
    static func expiry(attachmentId: String) -> Date? {
        indexLock.lock()
        defer { indexLock.unlock() }
        return loadIndexLocked()?[filePrefix(attachmentId: attachmentId)].map { Date(timeIntervalSince1970: $0) }
    }

    /// Remembers that attachment `id`'s copy must be gone at `at` (the earliest time given wins). Nil: nothing.
    static func noteExpiry(attachmentId: String, at: Date?) {
        guard let at else { return }
        let key = filePrefix(attachmentId: attachmentId)
        updateIndex { index in
            let t = at.timeIntervalSince1970
            if let known = index[key], known <= t { return }
            index[key] = t
        }
    }

    /// Deletes every copy whose expiry has passed. Run when Hey starts and comes back to the foreground.
    static func sweepExpired(now: Date = Date()) {
        let fm = FileManager.default
        indexLock.lock()
        defer { indexLock.unlock() }
        guard var index = loadIndexLocked() else { return }
        let due = index.filter { $0.value <= now.timeIntervalSince1970 }.map(\.key)
        guard !due.isEmpty else { return }
        for n in (try? fm.contentsOfDirectory(atPath: directory.path)) ?? [] where due.contains(where: { n.hasPrefix($0) }) {
            try? fm.removeItem(at: directory.appendingPathComponent(n))
        }
        for k in due { index[k] = nil }
        saveIndexLocked(index)
    }

    /// Night 3: start-up chores — expired files out, older copies (written "until first unlock") moved to `protection`,
    /// and temporary copies a crash left behind deleted.
    static func housekeeping(now: Date = Date()) {
        sweepExpired(now: now)
        let fm = FileManager.default
        let dir = directory
        try? fm.setAttributes([.protectionKey: protection], ofItemAtPath: dir.path)
        for n in (try? fm.contentsOfDirectory(atPath: dir.path)) ?? [] {
            let path = dir.appendingPathComponent(n).path
            let current = (try? fm.attributesOfItem(atPath: path))?[.protectionKey] as? FileProtectionType
            if current?.rawValue != protection.rawValue {
                try? fm.setAttributes([.protectionKey: protection], ofItemAtPath: path)
            }
        }
        sweepTemporary()
    }

    /**
     * Hey's own temporary copies in `tmp`: `hey-<UUID>.<ext>` (voice recordings) and `hey-cam-`, `hey-pick-`,
     * `hey-video-`, `hey-play-` + UUID (camera, picked files, video exports, playable copies of decrypted videos).
     * Matched exactly, so nothing else in the folder is touched.
     */
    static func isTemporaryCopy(_ name: String) -> Bool {
        name.range(of: "^hey-(cam-|pick-|video-|play-)?[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\\.[A-Za-z0-9]{1,8}$",
                   options: .regularExpression) != nil
    }
    /// Where they are (tests replace it).
    static var temporaryDirectory: URL = FileManager.default.temporaryDirectory

    /// Deletes them. Only at start-up and in a wipe: nothing of Hey's is using one then.
    static func sweepTemporary() {
        let fm = FileManager.default
        for n in (try? fm.contentsOfDirectory(atPath: temporaryDirectory.path)) ?? [] where isTemporaryCopy(n) {
            try? fm.removeItem(at: temporaryDirectory.appendingPathComponent(n))
        }
    }
}

/**
 * Night 3 (SEC4): what Hey puts on the clipboard. `UIPasteboard.general.string = …` (how "Copy" worked) left a copied
 * message on the clipboard indefinitely and — through Universal Clipboard — on the person's Mac and iPad too, where
 * any app could read it later. Now: this phone only (`localOnly`), gone after `lifetime`, and taken back by a wipe or a
 * sign-out if it is still the item Hey put there.
 */
enum SecureClipboard {
    /// How long a copied message or link stays on the clipboard.
    static let lifetime: TimeInterval = 300
    /// The plain-text type (`UTType.plainText`).
    static let plainTextType = "public.utf8-plain-text"
    private static var ownChangeCount: Int?

    /// The `setItems` options for a copy made at `now` (tests read them).
    static func options(now: Date = Date()) -> [UIPasteboard.OptionsKey: Any] {
        [.localOnly: true, .expirationDate: now.addingTimeInterval(lifetime)]
    }

    /// Copies `text` (this phone only, for `lifetime`).
    static func copy(_ text: String, pasteboard: UIPasteboard = .general) {
        pasteboard.setItems([[plainTextType: text]], options: options())
        ownChangeCount = pasteboard.changeCount
    }

    /// Clears the clipboard if what is on it is still Hey's last copy (sign-out, emergency wipe).
    static func clearIfOurs(pasteboard: UIPasteboard = .general) {
        guard let own = ownChangeCount, pasteboard.changeCount == own else { return }
        pasteboard.setItems([], options: [:])
        ownChangeCount = nil
    }
}
