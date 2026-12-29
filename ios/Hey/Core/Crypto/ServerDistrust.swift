import Foundation

/*
 * Night 3 (SEC4, from SEC2's malicious-server findings S1–S10, team/n3/SEC2-report.md; proofs in
 * server/tools/crypto_n3_attacks.py). The rules that stop a HOSTILE SERVER from using what it controls — the device
 * list, the identity keys it hands out, the member list, re-sent envelopes — against the people using Hey. The same
 * rules, with the same words, as Android's crypto/ServerDistrust.kt (SEC3). Pure, tested in HeyTests/ServerDistrustTests.
 */

/// S1 / S2 — which device keys this phone will certify with the account identity key.
enum LinkRules {
    /// Domain of the browser key binding in a link QR: `hey://link/<secret>#<b64url(H20("HeyLink/v1" || sign_pk))>`.
    static let domain = "HeyLink/v1"

    /**
     * S2(a): never this phone's own slot (device id = the account's user id, §4.1) and never a "phone": a certificate is
     * for a linked BROWSER. The server lists the devices, so a row it made up could otherwise put its own key into the
     * bundle as this account's phone — contacts would see no change at all.
     */
    static func mayCertify(deviceId: String, kind: String?, ownerId: String?) -> Bool {
        let id = deviceId.trimmingCharacters(in: .whitespaces)
        guard !id.isEmpty else { return false }
        if let ownerId, id == ownerId { return false }
        return (kind ?? "").trimmingCharacters(in: .whitespaces).lowercased() != "phone"
    }

    /// A scanned link code split into the part the server sees and the key binding after `#` (nil = none).
    static func split(_ code: String) -> (secret: String, binding: String?) {
        let c = code.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let i = c.firstIndex(of: "#") else { return (c, nil) }
        let b = c[c.index(after: i)...].trimmingCharacters(in: .whitespaces)
        return (String(c[..<i]), b.isEmpty ? nil : b)
    }

    /// What a browser with signing key `signPk` puts after `#`: b64url(H20("HeyLink/v1" || sign_pk)). Empty if invalid.
    static func keyHash(signPkB64: String?) -> String {
        guard let pk = HeyCrypto.unb64(signPkB64), pk.count == 32 else { return "" }
        return HeyCrypto.b64(HeyCrypto.hash20(Bytes(domain.utf8) + pk))
    }

    /// `binding` (from the QR) equals `expected` (computed here from the key the server sent), in constant time.
    static func bindingMatches(_ binding: String?, expected: String) -> Bool {
        guard let binding, !binding.isEmpty, !expected.isEmpty else { return false }
        let a = Array(binding.utf8), b = Array(expected.utf8)
        guard a.count == b.count else { return false }
        var diff: UInt8 = 0
        for i in 0..<a.count { diff |= a[i] ^ b[i] }
        return diff == 0
    }

    /// Night 5 (B5, gap G7): refuse a link QR that carries NO key binding. OFF tonight: Hey for web does not
    /// print `#<hash>` yet (G2), so switching this on now would stop every browser from linking. Switch it on in the
    /// release in which the web client prints the binding (and flip the first line of the G7 test in
    /// HeyTests/CryptoKeysN5Test with it).
    static let bindingRequired = false

    /// True when a scanned link code must be refused before anything is sent to the server: it has no binding and one
    /// is required. (A binding that IS there is checked against the key by `bindingMatches`.)
    static func refusesUnbound(binding: String?, required: Bool) -> Bool {
        required && (binding ?? "").isEmpty
    }

    /// What the person is told then.
    static let unboundMessage = "This QR code has no key check, so Hey can't tell whose browser it is. Update Hey for web, then scan again."
}

/**
 * Night 5 (B5, N5-B5-1) a key bundle answers for the user it was ASKED for. `GET /api/keys/<bob>` used to be believed
 * whatever `user_id` came back: a hostile server answered with the bundle of an account it owns, `E2ee.accept` filed it
 * under THAT account (a "first seen" line nobody is told about), Bob's own line never changed (no re-issued alert, no
 * hold, the seal stayed) and the message for Bob was sealed to the server's device. The same answer to the lookup of
 * an unknown sending device let the server write as Bob. Pure; tested in HeyTests/CryptoKeysN5Test.
 */
enum BundleOwner {
    /// True only when the bundle the server sent is for `asked`: the same id, compared as it is. No id is no answer.
    static func answers(asked: String, bundleUserId: String) -> Bool {
        !asked.isEmpty && asked == bundleUserId
    }

    /// What the person is told when a send is stopped by this.
    static let refused = "The server sent keys that belong to someone else, so Hey used none of them. Nothing was sent."
}

/// S3 — a contact's EARLIER identity keys open only what was sealed before this phone saw them replaced.
enum PreviousKeys {
    /// `retiredAt`: when this phone saw that key replaced (nil = unknown: refused).
    static func accepts(sentAt: Int64, retiredAt: Int64?) -> Bool {
        guard let retiredAt else { return false }
        return sentAt < retiredAt
    }
}

/// S3 — what a key change does to a line's earlier keys (`KeyStore.observe`).
enum KeyChange {
    /**
     * The line's key goes from `oldPk` (in use since `oldFirstSeen`) to `newPk` at `now`. Returns the earlier keys
     * (newest first, at most 3, never the new key itself — a server that switches BACK must not leave it "earlier") and
     * when each was retired: `oldPk` now; the others keep their recorded time, or — recorded before this rule — the time
     * their successor arrived (`oldFirstSeen`).
     */
    static func previousAfter(oldPk: String, oldPrevious: [String], oldRetiredAt: [String: Int64], oldFirstSeen: Int64,
                              newPk: String, now: Int64) -> (previous: [String], retiredAt: [String: Int64]) {
        var previous: [String] = []
        for k in [oldPk] + oldPrevious where k != newPk && !previous.contains(k) { previous.append(k) }
        previous = Array(previous.prefix(3))
        var retired: [String: Int64] = [:]
        for k in previous { retired[k] = k == oldPk ? now : (oldRetiredAt[k] ?? oldFirstSeen) }
        return (previous, retired)
    }
}

/// S4 — a verified line whose key changes is HELD: nothing is sealed to it until the person accepts the new key.
enum KeyHold {
    static func heldAfterChange(wasVerified: Bool, wasHeld: Bool) -> Bool { wasVerified || wasHeld }

    static func heldMessage(_ first: String) -> String {
        "\(first)'s security key changed. Nothing was sent. Check it with \(first), then tap \"Accept new key\" on their line, or scan their code again."
    }

    /// The phone-written notice in a group when held members are left out of a send.
    static func groupNotice(_ name: String) -> String {
        "Not sent to \(name): their security key changed. Accept it on their line first."
    }

    /// Error code for a send refused by the hold.
    static let code = -4
}

/// S10 — a member the phone has never shown, appearing only in the answer for one send ("flash member").
enum GroupNewcomers {
    /// Members about to receive this message who were not in the set this phone last SHOWED (`lastShown` nil = never
    /// shown here: nothing to compare with). This phone's own account never counts.
    static func newcomers(current: Set<String>, lastShown: Set<String>?, me: String?) -> Set<String> {
        guard let lastShown else { return [] }
        return current.filter { !lastShown.contains($0) && $0 != me }
    }

    static func notice(_ names: [String]) -> String {
        switch names.count {
        case 0: return ""
        case 1: return "\(names[0]) was added to the group"
        default: return names.dropLast().joined(separator: ", ") + " and \(names.last!) were added to the group"
        }
    }

    static let held = "Someone new is in this group. Check who was added, then send again."
}

/// S5 — devices this account removed stay removed on this phone, whatever the server keeps listing.
enum RevokedDevices {
    static func entry(deviceId: String, signPk: String?) -> String { "\(deviceId)|\(signPk ?? "")" }

    /// Drops my devices whose (id, key) I removed. A removed id that comes back with a NEW key (re-linked) is kept.
    static func filter(_ devices: [DeviceKeys], revoked: Set<String>) -> [DeviceKeys] {
        guard !revoked.isEmpty else { return devices }
        return devices.filter { !revoked.contains(entry(deviceId: $0.deviceId, signPk: HeyCrypto.b64($0.signPk))) }
    }
}

/// SEC2 "prekey rollback" — the highest prekey id seen per device KEY; a lower one is refused (a reinstall with new
/// keys starts again, since the key is part of the entry).
enum PrekeyRollback {
    static func accepts(highestSeen: Int?, offered: Int) -> Bool { highestSeen.map { offered >= $0 } ?? true }
    static func key(deviceId: String, signPkB64: String) -> String { "\(deviceId)|\(signPkB64)" }
}

/**
 * S7 — every envelope this phone opened, by sending device and nonce, with the message it came as. The same envelope
 * again under ANOTHER message id is a replay by the server (after "Clear chat", outside the loaded page, or a view-once
 * photo again) and does not open. Bounded: the newest `cap` entries are kept. Kept in a file (append-only, compacted
 * when it doubles): ids and hashes only, no content. Belongs to one account (`owner`): another account starts empty.
 */
final class NonceLedger: @unchecked Sendable {
    enum Verdict: Equatable { case new, sameMessage, replay }

    static let defaultCap = 20_000
    private let cap: Int
    private let file: URL?
    private let lock = NSLock()
    private var map: [String: String] = [:]
    private var order: [String] = []
    private var owner: String?
    private var loaded = false
    private var lines = 0

    /// A ledger in `file` (nil = memory only, tests).
    init(file: URL?, cap: Int = NonceLedger.defaultCap) {
        self.file = file
        self.cap = cap
    }

    /// The app's ledger: `Application Support/hey.nonces`.
    static func appFile() -> URL? {
        guard let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first else { return nil }
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        return base.appendingPathComponent("hey.nonces")
    }

    /// The ledger key for one envelope: a short hash of "from_dev|n".
    /// Night 5 (B5, N5-B5-2): `n` is taken as the nonce BYTES, written back the one canonical way (base64url, no
    /// padding). It used to be the text as the server sent it, and `HeyCrypto.unb64` reads many texts as the same
    /// bytes (a trailing `=`, a newline, the classic `+/` alphabet), so a server re-sent an opened envelope with `n`
    /// respelt: it decrypted exactly as before (the AEAD nonce is the bytes; `n` is not in the associated data) and
    /// the ledger saw a new envelope. A canonical `n`, which is what every client writes, keeps the key it had, so
    /// ledger files written before tonight stay valid. Text that does not decode at all is kept as it is.
    static func key(fromDev: String, nonce: String) -> String {
        let canonical = HeyCrypto.unb64(nonce).map { HeyCrypto.b64($0) } ?? nonce
        return HeyCrypto.hex(Array(HeyCrypto.hash(Bytes("\(fromDev)|\(canonical)".utf8)).prefix(12)))
    }

    /// Records `nonceKey` for `messageKey` (account `owner`) unless it is a replay.
    func check(nonceKey: String, messageKey: String, owner: String) -> Verdict {
        lock.lock(); defer { lock.unlock() }
        loadLocked()
        if self.owner != owner { resetLocked(owner: owner) }
        if let known = map[nonceKey] { return known == messageKey ? .sameMessage : .replay }
        map[nonceKey] = messageKey
        order.append(nonceKey)
        if order.count > cap {
            let drop = order.count - cap
            for k in order.prefix(drop) { map[k] = nil }
            order.removeFirst(drop)
        }
        appendLocked("\(nonceKey) \(messageKey)\n")
        if lines > 2 * cap { compactLocked() }
        return .new
    }

    /// Forgets everything (wipe, new account).
    func clear() {
        lock.lock(); defer { lock.unlock() }
        loaded = true
        resetLocked(owner: nil)
    }

    var count: Int { lock.lock(); defer { lock.unlock() }; loadLocked(); return map.count }

    private func loadLocked() {
        guard !loaded else { return }
        loaded = true
        guard let file, let text = try? String(contentsOf: file, encoding: .utf8) else { return }
        var first = true
        for line in text.split(separator: "\n") {
            if first { first = false; if line.hasPrefix("owner ") { owner = String(line.dropFirst(6)) }; continue }
            let parts = line.split(separator: " ")
            guard parts.count == 2, parts[0].count == 24 else { continue }
            let k = String(parts[0])
            if map[k] == nil { map[k] = String(parts[1]); order.append(k) }
            lines += 1
        }
        if order.count > cap {
            for k in order.prefix(order.count - cap) { map[k] = nil }
            order.removeFirst(order.count - cap)
        }
    }

    private func resetLocked(owner: String?) {
        map = [:]; order = []; lines = 0
        self.owner = owner
        guard let file else { return }
        if let owner { writeLocked("owner \(owner)\n", to: file) } else { try? FileManager.default.removeItem(at: file) }
    }

    private func compactLocked() {
        guard let file else { return }
        var text = "owner \(owner ?? "")\n"
        for k in order { if let v = map[k] { text += "\(k) \(v)\n" } }
        writeLocked(text, to: file)
        lines = order.count
    }

    private func appendLocked(_ s: String) {
        lines += 1
        guard let file else { return }
        if let h = try? FileHandle(forWritingTo: file) {
            h.seekToEndOfFile()
            h.write(Data(s.utf8))
            h.closeFile()
        } else {
            writeLocked("owner \(owner ?? "")\n" + s, to: file)
        }
    }

    private func writeLocked(_ s: String, to file: URL) {
        // Readable after the first unlock: messages are opened in the background during a call.
        try? Data(s.utf8).write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }
}

/**
 * S9 — the sealed JSON is padded with `"p":"…"` up to a size bucket, so the server no longer learns the exact length of
 * a message ("yes" vs "no"). Compatible: every reader ignores unknown fields (PROTOCOL.md §2.1; `Plain.init(from:)`
 * reads only the keys it knows), and the protocol vectors are untouched (they decode fixed bytes).
 */
enum Padding {
    static let buckets = [128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]
    /// The `,"p":""` the field adds before any padding characters.
    static let fieldOverhead = 7

    /// How many '.' to put in `p` for an unpadded encoding of `rawBytes` bytes (0 past the largest bucket).
    static func fill(_ rawBytes: Int) -> Int {
        let base = rawBytes + fieldOverhead
        guard let target = buckets.first(where: { $0 >= base }) else { return 0 }
        return target - base
    }

    /// `json` (one JSON object, as `Plain.encoded()` writes it) with `"p"` added to reach the next bucket.
    static func padded(_ json: Bytes) -> Bytes {
        guard json.last == UInt8(ascii: "}"), json.count >= 2 else { return json }
        let n = fill(json.count)
        let sep: Bytes = json.count > 2 ? Array(",".utf8) : []
        return Array(json.dropLast()) + sep + Array("\"p\":\"".utf8) + Bytes(repeating: UInt8(ascii: "."), count: n) + Array("\"}".utf8)
    }
}
