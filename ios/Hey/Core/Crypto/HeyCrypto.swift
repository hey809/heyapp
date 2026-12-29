import Foundation

/*
 * Hey Protocol v1 (hey-server/PROTOCOL.md) — the maths, and nothing else.
 *
 * Pure functions over byte arrays on top of libsodium (LibSodium.swift): no UIKit, no storage, no network. A line-by-line
 * port of Android's crypto/HeyCrypto.kt. Every operation is named after the section of PROTOCOL.md it implements, and
 * the test vectors (§7, HeyTests/ProtocolVectorTests.swift) pin every one of them byte-for-byte.
 */

/// A public/secret key pair (Ed25519: 32/64 bytes, X25519: 32/32 bytes).
struct KeyPair: Equatable {
    let pk: Bytes
    let sk: Bytes
}

/// One certified device from a key bundle (§5.1), decoded and checked, with its X25519 identity derived (§1.1).
struct DeviceKeys: Equatable, Hashable, Identifiable {
    let deviceId: String
    let kind: String
    let signPk: Bytes
    let idxPk: Bytes
    let spkId: Int
    let spkPk: Bytes
    /// Same as `deviceId`.
    var id: String { deviceId }
}

/// An attachment encrypted once (§2.2): what is uploaded (`blob`) and what travels inside the message (`key`, `nonce`, `hash`).
struct FileCipher: Equatable {
    let key: Bytes
    let nonce: Bytes
    let blob: Bytes
    let hash: Bytes
}

/// The result of sealing one envelope, with the intermediate values the test vectors pin (§2).
struct Sealed {
    let envelope: Envelope
    let ephPk: Bytes
    let dh1: Bytes
    let dh2: Bytes
    let dh3: Bytes
    let key: Bytes
    let ad: Bytes
}

/// One envelope exactly as the server stores it (§2). Binary fields are base64url without padding.
/// JSON keys: `dev`, `from_dev`, `eph`, `spk`, `n`, `c` (snake_case comes from the coders' key strategies).
struct Envelope: Codable, Equatable, Hashable {
    var dev: String
    var fromDev: String
    var eph: String
    var spk: Int
    var n: String
    var c: String
}

/**
 * The plaintext inside an envelope (§2.1): `t` = "text" or "file". For a file, `key`/`nonce`/`hash` are base64url and
 * `kind` is image | video | audio | file | viewonce; `text` is the caption. Unknown fields from newer clients are ignored;
 * nil fields are not written (so the JSON is exactly what Android and the web write).
 */
struct Plain: Codable, Equatable {
    var v: Int = 1
    var t: String
    var text: String? = nil
    var kind: String? = nil
    var key: String? = nil
    var nonce: String? = nil
    var hash: String? = nil
    var name: String? = nil
    var mime: String? = nil
    var size: Int64? = nil
    var durationMs: Int64? = nil
    var sentAt: Int64 = 0
    /// 5.1 §2: the voice style a voice note was recorded with ("deep", "bright", "robot", "radio"); nil = real voice.
    var voice: String? = nil
    /// 5.1 §3: sent with /silent — the recipient gets no sound or pop-up. nil = false.
    var silent: Bool? = nil
    /// 8.1 (SECURITY-AUDIT.md M1): a scheduled message (5.1 §7) seals the time it is due, unix ms. Lets it keep its
    /// delivery position in the chat without trusting the server's clock (Core/MessageOrder.swift). nil = not scheduled.
    var deliverAt: Int64? = nil
    /// Night 2 (§2.1, SECURITY-AUDIT N2-M3): the chat this was sealed for — `to` = the recipient's user id (1:1), `g` =
    /// the group id. Optional: old clients write neither and ignore both. See `ChatContext`.
    var to: String? = nil
    var g: String? = nil

    var isText: Bool { t == "text" }
    var isFile: Bool { t == "file" }

    init(v: Int = 1, t: String, text: String? = nil, kind: String? = nil, key: String? = nil, nonce: String? = nil,
         hash: String? = nil, name: String? = nil, mime: String? = nil, size: Int64? = nil, durationMs: Int64? = nil,
         sentAt: Int64 = 0, voice: String? = nil, silent: Bool? = nil, deliverAt: Int64? = nil, to: String? = nil, g: String? = nil) {
        self.v = v; self.t = t; self.text = text; self.kind = kind; self.key = key; self.nonce = nonce
        self.hash = hash; self.name = name; self.mime = mime; self.size = size; self.durationMs = durationMs
        self.sentAt = sentAt; self.voice = voice; self.silent = silent; self.deliverAt = deliverAt
        self.to = to; self.g = g
    }

    private enum CodingKeys: String, CodingKey {
        case v, t, text, kind, key, nonce, hash, name, mime, size, durationMs, sentAt, voice, silent, deliverAt, to, g
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        v = try c.decodeIfPresent(Int.self, forKey: .v) ?? 0
        t = try c.decodeIfPresent(String.self, forKey: .t) ?? ""
        text = try c.decodeIfPresent(String.self, forKey: .text)
        kind = try c.decodeIfPresent(String.self, forKey: .kind)
        key = try c.decodeIfPresent(String.self, forKey: .key)
        nonce = try c.decodeIfPresent(String.self, forKey: .nonce)
        hash = try c.decodeIfPresent(String.self, forKey: .hash)
        name = try c.decodeIfPresent(String.self, forKey: .name)
        mime = try c.decodeIfPresent(String.self, forKey: .mime)
        size = try c.decodeIfPresent(Int64.self, forKey: .size)
        durationMs = try c.decodeIfPresent(Int64.self, forKey: .durationMs)
        sentAt = try c.decodeIfPresent(Int64.self, forKey: .sentAt) ?? 0
        voice = try c.decodeIfPresent(String.self, forKey: .voice)
        silent = try c.decodeIfPresent(Bool.self, forKey: .silent)
        deliverAt = try c.decodeIfPresent(Int64.self, forKey: .deliverAt)
        to = try? c.decodeIfPresent(String.self, forKey: .to)
        g = try? c.decodeIfPresent(String.self, forKey: .g)
    }

    // Synthesised-style encode: encodeIfPresent leaves nil fields out.
    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(v, forKey: .v)
        try c.encode(t, forKey: .t)
        try c.encodeIfPresent(text, forKey: .text)
        try c.encodeIfPresent(kind, forKey: .kind)
        try c.encodeIfPresent(key, forKey: .key)
        try c.encodeIfPresent(nonce, forKey: .nonce)
        try c.encodeIfPresent(hash, forKey: .hash)
        try c.encodeIfPresent(name, forKey: .name)
        try c.encodeIfPresent(mime, forKey: .mime)
        try c.encodeIfPresent(size, forKey: .size)
        try c.encodeIfPresent(durationMs, forKey: .durationMs)
        try c.encode(sentAt, forKey: .sentAt)
        try c.encodeIfPresent(voice, forKey: .voice)
        try c.encodeIfPresent(silent, forKey: .silent)
        try c.encodeIfPresent(deliverAt, forKey: .deliverAt)
        try c.encodeIfPresent(to, forKey: .to)
        try c.encodeIfPresent(g, forKey: .g)
    }

    /// §2.1 JSON coders: snake_case keys (`sent_at`, `duration_ms`), no escaped slashes.
    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        e.outputFormatting = [.withoutEscapingSlashes]
        return e
    }()

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    /// UTF-8 JSON bytes of this plaintext.
    func encoded() throws -> Bytes { Bytes(try Plain.encoder.encode(self)) }

    /// Parses §2.1 JSON; nil unless it is a v1 text or file message.
    static func decode(_ bytes: Bytes) -> Plain? {
        guard let p = try? decoder.decode(Plain.self, from: Data(bytes)) else { return nil }
        return (p.v == 1 && (p.isText || p.isFile)) ? p : nil
    }
}

/// A parsed `hey://verify/…` or `hey://invite/…` QR (§1.3). `pk` is nil for an old `hey://invite/<alias>` code.
struct HeyUrl: Equatable {
    let type: String
    var userId: String? = nil
    var alias: String? = nil
    var pk: Bytes? = nil
}

/// Hey Protocol v1 over libsodium. Stateless: every member is static.
enum HeyCrypto {

    static let spkDomain = "HeySPK/v1"
    static let deviceDomain = "HeyDevice/v1"
    static let fpDomain = "HeyFP/v1"
    static let pairDomain = "HeyPair/v1"
    static let msgKeyDomain = "HeyMsgKey/v1"
    static let fileDomain = "HeyFile/v1"

    /// Attachments: whole-file AEAD, so the plaintext limit stays 60 MB (§2.2).
    static let maxFileBytes = 60 * 1024 * 1024

    private static let b64Alphabet = Array("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_".utf8)
    private static let b32Alphabet = Array("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".utf8)
    private static let b64Index: [Int] = {
        var t = [Int](repeating: -1, count: 256)
        for (i, c) in b64Alphabet.enumerated() { t[Int(c)] = i }
        return t
    }()

    // ---- §0 conventions: pure byte helpers -------------------------------------------------------------------

    /// bytes → base64url without padding (RFC 4648 §5).
    static func b64(_ bytes: Bytes) -> String {
        var out = [UInt8]()
        out.reserveCapacity((bytes.count + 2) / 3 * 4)
        var i = 0
        while i < bytes.count {
            let b0 = Int(bytes[i])
            let b1 = i + 1 < bytes.count ? Int(bytes[i + 1]) : -1
            let b2 = i + 2 < bytes.count ? Int(bytes[i + 2]) : -1
            out.append(b64Alphabet[b0 >> 2])
            out.append(b64Alphabet[((b0 & 0x03) << 4) | (b1 >= 0 ? b1 >> 4 : 0)])
            if b1 >= 0 { out.append(b64Alphabet[((b1 & 0x0F) << 2) | (b2 >= 0 ? b2 >> 6 : 0)]) }
            if b2 >= 0 { out.append(b64Alphabet[b2 & 0x3F]) }
            i += 3
        }
        return String(decoding: out, as: UTF8.self)
    }

    /// base64url → bytes. Padding and the classic `+/` alphabet are tolerated; anything else returns nil.
    static func unb64(_ text: String?) -> Bytes? {
        guard let text else { return nil }
        var chars = Array(text.trimmingCharacters(in: .whitespacesAndNewlines).utf8)
        while chars.last == UInt8(ascii: "=") { chars.removeLast() }
        if chars.count % 4 == 1 { return nil }
        var out = Bytes()
        out.reserveCapacity(chars.count * 6 / 8)
        var buffer = 0
        var bits = 0
        for raw in chars {
            var ch = raw
            if ch == UInt8(ascii: "+") { ch = UInt8(ascii: "-") }
            if ch == UInt8(ascii: "/") { ch = UInt8(ascii: "_") }
            let v = b64Index[Int(ch)]
            if v < 0 { return nil }
            buffer = ((buffer << 6) | v) & 0xFFFFFF
            bits += 6
            if bits >= 8 {
                bits -= 8
                out.append(UInt8((buffer >> bits) & 0xFF))
            }
        }
        return out
    }

    /// RFC 4648 base32 (A–Z2–7), no padding.
    static func base32(_ bytes: Bytes) -> String {
        var out = [UInt8]()
        var value = 0
        var bits = 0
        for b in bytes {
            value = ((value << 8) | Int(b)) & 0xFFFF
            bits += 8
            while bits >= 5 {
                out.append(b32Alphabet[(value >> (bits - 5)) & 31])
                bits -= 5
            }
        }
        if bits > 0 { out.append(b32Alphabet[(value << (5 - bits)) & 31]) }
        return String(decoding: out, as: UTF8.self)
    }

    /// UTF-8 bytes of a string.
    static func utf8(_ text: String) -> Bytes { Bytes(text.utf8) }

    /// Big-endian 32-bit encoding (the `spk_id_be32` of §1.1).
    static func be32(_ n: Int) -> Bytes {
        let u = UInt32(truncatingIfNeeded: n)
        return [UInt8((u >> 24) & 0xFF), UInt8((u >> 16) & 0xFF), UInt8((u >> 8) & 0xFF), UInt8(u & 0xFF)]
    }

    /// Raw concatenation `a || b || …`.
    static func concat(_ parts: Bytes...) -> Bytes {
        var out = Bytes()
        out.reserveCapacity(parts.reduce(0) { $0 + $1.count })
        for p in parts { out.append(contentsOf: p) }
        return out
    }

    /// Lower-case hex.
    static func hex(_ bytes: Bytes) -> String {
        let digits = Array("0123456789abcdef".utf8)
        var out = [UInt8]()
        out.reserveCapacity(bytes.count * 2)
        for b in bytes {
            out.append(digits[Int(b >> 4)])
            out.append(digits[Int(b & 0x0F)])
        }
        return String(decoding: out, as: UTF8.self)
    }

    /// Hex → bytes; nil for odd length or a non-hex character.
    static func unhex(_ s: String) -> Bytes? {
        let chars = Array(s.utf8)
        guard chars.count % 2 == 0 else { return nil }
        func nibble(_ c: UInt8) -> UInt8? {
            switch c {
            case 48...57: return c - 48
            case 97...102: return c - 87
            case 65...70: return c - 55
            default: return nil
            }
        }
        var out = Bytes()
        out.reserveCapacity(chars.count / 2)
        var i = 0
        while i < chars.count {
            guard let hi = nibble(chars[i]), let lo = nibble(chars[i + 1]) else { return nil }
            out.append(hi << 4 | lo)
            i += 2
        }
        return out
    }

    /// Lexicographic compare of raw bytes (unsigned), the `min/max` of §1.3. Negative, zero or positive.
    static func compareBytes(_ a: Bytes, _ b: Bytes) -> Int {
        let n = min(a.count, b.count)
        for i in 0..<n where a[i] != b[i] {
            return a[i] < b[i] ? -1 : 1
        }
        return a.count == b.count ? 0 : (a.count < b.count ? -1 : 1)
    }

    /// Constant-time equality (false when either is nil or lengths differ).
    static func bytesEqual(_ a: Bytes?, _ b: Bytes?) -> Bool {
        guard let a, let b, a.count == b.count else { return false }
        var diff: UInt8 = 0
        for i in 0..<a.count { diff |= a[i] ^ b[i] }
        return diff == 0
    }

    /// `"HeySPK/v1" || spk_id_be32 || spk.pk`.
    static func spkSigInput(spkId: Int, spkPk: Bytes) -> Bytes { concat(utf8(spkDomain), be32(spkId), spkPk) }

    /// `"HeyDevice/v1" || device_id_utf8 || device.sign.pk`.
    static func certInput(deviceId: String, deviceSignPk: Bytes) -> Bytes {
        concat(utf8(deviceDomain), utf8(deviceId), deviceSignPk)
    }

    /// The associated data of one envelope: `S.device_id|R.device_id|b64url(eph.pk)|spk_id` (§2).
    static func envelopeAd(senderDeviceId: String, recipientDeviceId: String, ephB64: String, spkId: Int) -> Bytes {
        utf8("\(senderDeviceId)|\(recipientDeviceId)|\(ephB64)|\(spkId)")
    }

    /// `hey://verify/<user_id>/<account_sign_pk_b64url>` (§1.3).
    static func verifyUrl(userId: String, accountSignPk: Bytes) -> String { "hey://verify/\(userId)/\(b64(accountSignPk))" }

    /// `hey://invite/<alias>/<account_sign_pk_b64url>` (§1.3).
    static func inviteUrl(alias: String, accountSignPk: Bytes) -> String { "hey://invite/\(alias)/\(b64(accountSignPk))" }

    private static let verifyRe = try! NSRegularExpression(pattern: "^hey://verify/([^/\\s]+)/([A-Za-z0-9_-]+)$")
    private static let inviteRe = try! NSRegularExpression(pattern: "^hey://invite/([^/\\s]+)/([A-Za-z0-9_-]+)$")
    private static let oldInviteRe = try! NSRegularExpression(pattern: "^hey://invite/([^/\\s]+)$")

    private static func groups(_ re: NSRegularExpression, _ s: String) -> [String]? {
        let ns = s as NSString
        guard let m = re.firstMatch(in: s, range: NSRange(location: 0, length: ns.length)),
              m.range.location == 0, m.range.length == ns.length else { return nil }
        return (1..<m.numberOfRanges).map { ns.substring(with: m.range(at: $0)) }
    }

    /// Parses a verify / invite QR. Nil if the text is not one (or carries a bad key).
    static func parseHeyUrl(_ text: String?) -> HeyUrl? {
        let t = (text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if let g = groups(verifyRe, t) {
            guard let pk = unb64(g[1]), pk.count == 32 else { return nil }
            return HeyUrl(type: "verify", userId: g[0], pk: pk)
        }
        if let g = groups(inviteRe, t) {
            guard let pk = unb64(g[1]), pk.count == 32 else { return nil }
            return HeyUrl(type: "invite", alias: g[0], pk: pk)
        }
        if let g = groups(oldInviteRe, t) {
            return HeyUrl(type: "invite", alias: g[0])
        }
        return nil
    }

    /// "PAIR-XXXX-XXXX-XXXX-XXXX" from the first 10 bytes of `pair` (§1.3).
    static func pairAliasFromBytes(_ pair: Bytes) -> String {
        let s = Array(base32(Array(pair.prefix(10))))
        guard s.count >= 16 else { return "PAIR-" + String(s) }
        return "PAIR-\(String(s[0..<4]))-\(String(s[4..<8]))-\(String(s[8..<12]))-\(String(s[12..<16]))"
    }

    // ---- §0 hashes & random --------------------------------------------------------------------------------

    /// H(x) = BLAKE2b-256, no key.
    static func hash(_ x: Bytes) -> Bytes { LibSodium.genericHash(outLen: 32, input: x) }

    /// H20(x) = BLAKE2b-160, no key.
    static func hash20(_ x: Bytes) -> Bytes { LibSodium.genericHash(outLen: 20, input: x) }

    /// `randombytes_buf(n)`.
    static func random(_ n: Int) -> Bytes { LibSodium.randomBytes(n) }

    // ---- §1.1 device keys ----------------------------------------------------------------------------------

    /// Ed25519 identity key pair (`sign`).
    static func signKeypair() throws -> KeyPair {
        let k = try LibSodium.signKeypair()
        return KeyPair(pk: k.pk, sk: k.sk)
    }

    /// Ed25519 key pair from a 32-byte seed: tests and vectors only.
    static func signSeedKeypair(seed: Bytes) throws -> KeyPair {
        let k = try LibSodium.signSeedKeypair(seed: seed)
        return KeyPair(pk: k.pk, sk: k.sk)
    }

    /// X25519 identity (`idx`) derived from the Ed25519 one.
    static func idxFromSign(_ sign: KeyPair) throws -> KeyPair {
        KeyPair(pk: try LibSodium.edPkToCurve(sign.pk), sk: try LibSodium.edSkToCurve(sign.sk))
    }

    /// X25519 public identity derived from an Ed25519 public key.
    static func idxPkFromSignPk(_ signPk: Bytes) throws -> Bytes { try LibSodium.edPkToCurve(signPk) }

    /// X25519 key pair for a signed prekey or an ephemeral key.
    static func boxKeypair() throws -> KeyPair {
        let k = try LibSodium.boxKeypair()
        return KeyPair(pk: k.pk, sk: k.sk)
    }

    /// X25519 key pair from a 32-byte seed: tests and vectors only.
    static func boxSeedKeypair(seed: Bytes) throws -> KeyPair {
        let k = try LibSodium.boxSeedKeypair(seed: seed)
        return KeyPair(pk: k.pk, sk: k.sk)
    }

    /// `spk_sig = sign(sign.sk, "HeySPK/v1" || spk_id_be32 || spk.pk)`.
    static func spkSignature(signSk: Bytes, spkId: Int, spkPk: Bytes) throws -> Bytes {
        try LibSodium.signDetached(message: spkSigInput(spkId: spkId, spkPk: spkPk), sk: signSk)
    }

    /// Night 5 (B5, N5-B5-3): a prekey id is a positive 32-bit number, 1 to 2^31 - 1: what the server accepts
    /// (`spk_id: ge=1, le=INT32_MAX`) and all an Android `Int` holds. The signature covers the id as 32 bits (`be32`),
    /// but the id in the JSON is 64 bits here, so id 1 + 2^32 carried the signature of id 1: a server passed an OLD
    /// prekey off as a newer one through `PrekeyRollback`, which then refused that device's real prekeys for good.
    static func validSpkId(_ spkId: Int) -> Bool { spkId >= 1 && spkId <= Int(Int32.max) }

    /// Checks a prekey signature. False for an id outside `validSpkId`, whatever the signature says.
    static func verifySpk(signPk: Bytes, spkId: Int, spkPk: Bytes, sig: Bytes) -> Bool {
        guard validSpkId(spkId) else { return false }
        return LibSodium.verifyDetached(signature: sig, message: spkSigInput(spkId: spkId, spkPk: spkPk), pk: signPk)
    }

    // ---- §1.2 certificates ---------------------------------------------------------------------------------

    /// `cert = sign(account.sign.sk, "HeyDevice/v1" || device_id_utf8 || device.sign.pk)`.
    static func makeCert(accountSignSk: Bytes, deviceId: String, deviceSignPk: Bytes) throws -> Bytes {
        try LibSodium.signDetached(message: certInput(deviceId: deviceId, deviceSignPk: deviceSignPk), sk: accountSignSk)
    }

    /// Checks a device certificate against the account identity key.
    static func verifyCert(accountSignPk: Bytes, deviceId: String, deviceSignPk: Bytes, cert: Bytes) -> Bool {
        LibSodium.verifyDetached(signature: cert, message: certInput(deviceId: deviceId, deviceSignPk: deviceSignPk), pk: accountSignPk)
    }

    /**
     * Checks one device of a `GET /api/keys/{user}` bundle (§5.1) against the account identity key: the cert must be the
     * identity key's signature over this device, and the prekey must be signed by the device. Nil if anything fails.
     */
    static func checkBundleDevice(identityPk: Bytes, deviceId: String, kind: String, signPkB64: String?, certB64: String?,
                                  spkId: Int, spkPkB64: String?, spkSigB64: String?) -> DeviceKeys? {
        guard let signPk = unb64(signPkB64), let cert = unb64(certB64),
              let spkPk = unb64(spkPkB64), let spkSig = unb64(spkSigB64) else { return nil }
        guard identityPk.count == 32, signPk.count == 32, spkPk.count == 32,
              !deviceId.trimmingCharacters(in: .whitespaces).isEmpty else { return nil }
        guard verifyCert(accountSignPk: identityPk, deviceId: deviceId, deviceSignPk: signPk, cert: cert) else { return nil }
        guard verifySpk(signPk: signPk, spkId: spkId, spkPk: spkPk, sig: spkSig) else { return nil }
        guard let idxPk = try? idxPkFromSignPk(signPk) else { return nil }
        return DeviceKeys(deviceId: deviceId, kind: kind, signPk: signPk, idxPk: idxPk, spkId: spkId, spkPk: spkPk)
    }

    // ---- §1.3 fingerprint, pair alias ----------------------------------------------------------------------

    /// fp(user) = H20("HeyFP/v1" || account_sign_pk), 20 bytes.
    static func fingerprint(_ accountSignPk: Bytes) -> Bytes { hash20(concat(utf8(fpDomain), accountSignPk)) }

    private static func groupsOf4(_ s: String) -> String {
        var parts = [String]()
        var current = ""
        for ch in s {
            current.append(ch)
            if current.count == 4 { parts.append(current); current = "" }
        }
        if !current.isEmpty { parts.append(current) }
        return parts.joined(separator: " ")
    }

    /// Short human form: the first 10 bytes as 5 groups of 4 hex ("a1b2 c3d4 …"), the same as the web shows.
    static func fingerprintShort(_ accountSignPk: Bytes) -> String {
        groupsOf4(String(hex(fingerprint(accountSignPk)).prefix(20)))
    }

    /// Full fingerprint as 10 groups of 4 hex.
    static func fingerprintFull(_ accountSignPk: Bytes) -> String { groupsOf4(hex(fingerprint(accountSignPk))) }

    /// pair = H20("HeyPair/v1" || min(pkA, pkB) || max(pkA, pkB)), 20 bytes.
    static func pairBytes(_ pkA: Bytes, _ pkB: Bytes) -> Bytes {
        let (lo, hi) = compareBytes(pkA, pkB) <= 0 ? (pkA, pkB) : (pkB, pkA)
        return hash20(concat(utf8(pairDomain), lo, hi))
    }

    /// "PAIR-XXXX-XXXX-XXXX-XXXX": the same on both phones, never produced by the server.
    static func pairAlias(_ pkA: Bytes, _ pkB: Bytes) -> String { pairAliasFromBytes(pairBytes(pkA, pkB)) }

    // ---- §2 envelopes --------------------------------------------------------------------------------------

    /// key = H("HeyMsgKey/v1" || dh1 || dh2 || dh3).
    static func messageKey(dh1: Bytes, dh2: Bytes, dh3: Bytes) -> Bytes { hash(concat(utf8(msgKeyDomain), dh1, dh2, dh3)) }

    /**
     * Seals `plaintext` for one recipient device. `eph` and `nonce` are only given by tests; the app draws fresh ones.
     * `dh1 = eph·spk, dh2 = idx·spk, dh3 = eph·idx, key = H("HeyMsgKey/v1" || dh1 || dh2 || dh3)`.
     */
    static func encryptEnvelope(senderDeviceId: String, senderIdxSk: Bytes, recipient: DeviceKeys, plaintext: Bytes,
                                eph: KeyPair? = nil, nonce: Bytes? = nil) throws -> Sealed {
        let e = try eph ?? boxKeypair()
        let dh1 = try LibSodium.scalarMult(n: e.sk, p: recipient.spkPk)
        let dh2 = try LibSodium.scalarMult(n: senderIdxSk, p: recipient.spkPk)
        let dh3 = try LibSodium.scalarMult(n: e.sk, p: recipient.idxPk)
        let key = messageKey(dh1: dh1, dh2: dh2, dh3: dh3)
        let n = nonce ?? random(24)
        let ephB64 = b64(e.pk)
        let ad = envelopeAd(senderDeviceId: senderDeviceId, recipientDeviceId: recipient.deviceId, ephB64: ephB64, spkId: recipient.spkId)
        let c = try LibSodium.aeadEncrypt(message: plaintext, ad: ad, nonce: n, key: key)
        let env = Envelope(dev: recipient.deviceId, fromDev: senderDeviceId, eph: ephB64, spk: recipient.spkId, n: b64(n), c: b64(c))
        return Sealed(envelope: env, ephPk: e.pk, dh1: dh1, dh2: dh2, dh3: dh3, key: key, ad: ad)
    }

    /**
     * Opens an envelope addressed to this device. `spkSkById` returns the secret half of the prekey the sender used
     * (current or previous, §4.3) or nil when it is gone. `senderIdxPk` is the sender device's X25519 identity from its
     * verified bundle entry (`dh2` is what proves the message came from that account). Nil on any failure: never throws.
     */
    static func decryptEnvelope(_ env: Envelope, myDeviceId: String, myIdxSk: Bytes,
                                spkSkById: (Int) -> Bytes?, senderIdxPk: Bytes) -> Bytes? {
        guard env.dev == myDeviceId, let spkSk = spkSkById(env.spk),
              let ephPk = unb64(env.eph), let nonce = unb64(env.n), let cipher = unb64(env.c),
              ephPk.count == 32, nonce.count == 24, senderIdxPk.count == 32 else { return nil }
        guard let dh1 = try? LibSodium.scalarMult(n: spkSk, p: ephPk),
              let dh2 = try? LibSodium.scalarMult(n: spkSk, p: senderIdxPk),
              let dh3 = try? LibSodium.scalarMult(n: myIdxSk, p: ephPk) else { return nil }
        let key = messageKey(dh1: dh1, dh2: dh2, dh3: dh3)
        let ad = envelopeAd(senderDeviceId: env.fromDev, recipientDeviceId: env.dev, ephB64: env.eph, spkId: env.spk)
        return LibSodium.aeadDecrypt(cipher: cipher, ad: ad, nonce: nonce, key: key)
    }

    // ---- §2.2 attachments ----------------------------------------------------------------------------------

    /// Encrypts a file once: `blob = aead(file, ad = "HeyFile/v1", nonce, key)`, `hash = H(blob)`.
    static func encryptFile(_ fileBytes: Bytes, key: Bytes? = nil, nonce: Bytes? = nil) throws -> FileCipher {
        let k = key ?? random(32)
        let n = nonce ?? random(24)
        let blob = try LibSodium.aeadEncrypt(message: fileBytes, ad: utf8(fileDomain), nonce: n, key: k)
        return FileCipher(key: k, nonce: n, blob: blob, hash: hash(blob))
    }

    /// Checks `H(blob) == hash` first, then opens the blob. Nil on a hash mismatch or a bad tag.
    static func decryptFile(_ blob: Bytes, key: Bytes, nonce: Bytes, hash expected: Bytes?) -> Bytes? {
        if let expected, !bytesEqual(hash(blob), expected) { return nil }
        guard key.count == 32, nonce.count == 24 else { return nil }
        return LibSodium.aeadDecrypt(cipher: blob, ad: utf8(fileDomain), nonce: nonce, key: key)
    }
}
