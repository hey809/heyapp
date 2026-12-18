import Foundation
// The raw libsodium C API from swift-sodium's prebuilt Clibsodium.xcframework (see project.yml).
// Implementation-only: no libsodium type ever appears in Hey's own declarations, so importing the Hey module
// (e.g. `@testable import Hey` in HeyTests) never needs the C module.
#if canImport(Clibsodium)
@_implementationOnly import Clibsodium
#else
@_implementationOnly import _Clibsodium
#endif

/// Raw bytes. Every protocol value is handled as `[UInt8]`; `Data` only at the network / file edges.
typealias Bytes = [UInt8]

/// A libsodium call failed (bad key length, an all-zero DH result, …). Messages are for logs, not for people.
struct SodiumError: Error, CustomStringConvertible {
    let description: String
}

/// The libsodium primitives Hey Protocol v1 needs (PROTOCOL.md §0), each a thin, checked wrapper over the C function
/// of the same name — the same calls lazysodium makes on Android and libsodium.js makes on the web.
enum LibSodium {

    /// `sodium_init()` once per process (thread-safe: Swift runs a static `let` initialiser exactly once).
    private static let initialised: Bool = {
        let rc = sodium_init()
        precondition(rc >= 0, "libsodium could not be initialised")
        return true
    }()

    @inline(__always) private static func ready() { _ = initialised }

    // ---- pointer helpers: never hand libsodium a nil pointer, even for an empty buffer ----

    private static func withIn<R>(_ b: Bytes, _ body: (UnsafePointer<UInt8>) throws -> R) rethrows -> R {
        if b.isEmpty {
            var zero: UInt8 = 0
            return try withUnsafePointer(to: &zero) { try body($0) }
        }
        return try b.withUnsafeBufferPointer { try body($0.baseAddress!) }
    }

    private static func withOut<R>(_ b: inout Bytes, _ body: (UnsafeMutablePointer<UInt8>) throws -> R) rethrows -> R {
        if b.isEmpty {
            var zero: UInt8 = 0
            return try withUnsafeMutablePointer(to: &zero) { try body($0) }
        }
        return try b.withUnsafeMutableBufferPointer { try body($0.baseAddress!) }
    }

    private static func check(_ rc: Int32, _ what: String) throws {
        if rc != 0 { throw SodiumError(description: "libsodium: \(what) failed") }
    }

    // ---- random ----

    /// `randombytes_buf`.
    static func randomBytes(_ n: Int) -> Bytes {
        ready()
        var out = Bytes(repeating: 0, count: n)
        if n > 0 {
            out.withUnsafeMutableBytes { randombytes_buf($0.baseAddress!, n) }
        }
        return out
    }

    // ---- Ed25519 ----

    /// `crypto_sign_keypair` → (pk 32, sk 64).
    static func signKeypair() throws -> (pk: Bytes, sk: Bytes) {
        ready()
        var pk = Bytes(repeating: 0, count: 32)
        var sk = Bytes(repeating: 0, count: 64)
        let rc = withOut(&pk) { p in withOut(&sk) { s in crypto_sign_keypair(p, s) } }
        try check(rc, "crypto_sign_keypair")
        return (pk, sk)
    }

    /// `crypto_sign_seed_keypair` (tests / vectors only).
    static func signSeedKeypair(seed: Bytes) throws -> (pk: Bytes, sk: Bytes) {
        ready()
        guard seed.count == 32 else { throw SodiumError(description: "seed must be 32 bytes") }
        var pk = Bytes(repeating: 0, count: 32)
        var sk = Bytes(repeating: 0, count: 64)
        let rc = withOut(&pk) { p in withOut(&sk) { s in withIn(seed) { sd in crypto_sign_seed_keypair(p, s, sd) } } }
        try check(rc, "crypto_sign_seed_keypair")
        return (pk, sk)
    }

    /// `crypto_sign_detached` → 64-byte signature.
    static func signDetached(message: Bytes, sk: Bytes) throws -> Bytes {
        ready()
        guard sk.count == 64 else { throw SodiumError(description: "ed25519 sk must be 64 bytes") }
        var sig = Bytes(repeating: 0, count: 64)
        let rc = withOut(&sig) { sp in
            withIn(message) { mp in
                withIn(sk) { kp in crypto_sign_detached(sp, nil, mp, UInt64(message.count), kp) }
            }
        }
        try check(rc, "crypto_sign_detached")
        return sig
    }

    /// `crypto_sign_verify_detached`. False for wrong lengths too (never throws).
    static func verifyDetached(signature: Bytes, message: Bytes, pk: Bytes) -> Bool {
        ready()
        guard signature.count == 64, pk.count == 32 else { return false }
        let rc = withIn(signature) { sp in
            withIn(message) { mp in
                withIn(pk) { kp in crypto_sign_verify_detached(sp, mp, UInt64(message.count), kp) }
            }
        }
        return rc == 0
    }

    /// `crypto_sign_ed25519_pk_to_curve25519`.
    static func edPkToCurve(_ pk: Bytes) throws -> Bytes {
        ready()
        guard pk.count == 32 else { throw SodiumError(description: "ed25519 pk must be 32 bytes") }
        var out = Bytes(repeating: 0, count: 32)
        let rc = withOut(&out) { o in withIn(pk) { p in crypto_sign_ed25519_pk_to_curve25519(o, p) } }
        try check(rc, "crypto_sign_ed25519_pk_to_curve25519")
        return out
    }

    /// `crypto_sign_ed25519_sk_to_curve25519`.
    static func edSkToCurve(_ sk: Bytes) throws -> Bytes {
        ready()
        guard sk.count == 64 else { throw SodiumError(description: "ed25519 sk must be 64 bytes") }
        var out = Bytes(repeating: 0, count: 32)
        let rc = withOut(&out) { o in withIn(sk) { s in crypto_sign_ed25519_sk_to_curve25519(o, s) } }
        try check(rc, "crypto_sign_ed25519_sk_to_curve25519")
        return out
    }

    // ---- X25519 ----

    /// `crypto_box_keypair` → (pk 32, sk 32).
    static func boxKeypair() throws -> (pk: Bytes, sk: Bytes) {
        ready()
        var pk = Bytes(repeating: 0, count: 32)
        var sk = Bytes(repeating: 0, count: 32)
        let rc = withOut(&pk) { p in withOut(&sk) { s in crypto_box_keypair(p, s) } }
        try check(rc, "crypto_box_keypair")
        return (pk, sk)
    }

    /// `crypto_box_seed_keypair` (tests / vectors only).
    static func boxSeedKeypair(seed: Bytes) throws -> (pk: Bytes, sk: Bytes) {
        ready()
        guard seed.count == 32 else { throw SodiumError(description: "seed must be 32 bytes") }
        var pk = Bytes(repeating: 0, count: 32)
        var sk = Bytes(repeating: 0, count: 32)
        let rc = withOut(&pk) { p in withOut(&sk) { s in withIn(seed) { sd in crypto_box_seed_keypair(p, s, sd) } } }
        try check(rc, "crypto_box_seed_keypair")
        return (pk, sk)
    }

    /// `crypto_scalarmult(n, p)`. Throws for an all-zero result (a low-order point), as libsodium does.
    static func scalarMult(n: Bytes, p: Bytes) throws -> Bytes {
        ready()
        guard n.count == 32, p.count == 32 else { throw SodiumError(description: "x25519 keys must be 32 bytes") }
        var q = Bytes(repeating: 0, count: 32)
        let rc = withOut(&q) { qp in withIn(n) { np in withIn(p) { pp in crypto_scalarmult(qp, np, pp) } } }
        try check(rc, "crypto_scalarmult")
        return q
    }

    // ---- BLAKE2b ----

    /// `crypto_generichash(outLen, input)` with no key.
    static func genericHash(outLen: Int, input: Bytes) -> Bytes {
        ready()
        var out = Bytes(repeating: 0, count: outLen)
        let rc = withOut(&out) { o in
            withIn(input) { i in crypto_generichash(o, outLen, i, UInt64(input.count), nil, 0) }
        }
        precondition(rc == 0, "crypto_generichash failed (bad output length \(outLen))")
        return out
    }

    // ---- XChaCha20-Poly1305 (IETF), tag appended ----

    /// `crypto_aead_xchacha20poly1305_ietf_encrypt` → ciphertext ‖ 16-byte tag.
    static func aeadEncrypt(message: Bytes, ad: Bytes, nonce: Bytes, key: Bytes) throws -> Bytes {
        ready()
        guard nonce.count == 24, key.count == 32 else {
            throw SodiumError(description: "xchacha20 needs a 24-byte nonce and a 32-byte key")
        }
        var c = Bytes(repeating: 0, count: message.count + 16)
        var clen: UInt64 = 0
        let rc = withOut(&c) { cp in
            withIn(message) { mp in
                withIn(ad) { ap in
                    withIn(nonce) { np in
                        withIn(key) { kp in
                            crypto_aead_xchacha20poly1305_ietf_encrypt(
                                cp, &clen, mp, UInt64(message.count), ap, UInt64(ad.count), nil, np, kp
                            )
                        }
                    }
                }
            }
        }
        try check(rc, "crypto_aead_xchacha20poly1305_ietf_encrypt")
        return Array(c.prefix(Int(clen)))
    }

    /// `crypto_aead_xchacha20poly1305_ietf_decrypt`. Nil when the tag does not verify (or lengths are wrong).
    static func aeadDecrypt(cipher: Bytes, ad: Bytes, nonce: Bytes, key: Bytes) -> Bytes? {
        ready()
        guard cipher.count >= 16, nonce.count == 24, key.count == 32 else { return nil }
        var m = Bytes(repeating: 0, count: cipher.count - 16)
        var mlen: UInt64 = 0
        let rc = withOut(&m) { mp in
            withIn(cipher) { cp in
                withIn(ad) { ap in
                    withIn(nonce) { np in
                        withIn(key) { kp in
                            crypto_aead_xchacha20poly1305_ietf_decrypt(
                                mp, &mlen, nil, cp, UInt64(cipher.count), ap, UInt64(ad.count), np, kp
                            )
                        }
                    }
                }
            }
        }
        guard rc == 0 else { return nil }
        return Array(m.prefix(Int(mlen)))
    }

    // ---- hygiene ----

    /// `sodium_memzero`: overwrite a secret in place.
    static func wipe(_ b: inout Bytes) {
        guard !b.isEmpty else { return }
        b.withUnsafeMutableBytes { sodium_memzero($0.baseAddress!, $0.count) }
    }
}
