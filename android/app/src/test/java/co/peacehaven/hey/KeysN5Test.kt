package co.peacehaven.hey

import co.peacehaven.hey.crypto.BundleOwner
import co.peacehaven.hey.crypto.HeyCrypto
import co.peacehaven.hey.crypto.LinkRules
import co.peacehaven.hey.crypto.NonceLedger
import com.goterl.lazysodium.LazySodiumJava
import com.goterl.lazysodium.SodiumJava
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 5 (B2, Android keys and encryption code): rules in crypto/ServerDistrust.kt.
 * Each test names the finding it reproduces (docs/SECURITY-AUDIT.md, Night 5). The attack behind N5-B2-1 is run end to end
 * against a hostile server in server/tests/test_crypto_n5_b2_bundle_owner.py.
 */
class KeysN5Test {

    // ---- N5-B2-1: a key bundle answered under another user id ----------------------------------------------------------

    @Test
    fun `N5-B2-1 - a bundle is used only for the user it was asked for`() {
        assertTrue(BundleOwner.matches(askedFor = "u_bob", answered = "u_bob"))
        assertFalse("the server answered about someone this phone never saw", BundleOwner.matches("u_bob", "zz-u_bob"))
        assertFalse("ids are exact, not folded", BundleOwner.matches("u_bob", "U_BOB"))
        assertFalse(BundleOwner.matches("u_bob", " u_bob"))
        assertFalse(BundleOwner.matches("u_bob", ""))
        assertFalse(BundleOwner.matches("u_bob", null))
        assertFalse("nothing was asked for", BundleOwner.matches("", ""))
        assertFalse("no long dash in text a person reads", BundleOwner.REFUSED.contains('\u2014'))
    }

    @Test
    fun `N5-B2-1 - nothing else in a bundle says whose it is`() {
        // Why the rule is needed: a bundle the server makes up from its OWN identity key, carrying a device with
        // Bob's device id, passes every signature check there is. Only "is this answer about Bob?" is in its way.
        val crypto = HeyCrypto(LazySodiumJava(SodiumJava()))
        val serverIdentity = crypto.signKeypair()
        val serverSpk = crypto.boxKeypair()
        val device = crypto.checkBundleDevice(
            identityPk = serverIdentity.pk, deviceId = "u_bob", kind = "phone",
            signPkB64 = HeyCrypto.b64(serverIdentity.pk),
            certB64 = HeyCrypto.b64(crypto.makeCert(serverIdentity.sk, "u_bob", serverIdentity.pk)),
            spkId = 7, spkPkB64 = HeyCrypto.b64(serverSpk.pk),
            spkSigB64 = HeyCrypto.b64(crypto.spkSignature(serverIdentity.sk, 7, serverSpk.pk)),
        )
        assertNotNull("the made-up device is 'certified' under the made-up identity", device)
        assertEquals("u_bob", device!!.deviceId)
    }

    // ---- N5-B2-2: the replay ledger and the spelling of a nonce --------------------------------------------------------

    /** 24 bytes whose base64url has both '-' and '_' in it ("-_v7" eight times). */
    private val nonceBytes = ByteArray(24) { 0xFB.toByte() }
    private val nonce = HeyCrypto.b64(nonceBytes)

    /** Other spellings of the same 24 bytes that HeyCrypto.unb64 (and so decryptEnvelope) accepts. */
    private val otherSpellings: List<String>
        get() = listOf("$nonce=", "$nonce==", " $nonce", "$nonce\n", nonce.replace('-', '+'), nonce.replace('_', '/'), nonce.replace('-', '+').replace('_', '/') + "=")

    @Test
    fun `N5-B2-2 - the spellings really are the same nonce to the code that opens envelopes`() {
        assertEquals("-_v7".repeat(8), nonce)
        for (s in otherSpellings) {
            assertNotEquals(nonce, s)
            assertArrayEquals("\"$s\"", nonceBytes, HeyCrypto.unb64(s))
        }
    }

    @Test
    fun `N5-B2-2 - a nonce spelled another way is the same envelope to the ledger`() {
        val key = NonceLedger.key("u_bob", nonce)
        for (s in otherSpellings) assertEquals("\"$s\"", key, NonceLedger.key("u_bob", s))
    }

    @Test
    fun `N5-B2-2 - a replay with a respelled nonce does not open as a new message`() {
        val l = NonceLedger()
        assertEquals(NonceLedger.Verdict.NEW, l.check(NonceLedger.key("u_bob", nonce), "m:10"))
        for ((i, s) in otherSpellings.withIndex()) {
            assertEquals("re-sent by the server as m:${900 + i} with n = \"$s\"", NonceLedger.Verdict.REPLAY, l.check(NonceLedger.key("u_bob", s), "m:${900 + i}"))
        }
        assertEquals("the message itself still opens after a restart", NonceLedger.Verdict.SAME_MESSAGE, l.check(NonceLedger.key("u_bob", nonce), "m:10"))
    }

    @Test
    fun `N5-B2-2 - what phones already wrote to their ledger still matches`() {
        // Honest senders write base64url without padding, and that spelling keeps the key it always had.
        val d = java.security.MessageDigest.getInstance("SHA-256").digest("u_bob|$nonce".toByteArray(Charsets.UTF_8))
        assertEquals(d.take(12).joinToString("") { "%02x".format(it) }, NonceLedger.key("u_bob", nonce))
        // Anything that is not a 24-byte nonce (it could never open) is keyed as written, as before.
        assertNotEquals(NonceLedger.key("d", "n1"), NonceLedger.key("d", "n2"))
        assertEquals(24, NonceLedger.key("d", "not base64 at all !").length)
        assertNotEquals("another sending device", NonceLedger.key("u_bob", nonce), NonceLedger.key("u_carol", nonce))
    }

    // ---- G7: a link code with no key hash (the flag day, switched off for now) -----------------------------------------

    @Test
    fun `G7 - today a link code with no key hash is still accepted, a wrong hash never`() {
        assertFalse("the flag day has not come: Hey for web prints no hash yet", LinkRules.REQUIRE_BINDING)
        assertTrue(LinkRules.mayLink(binding = null, expected = "Zm9vYmFy"))
        assertTrue(LinkRules.mayLink(binding = "Zm9vYmFy", expected = "Zm9vYmFy"))
        assertFalse("the server swapped the key", LinkRules.mayLink(binding = "Zm9vYmFy", expected = "YmFyZm9v"))
        assertFalse("the key the server sent could not be read", LinkRules.mayLink(binding = "Zm9vYmFy", expected = ""))
    }

    @Test
    fun `G7 - after the flag day a link code with no key hash is refused`() {
        assertFalse(LinkRules.mayLink(binding = null, expected = "Zm9vYmFy", requireBinding = true))
        assertFalse("hey://link/abc# has no hash either (LinkRules.split gives null)", LinkRules.mayLink(LinkRules.split("hey://link/abc#").second, "Zm9vYmFy", requireBinding = true))
        assertTrue(LinkRules.mayLink(binding = "Zm9vYmFy", expected = "Zm9vYmFy", requireBinding = true))
        assertFalse(LinkRules.mayLink(binding = "Zm9vYmFy", expected = "YmFyZm9v", requireBinding = true))
    }
}
