import Foundation

/// A message after this device tried to open it.
enum Opened: Equatable {
    /// Opened: the plaintext the sender wrote (§2.1).
    case ok(Plain)
    /// The server holds no envelope for this device (sent before it was set up, deleted, opened view-once).
    case noEnvelope
    /// There is an envelope but it doesn't open (wrong keys, prekey gone, tampered): "Couldn't open this message".
    case failed

    /// The plaintext when opened.
    var plain: Plain? { if case .ok(let p) = self { return p }; return nil }
}

/**
 * Night 2 (§2.1, SECURITY-AUDIT N2-M3): the chat a message was SEALED for, against the chat the server filed it under.
 * The envelope binds sender and recipient devices but not the conversation, so a server could move Alice's group
 * message into her 1:1 chat with Bob (or between chats) and it opened cleanly. Senders seal `to` (1:1: the recipient's
 * user id) or `g` (the group id).
 * Night 3 (SEC4, SEC2 S6 — PROTOCOL.md §2.1, the same words as Android): the context is REQUIRED. A message opens only
 * if its sealed plaintext has exactly the field for the chat the server filed it under — 1:1: `to == recipient_id` and
 * no `g`; group: `g == group_id` and no `to`. Neither field, both fields, or a mismatch → "Couldn't open", for every
 * sender, every device and every `sent_at`. (Context-less messages could still be moved between chats; before launch
 * there are no real ones to keep.)
 */
enum ChatContext: Equatable {
    /// A 1:1 message the server says went to `recipientId`.
    case direct(recipientId: String)
    /// A message the server filed in group `groupId`.
    case group(String)

    /// True only when the sealed context is exactly this chat.
    static func agrees(_ p: Plain, with filed: ChatContext) -> Bool {
        switch filed {
        case .direct(let recipient):
            return p.g == nil && p.to != nil && p.to == recipient
        case .group(let gid):
            return p.to == nil && p.g != nil && p.g == gid
        }
    }

    /// `plain` with this context sealed in (sending).
    func sealed(into plain: Plain) -> Plain {
        var p = plain
        switch self {
        case .direct(let recipient): p.to = recipient; p.g = nil
        case .group(let gid): p.g = gid; p.to = nil
        }
        return p
    }
}

/// A bundle whose devices all passed `HeyCrypto.checkBundleDevice`. `identityPk` is nil until their phone registers.
struct VerifiedBundle: Equatable {
    let userId: String
    let identityPk: Bytes?
    let devices: [DeviceKeys]
}

/// Bundles fetched from the server, kept in memory for a few minutes; invalidated on "Missing a device" and key events.
final class BundleCache: @unchecked Sendable {
    private struct Entry { let value: VerifiedBundle; let at: Date }
    private var map: [String: Entry] = [:]
    private let lock = NSLock()
    private let ttl: TimeInterval

    /// A cache whose entries are fresh for `ttl` seconds (5 minutes, like Android).
    init(ttl: TimeInterval = 300) { self.ttl = ttl }

    /// A fresh entry, or nil.
    func get(_ userId: String, now: Date = Date()) -> VerifiedBundle? {
        lock.lock(); defer { lock.unlock() }
        guard let e = map[userId], now.timeIntervalSince(e.at) < ttl else { return nil }
        return e.value
    }

    /// The last bundle seen for `userId`, however old (to look up a sender device while offline).
    func stale(_ userId: String) -> VerifiedBundle? {
        lock.lock(); defer { lock.unlock() }
        return map[userId]?.value
    }

    /// Stores a bundle.
    func put(_ b: VerifiedBundle, now: Date = Date()) {
        lock.lock(); map[b.userId] = Entry(value: b, at: now); lock.unlock()
    }

    /// Drops one user's bundle, or all of them.
    func invalidate(_ userId: String? = nil) {
        lock.lock()
        if let userId { map[userId] = nil } else { map.removeAll() }
        lock.unlock()
    }
}

/**
 * End-to-end encryption for this phone (PROTOCOL.md §1–§5), on top of `HeyCrypto` (maths), `KeyStore` (secrets) and
 * `Api` (transport). A port of Android's crypto/E2ee.kt plus the E2EE parts of HeyViewModel:
 * - `ensureDevice`: keys exist for the signed-in account and the server has them (§4.1, the token is replaced), prekey
 *   rotation (§4.3);
 * - bundles: fetched, every cert + prekey signature checked, my own devices against MY key, TOFU kept (§1.3, §5.1);
 * - `sendDirect` / `sendGroup`: seal one envelope per certified device of the recipient(s) and of me, send, and on
 *   400 "Missing a device" refetch and resend once (§5.2, §3);
 * - `open`: decrypt the envelope addressed to this device (§2);
 * - files: encrypt once + upload, download + hash check + decrypt (§2.2);
 * - linking: certify a scanned web device (§4.2).
 * An actor: crypto and network run off the main thread; AppModel awaits the results.
 */
actor E2ee {
    /// This phone's secrets.
    nonisolated let keys: KeyStore
    /// The server.
    nonisolated let api: Api
    /// Checked bundles, 5-minute cache.
    nonisolated let bundles = BundleCache()

    /// Called (on any thread) when a contact's identity key is seen for the first time or changed (`.changed` = re-issued).
    private let onLineSeen: @Sendable (String, KeyStore.Seen) -> Void

    private var deviceTask: Task<Bool, Error>?
    private var deviceReadyFor: String?

    /// Error code used for "{Name} hasn't opened the new Hey yet" (no certified device).
    static let noDevicesCode = -2

    /// The E2EE layer for `keys` over `api`; `onLineSeen` drives the "re-issued" alert and seal refresh.
    init(keys: KeyStore, api: Api, onLineSeen: @escaping @Sendable (String, KeyStore.Seen) -> Void) {
        self.keys = keys
        self.api = api
        self.onLineSeen = onLineSeen
    }

    /// This phone's device id: the account's user id (§4.1). Nil before keys exist.
    nonisolated var deviceId: String? { keys.owner }

    // MARK: - device registration (§4.1, §4.3)

    /// Forget that the device was checked (sign-out, SOS wipe, account change).
    func reset() {
        deviceTask?.cancel()
        deviceTask = nil
        deviceReadyFor = nil
        bundles.invalidate()
    }

    /**
     * Makes sure this phone has keys for `userId` and the server has them: registers when it doesn't (`POST
     * /api/keys/device`; the new token is put into `api.token`), and rotates the prekey when it is a week old.
     * Returns true when the token changed (the caller must persist it and reopen the live connection — sockets are
     * per device). Runs once per app start; concurrent callers share one run.
     */
    @discardableResult
    func ensureDevice(userId: String, deviceName: String) async throws -> Bool {
        if deviceReadyFor == userId, keys.owner == userId { return false }
        if let running = deviceTask { return try await running.value }
        let task = Task { try await self.registerIfNeeded(userId: userId, deviceName: deviceName) }
        deviceTask = task
        defer { deviceTask = nil }
        let changed = try await task.value
        deviceReadyFor = userId
        return changed
    }

    private func registerIfNeeded(userId: String, deviceName: String) async throws -> Bool {
        let fresh = try keys.ensureKeys(userId: userId)
        guard let mine = keys.identity() else { throw ApiError("Couldn't make this phone's keys.") }
        let pk = HeyCrypto.b64(mine.pk)
        var current: Device? = nil
        if !fresh {
            do { current = try await api.currentDevice() } catch let e as ApiError {
                if e.isUnauthorized { throw e }
            }
        }
        var tokenChanged = false
        let registered = current.map { $0.id == userId && $0.active && $0.signPk == pk } ?? false
        if !registered {
            guard let spkPk = keys.currentSpkPk(), let spkSig = keys.currentSpkSig() else {
                throw ApiError("Couldn't make this phone's keys.")
            }
            let cert = try HeyCrypto.makeCert(accountSignSk: mine.sk, deviceId: userId, deviceSignPk: mine.pk)
            let session = api.sessionEpoch
            // Night 2 (N2-H1): the old token stops working the moment this succeeds — every other request waits for
            // the new one (Api.beginTokenChange).
            api.beginTokenChange()
            defer { api.endTokenChange() }
            let out = try await api.registerDevice(DeviceKeysIn(
                kind: "phone", name: String(deviceName.prefix(80)), signPk: pk, spkId: keys.currentSpkId(),
                spkPk: HeyCrypto.b64(spkPk), spkSig: HeyCrypto.b64(spkSig), cert: HeyCrypto.b64(cert)
            ))
            // Night 2: only for the session that asked — a sign-out meanwhile must not be undone by the new token.
            guard api.replaceToken(out.token, ifSession: session) else { throw CancellationError() }
            keys.markRegistered(userId: userId)
            bundles.invalidate(userId)
            tokenChanged = true
        }
        if keys.prekeyDue(), let p = keys.newPrekey() {
            do {
                _ = try await api.rotatePrekey(PrekeyIn(spkId: p.id, spkPk: HeyCrypto.b64(p.keys.pk), spkSig: HeyCrypto.b64(p.sig)))
                keys.commitPrekey(p)
                bundles.invalidate(userId)
            } catch let e as ApiError where e.isUnauthorized {
                throw e
            } catch {
                // try again next start; the current prekey keeps working
            }
        }
        return tokenChanged
    }

    // MARK: - bundles (§5.1)

    /// `userId`'s checked bundle, from the cache unless `fresh`. Throws ApiError if the server refuses.
    func bundle(_ userId: String, fresh: Bool = false) async throws -> VerifiedBundle {
        if !fresh, let b = bundles.get(userId) { return b }
        // Night 5 (N5-B5-1): the answer must be about the user that was asked for, or nothing in it is used.
        let b = try await api.keys(userId: userId)
        guard BundleOwner.answers(asked: userId, bundleUserId: b.userId) else { throw ApiError(BundleOwner.refused) }
        return accept(b)
    }

    /// Every member's checked bundle for a group (§3), also cached per user.
    func groupBundles(_ groupId: String) async throws -> [VerifiedBundle] {
        try await api.groupKeys(groupId: groupId).map { accept($0) }
    }

    /**
     * Night 2 (SECURITY-AUDIT N2-M5): only the people in the member list Hey shows (and my own devices). The keys
     * answer and the member list are separate server answers; a server that adds its own account to the first but not
     * the second would have received every group message with nobody seeing a new member. A server that wants an
     * extra recipient now has to show them as a member. (A full fix needs signed membership — a protocol change.)
     */
    static func onlyMembers(_ bundles: [VerifiedBundle], members: Set<String>, me: String?) -> [VerifiedBundle] {
        bundles.filter { members.contains($0.userId) || $0.userId == me }
    }

    /**
     * Checks a bundle from the server. A contact's devices are checked against the identity key the server gives (after
     * recording it in the TOFU table, which raises the "re-issued" alert if it changed). My own devices are checked
     * against MY key, never the server's word for it.
     */
    func accept(_ b: KeyBundle) -> VerifiedBundle {
        let serverIdentity = HeyCrypto.unb64(b.identityPk).flatMap { $0.count == 32 ? $0 : nil }
        let mine = b.userId == keys.owner
        if !mine, let serverIdentity {
            let seen = keys.observe(userId: b.userId, pk: HeyCrypto.b64(serverIdentity))
            // Night 3 (SEC2 review): the TOFU table can't be read yet — fail closed: no device, nothing cached.
            if seen == .unknown { return VerifiedBundle(userId: b.userId, identityPk: serverIdentity, devices: []) }
            if seen != .same { onLineSeen(b.userId, seen) }
        }
        let anchor = mine ? keys.identity()?.pk : serverIdentity
        var devices: [DeviceKeys] = []
        if let anchor {
            var seenIds = Set<String>()
            for d in b.devices {
                guard let k = HeyCrypto.checkBundleDevice(identityPk: anchor, deviceId: d.deviceId, kind: d.kind,
                                                          signPkB64: d.signPk, certB64: d.cert, spkId: d.spkId,
                                                          spkPkB64: d.spkPk, spkSigB64: d.spkSig),
                      !seenIds.contains(k.deviceId) else { continue }
                seenIds.insert(k.deviceId)
                // Night 3 (SEC4, SEC2 "prekey rollback"): never an older prekey than one already seen for that device key.
                guard keys.acceptPrekey(deviceId: k.deviceId, signPk: HeyCrypto.b64(k.signPk), spkId: k.spkId) else { continue }
                devices.append(k)
            }
        }
        // Night 3 (SEC4, S5): a device I removed stays removed for my own messages, even if the server keeps listing it
        // (its certificate never expires). Contacts' side: needs the signed device list (protocol v2).
        if mine { devices = RevokedDevices.filter(devices, revoked: keys.revokedDevices()) }
        let vb = VerifiedBundle(userId: b.userId, identityPk: mine ? anchor : serverIdentity, devices: devices)
        bundles.put(vb)
        return vb
    }

    // MARK: - sealing (§2, §3)

    /// One envelope per certified device in `targets` (each device once). Throws if this phone has no keys.
    func seal(_ plain: Plain, to targets: [VerifiedBundle]) throws -> [Envelope] {
        guard let me = keys.owner, let idx = keys.idx() else { throw ApiError("This phone has no keys yet.") }
        let bytes = Padding.padded(try plain.encoded()) // Night 3 (SEC4, S9): length hidden to a bucket
        var seen = Set<String>()
        var out: [Envelope] = []
        for d in targets.flatMap({ $0.devices }) where !seen.contains(d.deviceId) {
            seen.insert(d.deviceId)
            out.append(try HeyCrypto.encryptEnvelope(senderDeviceId: me, senderIdxSk: idx.sk, recipient: d, plaintext: bytes).envelope)
        }
        return out
    }

    /**
     * Seals `plain` for every certified device of `userId` and of me (my other devices read it too; for "Message
     * yourself" just mine), sends it, and returns the server's message. A changed device list (400 "Missing a device")
     * is fetched again and the message sealed and sent once more (§5.2). `name` words the "hasn't opened the new Hey"
     * error. `recipientDevices` = their certified devices as used (for the lock line).
     */
    func sendDirect(to userId: String, name: String, kind: String, attachmentId: String?, plain: Plain,
                    deliverAt: Date? = nil) async throws -> (message: Message, recipientDevices: [DeviceKeys]) {
        guard let my = keys.owner else { throw ApiError("Sign in again to send messages.") }
        var retry = false
        let attempt = SendAttempt() // Night 2, wave 3: one client_id for every try of this message
        while true {
            let targets: [VerifiedBundle]
            if userId == my {
                targets = [try await bundle(my, fresh: retry)]
            } else {
                targets = [try await bundle(userId, fresh: retry), try await bundle(my, fresh: retry)]
                if targets[0].devices.isEmpty {
                    throw ApiError("\(name) hasn't opened the new Hey yet.", code: Self.noDevicesCode)
                }
                // Night 3 (SEC4, S4): fetching the bundle may just have recorded a key change on a VERIFIED line. Then
                // nothing is sealed to the new key until the person accepts it — it may be the server's.
                if keys.line(userId)?.isHeld == true { throw ApiError(KeyHold.heldMessage(name), code: KeyHold.code) }
            }
            let envelopes = try seal(plain, to: targets)
            do {
                let m = try await api.send(MessageIn(to: userId, kind: kind, attachmentId: attachmentId,
                                                     envelopes: envelopes, deliverAt: deliverAt, clientId: attempt.clientId))
                return (m, targets[0].devices)
            } catch let e as ApiError {
                if e.code == 400 && e.message.contains("hasn't opened the new Hey") {
                    throw ApiError(e.message, code: Self.noDevicesCode)
                }
                switch attempt.afterFailure(code: e.code, keysOutdated: e.keysOutdated) {
                case .giveUp: throw e
                case .refreshKeys: retry = true; bundles.invalidate()
                case .sameId: try await Task.sleep(nanoseconds: SendAttempt.networkRetryDelay)
                case .newId: break
                }
            }
        }
    }

    /// §3: one envelope per certified device of every current member (mine included), fetched fresh for each send.
    /// Night 3 (SEC4, S4): `heldOut` = members left out because their verified line's key changed (not yet accepted).
    func sendGroup(groupId: String, kind: String, attachmentId: String?, plain: Plain, deliverAt: Date? = nil,
                   members: Set<String>? = nil) async throws -> (message: GroupMessage, heldOut: [String]) {
        let attempt = SendAttempt() // Night 2, wave 3: one client_id for every try of this message
        while true {
            let all = try await groupBundles(groupId)
            let listed = members.map { Self.onlyMembers(all, members: $0, me: keys.owner) } ?? all
            let me = keys.owner
            let held = listed.filter { $0.userId != me && keys.line($0.userId)?.isHeld == true }.map(\.userId)
            let targets = listed.filter { !held.contains($0.userId) }
            let envelopes = try seal(plain, to: targets)
            do {
                let m = try await api.sendGroupMessage(id: groupId, GroupMessageIn(kind: kind, attachmentId: attachmentId,
                                                                                    envelopes: envelopes, deliverAt: deliverAt,
                                                                                    clientId: attempt.clientId))
                return (m, held)
            } catch let e as ApiError {
                switch attempt.afterFailure(code: e.code, keysOutdated: e.keysOutdated) {
                case .giveUp: throw e
                case .refreshKeys: break // group bundles are fetched fresh on every try
                case .sameId: try await Task.sleep(nanoseconds: SendAttempt.networkRetryDelay)
                case .newId: break
                }
            }
        }
    }

    // MARK: - opening (§2)

    /**
     * Opens `env` (the copy for this device) of a message sent by `senderId`. Never throws: a network problem while
     * looking up the sender device leaves the result `.failed` for this attempt only (callers may retry later).
     */
    func open(_ env: Envelope?, senderId: String) async -> Opened {
        guard let env else { return .noEnvelope }
        guard let me = keys.owner, let idx = keys.idx(), env.dev == me else { return .failed }
        for (senderIdx, retiredAt) in await senderIdxCandidates(senderId: senderId, fromDev: env.fromDev) {
            guard let bytes = HeyCrypto.decryptEnvelope(env, myDeviceId: me, myIdxSk: idx.sk,
                                                        spkSkById: { self.keys.spkSk(id: $0) },
                                                        senderIdxPk: senderIdx) else { continue }
            guard let p = Plain.decode(bytes) else { return .failed }
            // Night 3 (SEC4, S3): opened only with an EARLIER identity key — accepted only if sealed before this phone
            // saw that key replaced. An in-person seal forgets earlier keys altogether (KeyStore.markVerified).
            if retiredAt != Self.current, !PreviousKeys.accepts(sentAt: p.sentAt, retiredAt: retiredAt) { return .failed }
            // B1: remember what the sender sealed, so Message.kind is that and not the server's column.
            SealedKind.record(env, t: p.t, kind: p.kind)
            return .ok(p)
        }
        return .failed
    }

    /**
     * The X25519 identity keys the sending device may have used, best first: this phone itself; the device in the
     * sender's checked bundle (refetched once if it isn't there); then, for a phone (device id = user id), its earlier
     * identity keys from the TOFU table, so messages from before a re-issue still open.
     */
    /// Night 3 (S3): each with its limit — `current` (none) or, for an earlier key, when it was retired (nil = unknown).
    private func senderIdxCandidates(senderId: String, fromDev: String) async -> [(Bytes, Int64?)] {
        var out: [(Bytes, Int64?)] = []
        let me = keys.owner
        if senderId == me, fromDev == me, let pk = keys.idx()?.pk { out.append((pk, Self.current)) }
        var device = (bundles.get(senderId) ?? bundles.stale(senderId))?.devices.first { $0.deviceId == fromDev }
        if device == nil {
            device = (try? await bundle(senderId, fresh: true))?.devices.first { $0.deviceId == fromDev }
        }
        if let device { out.append((device.idxPk, Self.current)) }
        if fromDev == senderId, senderId != me, let line = keys.line(senderId) {
            for old in line.previous {
                if let pk = HeyCrypto.unb64(old), pk.count == 32, let x = try? HeyCrypto.idxPkFromSignPk(pk) {
                    out.append((x, line.retiredAt?[old]))
                }
            }
        }
        return out
    }

    /// "No limit": the key in the sender's current, checked bundle (or this phone's own).
    private static let current: Int64? = Int64.max

    // MARK: - files (§2.2)

    /// Encrypts `bytes` once and uploads the blob for a 1:1 chat. Returns the attachment id and the cipher (key, nonce, hash).
    /// The server is told no real duration or name: those travel inside the sealed message.
    func uploadFile(to userId: String, bytes: Data, kind: String) async throws -> (attachmentId: String, cipher: FileCipher) {
        if bytes.count > HeyCrypto.maxFileBytes { throw ApiError("Files can be up to 60 MB.") }
        let enc = try HeyCrypto.encryptFile(Bytes(bytes))
        let out = try await api.upload(to: userId, blob: Data(enc.blob), kind: kind, durationMs: 0)
        return (out.id, enc)
    }

    /// Encrypts `bytes` once and uploads the blob for a group chat.
    func uploadGroupFile(groupId: String, bytes: Data, kind: String) async throws -> (attachmentId: String, cipher: FileCipher) {
        if bytes.count > HeyCrypto.maxFileBytes { throw ApiError("Files can be up to 60 MB.") }
        let enc = try HeyCrypto.encryptFile(Bytes(bytes))
        let out = try await api.uploadGroupFile(id: groupId, blob: Data(enc.blob), kind: kind, durationMs: 0)
        return (out.id, enc)
    }

    /// The §2.1 plaintext for a file just encrypted. `voice` "off"/nil = real voice (not written).
    static func filePlain(kind: String, cipher: FileCipher, name: String, mime: String, size: Int,
                                      durationMs: Int, caption: String? = nil, voice: String? = nil, silent: Bool = false) -> Plain {
        Plain(t: "file", text: caption?.isEmpty == false ? caption : nil, kind: kind, key: HeyCrypto.b64(cipher.key),
              nonce: HeyCrypto.b64(cipher.nonce), hash: HeyCrypto.b64(cipher.hash), name: name, mime: mime,
              size: Int64(size), durationMs: durationMs > 0 ? Int64(durationMs) : nil, sentAt: nowMillis(),
              voice: (voice == nil || voice == "off") ? nil : voice, silent: silent ? true : nil)
    }

    /**
     * Night 2 (SECURITY-AUDIT N2-M2): the name a decrypted file is cached under, in memory and on disk — derived from
     * the SEALED `hash` and `key` (H(hash ‖ key), hex), never from the server's `attachment_id`. The caches used to be
     * looked up by the server's id before any hash check, so a server could point a new message at an old attachment
     * and show someone else's photo. Nil when the sealed message has no file key/hash (then nothing is cached).
     */
    static func fileCacheId(_ plain: Plain) -> String? {
        guard let key = HeyCrypto.unb64(plain.key), let hash = HeyCrypto.unb64(plain.hash), !key.isEmpty, !hash.isEmpty else { return nil }
        return cacheId(hash: hash, key: key)
    }

    /// The same for a file this phone just encrypted (`uploadFile`), so its own copy is found by the sealed message.
    static func fileCacheId(cipher: FileCipher) -> String { cacheId(hash: cipher.hash, key: cipher.key) }

    private static func cacheId(hash: Bytes, key: Bytes) -> String {
        "f" + HeyCrypto.hex(Array(HeyCrypto.hash(hash + key).prefix(16)))
    }

    /**
     * The plaintext of an attachment (§2.2): `fetch` downloads the blob, which must hash to the value inside the sealed
     * message; then it is decrypted with the key from the message.
     */
    static func decryptAttachment(plain: Plain, blob: Data) throws -> Data {
        guard let key = HeyCrypto.unb64(plain.key), let nonce = HeyCrypto.unb64(plain.nonce),
              let hash = HeyCrypto.unb64(plain.hash) else { throw ApiError("Couldn't open this file.") }
        guard let bytes = HeyCrypto.decryptFile(Bytes(blob), key: key, nonce: nonce, hash: hash) else {
            throw ApiError("This file doesn't match what was sent, so it wasn't opened.")
        }
        return Data(bytes)
    }

    // MARK: - linking (§4.2)

    /// Certifies device `deviceId` whose own key is `signPkB64` with this phone's identity key (`POST /api/keys/certify`).
    func certify(deviceId: String, signPkB64: String, kind: String?) async throws -> Device {
        guard let mine = keys.identity() else { throw ApiError("This phone's keys aren't ready yet. Try again.") }
        // Night 3 (SEC4, S2): never this phone's own slot, never a "phone" — only a linked browser gets a certificate.
        guard LinkRules.mayCertify(deviceId: deviceId, kind: kind, ownerId: keys.owner) else {
            throw ApiError("Hey won't confirm that device: the server listed it as this phone. Don't trust it, and remove it.")
        }
        guard let pk = HeyCrypto.unb64(signPkB64), pk.count == 32 else { throw ApiError("That device's key isn't valid. Link it again.") }
        let cert = try HeyCrypto.makeCert(accountSignSk: mine.sk, deviceId: deviceId, deviceSignPk: pk)
        let d = try await api.certify(deviceId: deviceId, cert: HeyCrypto.b64(cert))
        if let me = keys.owner { bundles.invalidate(me) }
        return d
    }

    /// A scanned `hey://link/…` QR: approve, then certify the browser's key. Returns the approval; `certified` false when
    /// the link carried no keys (an old web build: it can never read messages).
    /// Night 3 (SEC4, S1): the browser may put a hash of its own key after `#` (`LinkRules`). The server never sees it
    /// (only the part before `#` is sent), so when it is there the key the server hands back must match it.
    func approveLink(code: String) async throws -> (approved: LinkApproveOut, certified: Bool) {
        let (secret, binding) = LinkRules.split(code)
        let d = try await api.approveLink(code: secret)
        guard let k = d.keys else { return (d, false) }
        if binding != nil, !LinkRules.bindingMatches(binding, expected: LinkRules.keyHash(signPkB64: k.signPk)) {
            throw ApiError("This browser's key doesn't match its QR code. Don't link it: remove it in Linked devices.")
        }
        _ = try await certify(deviceId: k.deviceId, signPkB64: k.signPk, kind: d.kind)
        return (d, true)
    }

    // MARK: - lines (§1.3), synchronous helpers

    /// The pair alias of my line with someone whose identity key is `theirPkB64` (computed here, never by the server).
    nonisolated func pairAlias(theirPkB64: String?) -> String? {
        guard let mine = keys.identity()?.pk, let theirs = HeyCrypto.unb64(theirPkB64), theirs.count == 32 else { return nil }
        return HeyCrypto.pairAlias(mine, theirs)
    }

    /// My verify QR: `hey://verify/<my id>/<my key>`.
    nonisolated func myVerifyQr(userId: String) -> String? {
        guard let pk = keys.identity()?.pk else { return nil }
        return HeyCrypto.verifyUrl(userId: userId, accountSignPk: pk)
    }

    /// My invite QR with my key in it (§1.3), so whoever scans it starts with a sealed line.
    nonisolated func myInviteQr(alias: String) -> String {
        guard let pk = keys.identity()?.pk else { return "hey://invite/\(alias)" }
        return HeyCrypto.inviteUrl(alias: alias, accountSignPk: pk)
    }

    /// "a1b2 c3d4 e5f6 a7b8 c9d0" for an identity / device key (base64url).
    static func fingerprintShort(_ pkB64: String?) -> String? {
        guard let pk = HeyCrypto.unb64(pkB64), pk.count == 32 else { return nil }
        return HeyCrypto.fingerprintShort(pk)
    }
}
