package co.peacehaven.hey.crypto

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import co.peacehaven.hey.net.ViewOnceRecord

/**
 * What this phone keeps for end-to-end encryption (PROTOCOL.md §1), never sent anywhere:
 * - its device keys: `sign` (the account identity, Ed25519) and the current + previous signed prekey with their dates;
 * - the TOFU table: for every contact the account identity key first seen, whether the line was verified on this
 *   phone (scanned QR / invite QR), and when.
 *
 * Stored in `EncryptedSharedPreferences` ("hey.keys"): values are AES-256-GCM encrypted with a master key that lives
 * in the Android Keystore. Binary values are base64url strings. The keys belong to one account: signing in with a
 * different account on this phone starts over with new keys.
 */
class KeyStore(context: Context, private val crypto: HeyCrypto) {

    private val prefs: SharedPreferences = open(context)

    /** Night 3 (SEC3, S7): the replay ledger's file, in the app's private files (nonces are not secret). */
    private val ledgerFile = java.io.File(context.applicationContext.filesDir, "hey.nonces")

    private val json = Json { ignoreUnknownKeys = true }

    /** A contact's line as this phone sees it. [pk] = their account identity key (base64url). */
    @Serializable
    data class Line(
        val pk: String,
        val verified: Boolean = false,
        @SerialName("first_seen") val firstSeen: Long = 0,
        @SerialName("verified_at") val verifiedAt: Long = 0,
        /** True after their key changed, until the line is verified again (drives the alert pill). */
        val reissued: Boolean = false,
        /** Earlier identity keys (newest first, max 3): their old messages still open after a re-issue. */
        val previous: List<String> = emptyList(),
        /**
         * Night 3 (SEC3, SEC2 S3): when this phone saw each [previous] key replaced (key → unix ms). A message that opens
         * only with an earlier key must have been sealed before that moment (PreviousKeys).
         */
        @SerialName("retired_at") val retiredAt: Map<String, Long> = emptyMap(),
        /**
         * Night 3 (SEC3, SEC2 S4): this line was VERIFIED and its key then changed. Nothing is sealed to this contact
         * until the person accepts the new key ([acceptNewKey]) or verifies the line again in person (KeyHold).
         */
        val held: Boolean = false,
    )

    /** What a fresh look at someone's key did to their line. */
    enum class Seen { FIRST, SAME, CHANGED }

    // ---- device keys -------------------------------------------------------------------------------------------

    /** The account this phone's keys belong to (its user id = the phone's device id, §4.1). */
    val owner: String? get() = prefs.getString(OWNER, null)

    /** This phone's identity key pair, or null before [ensureKeys]. */
    fun identity(): Keys? {
        val pk = HeyCrypto.unb64(prefs.getString(SIGN_PK, null)) ?: return null
        val sk = HeyCrypto.unb64(prefs.getString(SIGN_SK, null)) ?: return null
        return if (pk.size == 32 && sk.size == 64) Keys(pk, sk) else null
    }

    private var idxCache: Keys? = null

    /** X25519 identity derived from [identity] (§1.1), cached. */
    fun idx(): Keys? {
        idxCache?.let { return it }
        val sign = identity() ?: return null
        return crypto.idxFromSign(sign).also { idxCache = it }
    }

    /**
     * Makes sure this phone holds keys for [userId]: new keys on first use or for a different account (that wipes the
     * old account's keys and TOFU table). Returns true when new keys were made (the phone must register them).
     */
    @Synchronized
    fun ensureKeys(userId: String, now: Long = System.currentTimeMillis()): Boolean {
        if (owner == userId && identity() != null && currentSpkId() > 0) return false
        val sign = crypto.signKeypair()
        val spk = crypto.boxKeypair()
        val spkId = 1
        prefs.edit().clear()
            .putString(OWNER, userId)
            .putString(SIGN_PK, HeyCrypto.b64(sign.pk))
            .putString(SIGN_SK, HeyCrypto.b64(sign.sk))
            .putInt(SPK_ID, spkId)
            .putString(SPK_PK, HeyCrypto.b64(spk.pk))
            .putString(SPK_SK, HeyCrypto.b64(spk.sk))
            .putLong(SPK_AT, now)
            .commit()
        idxCache = null
        openedCache = null // the clear() above took the previous account's view-once record with its keys
        contextCache.clear()
        forgetLedger()
        return true
    }

    /** The server accepted these keys for [userId] (POST /api/keys/device). */
    fun markRegistered(userId: String) {
        prefs.edit().putString(REGISTERED, "$userId|${prefs.getString(SIGN_PK, "")}").apply()
    }

    /** True once the server has this phone's current identity key. */
    fun isRegistered(userId: String): Boolean = prefs.getString(REGISTERED, null) == "$userId|${prefs.getString(SIGN_PK, "")}"

    fun currentSpkId(): Int = prefs.getInt(SPK_ID, 0)

    fun currentSpkPk(): ByteArray? = HeyCrypto.unb64(prefs.getString(SPK_PK, null))

    /** `spk_sig` for the current prekey (made on demand from the stored keys). */
    fun currentSpkSig(): ByteArray? {
        val sign = identity() ?: return null
        val pk = currentSpkPk() ?: return null
        return crypto.spkSignature(sign.sk, currentSpkId(), pk)
    }

    /**
     * The secret half of prekey [id]: the current one, or the previous one for 14 days after it was replaced (§4.3).
     * Null for anything older: those envelopes can't be opened any more.
     */
    fun spkSk(id: Int, now: Long = System.currentTimeMillis()): ByteArray? {
        if (id == currentSpkId()) return HeyCrypto.unb64(prefs.getString(SPK_SK, null))
        if (id == prefs.getInt(PREV_SPK_ID, 0) && now < prefs.getLong(PREV_SPK_UNTIL, 0)) return HeyCrypto.unb64(prefs.getString(PREV_SPK_SK, null))
        return null
    }

    /** A new prekey waiting to be uploaded; [commitPrekey] makes it current once the server took it. */
    class PendingSpk(val id: Int, val keys: Keys, val sig: ByteArray)

    /** Due at most once per 7 days (§4.3). */
    fun prekeyDue(now: Long = System.currentTimeMillis()): Boolean = now - prefs.getLong(SPK_AT, 0) >= ROTATE_MS

    fun newPrekey(): PendingSpk? {
        val sign = identity() ?: return null
        val id = currentSpkId() + 1
        val kp = crypto.boxKeypair()
        return PendingSpk(id, kp, crypto.spkSignature(sign.sk, id, kp.pk))
    }

    @Synchronized
    fun commitPrekey(p: PendingSpk, now: Long = System.currentTimeMillis()) {
        prefs.edit()
            .putInt(PREV_SPK_ID, currentSpkId())
            .putString(PREV_SPK_SK, prefs.getString(SPK_SK, null))
            .putLong(PREV_SPK_UNTIL, now + KEEP_PREVIOUS_MS)
            .putInt(SPK_ID, p.id)
            .putString(SPK_PK, HeyCrypto.b64(p.keys.pk))
            .putString(SPK_SK, HeyCrypto.b64(p.keys.sk))
            .putLong(SPK_AT, now)
            .commit()
    }

    // ---- TOFU (§1.3) ----------------------------------------------------------------------------------------------

    fun line(userId: String): Line? =
        prefs.getString(TOFU + userId, null)?.let { runCatching { json.decodeFromString(Line.serializer(), it) }.getOrNull() }

    private fun save(userId: String, line: Line) {
        prefs.edit().putString(TOFU + userId, json.encodeToString(Line.serializer(), line)).apply()
    }

    /** All lines this phone knows (user id → line). */
    fun lines(): Map<String, Line> = prefs.all.keys.filter { it.startsWith(TOFU) }.mapNotNull { k ->
        val id = k.removePrefix(TOFU)
        line(id)?.let { id to it }
    }.toMap()

    /**
     * The server says [userId]'s identity key is [pk]. First time: remembered. Same: nothing. Different: the new key is
     * used from now on, the seal drops and the line is marked re-issued until it is verified again.
     */
    @Synchronized
    fun observe(userId: String, pk: String, now: Long = System.currentTimeMillis()): Seen {
        val known = line(userId)
        if (known == null) {
            save(userId, Line(pk = pk, firstSeen = now))
            return Seen.FIRST
        }
        if (known.pk == pk) return Seen.SAME
        // S3: the moment each earlier key stopped being the one in use, as this phone saw it (KeyChange).
        val (previous, retired) = KeyChange.previousAfter(known.pk, known.previous, known.retiredAt, known.firstSeen, pk, now)
        save(
            userId,
            Line(
                pk = pk, firstSeen = now, reissued = true, previous = previous, retiredAt = retired,
                held = KeyHold.heldAfterChange(wasVerified = known.verified, wasHeld = known.held),
            ),
        )
        return Seen.CHANGED
    }

    /**
     * The key in a verify QR (or invite QR) is [pk]: if it came from an in-person scan ([proof], SECURITY-AUDIT.md
     * N2-H3 — no default, every caller says) and it is the key this phone holds, the line is sealed (SealRule).
     */
    @Synchronized
    fun markVerified(userId: String, pk: String, proof: SealProof, now: Long = System.currentTimeMillis()): Boolean {
        val known = line(userId)
        if (SealRule.decide(proof, known?.pk, pk) != SealDecision.SEAL) return false
        // Night 3 (SEC3, S3/S4): an in-person seal vouches for THIS key only. Earlier keys are forgotten (a fake key the
        // server slipped in before can't keep writing into the sealed line) and a hold is lifted.
        save(
            userId,
            (known ?: Line(pk = pk, firstSeen = now)).copy(
                verified = true, verifiedAt = now, reissued = false, previous = emptyList(), retiredAt = emptyMap(), held = false,
            ),
        )
        return true
    }

    /** Night 3 (SEC3, S4): the person tapped "Accept new key": sending to this contact resumes. The seal stays off. */
    fun acceptNewKey(userId: String) {
        val known = line(userId) ?: return
        if (known.held || known.reissued) save(userId, known.copy(held = false, reissued = false))
    }

    // ---- Night 3 (SEC3, S5): my devices removed on this phone -----------------------------------------------------

    /** "deviceId|signPk" of every device this account removed here (RevokedDevices). */
    fun revokedDevices(): Set<String> = prefs.getStringSet(REVOKED, emptySet()).orEmpty().toSet()

    @Synchronized
    fun recordRevoked(deviceId: String, signPk: String?) {
        if (signPk.isNullOrBlank()) return
        prefs.edit().putStringSet(REVOKED, revokedDevices() + RevokedDevices.entry(deviceId, signPk)).commit()
    }

    // ---- Night 3 (SEC3, SEC2 "prekey rollback"): the highest prekey id seen per device key --------------------------

    /** Refuses a prekey older than one already seen for this device key; remembers a newer one (PrekeyRollback). */
    @Synchronized
    fun acceptPrekey(deviceId: String, signPkB64: String, spkId: Int): Boolean {
        val k = SPK_SEEN + PrekeyRollback.key(deviceId, signPkB64)
        val seen = prefs.getInt(k, -1).takeIf { it >= 0 }
        if (!PrekeyRollback.accepts(seen, spkId)) return false
        if (seen == null || spkId > seen) prefs.edit().putInt(k, spkId).apply()
        return true
    }

    // ---- Night 3 (SEC3, S10): the members this phone last SHOWED for each group -----------------------------------

    fun shownMembers(groupId: String): Set<String>? =
        prefs.getString(SHOWN + groupId, null)?.split(',')?.filter { it.isNotEmpty() }?.toSet()

    fun recordShownMembers(groupId: String, ids: Set<String>) {
        prefs.edit().putString(SHOWN + groupId, ids.sorted().joinToString(",")).apply()
    }

    // ---- Night 3 (SEC3, S7): envelopes already opened ------------------------------------------------------------

    private var ledger: NonceLedger? = null

    private fun ledger(): NonceLedger = ledger ?: NonceLedger(
        loaded = runCatching { ledgerFile.readLines().mapNotNull { NonceLedger.parse(it) } }.getOrDefault(emptyList()),
    ).also { ledger = it }

    /**
     * Is the envelope [fromDev]/[nonce] arriving as [messageKey] ("m:<id>" / "g:<id>") a replay of one this phone already
     * opened as a DIFFERENT message? New envelopes are appended to the ledger file (compacted when it doubles).
     */
    @Synchronized
    fun isReplay(fromDev: String, nonce: String, messageKey: String): Boolean {
        val l = ledger()
        val key = NonceLedger.key(fromDev, nonce)
        return when (l.check(key, messageKey)) {
            NonceLedger.Verdict.REPLAY -> true
            NonceLedger.Verdict.SAME_MESSAGE -> false
            NonceLedger.Verdict.NEW -> {
                runCatching {
                    ledgerFile.appendText(NonceLedger.format(key, messageKey) + "\n")
                    if (ledgerFile.length() > 2L * NonceLedger.CAP * 40) {
                        ledgerFile.writeText(l.entries().joinToString("") { NonceLedger.format(it.first, it.second) + "\n" })
                    }
                }
                false
            }
        }
    }

    private fun forgetLedger() {
        ledger = null
        runCatching { ledgerFile.delete() }
    }

    /** Forget the alert without verifying (the person dismissed the pill). The seal stays off. */
    fun clearReissued(userId: String) {
        val known = line(userId) ?: return
        if (known.reissued) save(userId, known.copy(reissued = false))
    }

    /**
     * Emergency wipe (FEATURES-5.1 §5): forgets this phone's keys, prekeys and the whole TOFU table, in memory and on
     * disk. The next sign-in makes new keys (contacts then see "re-issued").
     */
    @Synchronized
    fun wipe() {
        prefs.edit().clear().commit()
        idxCache = null
        openedCache = null
        contextCache.clear()
        forgetLedger()
    }

    // ---- view-once photos this account has opened on this phone (net/ViewOnceRecord.kt) ------------------------------
    //
    // Kept HERE, beside the keys, on purpose: same lifecycle. A plain sign-out does not touch this store, so signing out
    // and back in cannot reset it; a different account signing in clears it in ensureKeys; the wipe clears it above.

    /** Decoded once and kept in memory: it is consulted for every message the server sends. */
    private var openedCache: List<Long>? = null

    /** Ids of the view-once photos [owner] has opened on this phone. */
    @Synchronized
    fun openedViewOnce(): Set<Long> = openedList().toSet()

    private fun openedList(): List<Long> =
        openedCache ?: ViewOnceRecord.decode(prefs.getString(VIEW_ONCE, null)).also { openedCache = it }

    /**
     * Remembers that view-once photo [messageId] has been shown. Written with commit(), not apply(): this has to
     * reach the disk even if the app is killed a moment later. Call it off the main thread.
     */
    @Synchronized
    fun recordViewOnceOpened(messageId: Long) {
        val next = ViewOnceRecord.add(openedList(), messageId)
        prefs.edit().putString(VIEW_ONCE, ViewOnceRecord.encode(next)).commit()
        openedCache = next
    }

    // ---- chat context per sending device (crypto/SealedContext.kt) ---------------------------------------------------
    //
    // Kept here, beside the TOFU table, so it has the same life: a different account or the emergency wipe clears it.

    private val contextCache = HashMap<String, Long?>()

    /** The earliest sealed send time at which [deviceId] was seen sealing a chat context; null = never. */
    @Synchronized
    fun firstContextAt(deviceId: String): Long? {
        if (contextCache.containsKey(deviceId)) return contextCache[deviceId] // null cached too: one read per device
        return prefs.getLong(CONTEXT + deviceId, -1L).takeIf { it >= 0 }.also { contextCache[deviceId] = it }
    }

    @Synchronized
    fun recordContextAt(deviceId: String, sentAt: Long) {
        if (firstContextAt(deviceId) == sentAt) return
        contextCache[deviceId] = sentAt
        prefs.edit().putLong(CONTEXT + deviceId, sentAt).apply()
    }

    companion object {
        private const val CONTEXT = "ctx:"
        private const val REVOKED = "revoked_devices"
        private const val SHOWN = "shown_members:"
        private const val SPK_SEEN = "spk_seen:"
        private const val FILE = "hey.keys"
        private const val OWNER = "owner"
        private const val SIGN_PK = "sign_pk"
        private const val SIGN_SK = "sign_sk"
        private const val SPK_ID = "spk_id"
        private const val SPK_PK = "spk_pk"
        private const val SPK_SK = "spk_sk"
        private const val SPK_AT = "spk_at"
        private const val PREV_SPK_ID = "prev_spk_id"
        private const val PREV_SPK_SK = "prev_spk_sk"
        private const val PREV_SPK_UNTIL = "prev_spk_until"
        private const val REGISTERED = "registered"
        private const val TOFU = "tofu:"
        private const val VIEW_ONCE = "viewonce_opened"

        const val ROTATE_MS = 7L * 24 * 3600 * 1000
        const val KEEP_PREVIOUS_MS = 14L * 24 * 3600 * 1000

        private fun create(context: Context): SharedPreferences {
            val master = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
            return EncryptedSharedPreferences.create(
                context, FILE, master,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        }

        private const val OPEN_TRIES = 3
        private const val OPEN_PAUSE_MS = 150L

        /**
         * Opens the encrypted store. If the Keystore lost its master key (restored backup, some OEM updates) the file can't be
         * read any more: it is deleted and started fresh, the phone then registers new keys and contacts see "re-issued".
         *
         * Night 5 (G8): only after [OPEN_TRIES] failures in a row. It used to be deleted after ONE failure of any
         * kind, and the Android Keystore also fails for passing reasons (busy right after start, a system error): one
         * such moment cost the phone its identity key and every sealed line.
         */
        private fun open(context: Context): SharedPreferences {
            repeat(OPEN_TRIES) { attempt ->
                try {
                    return create(context)
                } catch (e: Exception) {
                    if (attempt < OPEN_TRIES - 1) {
                        try { Thread.sleep(OPEN_PAUSE_MS) } catch (_: InterruptedException) { Thread.currentThread().interrupt() }
                    }
                }
            }
            context.deleteSharedPreferences(FILE)
            return create(context)
        }
    }
}

/** Bundles fetched from the server, kept in memory for a few minutes; invalidated on "Missing a device" and key events. */
class BundleCache(private val ttlMs: Long = 5 * 60 * 1000L) {
    private class Entry(val value: VerifiedBundle, val at: Long)

    private val map = HashMap<String, Entry>()

    @Synchronized
    fun get(userId: String, now: Long = System.currentTimeMillis()): VerifiedBundle? {
        val e = map[userId] ?: return null
        return if (now - e.at < ttlMs) e.value else null
    }

    /** The last bundle seen for [userId], however old (to look up a sender device while offline). */
    @Synchronized
    fun stale(userId: String): VerifiedBundle? = map[userId]?.value

    @Synchronized
    fun put(b: VerifiedBundle, now: Long = System.currentTimeMillis()) {
        map[b.userId] = Entry(b, now)
    }

    @Synchronized
    fun invalidate(userId: String? = null) {
        if (userId == null) map.clear() else map.remove(userId)
    }
}

/** A bundle whose devices all passed [HeyCrypto.checkBundleDevice]. [identityPk] is null until their phone registers. */
class VerifiedBundle(val userId: String, val identityPk: ByteArray?, val devices: List<DeviceKeys>)
