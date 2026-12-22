package co.peacehaven.hey

import co.peacehaven.hey.crypto.GroupNewcomers
import co.peacehaven.hey.crypto.KeyChange
import co.peacehaven.hey.crypto.KeyHold
import co.peacehaven.hey.crypto.LinkRules
import co.peacehaven.hey.crypto.NonceLedger
import co.peacehaven.hey.crypto.Padding
import co.peacehaven.hey.crypto.PrekeyRollback
import co.peacehaven.hey.crypto.PreviousKeys
import co.peacehaven.hey.crypto.RevokedDevices
import co.peacehaven.hey.net.Reconnect
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 3 (SEC3): SEC2's hostile-server findings (team/n3/SEC2-report.md, server/tools/crypto_n3_attacks.py), the
 * Android rules that close them (crypto/ServerDistrust.kt). Each test names the scenario it reproduces.
 */
class ServerDistrustTest {

    // ---- S2: Confirm on a server-made row --------------------------------------------------------------------------

    @Test
    fun `S2 - a row filed as this phone, or as any phone, is never certified`() {
        assertFalse("the phone's own slot (device id = user id)", LinkRules.mayCertify("u_alice", "web", ownerId = "u_alice"))
        assertFalse(LinkRules.mayCertify("dev_x", "phone", ownerId = "u_alice"))
        assertFalse(LinkRules.mayCertify("dev_x", " Phone ", ownerId = "u_alice"))
        assertFalse(LinkRules.mayCertify("", "web", ownerId = "u_alice"))
        assertTrue(LinkRules.mayCertify("dev_web1", "web", ownerId = "u_alice"))
        assertTrue("old servers send no kind for a browser", LinkRules.mayCertify("dev_web1", null, ownerId = "u_alice"))
    }

    @Test
    fun `S1-S2 - the key binding after the hash mark`() {
        assertEquals("hey://link/abc" to "Zm9v", LinkRules.split("hey://link/abc#Zm9v"))
        assertEquals("hey://link/abc" to null, LinkRules.split(" hey://link/abc "))
        assertEquals("hey://link/abc" to null, LinkRules.split("hey://link/abc#"))
        assertTrue(LinkRules.bindingMatches("Zm9vYmFy", "Zm9vYmFy"))
        assertFalse("the server swapped the key", LinkRules.bindingMatches("Zm9vYmFy", "YmFyZm9v"))
        assertFalse("Confirm needs a binding", LinkRules.bindingMatches(null, "Zm9vYmFy"))
        assertFalse(LinkRules.bindingMatches("", ""))
    }

    // ---- S3: earlier identity keys --------------------------------------------------------------------------------

    @Test
    fun `S3 - an earlier key opens only what was sealed before it was replaced`() {
        assertTrue(PreviousKeys.accepts(sentAt = 999, retiredAt = 1_000))
        assertFalse("sealed after the switch: the server writing with the old (fake) key", PreviousKeys.accepts(sentAt = 1_000, retiredAt = 1_000))
        assertFalse(PreviousKeys.accepts(sentAt = 5_000, retiredAt = 1_000))
        assertFalse("unknown retirement: refused", PreviousKeys.accepts(sentAt = 1, retiredAt = null))
    }

    @Test
    fun `S3 - a key change records when each earlier key was retired`() {
        // real K, then the server's fake F at t=100, then back to K at t=200 (the S3 attack)
        val (p1, r1) = KeyChange.previousAfter("K", emptyList(), emptyMap(), oldFirstSeen = 0, newPk = "F", now = 100)
        assertEquals(listOf("K"), p1); assertEquals(mapOf("K" to 100L), r1)
        val (p2, r2) = KeyChange.previousAfter("F", p1, r1, oldFirstSeen = 100, newPk = "K", now = 200)
        assertEquals("the key in use again is not an earlier key", listOf("F"), p2)
        assertEquals(mapOf("F" to 200L), r2)
    }

    @Test
    fun `S3 - keys from before the rule get their successor's arrival time, and at most three are kept`() {
        val (p, r) = KeyChange.previousAfter("C", listOf("B", "A", "Z"), mapOf("B" to 50L), oldFirstSeen = 70, newPk = "D", now = 90)
        assertEquals(listOf("C", "B", "A"), p)
        assertEquals(mapOf("C" to 90L, "B" to 50L, "A" to 70L), r)
    }

    // ---- S4: verified line whose key changes ----------------------------------------------------------------------

    @Test
    fun `S4 - a verified line is held after a key change, an unverified one is not`() {
        assertTrue(KeyHold.heldAfterChange(wasVerified = true, wasHeld = false))
        assertTrue("changed again while held: still held", KeyHold.heldAfterChange(wasVerified = false, wasHeld = true))
        assertFalse(KeyHold.heldAfterChange(wasVerified = false, wasHeld = false))
        assertTrue(KeyHold.heldMessage("Meera").contains("Accept new key"))
    }

    // ---- S10: flash member ----------------------------------------------------------------------------------------

    @Test
    fun `S10 - a member this phone never showed is a newcomer, this account never is`() {
        assertEquals(setOf("spy"), GroupNewcomers.newcomers(setOf("a", "b", "spy", "me"), lastShown = setOf("a", "b"), me = "me"))
        assertEquals(emptySet<String>(), GroupNewcomers.newcomers(setOf("a"), lastShown = setOf("a", "b"), me = "me"))
        assertEquals("nothing shown yet on this phone", emptySet<String>(), GroupNewcomers.newcomers(setOf("a", "spy"), lastShown = null, me = "me"))
    }

    @Test
    fun `S10 - the phone-written notice names them`() {
        assertEquals("Ravi was added to the group", GroupNewcomers.notice(listOf("Ravi")))
        assertEquals("Ravi, Asha and Dev were added to the group", GroupNewcomers.notice(listOf("Ravi", "Asha", "Dev")))
    }

    // ---- S5: removed browser --------------------------------------------------------------------------------------

    @Test
    fun `S5 - a removed device is dropped from my bundle, unless it came back with a new key`() {
        data class D(val id: String, val pk: String)
        val listed = listOf(D("u_alice", "P"), D("web1", "K1"), D("web1b", "K2"))
        val revoked = setOf(RevokedDevices.entry("web1", "K1"), RevokedDevices.entry("web1b", "OLD"))
        assertEquals(listOf(D("u_alice", "P"), D("web1b", "K2")), RevokedDevices.filter(listed, revoked, { it.id }, { it.pk }))
        assertEquals(listed, RevokedDevices.filter(listed, emptySet(), { it.id }, { it.pk }))
    }

    // ---- S7: replays ----------------------------------------------------------------------------------------------

    @Test
    fun `S7 - the same envelope under a new message id is a replay, the same message again is not`() {
        val l = NonceLedger()
        val k = NonceLedger.key("u_bob", "nonceA")
        assertEquals(NonceLedger.Verdict.NEW, l.check(k, "m:10"))
        assertEquals("reopened after a restart", NonceLedger.Verdict.SAME_MESSAGE, l.check(k, "m:10"))
        assertEquals("re-sent by the server as m:99", NonceLedger.Verdict.REPLAY, l.check(k, "m:99"))
        assertEquals("moved to a group", NonceLedger.Verdict.REPLAY, l.check(k, "g:10"))
        assertEquals("another device's nonce", NonceLedger.Verdict.NEW, l.check(NonceLedger.key("u_carol", "nonceA"), "m:11"))
    }

    @Test
    fun `S7 - the ledger survives a restart and stays bounded`() {
        val l = NonceLedger(cap = 3)
        for (i in 1..5) l.check(NonceLedger.key("d", "n$i"), "m:$i")
        assertEquals(3, l.size)
        val lines = l.entries().map { NonceLedger.format(it.first, it.second) }
        val back = NonceLedger(cap = 3, loaded = lines.mapNotNull { NonceLedger.parse(it) } + listOfNotNull(NonceLedger.parse("garbage")))
        assertEquals(NonceLedger.Verdict.REPLAY, back.check(NonceLedger.key("d", "n5"), "m:500"))
        assertEquals("the oldest went first", NonceLedger.Verdict.NEW, back.check(NonceLedger.key("d", "n1"), "m:100"))
        assertEquals(24, NonceLedger.key("d", "n").length)
    }

    // ---- S9: padding ----------------------------------------------------------------------------------------------

    @Serializable
    data class P(val v: Int, val t: String, val text: String? = null, val sent_at: Long = 0, val to: String? = null, val p: String? = null)

    @Serializable
    data class OldReader(val v: Int, val t: String, val text: String? = null, val sent_at: Long = 0, val to: String? = null)

    private val json = Json { ignoreUnknownKeys = true }

    private fun padded(plain: P): String {
        val raw = json.encodeToString(P.serializer(), plain.copy(p = null)).toByteArray().size
        return json.encodeToString(P.serializer(), plain.copy(p = ".".repeat(Padding.fill(raw))))
    }

    @Test
    fun `S9 - yes and no seal to the same length, and the length is a bucket`() {
        // Repro of SEC2 S9: unpadded, "yes" and "no" differ by one byte on the wire.
        val yes = P(1, "text", "yes", 1_760_000_000_000, to = "u_bob")
        val no = yes.copy(text = "no")
        assertEquals(1, json.encodeToString(P.serializer(), yes).length - json.encodeToString(P.serializer(), no).length)
        assertEquals(padded(yes).toByteArray().size, padded(no).toByteArray().size)
        assertEquals(128, padded(yes).toByteArray().size)
        assertEquals(256, padded(yes.copy(text = "x".repeat(150))).toByteArray().size)
        val long = "é".repeat(300) // multi-byte UTF-8 counts in bytes
        assertEquals(1024, padded(yes.copy(text = long)).toByteArray(Charsets.UTF_8).size)
    }

    @Test
    fun `S9 - a reader that knows nothing of padding reads a padded message`() {
        val back = json.decodeFromString(OldReader.serializer(), padded(P(1, "text", "hi", 5, to = "u_bob")))
        assertEquals(OldReader(1, "text", "hi", 5, "u_bob"), back)
    }

    @Test
    fun `S9 - past the largest bucket nothing is added`() {
        assertEquals(0, Padding.fill(70_000))
        assertEquals(128 - 50 - Padding.FIELD_OVERHEAD, Padding.fill(50))
    }

    // ---- prekey rollback ------------------------------------------------------------------------------------------

    @Test
    fun `an older prekey than one already seen is refused, a reinstall with new keys starts again`() {
        assertTrue(PrekeyRollback.accepts(highestSeen = null, offered = 1))
        assertTrue(PrekeyRollback.accepts(highestSeen = 4, offered = 4))
        assertTrue(PrekeyRollback.accepts(highestSeen = 4, offered = 5))
        assertFalse("the server serving a stolen old prekey", PrekeyRollback.accepts(highestSeen = 4, offered = 3))
        assertTrue(PrekeyRollback.key("u_bob", "KEY1") != PrekeyRollback.key("u_bob", "KEY2"))
    }

    // ---- Reconnect (DO5 load test: 600 phones in lock-step) -------------------------------------------------------

    @Test
    fun `the reconnect wait is full jitter within the old back-off, capped at 15 s`() {
        assertEquals(listOf(1_000L, 2_000L, 4_000L, 8_000L, 15_000L, 15_000L), (0..5).map { Reconnect.backoffMs(it) })
        assertEquals(1_000L, Reconnect.backoffMs(-3))
        for (n in 0..8) {
            assertEquals(0L, Reconnect.delayMs(n) { 0L })
            assertEquals(Reconnect.backoffMs(n), Reconnect.delayMs(n) { it })
            assertEquals("clamped", Reconnect.backoffMs(n), Reconnect.delayMs(n) { it * 10 })
            assertEquals("clamped", 0L, Reconnect.delayMs(n) { -5 })
        }
    }

    @Test
    fun `600 phones dropped together spread over the window instead of one instant`() {
        // Repro of DO5: the old wait was exactly backoff(n) for everyone — 600 identical values.
        val rnd = kotlin.random.Random(42)
        val waits = (1..600).map { Reconnect.delayMs(3) { b -> rnd.nextLong(b + 1) } }
        assertTrue(waits.all { it in 0L..8_000L })
        assertTrue("spread out", waits.toSet().size > 500)
        val perSecond = waits.groupingBy { it / 1_000 }.eachCount()
        assertTrue("no second gets more than a quarter of them: ${perSecond}", perSecond.values.max() < 150)
    }

    @Test
    fun `a catch-up after a reconnect is skipped only if a refresh reached the server since the drop`() {
        assertTrue(Reconnect.catchUpNeeded(lastRefreshStartedAt = 1_000, droppedAt = 5_000))
        assertFalse(Reconnect.catchUpNeeded(lastRefreshStartedAt = 6_000, droppedAt = 5_000))
        assertFalse(Reconnect.catchUpNeeded(lastRefreshStartedAt = 5_000, droppedAt = 5_000))
        assertTrue("never dropped (first open with attempts > 0)", Reconnect.catchUpNeeded(lastRefreshStartedAt = 9_000, droppedAt = 0))
        val rnd = kotlin.random.Random(7)
        repeat(100) { assertTrue(Reconnect.catchUpDelayMs { b -> rnd.nextLong(b + 1) } in 0L..Reconnect.CATCH_UP_SPREAD_MS) }
    }
}
