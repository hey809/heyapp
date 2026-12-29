package co.peacehaven.hey.crypto

import androidx.compose.runtime.mutableStateMapOf
import co.peacehaven.hey.net.Api
import co.peacehaven.hey.net.ApiError
import co.peacehaven.hey.net.Bundle
import co.peacehaven.hey.net.SealedKind
import kotlinx.serialization.json.Json

/** A message after this phone tried to open it. */
sealed interface Opened {
    /** Opened: [plain] is what the sender wrote (§2.1). */
    data class Ok(val plain: Plain) : Opened

    /** The server holds no envelope for this phone (sent before it was set up). */
    data object NoEnvelope : Opened

    /** There is an envelope but it doesn't open (wrong keys, prekey gone, tampered): "Couldn't open this message". */
    data object Failed : Opened
}

/**
 * Sealing and opening messages for this phone (PROTOCOL.md §2, §3), with the key bundles (§5.1) checked and the TOFU
 * table (§1.3) kept up to date. Everything here is on top of [HeyCrypto] (maths) and [KeyStore] (secrets).
 */
class E2ee(val crypto: HeyCrypto, val keys: KeyStore, private val api: Api) {

    val bundles = BundleCache()

    init {
        // B1: a message's kind is read from what it sealed (SealedKind). A snapshot map, so a chat already showing a
        // message the server mislabelled redraws as what it really is the moment it opens.
        SealedKind.useStore(mutableStateMapOf())
    }

    /** Called when a contact's identity key is seen for the first time or changed ([KeyStore.Seen.CHANGED] = re-issued). */
    var onLineSeen: (userId: String, seen: KeyStore.Seen) -> Unit = { _, _ -> }

    /** §2.1 JSON: unknown fields ignored; fields left at their default (the optional ones, null) are not written. */
    private val plainJson = Json { ignoreUnknownKeys = true }

    /** This phone's device id: the account's user id (§4.1). Null before keys exist. */
    val deviceId: String? get() = keys.owner

    // ---- bundles -------------------------------------------------------------------------------------------------

    /** [userId]'s checked bundle, from the cache unless [fresh]. Throws ApiError if the server refuses. */
    suspend fun bundle(userId: String, fresh: Boolean = false): VerifiedBundle {
        if (!fresh) bundles.get(userId)?.let { return it }
        // Night 5 (N5-B2-1): the answer must be about the user that was asked for, or nothing in it is used.
        val b = api.keys(userId)
        if (!BundleOwner.matches(userId, b.userId)) throw ApiError(BundleOwner.REFUSED)
        return accept(b)
    }

    /**
     * Every member's checked bundle for a group (§3), also cached per user. Night 2, SECURITY-AUDIT.md N2-M5: only for
     * users in [members] (the group's member list, as shown) — a bundle the server adds for anyone else is dropped
     * before it is even looked at (GroupRecipients).
     */
    suspend fun groupBundles(groupId: String, members: Set<String>): List<VerifiedBundle> {
        val all = api.groupKeys(groupId)
        val allowed = GroupRecipients.allowed(all.map { it.userId }, members, keys.owner)
        return all.filter { it.userId in allowed }.map { accept(it) }
    }

    /**
     * Checks a bundle from the server. A contact's devices are checked against the identity key the server gives (after
     * recording it in the TOFU table, which raises the "re-issued" alert if it changed). My own devices are checked against
     * MY key, never the server's word for it.
     */
    fun accept(b: Bundle): VerifiedBundle {
        val serverIdentity = HeyCrypto.unb64(b.identityPk)?.takeIf { it.size == 32 }
        val mine = b.userId == keys.owner
        if (!mine && serverIdentity != null) {
            val seen = keys.observe(b.userId, HeyCrypto.b64(serverIdentity))
            if (seen != KeyStore.Seen.SAME) onLineSeen(b.userId, seen)
        }
        val anchor = if (mine) keys.identity()?.pk else serverIdentity
        val checked = if (anchor == null) emptyList() else b.devices.mapNotNull { d ->
            crypto.checkBundleDevice(anchor, d.deviceId, d.kind, d.signPk, d.cert, d.spkId, d.spkPk, d.spkSig)
        }.distinctBy { it.deviceId }
            // Night 3 (SEC3, SEC2 "prekey rollback"): never an older prekey than one already seen for that device key.
            .filter { runCatching { keys.acceptPrekey(it.deviceId, HeyCrypto.b64(it.signPk), it.spkId) }.getOrDefault(true) }
        // Night 3 (SEC3, S5): a device I removed stays removed for my own messages, even if the server keeps listing it
        // (its certificate never expires). Contacts still need the signed device list (protocol v2) for their side.
        val devices = if (mine) RevokedDevices.filter(checked, keys.revokedDevices(), { it.deviceId }, { HeyCrypto.b64(it.signPk) }) else checked
        return VerifiedBundle(b.userId, if (mine) anchor else serverIdentity, devices).also { bundles.put(it) }
    }

    // ---- sealing -------------------------------------------------------------------------------------------------

    /**
     * The sealed JSON. Night 3 (SEC3, S9): padded with `"p":"…"` to a size bucket (Padding), so the server can't tell
     * "yes" from "no" by the envelope's length. Readers ignore the field (§2.1).
     */
    fun encode(plain: Plain): ByteArray {
        val raw = plainJson.encodeToString(Plain.serializer(), plain.copy(p = null)).toByteArray(Charsets.UTF_8)
        val fill = Padding.fill(raw.size)
        return plainJson.encodeToString(Plain.serializer(), plain.copy(p = ".".repeat(fill))).toByteArray(Charsets.UTF_8)
    }

    /** One envelope per certified device in [targets] (each device once). Throws if this phone has no keys. */
    fun sealAll(plain: Plain, targets: List<VerifiedBundle>): List<Envelope> {
        val me = keys.owner ?: throw IllegalStateException("This phone has no keys yet")
        val idx = keys.idx() ?: throw IllegalStateException("This phone has no keys yet")
        val bytes = encode(plain)
        return targets.flatMap { it.devices }.distinctBy { it.deviceId }.map { d ->
            crypto.encryptEnvelope(me, idx.sk, d, bytes).envelope
        }
    }

    // ---- opening -------------------------------------------------------------------------------------------------

    /**
     * Opens [env] (the copy for this phone) of a message sent by [senderId]. Never throws: a network problem while
     * looking up the sender device leaves the result [Opened.Failed] for this attempt only (callers may retry later).
     */
    suspend fun open(env: Envelope?, senderId: String): Opened {
        if (env == null) return Opened.NoEnvelope
        val me = keys.owner ?: return Opened.Failed
        val idx = keys.idx() ?: return Opened.Failed
        if (env.dev != me) return Opened.Failed
        for ((senderIdx, retiredAt) in senderIdxCandidates(senderId, env.fromDev)) {
            val bytes = crypto.decryptEnvelope(env, me, idx.sk, { keys.spkSk(it) }, senderIdx) ?: continue
            val plain = decode(bytes) ?: return Opened.Failed
            // Night 3 (SEC3, S3): opened only with an EARLIER identity key: accepted only if sealed before that key was
            // replaced on this phone (PreviousKeys). An in-person seal forgets earlier keys altogether (KeyStore.markVerified).
            if (retiredAt != CURRENT && !PreviousKeys.accepts(plain.sentAt, retiredAt)) return Opened.Failed
            // B1: remember what the sender sealed, so Message.kind is that and not the server's column.
            SealedKind.record(env, plain.t, plain.kind)
            return Opened.Ok(plain)
        }
        return Opened.Failed
    }

    fun decode(bytes: ByteArray): Plain? = runCatching {
        plainJson.decodeFromString(Plain.serializer(), String(bytes, Charsets.UTF_8))
    }.getOrNull()?.takeIf { it.v == 1 && (it.isText || it.isFile) }

    /**
     * The X25519 identity keys the sending device may have used, best first: this phone itself; the device in the sender's
     * checked bundle (refetched once if it isn't there); then, for a phone (device id = user id), its earlier identity
     * keys from the TOFU table, so messages from before a re-issue still open.
     */
    private suspend fun senderIdxCandidates(senderId: String, fromDev: String): List<Pair<ByteArray, Long?>> {
        // Each candidate with its limit: CURRENT (no limit) or, for an earlier key, when it was retired (null = unknown).
        val out = ArrayList<Pair<ByteArray, Long?>>(2)
        val me = keys.owner
        if (senderId == me && fromDev == me) keys.idx()?.pk?.let { out.add(it to CURRENT) }
        var device = (bundles.get(senderId) ?: bundles.stale(senderId))?.devices?.firstOrNull { it.deviceId == fromDev }
        if (device == null) {
            device = runCatching { bundle(senderId, fresh = true) }.getOrNull()?.devices?.firstOrNull { it.deviceId == fromDev }
        }
        device?.let { out.add(it.idxPk to CURRENT) }
        if (fromDev == senderId && senderId != me) {
            val line = keys.line(senderId)
            if (line != null) {
                for (old in line.previous) {
                    val pk = HeyCrypto.unb64(old)?.takeIf { it.size == 32 } ?: continue
                    val idxPk = runCatching { crypto.idxPkFromSignPk(pk) }.getOrNull() ?: continue
                    out.add(idxPk to line.retiredAt[old])
                }
            }
        }
        return out
    }

    private companion object {
        /** "No limit": the key in the sender's current, checked bundle (or this phone's own). */
        const val CURRENT = Long.MAX_VALUE
    }
}
