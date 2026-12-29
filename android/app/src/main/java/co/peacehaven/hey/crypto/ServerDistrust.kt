package co.peacehaven.hey.crypto

/*
 * Night 3 (SEC3, from SEC2's malicious-server findings S2–S10, team/n3/SEC2-report.md, proofs in
 * server/tools/crypto_n3_attacks.py). Rules that stop a HOSTILE SERVER from using what it controls — the device list,
 * the identity keys it hands out, the member list, re-sent envelopes, message lengths — against the people using Hey.
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/ServerDistrustTest.kt). iPhone mirrors these rules.
 */

/** S1 / S2 — which device keys this phone will certify with the account identity key. */
object LinkRules {
    /** Domain of the browser key binding in a link QR: `hey://link/<secret>#<b64url(H20("HeyLink/v1" || sign_pk))>`. */
    const val DOMAIN = "HeyLink/v1"

    /**
     * S2(a): never this phone's own slot (device id = the account's user id, §4.1) and never a "phone": a certificate
     * is for a linked BROWSER. The server lists the devices, so a row it made up could otherwise put its own key into
     * the bundle as this account's phone — contacts would see no change at all.
     */
    fun mayCertify(deviceId: String, kind: String?, ownerId: String?): Boolean =
        deviceId.isNotBlank() && (ownerId == null || deviceId != ownerId) && !kind.orEmpty().trim().equals("phone", ignoreCase = true)

    /** A scanned link code split into the part the server sees and the key binding after `#` (null = none). */
    fun split(code: String): Pair<String, String?> {
        val c = code.trim()
        val i = c.indexOf('#')
        return if (i < 0) c to null else c.substring(0, i) to c.substring(i + 1).trim().takeIf { it.isNotEmpty() }
    }

    /** [binding] (from the QR) equals [expected] (computed here from the key the server sent), in constant time. */
    fun bindingMatches(binding: String?, expected: String): Boolean {
        if (binding.isNullOrEmpty() || expected.isEmpty()) return false
        return java.security.MessageDigest.isEqual(binding.toByteArray(), expected.toByteArray())
    }

    /**
     * Night 5 (G7): refuse a link QR that carries NO key binding. OFF for now: Hey for web does not print `#<hash>`
     * yet, so switching this on would stop every browser from linking. Switch it on in the release in which the web
     * client prints the binding.
     */
    const val REQUIRE_BINDING = false

    /**
     * May the browser behind this QR be linked? A binding that is there must match the key the server sent. One that
     * is missing is accepted on the server's word only while [requireBinding] is off.
     */
    fun mayLink(binding: String?, expected: String, requireBinding: Boolean = REQUIRE_BINDING): Boolean =
        if (binding.isNullOrEmpty()) !requireBinding else bindingMatches(binding, expected)
}

/** S3 — a contact's EARLIER identity keys open only what was sealed before this phone saw them replaced. */
object PreviousKeys {
    /**
     * [retiredAt]: when this phone saw that key replaced (null = unknown: refused). A message that opens only with an
     * earlier key is accepted if its sealed `sent_at` is before that moment. Otherwise a server that once slipped in a
     * fake key could keep writing as the contact with it forever — even after the line was sealed in person.
     */
    fun accepts(sentAt: Long, retiredAt: Long?): Boolean = retiredAt != null && sentAt < retiredAt
}

/** S3 — what a key change does to a line's earlier keys (KeyStore.observe). */
object KeyChange {
    /**
     * The line's key goes from [oldPk] (in use since [oldFirstSeen]) to [newPk] at [now]. Returns the earlier keys
     * (newest first, at most 3, never the new key itself — a server that switches BACK must not leave it "earlier") and
     * when each was retired: [oldPk] now; the others keep their recorded time, or, recorded before this rule, the time
     * their successor arrived ([oldFirstSeen]).
     */
    fun previousAfter(
        oldPk: String, oldPrevious: List<String>, oldRetiredAt: Map<String, Long>, oldFirstSeen: Long, newPk: String, now: Long,
    ): Pair<List<String>, Map<String, Long>> {
        val previous = (listOf(oldPk) + oldPrevious).distinct().filter { it != newPk }.take(3)
        val retired = previous.associateWith { k -> if (k == oldPk) now else oldRetiredAt[k] ?: oldFirstSeen }
        return previous to retired
    }
}

/** S4 — a verified line whose key changes is HELD: nothing is sealed to it until the person accepts the new key. */
object KeyHold {
    /** The line as it was ([wasVerified], [wasHeld]) when its key changed: held from now on? */
    fun heldAfterChange(wasVerified: Boolean, wasHeld: Boolean): Boolean = wasVerified || wasHeld

    fun heldMessage(first: String): String =
        "$first's security key changed. Nothing was sent. Check it with $first, then tap \"Accept new key\" on their line, or scan their code again."
}

/** S10 — a member the phone has never shown, appearing only in the answer for one send ("flash member"). */
object GroupNewcomers {
    /**
     * The members about to receive this message who were not in the set this phone last SHOWED ([lastShown], null =
     * never shown on this phone: nothing to compare with). This phone's own account never counts.
     */
    fun newcomers(current: Set<String>, lastShown: Set<String>?, me: String?): Set<String> =
        if (lastShown == null) emptySet() else current.filter { it !in lastShown && it != me }.toSet()

    fun notice(names: List<String>): String = when (names.size) {
        0 -> ""
        1 -> "${names[0]} was added to the group"
        else -> names.dropLast(1).joinToString(", ") + " and ${names.last()} were added to the group"
    }

    const val HELD = "Someone new is in this group. Check who was added, then send again."
}

/** S5 — devices this account removed stay removed on this phone, whatever the server keeps listing. */
object RevokedDevices {
    fun entry(deviceId: String, signPk: String?): String = "$deviceId|${signPk.orEmpty()}"

    /** Drops my devices whose (id, key) I removed. A removed id that comes back with a NEW key (re-linked) is kept. */
    fun <T> filter(devices: List<T>, revoked: Set<String>, id: (T) -> String, signPk: (T) -> String): List<T> =
        if (revoked.isEmpty()) devices else devices.filter { entry(id(it), signPk(it)) !in revoked }
}

/**
 * S7 — every envelope this phone opened, by sending device and nonce, with the message it came as. The same envelope
 * again under ANOTHER message id is a replay by the server (after "Clear chat", outside the loaded page, or a
 * view-once photo again) and does not open. Bounded: the oldest [cap] entries are kept.
 */
class NonceLedger(private val cap: Int = CAP, loaded: List<Pair<String, String>> = emptyList()) {
    private val map = object : LinkedHashMap<String, String>(16, 0.75f, false) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, String>?): Boolean = size > cap
    }

    init { loaded.forEach { (k, v) -> if (k !in map) map[k] = v } }

    enum class Verdict { NEW, SAME_MESSAGE, REPLAY }

    /** Records [nonceKey] for [messageKey] unless it is a replay. NEW: write it to disk ([entry]). */
    @Synchronized
    fun check(nonceKey: String, messageKey: String): Verdict {
        val known = map[nonceKey]
        return when {
            known == null -> { map[nonceKey] = messageKey; Verdict.NEW }
            known == messageKey -> Verdict.SAME_MESSAGE
            else -> Verdict.REPLAY
        }
    }

    @Synchronized
    fun entries(): List<Pair<String, String>> = map.entries.map { it.key to it.value }

    val size: Int @Synchronized get() = map.size

    companion object {
        const val CAP = 20_000

        /**
         * The ledger key for one envelope: a short hash of "from_dev|n", so the file stays small.
         *
         * Night 5 (N5-B2-2): `n` is taken as the nonce BYTES, written back the one canonical way. It used to be the
         * text as the server sent it, and HeyCrypto.unb64 reads many texts as the same bytes (a trailing `=`, a
         * space, the classic `+/` alphabet), so a server re-sent an opened envelope with `n` respelled: it opened
         * exactly as before and the ledger saw a new envelope. A canonical `n`, which is what every client writes,
         * keeps the key it always had. Text that is not a 24-byte nonce (it could never open) is keyed as written.
         */
        fun key(fromDev: String, nonce: String): String {
            val n = HeyCrypto.unb64(nonce)?.takeIf { it.size == 24 }?.let { HeyCrypto.b64(it) } ?: nonce
            val d = java.security.MessageDigest.getInstance("SHA-256").digest("$fromDev|$n".toByteArray(Charsets.UTF_8))
            return d.take(12).joinToString("") { "%02x".format(it) }
        }

        /** One stored line: "<key> <message key>". Damaged lines are skipped. */
        fun parse(line: String): Pair<String, String>? {
            val parts = line.trim().split(' ')
            return if (parts.size == 2 && parts[0].length == 24 && parts[1].isNotEmpty()) parts[0] to parts[1] else null
        }

        fun format(key: String, messageKey: String): String = "$key $messageKey"
    }
}

/**
 * S9 — the sealed JSON is padded with `"p":"…"` up to a size bucket, so the server no longer learns the exact length
 * of a message ("yes" vs "no"). Compatible: every reader ignores unknown fields (PROTOCOL.md §2.1), and the protocol
 * vectors are untouched (they decode fixed bytes; nothing re-encodes them).
 */
object Padding {
    val BUCKETS = intArrayOf(128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536)

    /** The `,"p":""` the field adds before any padding characters. */
    const val FIELD_OVERHEAD = 7

    /** How many '.' to put in `p` for an unpadded encoding of [rawBytes] bytes (0 past the largest bucket). */
    fun fill(rawBytes: Int): Int {
        val base = rawBytes + FIELD_OVERHEAD
        val target = BUCKETS.firstOrNull { it >= base } ?: return 0
        return target - base
    }
}

/**
 * SEC2 "prekey rollback" — senders accepted ANY validly signed prekey, even an older one. A server holding a stolen
 * old prekey could keep serving it after the owner's phone rotated it, so a compromise never healed. Now the highest
 * prekey id seen per device KEY (device id + its signing key, so a reinstall with new keys starts again) is kept, and
 * a lower one is refused.
 */
/**
 * Night 5 (N5-B2-1): a key bundle is used only for the user it was ASKED for. `GET /api/keys/<bob>` used to be
 * believed whatever `user_id` came back: a hostile server answered with a bundle it made up under another id,
 * carrying a device with Bob's device id. E2ee.accept filed it under THAT id (a "first seen" line nobody is told
 * about), Bob's own line never changed (no re-issued alert, no hold, the seal stayed), and the message for Bob was
 * sealed to the server's device. The same answer let the server write into the sealed chat as Bob, and an answer
 * about the phone's OWN account added a reader to everything it sent. Pure; tested in KeysN5Test.
 */
object BundleOwner {
    /** What the person is told when a send is stopped by this. */
    const val REFUSED = "The server sent keys that belong to someone else, so Hey used none of them. Nothing was sent."

    /** True only when the answer is about [askedFor]: the same id, compared as it is. No id is no answer. */
    fun matches(askedFor: String, answered: String?): Boolean = askedFor.isNotEmpty() && askedFor == answered
}

object PrekeyRollback {
    fun accepts(highestSeen: Int?, offered: Int): Boolean = highestSeen == null || offered >= highestSeen

    fun key(deviceId: String, signPkB64: String): String = "$deviceId|$signPkB64"
}
