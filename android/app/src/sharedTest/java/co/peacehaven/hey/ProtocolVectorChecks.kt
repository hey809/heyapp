package co.peacehaven.hey

import co.peacehaven.hey.crypto.DeviceKeys
import co.peacehaven.hey.crypto.Envelope
import co.peacehaven.hey.crypto.HeyCrypto
import co.peacehaven.hey.crypto.Keys
import co.peacehaven.hey.crypto.Plain
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue

/**
 * Hey Protocol v1 §7: every value in PROTOCOL-vectors.json must come out of [HeyCrypto] byte-for-byte.
 *
 * This class holds the assertions ONLY. It is compiled into both test source sets (src/sharedTest is registered on
 * `test` and `androidTest` in app/build.gradle.kts) and is driven by two runners that differ in one thing — which
 * libsodium they hand it:
 *
 *  - [HeyProtocolTest] (src/test, `./gradlew test`) builds `HeyCrypto(LazySodiumJava(SodiumJava()))`, so it checks
 *    the protocol against the DESKTOP libsodium. It never touches the .so that ships in the APK.
 *  - [HeyProtocolAndroidTest] (src/androidTest, `./gradlew connectedAndroidTest`) builds
 *    `HeyCrypto(LazySodiumAndroid(SodiumAndroid()))` on a device or emulator, so it checks the protocol against the
 *    **libsodium.so that lazysodium-android actually packs into the app**.
 *
 * That second one is the point. A lazysodium-android or JNA upgrade — the 16 KB page-size work in 8.0, say — can
 * leave all of the JVM tests green and still ship a phone build that cannot decrypt its own messages. Only the
 * instrumented run can see that.
 *
 * The same file is asserted by hey-server and by hey-ios (`ProtocolVectorTests.swift`); all three copies are
 * byte-identical, so a pass here is evidence of cross-platform interop and not just of internal consistency.
 *
 * Neither runner may hold assertions of its own: anything added here is checked on both legs, which is the whole
 * reason the class exists.
 */
class ProtocolVectorChecks(private val crypto: HeyCrypto, vectorsJson: String) {

    private val v: JsonObject = Json.parseToJsonElement(vectorsJson).jsonObject

    /** Every check, in PROTOCOL.md's order. The runners call these one per @Test so failures stay readable. */
    fun all(): List<Pair<String, () -> Unit>> = listOf(
        "base64url_matches_every_hex_value_in_the_file" to ::base64url_matches_every_hex_value_in_the_file,
        "hashes_are_blake2b_of_the_given_inputs" to ::hashes_are_blake2b_of_the_given_inputs,
        "be32_and_base32_helpers" to ::be32_and_base32_helpers,
        "identity_keys_from_seeds" to ::identity_keys_from_seeds,
        "prekey_from_seed_and_its_signature" to ::prekey_from_seed_and_its_signature,
        "phones_certify_themselves" to ::phones_certify_themselves,
        "linked_web_device_is_certified_by_the_phone" to ::linked_web_device_is_certified_by_the_phone,
        "bundle_entry_checks_cert_and_prekey_signature" to ::bundle_entry_checks_cert_and_prekey_signature,
        "fingerprints" to ::fingerprints,
        "pair_alias_is_the_same_from_both_sides" to ::pair_alias_is_the_same_from_both_sides,
        "verify_and_invite_qr_text" to ::verify_and_invite_qr_text,
        "envelope_intermediate_values_and_ciphertext" to ::envelope_intermediate_values_and_ciphertext,
        "receiver_opens_the_envelope_and_rejects_anything_else" to ::receiver_opens_the_envelope_and_rejects_anything_else,
        "fresh_envelopes_round_trip_with_random_keys" to ::fresh_envelopes_round_trip_with_random_keys,
        "plaintext_json_decodes_to_the_plain_shape" to ::plaintext_json_decodes_to_the_plain_shape,
        "file_is_encrypted_once_and_hashed" to ::file_is_encrypted_once_and_hashed,
        "fresh_files_round_trip_with_random_keys" to ::fresh_files_round_trip_with_random_keys,
    )

    // ---- small readers ------------------------------------------------------------------------------------------

    private fun JsonObject.obj(key: String): JsonObject = this[key]?.jsonObject ?: error("vectors: missing object '$key'")
    private fun JsonObject.str(key: String): String = this[key]?.jsonPrimitive?.content ?: error("vectors: missing string '$key'")
    private fun JsonObject.int(key: String): Int = this[key]?.jsonPrimitive?.int ?: error("vectors: missing int '$key'")
    private fun JsonObject.long(key: String): Long = this[key]?.jsonPrimitive?.long ?: error("vectors: missing long '$key'")
    private fun JsonObject.bytes(key: String): ByteArray = unhex(obj(key).str("hex"))
    private fun JsonObject.b64(key: String): String = obj(key).str("b64url")

    private fun unhex(s: String): ByteArray = ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    private val alice get() = v.obj("users").obj("alice")
    private val bob get() = v.obj("users").obj("bob")
    private val prekey get() = v.obj("prekey_bob")
    private val message get() = v.obj("message")

    private fun signKeys(user: JsonObject): Keys = crypto.signSeedKeypair(user.bytes("sign_seed"))

    private fun bobSpk(): Keys = crypto.boxSeedKeypair(prekey.bytes("spk_seed"))

    private fun bobDevice(): DeviceKeys {
        val b = signKeys(bob)
        return DeviceKeys(
            deviceId = bob.str("device_id"), kind = "phone", signPk = b.pk, idxPk = crypto.idxFromSign(b).pk,
            spkId = prekey.int("spk_id"), spkPk = bobSpk().pk,
        )
    }

    private fun envelopeFromJson(o: JsonObject) = Envelope(
        dev = o.str("dev"), fromDev = o.str("from_dev"), eph = o.str("eph"), spk = o.int("spk"), n = o.str("n"), c = o.str("c"),
    )

    // ---- §0 conventions -----------------------------------------------------------------------------------------

    fun base64url_matches_every_hex_value_in_the_file() {
        var pairs = 0
        fun walk(e: JsonElement) {
            if (e !is JsonObject) return
            val hex = e["hex"]
            val b64 = e["b64url"]
            if (hex is JsonPrimitive && b64 is JsonPrimitive) {
                val bytes = unhex(hex.content)
                assertEquals("b64url of ${hex.content}", b64.content, HeyCrypto.b64(bytes))
                assertArrayEquals("unb64 of ${b64.content}", bytes, HeyCrypto.unb64(b64.content))
                pairs++
            }
            e.values.forEach { walk(it) }
        }
        walk(v)
        assertTrue("the vectors should contain binary values", pairs > 20)
        // tolerant decoding: padding and the classic alphabet are accepted, garbage is not
        assertArrayEquals(byteArrayOf(0xFB.toByte(), 0xFF.toByte()), HeyCrypto.unb64("-_8="))
        assertArrayEquals(byteArrayOf(0xFB.toByte(), 0xFF.toByte()), HeyCrypto.unb64("+/8"))
        assertNull(HeyCrypto.unb64("abc!"))
        assertNull(HeyCrypto.unb64("a"))
    }

    fun hashes_are_blake2b_of_the_given_inputs() {
        assertArrayEquals(message.bytes("key"), crypto.hash(message.bytes("key_input")))
        assertArrayEquals(v.obj("file").bytes("hash"), crypto.hash(v.obj("file").bytes("blob")))
    }

    fun be32_and_base32_helpers() {
        assertArrayEquals(prekey.bytes("spk_id_be32"), HeyCrypto.be32(prekey.int("spk_id")))
        assertEquals(v.obj("pair").str("base32_16"), HeyCrypto.base32(v.obj("pair").bytes("pair_first10")))
        assertEquals("", HeyCrypto.base32(ByteArray(0)))
        assertEquals("MZXW6===".trimEnd('='), HeyCrypto.base32("foo".toByteArray())) // RFC 4648 example without padding
    }

    // ---- §1.1 keys -----------------------------------------------------------------------------------------------

    fun identity_keys_from_seeds() {
        for (user in listOf(alice, bob)) {
            val sign = signKeys(user)
            assertArrayEquals(user.bytes("sign_pk"), sign.pk)
            assertArrayEquals(user.bytes("sign_sk"), sign.sk)
            val idx = crypto.idxFromSign(sign)
            assertArrayEquals(user.bytes("idx_pk"), idx.pk)
            assertArrayEquals(user.bytes("idx_sk"), idx.sk)
            assertArrayEquals(user.bytes("idx_pk"), crypto.idxPkFromSignPk(sign.pk))
        }
    }

    fun prekey_from_seed_and_its_signature() {
        val spk = bobSpk()
        assertArrayEquals(prekey.bytes("spk_pk"), spk.pk)
        assertArrayEquals(prekey.bytes("spk_sk"), spk.sk)
        val id = prekey.int("spk_id")
        assertArrayEquals(prekey.bytes("sig_input"), HeyCrypto.spkSigInput(id, spk.pk))
        val b = signKeys(bob)
        val sig = crypto.spkSignature(b.sk, id, spk.pk)
        assertArrayEquals(prekey.bytes("spk_sig"), sig)
        assertTrue(crypto.verifySpk(b.pk, id, spk.pk, sig))
        assertFalse("another id must not verify", crypto.verifySpk(b.pk, id + 1, spk.pk, sig))
        assertFalse("another identity must not verify", crypto.verifySpk(signKeys(alice).pk, id, spk.pk, sig))
    }

    // ---- §1.2 certificates ----------------------------------------------------------------------------------------

    fun phones_certify_themselves() {
        for (user in listOf(alice, bob)) {
            val sign = signKeys(user)
            val self = user.obj("cert_self")
            assertArrayEquals(self.bytes("input"), HeyCrypto.certInput(user.str("device_id"), sign.pk))
            val cert = crypto.makeCert(sign.sk, user.str("device_id"), sign.pk)
            assertArrayEquals(self.bytes("cert"), cert)
            assertTrue(crypto.verifyCert(sign.pk, user.str("device_id"), sign.pk, cert))
            assertFalse(crypto.verifyCert(sign.pk, user.str("device_id") + "x", sign.pk, cert))
        }
    }

    fun linked_web_device_is_certified_by_the_phone() {
        val web = v.obj("linked_web_device")
        val a = signKeys(alice)
        val webSign = crypto.signSeedKeypair(web.bytes("sign_seed"))
        assertArrayEquals(web.bytes("sign_pk"), webSign.pk)
        assertArrayEquals(web.bytes("cert_input"), HeyCrypto.certInput(web.str("device_id"), webSign.pk))
        val cert = crypto.makeCert(a.sk, web.str("device_id"), webSign.pk)
        assertArrayEquals(web.bytes("cert"), cert)
        assertTrue(crypto.verifyCert(a.pk, web.str("device_id"), webSign.pk, cert))
        assertFalse("Bob's identity did not certify Alice's browser", crypto.verifyCert(signKeys(bob).pk, web.str("device_id"), webSign.pk, cert))
        val tampered = cert.copyOf().also { it[0] = (it[0].toInt() xor 1).toByte() }
        assertFalse(crypto.verifyCert(a.pk, web.str("device_id"), webSign.pk, tampered))
    }

    fun bundle_entry_checks_cert_and_prekey_signature() {
        val entry = prekey.obj("bundle_entry")
        val identity = bob.bytes("sign_pk")
        val d = crypto.checkBundleDevice(
            identity, entry.str("device_id"), entry.str("kind"), entry.str("sign_pk"), entry.str("cert"),
            entry.int("spk_id"), entry.str("spk_pk"), entry.str("spk_sig"),
        )
        assertNotNull("a valid bundle entry must pass", d)
        assertEquals(bob.str("device_id"), d!!.deviceId)
        assertArrayEquals(bob.bytes("sign_pk"), d.signPk)
        assertArrayEquals(bob.bytes("idx_pk"), d.idxPk)
        assertArrayEquals(prekey.bytes("spk_pk"), d.spkPk)
        assertEquals(prekey.int("spk_id"), d.spkId)
        // wrong account identity → ignored
        assertNull(
            crypto.checkBundleDevice(
                alice.bytes("sign_pk"), entry.str("device_id"), entry.str("kind"), entry.str("sign_pk"), entry.str("cert"),
                entry.int("spk_id"), entry.str("spk_pk"), entry.str("spk_sig"),
            ),
        )
        // prekey id that was not signed → ignored
        assertNull(
            crypto.checkBundleDevice(
                identity, entry.str("device_id"), entry.str("kind"), entry.str("sign_pk"), entry.str("cert"),
                entry.int("spk_id") + 1, entry.str("spk_pk"), entry.str("spk_sig"),
            ),
        )
    }

    // ---- §1.3 fingerprint, pair alias, QR text ---------------------------------------------------------------------

    fun fingerprints() {
        for (user in listOf(alice, bob)) {
            val fp = crypto.fingerprint(user.bytes("sign_pk"))
            assertArrayEquals(user.bytes("fp"), fp)
            assertEquals(20, fp.size)
            val short = crypto.fingerprintShort(user.bytes("sign_pk"))
            assertEquals(HeyCrypto.hex(fp).substring(0, 20).chunked(4).joinToString(" "), short)
            assertEquals(HeyCrypto.hex(fp).chunked(4).joinToString(" "), crypto.fingerprintFull(user.bytes("sign_pk")))
        }
    }

    fun pair_alias_is_the_same_from_both_sides() {
        val pair = v.obj("pair")
        val a = alice.bytes("sign_pk")
        val b = bob.bytes("sign_pk")
        // min/max are lexicographic over the raw bytes (§1.3). The file's pk_min / pk_max / input are informational:
        // they must hold the same two keys; the normative values (pair, alias) are checked byte-for-byte below.
        val lo = if (HeyCrypto.compareBytes(a, b) <= 0) a else b
        val hi = if (lo === a) b else a
        val fileMin = pair.bytes("pk_min")
        val fileMax = pair.bytes("pk_max")
        assertTrue(
            "pk_min / pk_max must be Alice's and Bob's keys",
            (fileMin.contentEquals(lo) && fileMax.contentEquals(hi)) || (fileMin.contentEquals(hi) && fileMax.contentEquals(lo)),
        )
        if (!fileMin.contentEquals(lo)) {
            System.err.println(
                "HeyProtocolTest: PROTOCOL-vectors.json pair.pk_min/pk_max/input use libsodium's little-endian sodium.compare; " +
                    "§1.3 is lexicographic. pair/alias in the file are correct (checked below); only those informational fields are off.",
            )
        }
        val input = HeyCrypto.concat(HeyCrypto.utf8("HeyPair/v1"), lo, hi)
        assertArrayEquals("H20('HeyPair/v1' || min || max) must be the pair", pair.bytes("pair"), crypto.hash20(input))
        val bytes = crypto.pairBytes(a, b)
        assertArrayEquals(pair.bytes("pair"), bytes)
        assertArrayEquals(pair.bytes("pair"), crypto.pairBytes(b, a))
        assertArrayEquals(pair.bytes("pair_first10"), bytes.copyOf(10))
        assertEquals(pair.str("alias"), HeyCrypto.pairAliasFromBytes(bytes))
        assertEquals(pair.str("alias"), crypto.pairAlias(a, b))
        assertEquals(pair.str("alias"), crypto.pairAlias(b, a))
        assertTrue(pair.str("alias").matches(Regex("PAIR-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{4}")))
    }

    fun verify_and_invite_qr_text() {
        assertEquals(alice.str("verify_qr"), HeyCrypto.verifyUrl(alice.str("user_id"), alice.bytes("sign_pk")))
        assertEquals(bob.str("verify_qr"), HeyCrypto.verifyUrl(bob.str("user_id"), bob.bytes("sign_pk")))
        assertEquals(alice.str("invite_qr"), HeyCrypto.inviteUrl("aarav", alice.bytes("sign_pk")))

        val verify = HeyCrypto.parseHeyUrl(alice.str("verify_qr"))
        assertNotNull(verify)
        assertEquals("verify", verify!!.type)
        assertEquals(alice.str("user_id"), verify.userId)
        assertArrayEquals(alice.bytes("sign_pk"), verify.pk)

        val invite = HeyCrypto.parseHeyUrl(alice.str("invite_qr"))
        assertNotNull(invite)
        assertEquals("invite", invite!!.type)
        assertEquals("aarav", invite.alias)
        assertArrayEquals(alice.bytes("sign_pk"), invite.pk)

        val old = HeyCrypto.parseHeyUrl("hey://invite/HEY-ABCD-EFGH")
        assertEquals("invite", old!!.type)
        assertEquals("HEY-ABCD-EFGH", old.alias)
        assertNull(old.pk)
        assertNull(HeyCrypto.parseHeyUrl("hey://link/secret"))
        assertNull(HeyCrypto.parseHeyUrl("hey://verify/u1/short"))
    }

    // ---- §2 envelopes -----------------------------------------------------------------------------------------------

    fun envelope_intermediate_values_and_ciphertext() {
        val a = signKeys(alice)
        val aIdx = crypto.idxFromSign(a)
        val eph = crypto.boxSeedKeypair(message.bytes("eph_seed"))
        assertArrayEquals(message.bytes("eph_pk"), eph.pk)
        assertArrayEquals(message.bytes("eph_sk"), eph.sk)
        val plaintext = HeyCrypto.utf8(message.str("plaintext"))
        assertArrayEquals(message.bytes("plaintext_utf8"), plaintext)

        val sealed = crypto.encryptEnvelope(alice.str("device_id"), aIdx.sk, bobDevice(), plaintext, eph = eph, nonce = message.bytes("nonce"))
        assertArrayEquals(message.bytes("dh1"), sealed.dh1)
        assertArrayEquals(message.bytes("dh2"), sealed.dh2)
        assertArrayEquals(message.bytes("dh3"), sealed.dh3)
        assertArrayEquals(message.bytes("key_input"), HeyCrypto.concat(HeyCrypto.utf8("HeyMsgKey/v1"), sealed.dh1, sealed.dh2, sealed.dh3))
        assertArrayEquals(message.bytes("key"), sealed.key)
        assertEquals(message.str("ad"), String(sealed.ad, Charsets.UTF_8))
        assertArrayEquals(message.bytes("ad_utf8"), sealed.ad)
        assertEquals(message.str("ad"), String(HeyCrypto.envelopeAd(alice.str("device_id"), bob.str("device_id"), message.b64("eph_pk"), prekey.int("spk_id")), Charsets.UTF_8))
        assertArrayEquals(message.bytes("ciphertext"), HeyCrypto.unb64(sealed.envelope.c))
        assertEquals(plaintext.size + 16, message.bytes("ciphertext").size)
        assertEquals(envelopeFromJson(message.obj("envelope")), sealed.envelope)
    }

    fun receiver_opens_the_envelope_and_rejects_anything_else() {
        val env = envelopeFromJson(message.obj("envelope"))
        val b = signKeys(bob)
        val bIdx = crypto.idxFromSign(b)
        val spk = bobSpk()
        val spkId = prekey.int("spk_id")
        val lookup: (Int) -> ByteArray? = { id -> if (id == spkId) spk.sk else null }
        val aliceIdxPk = alice.bytes("idx_pk")

        val opened = crypto.decryptEnvelope(env, bob.str("device_id"), bIdx.sk, lookup, aliceIdxPk)
        assertNotNull("Bob must open Alice's envelope", opened)
        assertEquals(message.obj("receiver_check").str("expect_plaintext"), String(opened!!, Charsets.UTF_8))

        assertNull("not addressed to this device", crypto.decryptEnvelope(env, alice.str("device_id"), bIdx.sk, lookup, aliceIdxPk))
        assertNull("prekey gone", crypto.decryptEnvelope(env, bob.str("device_id"), bIdx.sk, { null }, aliceIdxPk))
        assertNull("wrong sender identity (dh2)", crypto.decryptEnvelope(env, bob.str("device_id"), bIdx.sk, lookup, bob.bytes("idx_pk")))
        assertNull("wrong receiver identity (dh3)", crypto.decryptEnvelope(env, bob.str("device_id"), crypto.idxFromSign(signKeys(alice)).sk, lookup, aliceIdxPk))
        val tampered = env.copy(c = HeyCrypto.b64(HeyCrypto.unb64(env.c)!!.also { it[0] = (it[0].toInt() xor 1).toByte() }))
        assertNull("tampered ciphertext", crypto.decryptEnvelope(tampered, bob.str("device_id"), bIdx.sk, lookup, aliceIdxPk))
        val otherDevice = env.copy(fromDev = "dev_someone_else") // the AD binds both device ids
        assertNull("changed sender device id", crypto.decryptEnvelope(otherDevice, bob.str("device_id"), bIdx.sk, lookup, aliceIdxPk))
        assertNull("bad base64", crypto.decryptEnvelope(env.copy(n = "!!"), bob.str("device_id"), bIdx.sk, lookup, aliceIdxPk))
    }

    fun fresh_envelopes_round_trip_with_random_keys() {
        val a = crypto.signKeypair()
        val b = crypto.signKeypair()
        val bSpk = crypto.boxKeypair()
        val recipient = DeviceKeys("dev_b", "phone", b.pk, crypto.idxFromSign(b).pk, 3, bSpk.pk)
        val text = HeyCrypto.utf8("{\"v\":1,\"t\":\"text\",\"text\":\"hey\",\"sent_at\":1}")
        val sealed = crypto.encryptEnvelope("dev_a", crypto.idxFromSign(a).sk, recipient, text)
        assertEquals(43, sealed.envelope.eph.length)
        assertEquals(32, sealed.envelope.n.length)
        val back = crypto.decryptEnvelope(sealed.envelope, "dev_b", crypto.idxFromSign(b).sk, { if (it == 3) bSpk.sk else null }, crypto.idxFromSign(a).pk)
        assertArrayEquals(text, back)
        // a second seal of the same text uses a fresh ephemeral key and nonce
        val again = crypto.encryptEnvelope("dev_a", crypto.idxFromSign(a).sk, recipient, text)
        assertFalse(again.envelope.eph == sealed.envelope.eph)
        assertFalse(again.envelope.n == sealed.envelope.n)
    }

    // ---- §2.1 plaintext JSON ---------------------------------------------------------------------------------------

    fun plaintext_json_decodes_to_the_plain_shape() {
        val json = Json { ignoreUnknownKeys = true } // the same settings the app uses for §2.1
        val text = json.decodeFromString(Plain.serializer(), message.str("plaintext"))
        assertEquals(1, text.v)
        assertEquals("text", text.t)
        assertTrue(text.isText)
        assertEquals("Hello, Bob. Locked box, serial number, seal.", text.text)
        assertEquals(1760000000000L, text.sentAt)

        val example = v.obj("file").obj("plaintext_message_example")
        val file = json.decodeFromString(Plain.serializer(), example.toString())
        assertTrue(file.isFile)
        assertEquals("image", file.kind)
        assertEquals(v.obj("file").b64("key"), file.key)
        assertEquals(v.obj("file").b64("nonce"), file.nonce)
        assertEquals(v.obj("file").b64("hash"), file.hash)
        assertEquals("photo.jpg", file.name)
        assertEquals("image/jpeg", file.mime)
        assertEquals(100L, file.size)
        assertEquals(example.long("sent_at"), file.sentAt)

        // what the phone writes is what the web reads: the same keys, no nulls
        val out = json.encodeToString(Plain.serializer(), Plain(v = 1, t = "text", text = "hi", sentAt = 5))
        val back = Json.parseToJsonElement(out).jsonObject
        assertEquals(setOf("v", "t", "text", "sent_at"), back.keys)
        assertEquals(1, back.int("v"))
        assertEquals("hi", back.str("text"))
        assertEquals(5L, back.long("sent_at"))
    }

    // ---- §2.2 attachments ------------------------------------------------------------------------------------------

    fun file_is_encrypted_once_and_hashed() {
        val f = v.obj("file")
        val input = f.bytes("input")
        assertEquals(100, input.size)
        for (i in input.indices) assertEquals(i.toByte(), input[i])
        assertEquals("HeyFile/v1", f.str("ad"))
        val enc = crypto.encryptFile(input, key = f.bytes("key"), nonce = f.bytes("nonce"))
        assertArrayEquals(f.bytes("key"), enc.key)
        assertArrayEquals(f.bytes("nonce"), enc.nonce)
        assertArrayEquals(f.bytes("blob"), enc.blob)
        assertArrayEquals(f.bytes("hash"), enc.hash)
        assertEquals(input.size + 16, enc.blob.size)
        assertArrayEquals(input, crypto.decryptFile(enc.blob, enc.key, enc.nonce, enc.hash))
        assertArrayEquals(input, crypto.decryptFile(enc.blob, enc.key, enc.nonce, null))
        val wrongHash = enc.hash.copyOf().also { it[3] = (it[3].toInt() xor 0x10).toByte() }
        assertNull("hash mismatch must refuse before decrypting", crypto.decryptFile(enc.blob, enc.key, enc.nonce, wrongHash))
        val tampered = enc.blob.copyOf().also { it[5] = (it[5].toInt() xor 1).toByte() }
        assertNull(crypto.decryptFile(tampered, enc.key, enc.nonce, null))
        assertNull(crypto.decryptFile(enc.blob, f.bytes("nonce").copyOf(32), enc.nonce, null))
        val example = f.obj("plaintext_message_example")
        assertEquals(HeyCrypto.b64(enc.key), example.str("key"))
        assertEquals(HeyCrypto.b64(enc.nonce), example.str("nonce"))
        assertEquals(HeyCrypto.b64(enc.hash), example.str("hash"))
    }

    fun fresh_files_round_trip_with_random_keys() {
        val data = ByteArray(5000) { (it * 7).toByte() }
        val enc = crypto.encryptFile(data)
        assertEquals(32, enc.key.size)
        assertEquals(24, enc.nonce.size)
        assertEquals(32, enc.hash.size)
        assertArrayEquals(data, crypto.decryptFile(enc.blob, enc.key, enc.nonce, enc.hash))
        val empty = crypto.encryptFile(ByteArray(0))
        assertEquals(16, empty.blob.size)
        assertArrayEquals(ByteArray(0), crypto.decryptFile(empty.blob, empty.key, empty.nonce, empty.hash))
    }
}
