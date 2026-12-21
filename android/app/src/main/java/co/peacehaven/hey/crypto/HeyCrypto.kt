package co.peacehaven.hey.crypto

import com.goterl.lazysodium.LazySodium
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/*
 * Hey Protocol v1 (hey-server/PROTOCOL.md) — the maths, and nothing else.
 *
 * Pure functions over byte arrays built on libsodium: no Android classes, no storage, no network. The phone passes a
 * `LazySodiumAndroid`, the JVM unit test a `LazySodiumJava`; both are a `LazySodium`. Every operation is named after
 * the section of PROTOCOL.md it implements, and the test vectors (§7) pin every one of them byte-for-byte.
 */

/** A public/secret key pair (Ed25519: 32/64 bytes, X25519: 32/32 bytes). */
class Keys(val pk: ByteArray, val sk: ByteArray)

/** One certified device from a key bundle (§5.1), decoded and checked, with its X25519 identity derived (§1.1). */
class DeviceKeys(
    val deviceId: String,
    val kind: String,
    val signPk: ByteArray,
    val idxPk: ByteArray,
    val spkId: Int,
    val spkPk: ByteArray,
)

/** An attachment encrypted once (§2.2): what is uploaded ([blob]) and what travels inside the message ([key], [nonce], [hash]). */
class FileCipher(val key: ByteArray, val nonce: ByteArray, val blob: ByteArray, val hash: ByteArray)

/** The result of sealing one envelope, with the intermediate values the test vectors pin (§2). */
class Sealed(
    val envelope: Envelope,
    val ephPk: ByteArray,
    val dh1: ByteArray,
    val dh2: ByteArray,
    val dh3: ByteArray,
    val key: ByteArray,
    val ad: ByteArray,
)

/** One envelope exactly as the server stores it (§2). Binary fields are base64url without padding. */
@Serializable
data class Envelope(
    val dev: String,
    @SerialName("from_dev") val fromDev: String,
    val eph: String,
    val spk: Int,
    val n: String,
    val c: String,
)

/**
 * The plaintext inside an envelope (§2.1): `t` = "text" or "file". For a file, [key]/[nonce]/[hash] are base64url and
 * [kind] is image | video | audio | file | viewonce; [text] is the caption. Unknown fields from newer clients are ignored.
 */
@Serializable
data class Plain(
    val v: Int,
    val t: String,
    val text: String? = null,
    val kind: String? = null,
    val key: String? = null,
    val nonce: String? = null,
    val hash: String? = null,
    val name: String? = null,
    val mime: String? = null,
    val size: Long? = null,
    @SerialName("duration_ms") val durationMs: Long? = null,
    @SerialName("sent_at") val sentAt: Long = 0,
    /** 5.1 §2: the voice style a voice note was recorded with ("deep", "bright", "robot", "radio"); absent = real voice. */
    val voice: String? = null,
    /** 5.1 §3: sent with /silent — the recipient gets no sound or pop-up. Absent = false. */
    val silent: Boolean? = null,
    /**
     * 8.1 (SECURITY-AUDIT.md M1): a scheduled message (5.1 §7) seals the time it is due, unix ms. Lets it keep its
     * delivery position in the chat without trusting the server's clock (net/MessageOrder.kt). Absent = not scheduled.
     */
    @SerialName("deliver_at") val deliverAt: Long? = null,
    /**
     * Night 2 (SECURITY-AUDIT.md N2-M3, PROTOCOL.md §2.1, same as iPhone): the conversation this was written for —
     * [to] the recipient's user id in a one-to-one chat, [g] the group id in a group. Absent from older apps
     * (accepted); when present it must match where the server filed the message (crypto/SealedContext.kt).
     */
    val to: String? = null,
    val g: String? = null,
    /**
     * Night 3 (SEC3, SEC2 S9): padding — only '.' characters, so the sealed JSON reaches a size bucket (crypto/Padding).
     * Ignored by every reader; never shown.
     */
    val p: String? = null,
) {
    val isText: Boolean get() = t == "text"
    val isFile: Boolean get() = t == "file"
}

/** A parsed `hey://verify/…` or `hey://invite/…` QR (§1.3). [pk] is null for an old `hey://invite/<alias>` code. */
class HeyUrl(val type: String, val userId: String? = null, val alias: String? = null, val pk: ByteArray? = null)

/**
 * The libsodium calls Hey needs (§0), so the protocol code above them can be exercised against any backend.
 * [LazySodiumPrimitives] is the real one.
 */
interface Primitives {
    fun randomBytes(n: Int): ByteArray
    fun signKeypair(): Keys
    fun signSeedKeypair(seed: ByteArray): Keys
    fun edPkToCurve(pk: ByteArray): ByteArray
    fun edSkToCurve(sk: ByteArray): ByteArray
    fun boxKeypair(): Keys
    fun boxSeedKeypair(seed: ByteArray): Keys
    fun scalarMult(n: ByteArray, p: ByteArray): ByteArray
    fun genericHash(outLen: Int, input: ByteArray): ByteArray
    fun aeadEncrypt(message: ByteArray, ad: ByteArray, nonce: ByteArray, key: ByteArray): ByteArray
    /** Null when the tag does not verify. */
    fun aeadDecrypt(cipher: ByteArray, ad: ByteArray, nonce: ByteArray, key: ByteArray): ByteArray?
    fun signDetached(message: ByteArray, sk: ByteArray): ByteArray
    fun verifyDetached(signature: ByteArray, message: ByteArray, pk: ByteArray): Boolean
}

/** The real primitives: lazysodium (lazysodium-android on the phone, lazysodium-java in the unit test). */
class LazySodiumPrimitives(private val s: LazySodium) : Primitives {
    private fun ok(result: Boolean, what: String) {
        if (!result) throw IllegalStateException("libsodium: $what failed")
    }

    override fun randomBytes(n: Int): ByteArray = s.randomBytesBuf(n)

    override fun signKeypair(): Keys {
        val pk = ByteArray(32)
        val sk = ByteArray(64)
        ok(s.cryptoSignKeypair(pk, sk), "crypto_sign_keypair")
        return Keys(pk, sk)
    }

    override fun signSeedKeypair(seed: ByteArray): Keys {
        require(seed.size == 32) { "seed must be 32 bytes" }
        val pk = ByteArray(32)
        val sk = ByteArray(64)
        ok(s.cryptoSignSeedKeypair(pk, sk, seed), "crypto_sign_seed_keypair")
        return Keys(pk, sk)
    }

    override fun edPkToCurve(pk: ByteArray): ByteArray {
        require(pk.size == 32) { "ed25519 pk must be 32 bytes" }
        val out = ByteArray(32)
        ok(s.convertPublicKeyEd25519ToCurve25519(out, pk), "crypto_sign_ed25519_pk_to_curve25519")
        return out
    }

    override fun edSkToCurve(sk: ByteArray): ByteArray {
        require(sk.size == 64) { "ed25519 sk must be 64 bytes" }
        val out = ByteArray(32)
        ok(s.convertSecretKeyEd25519ToCurve25519(out, sk), "crypto_sign_ed25519_sk_to_curve25519")
        return out
    }

    override fun boxKeypair(): Keys {
        val pk = ByteArray(32)
        val sk = ByteArray(32)
        ok(s.cryptoBoxKeypair(pk, sk), "crypto_box_keypair")
        return Keys(pk, sk)
    }

    override fun boxSeedKeypair(seed: ByteArray): Keys {
        require(seed.size == 32) { "seed must be 32 bytes" }
        val pk = ByteArray(32)
        val sk = ByteArray(32)
        ok(s.cryptoBoxSeedKeypair(pk, sk, seed), "crypto_box_seed_keypair")
        return Keys(pk, sk)
    }

    override fun scalarMult(n: ByteArray, p: ByteArray): ByteArray {
        require(n.size == 32 && p.size == 32) { "x25519 keys must be 32 bytes" }
        val out = ByteArray(32)
        ok(s.cryptoScalarMult(out, n, p), "crypto_scalarmult")
        return out
    }

    override fun genericHash(outLen: Int, input: ByteArray): ByteArray {
        val out = ByteArray(outLen)
        ok(s.cryptoGenericHash(out, outLen, input, input.size.toLong(), null, 0), "crypto_generichash")
        return out
    }

    override fun aeadEncrypt(message: ByteArray, ad: ByteArray, nonce: ByteArray, key: ByteArray): ByteArray {
        require(nonce.size == 24 && key.size == 32) { "xchacha20 needs a 24-byte nonce and a 32-byte key" }
        val c = ByteArray(message.size + 16)
        ok(
            s.cryptoAeadXChaCha20Poly1305IetfEncrypt(c, null, message, message.size.toLong(), ad, ad.size.toLong(), null, nonce, key),
            "crypto_aead_xchacha20poly1305_ietf_encrypt",
        )
        return c
    }

    override fun aeadDecrypt(cipher: ByteArray, ad: ByteArray, nonce: ByteArray, key: ByteArray): ByteArray? {
        if (cipher.size < 16 || nonce.size != 24 || key.size != 32) return null
        val m = ByteArray(cipher.size - 16)
        val good = s.cryptoAeadXChaCha20Poly1305IetfDecrypt(m, null, null, cipher, cipher.size.toLong(), ad, ad.size.toLong(), nonce, key)
        return if (good) m else null
    }

    override fun signDetached(message: ByteArray, sk: ByteArray): ByteArray {
        require(sk.size == 64) { "ed25519 sk must be 64 bytes" }
        val sig = ByteArray(64)
        ok(s.cryptoSignDetached(sig, message, message.size.toLong(), sk), "crypto_sign_detached")
        return sig
    }

    override fun verifyDetached(signature: ByteArray, message: ByteArray, pk: ByteArray): Boolean {
        if (signature.size != 64 || pk.size != 32) return false
        return s.cryptoSignVerifyDetached(signature, message, message.size, pk)
    }
}

/** Hey Protocol v1 over a [Primitives] backend. */
class HeyCrypto(private val p: Primitives) {

    constructor(sodium: LazySodium) : this(LazySodiumPrimitives(sodium))

    companion object {
        const val SPK_DOMAIN = "HeySPK/v1"
        const val DEVICE_DOMAIN = "HeyDevice/v1"
        const val FP_DOMAIN = "HeyFP/v1"
        const val PAIR_DOMAIN = "HeyPair/v1"
        const val MSG_KEY_DOMAIN = "HeyMsgKey/v1"
        const val FILE_DOMAIN = "HeyFile/v1"

        /** Attachments: whole-file AEAD, so the plaintext limit stays 60 MB (§2.2). */
        const val MAX_FILE_BYTES = 60L * 1024 * 1024

        private const val B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        private const val B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

        // ---- §0 conventions: pure byte helpers, usable without a backend ------------------------------------

        /** bytes → base64url without padding (RFC 4648 §5). */
        fun b64(bytes: ByteArray): String {
            val sb = StringBuilder((bytes.size + 2) / 3 * 4)
            var i = 0
            while (i < bytes.size) {
                val b0 = bytes[i].toInt() and 0xFF
                val b1 = if (i + 1 < bytes.size) bytes[i + 1].toInt() and 0xFF else -1
                val b2 = if (i + 2 < bytes.size) bytes[i + 2].toInt() and 0xFF else -1
                sb.append(B64[b0 shr 2])
                sb.append(B64[((b0 and 0x03) shl 4) or (if (b1 >= 0) b1 shr 4 else 0)])
                if (b1 >= 0) sb.append(B64[((b1 and 0x0F) shl 2) or (if (b2 >= 0) b2 shr 6 else 0)])
                if (b2 >= 0) sb.append(B64[b2 and 0x3F])
                i += 3
            }
            return sb.toString()
        }

        /** base64url → bytes. Padding and the classic `+/` alphabet are tolerated; anything else returns null. */
        fun unb64(text: String?): ByteArray? {
            if (text == null) return null
            val t = text.trim().trimEnd('=').replace('+', '-').replace('/', '_')
            if (t.length % 4 == 1) return null
            val out = ByteArray(t.length * 6 / 8)
            var buffer = 0
            var bits = 0
            var o = 0
            for (ch in t) {
                val v = B64.indexOf(ch)
                if (v < 0) return null
                buffer = (buffer shl 6) or v
                bits += 6
                if (bits >= 8) {
                    bits -= 8
                    out[o++] = ((buffer shr bits) and 0xFF).toByte()
                }
            }
            return if (o == out.size) out else out.copyOf(o)
        }

        /** RFC 4648 base32 (A–Z2–7), no padding. */
        fun base32(bytes: ByteArray): String {
            val sb = StringBuilder((bytes.size * 8 + 4) / 5)
            var value = 0
            var bits = 0
            for (b in bytes) {
                value = ((value shl 8) or (b.toInt() and 0xFF)) and 0xFFFF
                bits += 8
                while (bits >= 5) {
                    sb.append(B32[(value shr (bits - 5)) and 31])
                    bits -= 5
                }
            }
            if (bits > 0) sb.append(B32[(value shl (5 - bits)) and 31])
            return sb.toString()
        }

        fun utf8(text: String): ByteArray = text.toByteArray(Charsets.UTF_8)

        fun be32(n: Int): ByteArray = byteArrayOf((n ushr 24).toByte(), (n ushr 16).toByte(), (n ushr 8).toByte(), n.toByte())

        fun concat(vararg parts: ByteArray): ByteArray {
            var n = 0
            for (part in parts) n += part.size
            val out = ByteArray(n)
            var o = 0
            for (part in parts) {
                System.arraycopy(part, 0, out, o, part.size)
                o += part.size
            }
            return out
        }

        fun hex(bytes: ByteArray): String {
            val sb = StringBuilder(bytes.size * 2)
            for (b in bytes) {
                val v = b.toInt() and 0xFF
                sb.append("0123456789abcdef"[v shr 4]).append("0123456789abcdef"[v and 0x0F])
            }
            return sb.toString()
        }

        /** Lexicographic compare of raw bytes (unsigned), the `min/max` of §1.3. */
        fun compareBytes(a: ByteArray, b: ByteArray): Int {
            val n = minOf(a.size, b.size)
            for (i in 0 until n) {
                val x = a[i].toInt() and 0xFF
                val y = b[i].toInt() and 0xFF
                if (x != y) return if (x < y) -1 else 1
            }
            return a.size.compareTo(b.size)
        }

        fun bytesEqual(a: ByteArray?, b: ByteArray?): Boolean {
            if (a == null || b == null || a.size != b.size) return false
            var diff = 0
            for (i in a.indices) diff = diff or (a[i].toInt() xor b[i].toInt())
            return diff == 0
        }

        fun spkSigInput(spkId: Int, spkPk: ByteArray): ByteArray = concat(utf8(SPK_DOMAIN), be32(spkId), spkPk)

        fun certInput(deviceId: String, deviceSignPk: ByteArray): ByteArray = concat(utf8(DEVICE_DOMAIN), utf8(deviceId), deviceSignPk)

        /** The associated data of one envelope: `S.device_id|R.device_id|b64url(eph.pk)|spk_id` (§2). */
        fun envelopeAd(senderDeviceId: String, recipientDeviceId: String, ephB64: String, spkId: Int): ByteArray =
            utf8("$senderDeviceId|$recipientDeviceId|$ephB64|$spkId")

        /** `hey://verify/<user_id>/<account_sign_pk_b64url>` (§1.3). */
        fun verifyUrl(userId: String, accountSignPk: ByteArray): String = "hey://verify/$userId/${b64(accountSignPk)}"

        /** `hey://invite/<alias>/<account_sign_pk_b64url>` (§1.3). */
        fun inviteUrl(alias: String, accountSignPk: ByteArray): String = "hey://invite/$alias/${b64(accountSignPk)}"

        private val VERIFY_RE = Regex("^hey://verify/([^/\\s]+)/([A-Za-z0-9_-]+)$")
        private val INVITE_RE = Regex("^hey://invite/([^/\\s]+)/([A-Za-z0-9_-]+)$")
        private val OLD_INVITE_RE = Regex("^hey://invite/([^/\\s]+)$")

        /** Parses a verify / invite QR. Null if the text is not one (or carries a bad key). */
        fun parseHeyUrl(text: String?): HeyUrl? {
            val t = text?.trim().orEmpty()
            VERIFY_RE.matchEntire(t)?.let { m ->
                val pk = unb64(m.groupValues[2]) ?: return null
                return if (pk.size == 32) HeyUrl("verify", userId = m.groupValues[1], pk = pk) else null
            }
            INVITE_RE.matchEntire(t)?.let { m ->
                val pk = unb64(m.groupValues[2]) ?: return null
                return if (pk.size == 32) HeyUrl("invite", alias = m.groupValues[1], pk = pk) else null
            }
            OLD_INVITE_RE.matchEntire(t)?.let { m -> return HeyUrl("invite", alias = m.groupValues[1]) }
            return null
        }

        /** "PAIR-XXXX-XXXX-XXXX-XXXX" from the first 10 bytes of `pair` (§1.3). */
        fun pairAliasFromBytes(pair: ByteArray): String {
            val s = base32(pair.copyOf(10))
            return "PAIR-${s.substring(0, 4)}-${s.substring(4, 8)}-${s.substring(8, 12)}-${s.substring(12, 16)}"
        }
    }

    // ---- §0 hashes & random ---------------------------------------------------------------------------------

    /** H(x) = BLAKE2b-256, no key. */
    fun hash(x: ByteArray): ByteArray = p.genericHash(32, x)

    /** H20(x) = BLAKE2b-160, no key. */
    fun hash20(x: ByteArray): ByteArray = p.genericHash(20, x)

    fun random(n: Int): ByteArray = p.randomBytes(n)

    // ---- §1.1 device keys ---------------------------------------------------------------------------------------

    /** Ed25519 identity key pair (`sign`). */
    fun signKeypair(): Keys = p.signKeypair()

    /** Ed25519 key pair from a 32-byte seed: tests and vectors only. */
    fun signSeedKeypair(seed: ByteArray): Keys = p.signSeedKeypair(seed)

    /** X25519 identity (`idx`) derived from the Ed25519 one. */
    fun idxFromSign(sign: Keys): Keys = Keys(p.edPkToCurve(sign.pk), p.edSkToCurve(sign.sk))

    fun idxPkFromSignPk(signPk: ByteArray): ByteArray = p.edPkToCurve(signPk)

    /** X25519 key pair for a signed prekey or an ephemeral key. */
    fun boxKeypair(): Keys = p.boxKeypair()

    /** X25519 key pair from a 32-byte seed: tests and vectors only. */
    fun boxSeedKeypair(seed: ByteArray): Keys = p.boxSeedKeypair(seed)

    /** `spk_sig = sign(sign.sk, "HeySPK/v1" || spk_id_be32 || spk.pk)`. */
    fun spkSignature(signSk: ByteArray, spkId: Int, spkPk: ByteArray): ByteArray = p.signDetached(spkSigInput(spkId, spkPk), signSk)

    fun verifySpk(signPk: ByteArray, spkId: Int, spkPk: ByteArray, sig: ByteArray): Boolean =
        runCatching { p.verifyDetached(sig, spkSigInput(spkId, spkPk), signPk) }.getOrDefault(false)

    // ---- §1.2 certificates --------------------------------------------------------------------------------------

    /** `cert = sign(account.sign.sk, "HeyDevice/v1" || device_id_utf8 || device.sign.pk)`. */
    fun makeCert(accountSignSk: ByteArray, deviceId: String, deviceSignPk: ByteArray): ByteArray =
        p.signDetached(certInput(deviceId, deviceSignPk), accountSignSk)

    fun verifyCert(accountSignPk: ByteArray, deviceId: String, deviceSignPk: ByteArray, cert: ByteArray): Boolean =
        runCatching { p.verifyDetached(cert, certInput(deviceId, deviceSignPk), accountSignPk) }.getOrDefault(false)

    /**
     * Checks one device of a `GET /api/keys/{user}` bundle (§5.1) against the account identity key: the cert must be
     * the identity key's signature over this device, and the prekey must be signed by the device. Null if anything fails.
     */
    fun checkBundleDevice(
        identityPk: ByteArray,
        deviceId: String,
        kind: String,
        signPkB64: String?,
        certB64: String?,
        spkId: Int,
        spkPkB64: String?,
        spkSigB64: String?,
    ): DeviceKeys? {
        val signPk = unb64(signPkB64) ?: return null
        val cert = unb64(certB64) ?: return null
        val spkPk = unb64(spkPkB64) ?: return null
        val spkSig = unb64(spkSigB64) ?: return null
        if (identityPk.size != 32 || signPk.size != 32 || spkPk.size != 32 || deviceId.isBlank()) return null
        if (!verifyCert(identityPk, deviceId, signPk, cert)) return null
        if (!verifySpk(signPk, spkId, spkPk, spkSig)) return null
        val idxPk = runCatching { idxPkFromSignPk(signPk) }.getOrNull() ?: return null
        return DeviceKeys(deviceId, kind, signPk, idxPk, spkId, spkPk)
    }

    // ---- §1.3 fingerprint, pair alias ---------------------------------------------------------------------------

    /** fp(user) = H20("HeyFP/v1" || account_sign_pk), 20 bytes. */
    fun fingerprint(accountSignPk: ByteArray): ByteArray = hash20(concat(utf8(FP_DOMAIN), accountSignPk))

    /** Short human form: the first 10 bytes as 5 groups of 4 hex ("a1b2 c3d4 …"), the same as the web shows. */
    fun fingerprintShort(accountSignPk: ByteArray): String = hex(fingerprint(accountSignPk)).substring(0, 20).chunked(4).joinToString(" ")

    /** Full fingerprint as 10 groups of 4 hex. */
    fun fingerprintFull(accountSignPk: ByteArray): String = hex(fingerprint(accountSignPk)).chunked(4).joinToString(" ")

    /** pair = H20("HeyPair/v1" || min(pkA, pkB) || max(pkA, pkB)), 20 bytes. */
    fun pairBytes(pkA: ByteArray, pkB: ByteArray): ByteArray {
        val (lo, hi) = if (compareBytes(pkA, pkB) <= 0) pkA to pkB else pkB to pkA
        return hash20(concat(utf8(PAIR_DOMAIN), lo, hi))
    }

    /** "PAIR-XXXX-XXXX-XXXX-XXXX": the same on both phones, never produced by the server. */
    fun pairAlias(pkA: ByteArray, pkB: ByteArray): String = pairAliasFromBytes(pairBytes(pkA, pkB))

    // ---- §2 envelopes -------------------------------------------------------------------------------------------

    /**
     * Seals [plaintext] for one recipient device. [eph] and [nonce] are only given by tests; the phone draws fresh ones.
     * `dh1 = eph·spk, dh2 = idx·spk, dh3 = eph·idx, key = H("HeyMsgKey/v1" || dh1 || dh2 || dh3)`.
     */
    fun encryptEnvelope(
        senderDeviceId: String,
        senderIdxSk: ByteArray,
        recipient: DeviceKeys,
        plaintext: ByteArray,
        eph: Keys? = null,
        nonce: ByteArray? = null,
    ): Sealed {
        val e = eph ?: p.boxKeypair()
        val dh1 = p.scalarMult(e.sk, recipient.spkPk)
        val dh2 = p.scalarMult(senderIdxSk, recipient.spkPk)
        val dh3 = p.scalarMult(e.sk, recipient.idxPk)
        val key = messageKey(dh1, dh2, dh3)
        val n = nonce ?: p.randomBytes(24)
        val ephB64 = b64(e.pk)
        val ad = envelopeAd(senderDeviceId, recipient.deviceId, ephB64, recipient.spkId)
        val c = p.aeadEncrypt(plaintext, ad, n, key)
        val envelope = Envelope(dev = recipient.deviceId, fromDev = senderDeviceId, eph = ephB64, spk = recipient.spkId, n = b64(n), c = b64(c))
        return Sealed(envelope, e.pk, dh1, dh2, dh3, key, ad)
    }

    /** key = H("HeyMsgKey/v1" || dh1 || dh2 || dh3). */
    fun messageKey(dh1: ByteArray, dh2: ByteArray, dh3: ByteArray): ByteArray = hash(concat(utf8(MSG_KEY_DOMAIN), dh1, dh2, dh3))

    /**
     * Opens an envelope addressed to this device. [spkSkById] returns the secret half of the prekey the sender used
     * (current or previous, §4.3) or null when it is gone. [senderIdxPk] is the sender device's X25519 identity from its
     * verified bundle entry (`dh2` is what proves the message came from that account). Null on any failure: never throws.
     */
    fun decryptEnvelope(
        env: Envelope,
        myDeviceId: String,
        myIdxSk: ByteArray,
        spkSkById: (Int) -> ByteArray?,
        senderIdxPk: ByteArray,
    ): ByteArray? {
        if (env.dev != myDeviceId) return null
        val spkSk = spkSkById(env.spk) ?: return null
        val ephPk = unb64(env.eph) ?: return null
        val nonce = unb64(env.n) ?: return null
        val cipher = unb64(env.c) ?: return null
        if (ephPk.size != 32 || nonce.size != 24 || senderIdxPk.size != 32) return null
        return runCatching {
            val dh1 = p.scalarMult(spkSk, ephPk)
            val dh2 = p.scalarMult(spkSk, senderIdxPk)
            val dh3 = p.scalarMult(myIdxSk, ephPk)
            val key = messageKey(dh1, dh2, dh3)
            val ad = envelopeAd(env.fromDev, env.dev, env.eph, env.spk)
            p.aeadDecrypt(cipher, ad, nonce, key)
        }.getOrNull()
    }

    // ---- §2.2 attachments ---------------------------------------------------------------------------------------

    /** Encrypts a file once: `blob = aead(file, ad = "HeyFile/v1", nonce, key)`, `hash = H(blob)`. */
    fun encryptFile(fileBytes: ByteArray, key: ByteArray? = null, nonce: ByteArray? = null): FileCipher {
        val k = key ?: p.randomBytes(32)
        val n = nonce ?: p.randomBytes(24)
        val blob = p.aeadEncrypt(fileBytes, utf8(FILE_DOMAIN), n, k)
        return FileCipher(k, n, blob, hash(blob))
    }

    /** Checks `H(blob) == hash` first, then opens the blob. Null on a hash mismatch or a bad tag. */
    fun decryptFile(blob: ByteArray, key: ByteArray, nonce: ByteArray, hash: ByteArray?): ByteArray? {
        if (hash != null && !bytesEqual(hash(blob), hash)) return null
        if (key.size != 32 || nonce.size != 24) return null
        return runCatching { p.aeadDecrypt(blob, utf8(FILE_DOMAIN), nonce, key) }.getOrNull()
    }
}
