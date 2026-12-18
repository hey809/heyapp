package co.peacehaven.hey

import co.peacehaven.hey.crypto.HeyCrypto
import com.goterl.lazysodium.LazySodiumJava
import com.goterl.lazysodium.SodiumJava
import org.junit.BeforeClass
import org.junit.Test

/**
 * Hey Protocol v1 §7 on the JVM, with **lazysodium-java** (`./gradlew test`).
 *
 * Every assertion lives in [ProtocolVectorChecks] (src/sharedTest), which this class and
 * [HeyProtocolAndroidTest] both drive — so the two can never drift apart and check different things. This one
 * exercises the desktop libsodium; the instrumented one exercises the `libsodium.so` that actually ships in the
 * APK. Both matter, and only the second can catch a lazysodium-android or JNA upgrade that breaks the phone.
 *
 * Add nothing here but a delegating @Test: an assertion written in this file would never run on a device.
 */
class HeyProtocolTest {

    companion object {
        lateinit var checks: ProtocolVectorChecks

        @BeforeClass
        @JvmStatic
        fun setUp() {
            val json = HeyProtocolTest::class.java.classLoader!!.getResourceAsStream(ProtocolVectors.FILE)
                ?.bufferedReader()?.readText()
                ?: error("${ProtocolVectors.FILE} is missing from app/src/sharedTest/resources")
            checks = ProtocolVectorChecks(HeyCrypto(LazySodiumJava(SodiumJava())), json)
        }
    }

    @Test fun base64url_matches_every_hex_value_in_the_file() = checks.base64url_matches_every_hex_value_in_the_file()

    @Test fun hashes_are_blake2b_of_the_given_inputs() = checks.hashes_are_blake2b_of_the_given_inputs()

    @Test fun be32_and_base32_helpers() = checks.be32_and_base32_helpers()

    @Test fun identity_keys_from_seeds() = checks.identity_keys_from_seeds()

    @Test fun prekey_from_seed_and_its_signature() = checks.prekey_from_seed_and_its_signature()

    @Test fun phones_certify_themselves() = checks.phones_certify_themselves()

    @Test fun linked_web_device_is_certified_by_the_phone() = checks.linked_web_device_is_certified_by_the_phone()

    @Test fun bundle_entry_checks_cert_and_prekey_signature() = checks.bundle_entry_checks_cert_and_prekey_signature()

    @Test fun fingerprints() = checks.fingerprints()

    @Test fun pair_alias_is_the_same_from_both_sides() = checks.pair_alias_is_the_same_from_both_sides()

    @Test fun verify_and_invite_qr_text() = checks.verify_and_invite_qr_text()

    @Test fun envelope_intermediate_values_and_ciphertext() = checks.envelope_intermediate_values_and_ciphertext()

    @Test fun receiver_opens_the_envelope_and_rejects_anything_else() = checks.receiver_opens_the_envelope_and_rejects_anything_else()

    @Test fun fresh_envelopes_round_trip_with_random_keys() = checks.fresh_envelopes_round_trip_with_random_keys()

    @Test fun plaintext_json_decodes_to_the_plain_shape() = checks.plaintext_json_decodes_to_the_plain_shape()

    @Test fun file_is_encrypted_once_and_hashed() = checks.file_is_encrypted_once_and_hashed()

    @Test fun fresh_files_round_trip_with_random_keys() = checks.fresh_files_round_trip_with_random_keys()

    /** The list the runners walk must stay in step with the methods above. */
    @Test fun every_shared_check_is_run_by_this_class() = ProtocolVectors.assertRunnerCoversEveryCheck(
        checks,
        HeyProtocolTest::class.java.methods.map { it.name },
    )
}
