package co.peacehaven.hey.security

import android.content.Context
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

/**
 * Night 3 (SEC3): the Android Keystore key that ties fingerprint / face unlock to the fingerprints and faces that were
 * enrolled when the person last entered Hey's PIN. The rule is [BiometricRule]; this is only the Keystore part.
 *
 * The key needs a Class 3 biometric for every use, and the phone destroys it when a biometric is enrolled
 * (setInvalidatedByBiometricEnrollment). [state] notices that without asking for a fingerprint: initialising a cipher
 * with a destroyed key throws KeyPermanentlyInvalidatedException at once, while a valid key initialises fine (only
 * using it would need the fingerprint).
 *
 * [cipher] can also be handed to BiometricPrompt as a CryptoObject (request to the UI owner, ui/screens/Lock.kt), so
 * that the success callback carries proof from the secure hardware; [state] already closes the enrolment hole without it.
 */
class BiometricKey(context: Context) {

    private val prefs = context.getSharedPreferences("hey.lock", Context.MODE_PRIVATE)

    fun state(): BioKeyState {
        if (prefs.getBoolean(UNSUPPORTED, false)) return BioKeyState.UNSUPPORTED
        return try {
            val key = key() ?: return BioKeyState.MISSING
            Cipher.getInstance(TRANSFORMATION).init(Cipher.ENCRYPT_MODE, key)
            BioKeyState.VALID
        } catch (e: KeyPermanentlyInvalidatedException) {
            BioKeyState.INVALIDATED
        } catch (e: Exception) {
            // A Keystore that can't be read right now: no fingerprint shortcut, the PIN still works.
            BioKeyState.MISSING
        }
    }

    /** A cipher for BiometricPrompt.CryptoObject, or null when the key is missing or no longer valid. */
    fun cipher(): Cipher? = runCatching {
        val key = key() ?: return null
        Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.ENCRYPT_MODE, key) }
    }.getOrNull()

    /**
     * Called right after Hey's PIN was entered (or chosen): makes the key for the biometrics enrolled NOW, unless a
     * valid one is already there. With no biometric enrolled the Keystore refuses (IllegalStateException /
     * InvalidAlgorithmParameterException); that is normal and leaves [BioKeyState.MISSING].
     */
    fun renewAfterPin(biometricsEnrolled: Boolean) {
        if (state() == BioKeyState.VALID) return
        runCatching { keystore().deleteEntry(ALIAS) }
        if (!biometricsEnrolled) return
        try {
            val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setUserAuthenticationRequired(true)
                .setInvalidatedByBiometricEnrollment(true)
                .apply {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
                    }
                }
                .build()
            KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE).apply { init(spec) }.generateKey()
            prefs.edit().remove(UNSUPPORTED).apply()
        } catch (e: Exception) {
            // Biometrics ARE enrolled and the Keystore still can't make the key: an old or odd Keystore. Keep the old
            // behaviour on this phone rather than take fingerprint unlock away (BiometricRule.allow).
            prefs.edit().putBoolean(UNSUPPORTED, true).apply()
        }
    }

    /** Sign-out of the lock (not used by sign-out: the PIN belongs to the phone). */
    fun delete() {
        runCatching { keystore().deleteEntry(ALIAS) }
        prefs.edit().remove(UNSUPPORTED).apply()
    }

    private fun keystore(): KeyStore = KeyStore.getInstance(KEYSTORE).apply { load(null) }

    private fun key(): SecretKey? = keystore().getKey(ALIAS, null) as? SecretKey

    private companion object {
        const val KEYSTORE = "AndroidKeyStore"
        const val ALIAS = "hey.lock.biometric"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val UNSUPPORTED = "bioKeyUnsupported"
    }
}
