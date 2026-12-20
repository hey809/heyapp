package co.peacehaven.hey

import co.peacehaven.hey.crypto.SealDecision
import co.peacehaven.hey.crypto.SealProof
import co.peacehaven.hey.crypto.SealRule
import org.junit.Assert.assertEquals
import org.junit.Test

/** Night 2, SECURITY-AUDIT.md N2-H3: a line is sealed only by an in-person scan (crypto/SealProof.kt). */
class SealRuleTest {

    @Test
    fun `a scanned code with the key this phone holds seals the line`() {
        assertEquals(SealDecision.SEAL, SealRule.decide(SealProof.SCANNED_IN_PERSON, held = "K", pk = "K"))
    }

    @Test
    fun `a scanned invite for someone this phone holds no key for yet seals it with the scanned key`() {
        assertEquals(SealDecision.SEAL, SealRule.decide(SealProof.SCANNED_IN_PERSON, held = null, pk = "K"))
    }

    @Test
    fun `a scanned code with a different key does not seal - it is a warning`() {
        assertEquals(SealDecision.KEY_MISMATCH, SealRule.decide(SealProof.SCANNED_IN_PERSON, held = "K", pk = "X"))
    }

    @Test
    fun `a typed or pasted code never seals - not even with the held key, not even for a key never seen`() {
        // The exploit: the server swaps the key it hands out AND rewrites the code text the person pastes.
        assertEquals(SealDecision.NOT_ALLOWED, SealRule.decide(SealProof.NOT_IN_PERSON, held = "K", pk = "K"))
        assertEquals(SealDecision.NOT_ALLOWED, SealRule.decide(SealProof.NOT_IN_PERSON, held = null, pk = "K"))
        assertEquals(SealDecision.NOT_ALLOWED, SealRule.decide(SealProof.NOT_IN_PERSON, held = "K", pk = "X"))
    }
}
