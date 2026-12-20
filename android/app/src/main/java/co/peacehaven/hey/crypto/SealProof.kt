package co.peacehaven.hey.crypto

/**
 * Night 2, SECURITY-AUDIT.md N2-H3 — where a key that would SEAL a line came from.
 *
 * A seal exists to catch a server that handed this phone the wrong identity key, so it may only come from a channel
 * the server cannot touch: this phone's camera reading the other person's screen. A typed or pasted
 * `hey://invite/<alias>/<pk>` (MyCode's "type a code" box) arrives through text the server may have written or
 * rewritten — and on Android it used to seal the line, even for a key this phone had never seen.
 */
enum class SealProof {
    /** The camera read the other person's QR (MyCode's scanner). The only proof that seals. */
    SCANNED_IN_PERSON,

    /** Typed, pasted, or from a link: never seals, whatever key it carries. */
    NOT_IN_PERSON,
}

/** What [SealRule.decide] says about one attempt to seal a line. */
enum class SealDecision { SEAL, KEY_MISMATCH, NOT_ALLOWED }

/** Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/SealRuleTest.kt, in run-unit.sh). Used by KeyStore.markVerified. */
object SealRule {
    /** [held]: the key this phone holds for them (null = none yet). [pk]: the key the code carries. */
    fun decide(proof: SealProof, held: String?, pk: String): SealDecision = when {
        proof != SealProof.SCANNED_IN_PERSON -> SealDecision.NOT_ALLOWED
        held != null && held != pk -> SealDecision.KEY_MISMATCH
        else -> SealDecision.SEAL
    }
}
