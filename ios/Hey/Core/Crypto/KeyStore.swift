import Foundation

/// Where KeyStore keeps its two blobs. `Keychain` in the app; `MemorySecretStore` in unit tests.
protocol SecretStore: AnyObject {
    /// The stored bytes for `account`, or nil.
    func data(_ account: String) -> Data?
    /// Stores bytes for `account`; false if the store refused.
    @discardableResult func set(_ data: Data, for account: String) -> Bool
    /// Deletes one item.
    func remove(_ account: String)
    /// Deletes every item.
    func removeAll()
    /// Night 2: like `data`, but says when the store can't be read yet (`SecretRead.unavailable`).
    func read(_ account: String) -> SecretRead
}

extension SecretStore {
    /// Stores that are always readable (memory).
    func read(_ account: String) -> SecretRead { data(account).map { .value($0) } ?? .missing }
}

/// The Keychain as a `SecretStore`.
final class KeychainSecretStore: SecretStore {
    private let keychain: Keychain
    /// A store over the Keychain items of `service`.
    init(service: String) { keychain = Keychain(service: service) }
    func data(_ account: String) -> Data? { keychain.data(account) }
    func read(_ account: String) -> SecretRead { keychain.read(account) }
    @discardableResult func set(_ data: Data, for account: String) -> Bool { keychain.set(data, for: account) }
    func remove(_ account: String) { keychain.remove(account) }
    func removeAll() { keychain.removeAll() }
}

/// An in-memory `SecretStore` (tests, previews).
final class MemorySecretStore: SecretStore {
    private var items: [String: Data] = [:]
    private let lock = NSLock()
    init() {}
    func data(_ account: String) -> Data? { lock.lock(); defer { lock.unlock() }; return items[account] }
    @discardableResult func set(_ data: Data, for account: String) -> Bool { lock.lock(); items[account] = data; lock.unlock(); return true }
    func remove(_ account: String) { lock.lock(); items[account] = nil; lock.unlock() }
    func removeAll() { lock.lock(); items.removeAll(); lock.unlock() }
}

/// Milliseconds since 1970, like Android's `System.currentTimeMillis()`.
func nowMillis() -> Int64 { Int64((Date().timeIntervalSince1970 * 1000).rounded()) }

/**
 * What this phone keeps for end-to-end encryption (PROTOCOL.md §1), never sent anywhere — a port of Android's KeyStore:
 * - its device keys: `sign` (the account identity, Ed25519) and the current + previous signed prekey with their dates;
 * - the TOFU table: for every contact the account identity key first seen, whether the line was verified on this phone
 *   (scanned QR / invite QR), and when.
 *
 * Stored in the Keychain (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`, service `co.peacehaven.hey.keys`) as two
 * JSON items: `device` and `tofu`. The keys belong to one account: signing in with another account starts over.
 * Thread-safe (one lock); every call is synchronous and cheap (state is cached in memory after the first read).
 */
final class KeyStore: @unchecked Sendable {

    /// A contact's line as this phone sees it. `pk` = their account identity key (base64url).
    struct Line: Codable, Equatable {
        var pk: String
        var verified: Bool = false
        var firstSeen: Int64 = 0
        var verifiedAt: Int64 = 0
        /// True after their key changed, until the line is verified again (drives the alert pill).
        var reissued: Bool = false
        /// Earlier identity keys (newest first, max 3): their old messages still open after a re-issue.
        var previous: [String] = []
        /// Night 3 (SEC4, S3): when this phone saw each earlier key replaced (unix ms). A message that opens only with
        /// an earlier key is accepted only if it was sealed before that (`PreviousKeys`). Optional: older items lack it.
        var retiredAt: [String: Int64]? = nil
        /// Night 3 (SEC4, S4): a VERIFIED line whose key changed: nothing is sealed to it until "Accept new key" (or an
        /// in-person scan). Optional: older items lack it.
        var held: Bool? = nil

        /// S4: messages to this person are on hold.
        var isHeld: Bool { held == true }
    }

    /// What a fresh look at someone's key did to their line.
    /// Night 3 (SEC4): `unknown` = the table can't be read yet (before the first unlock): nothing was learnt, and
    /// nothing may be trusted — `E2ee.accept` then uses none of the bundle's devices (fails closed).
    enum Seen: Equatable { case first, same, changed, unknown }

    /**
     * Where an identity key came from, which decides whether it may seal a line on its own (§1.3).
     *
     * 8.0 bug fix: before this, ANY `hey://invite/<alias>/<pk>` could seal a line this phone had never seen —
     * including one tapped in a message, where the key is whatever the sender chose. The seal then claimed a key the
     * real contact does not hold until the first bundle fetch turned it into "re-issued".
     */
    enum KeyProof: Equatable {
        /// A QR read by this phone's camera, with the other person present: that IS the verification, so it may seal
        /// a line this phone has never seen before.
        case scannedInPerson
        /// A `hey://` link opened from somewhere else (a message, a browser, another app), or a typed code. Anyone can
        /// write one, so it never seals a line (night 2, N2-H3) — not even one whose key matches the held key.
        case openedLink
    }

    /// A new prekey waiting to be uploaded; `commitPrekey` makes it current once the server took it.
    struct PendingSpk {
        let id: Int
        let keys: KeyPair
        let sig: Bytes
    }

    /// Everything about this device's own keys (one Keychain item).
    private struct DeviceState: Codable {
        var owner: String
        var signPk: String
        var signSk: String
        var spkId: Int
        var spkPk: String
        var spkSk: String
        var spkAt: Int64
        var prevSpkId: Int = 0
        var prevSpkSk: String? = nil
        var prevSpkUntil: Int64 = 0
        var registered: String? = nil
    }

    /// Rotate the signed prekey at most once per 7 days (§4.3).
    static let rotateMs: Int64 = 7 * 24 * 3600 * 1000
    /// Keep the previous prekey 14 days so late envelopes still open (§4.3).
    static let keepPreviousMs: Int64 = 14 * 24 * 3600 * 1000

    private static let deviceAccount = "device"
    private static let tofuAccount = "tofu"
    /// 8.1: the view-once photos this phone has opened (see `viewOnceOpened`).
    private static let viewOnceAccount = "viewonce-opened"
    /// Night 2: `contextSince` (device id → unix ms).
    private static let contextAccount = "context-since"
    /// Night 3 (SEC4): S5 removed devices, S10 member sets last shown, prekey ids seen (one item).
    private static let distrustAccount = "server-distrust"
    /// 8.1: how many opened view-once ids are kept (the newest; ids only grow). Thousands of view-once photos to one
    /// person on one phone is far past real use, and it keeps the Keychain item small.
    static let defaultViewOnceLimit = 5000

    private let store: SecretStore
    private let lock = NSLock()
    /// Night 2: Keychain writes, in order, off the caller's thread (`persist`).
    private let persistQueue = DispatchQueue(label: "co.peacehaven.hey.keys.persist")
    private var device: DeviceState?
    private var tofu: [String: Line] = [:]
    private var viewOnce: Set<Int> = []
    /// Night 2: per sending device, the earliest sealed `sent_at` at which it sealed a chat context (`ChatContext.judge`).
    private var contextSince: [String: Int64] = [:]
    /// Night 3 (SEC4): see `Distrust`.
    private struct Distrust: Codable {
        /// S5: `RevokedDevices.entry` of every device this account removed.
        var revoked: Set<String> = []
        /// S10: group id → the member ids this phone last showed.
        var shownMembers: [String: Set<String>] = [:]
        /// SEC2 prekey rollback: `PrekeyRollback.key` → highest spk id seen.
        var prekeys: [String: Int] = [:]
    }
    private var distrust = Distrust()
    /// See `defaultViewOnceLimit`; smaller in tests.
    let viewOnceLimit: Int
    private var loaded = false
    private var idxCache: KeyPair?

    /// A key store over `store` (the Keychain by default).
    init(store: SecretStore = KeychainSecretStore(service: "co.peacehaven.hey.keys"),
         viewOnceLimit: Int = KeyStore.defaultViewOnceLimit) {
        self.store = store
        self.viewOnceLimit = viewOnceLimit
    }

    // ---- persistence ----

    /**
     * Reads the three items once. Night 2: not while the Keychain can't be read yet (before the first unlock after a
     * restart) — that used to be cached as "no keys", for the life of the process, and `ensureKeys` then made NEW
     * identity keys over the real ones. Until a read succeeds nothing is cached, and `ensureKeys` refuses.
     */
    private func loadLocked() {
        if loaded { return }
        let d = store.read(Self.deviceAccount), t = store.read(Self.tofuAccount), v = store.read(Self.viewOnceAccount)
        let cx = store.read(Self.contextAccount), ds = store.read(Self.distrustAccount)
        if d == .unavailable || t == .unavailable || v == .unavailable || cx == .unavailable || ds == .unavailable { return }
        loaded = true
        if let d = d.data { device = try? JSONDecoder().decode(DeviceState.self, from: d) }
        if let t = t.data { tofu = (try? JSONDecoder().decode([String: Line].self, from: t)) ?? [:] }
        if let v = v.data { viewOnce = Set((try? JSONDecoder().decode([Int].self, from: v)) ?? []) }
        if let cx = cx.data { contextSince = (try? JSONDecoder().decode([String: Int64].self, from: cx)) ?? [:] }
        if let ds = ds.data { distrust = (try? JSONDecoder().decode(Distrust.self, from: ds)) ?? Distrust() }
    }

    private func saveDistrustLocked() { persist(Self.distrustAccount, try? JSONEncoder().encode(distrust)) }

    // ---- Night 3 (SEC4): what the server can't be trusted with ----

    /// S5: remembers that this account removed device `deviceId` with key `signPk` (base64url).
    func recordRevoked(deviceId: String, signPk: String?) {
        locked {
            guard loaded, distrust.revoked.insert(RevokedDevices.entry(deviceId: deviceId, signPk: signPk)).inserted else { return }
            if distrust.revoked.count > 500 { distrust.revoked = Set(distrust.revoked.sorted().suffix(500)) }
            saveDistrustLocked()
        }
    }

    /// S5: every removed (device, key).
    func revokedDevices() -> Set<String> { locked { distrust.revoked } }

    /// S10: the members this phone last showed for `groupId` (nil = never).
    func shownMembers(_ groupId: String) -> Set<String>? { locked { distrust.shownMembers[groupId] } }

    /// S10: records what is shown now.
    func recordShownMembers(_ groupId: String, _ members: Set<String>) {
        locked {
            guard loaded, distrust.shownMembers[groupId] != members else { return }
            distrust.shownMembers[groupId] = members
            saveDistrustLocked()
        }
    }

    /// Prekey rollback: true if `spkId` is not lower than the highest seen for this device key (then it is recorded).
    func acceptPrekey(deviceId: String, signPk: String, spkId: Int) -> Bool {
        locked { () -> Bool in
            guard loaded else { return true }
            let k = PrekeyRollback.key(deviceId: deviceId, signPkB64: signPk)
            let known = distrust.prekeys[k]
            guard PrekeyRollback.accepts(highestSeen: known, offered: spkId) else { return false }
            if known != spkId {
                distrust.prekeys[k] = spkId
                if distrust.prekeys.count > 5000, let any = distrust.prekeys.keys.first { distrust.prekeys[any] = nil }
                saveDistrustLocked()
            }
            return true
        }
    }

    /// S4: "Accept new key" — messages to `userId` are sealed to the new key from now on (the line stays unsealed).
    func acceptNewKey(userId: String) {
        locked {
            guard loaded, var line = tofu[userId], line.isHeld else { return }
            line.held = nil
            tofu[userId] = line
            saveTofuLocked()
        }
    }

    /// Night 2: the earliest sealed time device `device` was seen sealing a chat context, or nil.
    func contextSince(device: String) -> Int64? { locked { contextSince[device] } }

    /// Night 2: remembers it — only when it is the first time for that device or EARLIER than the time kept (it is the
    /// earliest). Kept in the Keychain with the keys, at most 2,000 devices. Written in the background (`persist`):
    /// this runs on the main actor for incoming messages, and a Keychain call that stalls (securityd) must never
    /// block the main thread.
    func setContextSince(device: String, sentAt: Int64) {
        locked {
            guard loaded else { return } // Night 3: see `observe`
            if let known = contextSince[device], known <= sentAt { return }
            contextSince[device] = sentAt
            if contextSince.count > 2000, let oldest = contextSince.min(by: { $0.value < $1.value })?.key { contextSince[oldest] = nil }
            persist(Self.contextAccount, try? JSONEncoder().encode(contextSince))
        }
    }

    /**
     * Night 2 (CI stall: the main thread blocked while securityd was slow): Keychain writes happen on one serial
     * queue, in order, outside the lock — so a slow write blocks neither the caller nor anyone waiting for the lock.
     * `durable`: the caller waits until it (and every write queued before it) is done — for the device keys and the
     * opened-view-once record, which must be on disk before anything acts on them. Called with the lock held.
     */
    private func persist(_ account: String, _ data: Data?, durable: Bool = false) {
        let store = self.store
        let write = {
            if let data { store.set(data, for: account) } else { store.remove(account) }
        }
        if durable { persistQueue.sync(execute: write) } else { persistQueue.async(execute: write) }
    }

    /// Waits until every queued Keychain write is done (tests; and before a wipe).
    func flush() { persistQueue.sync {} }

    /// Night 2: the Keychain can't be read yet (the phone hasn't been unlocked since it started).
    var unavailable: Bool { locked { !loaded } }

    private func saveViewOnceLocked() {
        if let v = try? JSONEncoder().encode(viewOnce.sorted()) { persist(Self.viewOnceAccount, v, durable: true) }
    }

    private func saveDeviceLocked() {
        persist(Self.deviceAccount, device.flatMap { try? JSONEncoder().encode($0) }, durable: true)
    }

    private func saveTofuLocked() {
        if let t = try? JSONEncoder().encode(tofu) { persist(Self.tofuAccount, t) } // Night 2: in the background
    }

    private func locked<T>(_ body: () throws -> T) rethrows -> T {
        lock.lock()
        defer { lock.unlock() }
        loadLocked()
        return try body()
    }

    // ---- device keys ----

    /// The account these keys belong to (its user id = the phone's device id, §4.1).
    var owner: String? { locked { device?.owner } }

    /// This phone's identity key pair, or nil before `ensureKeys`.
    func identity() -> KeyPair? {
        locked { () -> KeyPair? in
            guard let d = device, let pk = HeyCrypto.unb64(d.signPk), let sk = HeyCrypto.unb64(d.signSk),
                  pk.count == 32, sk.count == 64 else { return nil }
            return KeyPair(pk: pk, sk: sk)
        }
    }

    /// X25519 identity derived from `identity()` (§1.1), cached.
    func idx() -> KeyPair? {
        if let c = locked({ idxCache }) { return c }
        guard let sign = identity(), let k = try? HeyCrypto.idxFromSign(sign) else { return nil }
        // Night 3 (SEC4): cached only if the identity is still the one it was derived from — `ensureKeys` / `wipe` on
        // another thread in between used to leave the OLD account's X25519 key cached for the new one.
        locked { if device?.signPk == HeyCrypto.b64(sign.pk) { idxCache = k } }
        return k
    }

    /**
     * Makes sure this phone holds keys for `userId`: new keys on first use or for a different account (that wipes the
     * old account's keys and TOFU table). Returns true when new keys were made (the phone must register them).
     */
    @discardableResult
    func ensureKeys(userId: String, now: Int64 = nowMillis()) throws -> Bool {
        try locked { () throws -> Bool in
            // Night 2: never make keys over ones that are only unreadable for now.
            guard loaded else { throw ApiError("Unlock your phone, then open Hey again.") }
            if let d = device, d.owner == userId, d.spkId > 0,
               let pk = HeyCrypto.unb64(d.signPk), pk.count == 32 { return false }
            let sign = try HeyCrypto.signKeypair()
            let spk = try HeyCrypto.boxKeypair()
            // 8.1: the opened-view-once record belongs to the account, like the TOFU table — but new keys for the SAME
            // account (a repair) keep it, or rebuilding the keys would reset it.
            if device?.owner != userId {
                viewOnce = []
                saveViewOnceLocked()
            }
            device = DeviceState(owner: userId, signPk: HeyCrypto.b64(sign.pk), signSk: HeyCrypto.b64(sign.sk),
                                 spkId: 1, spkPk: HeyCrypto.b64(spk.pk), spkSk: HeyCrypto.b64(spk.sk), spkAt: now)
            tofu = [:]
            contextSince = [:] // Night 2: goes with the TOFU table
            persist(Self.contextAccount, nil)
            distrust = Distrust() // Night 3: likewise
            persist(Self.distrustAccount, nil)
            idxCache = nil
            saveDeviceLocked()
            saveTofuLocked()
            return true
        }
    }

    /// The server accepted these keys for `userId` (POST /api/keys/device).
    func markRegistered(userId: String) {
        locked {
            guard var d = device else { return }
            d.registered = "\(userId)|\(d.signPk)"
            device = d
            saveDeviceLocked()
        }
    }

    /// True once the server has this phone's current identity key.
    func isRegistered(userId: String) -> Bool {
        locked { device.map { $0.registered == "\(userId)|\($0.signPk)" } ?? false }
    }

    /// The current signed prekey id (0 = none).
    func currentSpkId() -> Int { locked { device?.spkId ?? 0 } }

    /// The current signed prekey's public half.
    func currentSpkPk() -> Bytes? { locked { HeyCrypto.unb64(device?.spkPk) } }

    /// `spk_sig` for the current prekey (made on demand from the stored keys).
    func currentSpkSig() -> Bytes? {
        guard let sign = identity(), let pk = currentSpkPk() else { return nil }
        return try? HeyCrypto.spkSignature(signSk: sign.sk, spkId: currentSpkId(), spkPk: pk)
    }

    /**
     * The secret half of prekey `id`: the current one, or the previous one for 14 days after it was replaced (§4.3).
     * Nil for anything older: those envelopes can't be opened any more.
     */
    func spkSk(id: Int, now: Int64 = nowMillis()) -> Bytes? {
        locked { () -> Bytes? in
            guard let d = device else { return nil }
            if id == d.spkId { return HeyCrypto.unb64(d.spkSk) }
            if id == d.prevSpkId, now < d.prevSpkUntil { return HeyCrypto.unb64(d.prevSpkSk) }
            return nil
        }
    }

    /// Due at most once per 7 days (§4.3).
    func prekeyDue(now: Int64 = nowMillis()) -> Bool {
        locked { () -> Bool in guard let d = device else { return false }; return now - d.spkAt >= Self.rotateMs }
    }

    /// A fresh prekey (id = current + 1) signed with the identity key; not stored until `commitPrekey`.
    func newPrekey() -> PendingSpk? {
        guard let sign = identity() else { return nil }
        let id = currentSpkId() + 1
        guard let kp = try? HeyCrypto.boxKeypair(),
              let sig = try? HeyCrypto.spkSignature(signSk: sign.sk, spkId: id, spkPk: kp.pk) else { return nil }
        return PendingSpk(id: id, keys: kp, sig: sig)
    }

    /// The server took `p`: it becomes current, the old one is kept 14 days.
    func commitPrekey(_ p: PendingSpk, now: Int64 = nowMillis()) {
        locked {
            guard var d = device else { return }
            d.prevSpkId = d.spkId
            d.prevSpkSk = d.spkSk
            d.prevSpkUntil = now + Self.keepPreviousMs
            d.spkId = p.id
            d.spkPk = HeyCrypto.b64(p.keys.pk)
            d.spkSk = HeyCrypto.b64(p.keys.sk)
            d.spkAt = now
            device = d
            saveDeviceLocked()
        }
    }

    // ---- TOFU (§1.3) ----

    /// The line this phone holds for `userId`, or nil.
    func line(_ userId: String) -> Line? { locked { tofu[userId] } }

    /// All lines this phone knows (user id → line).
    func lines() -> [String: Line] { locked { tofu } }

    /**
     * The server says `userId`'s identity key is `pk`. First time: remembered. Same: nothing. Different: the new key is
     * used from now on, the seal drops and the line is marked re-issued until it is verified again.
     */
    @discardableResult
    func observe(userId: String, pk: String, now: Int64 = nowMillis()) -> Seen {
        locked { () -> Seen in
            // Night 3 (SEC4): nothing is learnt or written while the Keychain can't be read yet (before the first unlock
            // after a restart). The table in memory is empty then, so every contact looked "first seen" — a changed
            // key went unflagged — and the write that followed could replace the real table (or the context times)
            // with that near-empty one the moment the Keychain opened.
            // Night 3 (SEC2 review): `.unknown`, not `.same` — fail closed (E2ee.accept trusts no device then).
            guard loaded else { return .unknown }
            guard let known = tofu[userId] else {
                tofu[userId] = Line(pk: pk, firstSeen: now)
                saveTofuLocked()
                return .first
            }
            if known.pk == pk { return .same }
            // Night 3 (SEC4, S3/S4): earlier keys with the time they were retired (never the new key itself), and a
            // verified line is held.
            let after = KeyChange.previousAfter(oldPk: known.pk, oldPrevious: known.previous, oldRetiredAt: known.retiredAt ?? [:],
                                                oldFirstSeen: known.firstSeen, newPk: pk, now: now)
            var line = Line(pk: pk, firstSeen: now, reissued: true, previous: after.previous)
            line.retiredAt = after.retiredAt
            line.held = KeyHold.heldAfterChange(wasVerified: known.verified, wasHeld: known.isHeld) ? true : nil
            tofu[userId] = line
            saveTofuLocked()
            return .changed
        }
    }

    /**
     * The key in a scanned verify QR (or invite QR) is `pk`: if it is the key this phone holds, the line is sealed.
     * `proof` says where the key came from: only a camera scan in person seals (night 2, N2-H3); an opened link or a
     * typed code never does (`KeyProof`). False = nothing changed, and the caller says so.
     */
    @discardableResult
    func markVerified(userId: String, pk: String, proof: KeyProof, now: Int64 = nowMillis()) -> Bool {
        locked { () -> Bool in
            // Night 2 (SECURITY-AUDIT N2-H3): only the camera seals. An opened link or a typed code used to be allowed
            // to "confirm" the key this phone holds — but that key is exactly what a seal checks, and a server in the
            // middle can write the link with its own key, so the seal would vouch for the interception.
            if proof == .openedLink { return false }
            guard loaded else { return false } // Night 3: see `observe`
            let known = tofu[userId]
            if let known, known.pk != pk { return false }
            var line = known ?? Line(pk: pk, firstSeen: now)
            line.verified = true
            line.verifiedAt = now
            line.reissued = false
            // Night 3 (SEC4, S3/S4): checked in person — earlier keys are forgotten (a key the server slipped in once
            // can't keep writing as them), and any hold is lifted.
            line.previous = []
            line.retiredAt = nil
            line.held = nil
            tofu[userId] = line
            saveTofuLocked()
            return true
        }
    }

    /// Forget the alert without verifying (the person dismissed the pill). The seal stays off.
    func clearReissued(userId: String) {
        locked {
            guard loaded, var known = tofu[userId], known.reissued else { return }
            known.reissued = false
            tofu[userId] = known
            saveTofuLocked()
        }
    }

    /**
     * Emergency wipe (FEATURES-5.1 §5): forgets this phone's keys, prekeys and the whole TOFU table, in memory and in
     * the Keychain. The next sign-in makes new keys (contacts then see "re-issued").
     */
    func wipe() {
        locked {
            device = nil
            tofu = [:]
            viewOnce = []
            contextSince = [:]
            distrust = Distrust()
            idxCache = nil
            let store = self.store
            persistQueue.sync { store.removeAll() } // after every write queued before it
        }
    }

    // ---- 8.1: view-once photos opened on this phone ----

    /**
     * The phone's own record of the view-once photos it has opened, so that a server which resets `opened` (or keeps
     * the file it was told to delete) cannot show one twice here. SECURITY-AUDIT.md B1 follow-up: the server is not
     * trusted with this.
     *
     * Per account, and it lives and dies with the account's KEYS, in the same Keychain service: wiped by `wipe()`
     * (Settings ▸ wipe, emergency wipe) and replaced when another account's keys are made (`ensureKeys`). It is
     * deliberately NOT cleared by signing out — the keys aren't either, and clearing it would let "sign out, sign back
     * in" undo it on the very phone it protects. It holds message ids only, never content.
     */
    func viewOnceOpened(_ messageId: Int) -> Bool {
        locked { device != nil && viewOnce.contains(messageId) }
    }

    /// Records that this phone opened view-once message `messageId`. Nothing is recorded before there are keys.
    func markViewOnceOpened(_ messageId: Int) {
        locked {
            guard device != nil, viewOnce.insert(messageId).inserted else { return }
            if viewOnce.count > viewOnceLimit {
                viewOnce = Set(viewOnce.sorted().suffix(viewOnceLimit))
            }
            saveViewOnceLocked()
        }
    }

    // ---- fresh install ----

    /**
     * Keychain items survive deleting the app; UserDefaults do not. On the first launch after an install, everything Hey
     * ever put in the Keychain is erased, so deleting Hey really deletes its keys (as uninstalling does on Android).
     *
     * Night 2: not while `protectedDataAvailable` is false. Before the first unlock after a restart (a VoIP push can
     * start Hey then) the preferences file can't be read, every `bool(forKey:)` answers false, and the marker looks
     * missing on a phone that has had Hey for years — that launch must not erase the identity keys, nor write the
     * marker into preferences it can't read. The next launch that can read them decides.
     */
    static func wipeIfFreshInstall(defaults: UserDefaults = .standard, services: [String], protectedDataAvailable: Bool = true,
                                   removeAll: (String) -> Void = { Keychain(service: $0).removeAll() }) {
        let marker = "hey.installed"
        guard protectedDataAvailable, !defaults.bool(forKey: marker) else { return }
        for s in services { removeAll(s) }
        defaults.set(true, forKey: marker)
    }
}
