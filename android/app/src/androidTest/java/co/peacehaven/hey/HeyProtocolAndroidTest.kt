package co.peacehaven.hey

import androidx.test.platform.app.InstrumentationRegistry
import co.peacehaven.hey.crypto.HeyCrypto
import com.goterl.lazysodium.LazySodiumAndroid
import com.goterl.lazysodium.SodiumAndroid
import org.junit.BeforeClass
import org.junit.Test

/**
 * Hey Protocol v1 §7 **on a real device or emulator**, against the `libsodium.so` that lazysodium-android packs
 * into the APK. `./gradlew connectedAndroidTest`, or the green arrow next to this class in Android Studio.
 *
 * This is the test that the 8.0 native-library upgrade exists for. `./gradlew test` builds
 * `HeyCrypto(LazySodiumJava(SodiumJava()))` and so proves nothing about the shipped binary: a lazysodium-android
 * or JNA version that loads but computes differently — or does not load at all on a 16 KB-page device — leaves
 * every JVM test green and breaks every message on a phone. Run this after any of these move:
 *
 *   com.goterl:lazysodium-android · net.java.dev.jna:jna
 *
 * It asserts exactly what the JVM test asserts, because both drive [ProtocolVectorChecks] and neither is allowed
 * assertions of its own. A pass means the shipped binary reproduces every byte the protocol fixes — the same bytes
 * hey-server and hey-ios assert from their own copies of the file — so messages sealed by this build can still be
 * opened by the web app and the iPhone app, and vice versa.
 *
 * It needs no server, no account and no network: pure maths over fixed inputs.
 */
class HeyProtocolAndroidTest {

    companion object {
        lateinit var checks: ProtocolVectorChecks

        @BeforeClass
        @JvmStatic
        fun setUp() {
            // LazySodiumAndroid loads libsodium.so through JNA — the one line of this file that is the point of it.
            checks = ProtocolVectorChecks(HeyCrypto(LazySodiumAndroid(SodiumAndroid())), readVectors())
        }

        /**
         * The vectors come from src/sharedTest/resources, which build.gradle.kts registers on androidTest as both
         * a Java resource and an asset. Either is enough; both are tried so that the one button in Android Studio
         * works whichever way the bundle ends up packaging it, and says plainly what is wrong if neither does.
         */
        private fun readVectors(): String {
            HeyProtocolAndroidTest::class.java.classLoader
                ?.getResourceAsStream(ProtocolVectors.FILE)
                ?.use { return it.bufferedReader().readText() }
            val instrumentation = InstrumentationRegistry.getInstrumentation()
            for (assets in listOf(instrumentation.context.assets, instrumentation.targetContext.assets)) {
                runCatching { assets.open(ProtocolVectors.FILE) }.getOrNull()?.use { return it.bufferedReader().readText() }
            }
            error(
                "${ProtocolVectors.FILE} was not packaged with the test APK. It should come from " +
                    "app/src/sharedTest/resources — check the sourceSets block in app/build.gradle.kts.",
            )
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
        HeyProtocolAndroidTest::class.java.methods.map { it.name },
    )
}
