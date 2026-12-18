package co.peacehaven.hey

import co.peacehaven.hey.net.GroupMessage
import co.peacehaven.hey.net.Message
import co.peacehaven.hey.net.SealedKind
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * SECURITY-AUDIT.md B1: the server owns `Message.kind`, a plaintext column. One `UPDATE messages SET kind='image'`
 * turned a view-once photo into an ordinary one, because the app believed that column instead of the `kind` sealed
 * inside the encrypted plaintext (PROTOCOL.md §2.1). After a message is opened, the sealed kind is what the message
 * IS; the server's word is only a hint, and a disagreement is tampering.
 */
class SealedKindTest {

    private val json = Json { ignoreUnknownKeys = true }

    // Each message gets its own envelope. "stub" is only read by the Linux harness's stand-in Envelope; the real
    // one ignores it and reads the rest.
    private fun envelope(tag: String) =
        """{"stub":"$tag","dev":"b","from_dev":"a","eph":"eph-$tag","spk":1,"n":"n-$tag","c":"c-$tag"}"""

    private fun direct(id: Long, serverKind: String, tag: String = "m$id-$serverKind") = json.decodeFromString(
        Message.serializer(),
        """{"id":$id,"sender_id":"a","recipient_id":"b","kind":"$serverKind","envelope":${envelope(tag)},
           "attachment_id":"att-$id","created_at":"2026-12-18T09:00:00Z"}""",
    )

    private fun group(id: Long, serverKind: String, tag: String = "g$id-$serverKind") = json.decodeFromString(
        GroupMessage.serializer(),
        """{"id":$id,"group_id":"g1","sender_id":"a","kind":"$serverKind","envelope":${envelope(tag)},
           "attachment_id":"att-$id","created_at":"2026-12-18T09:00:00Z"}""",
    )

    private fun captureLog(block: () -> Unit): List<String> {
        val lines = ArrayList<String>()
        val before = SealedKind.onTamper
        SealedKind.onTamper = { lines.add(it) }
        try { block() } finally { SealedKind.onTamper = before }
        return lines
    }

    // ---- the B1 proof, as a test ------------------------------------------------------------------------------

    @Test
    fun serverRelabelsViewOnceAsImage_appStillTreatsItAsViewOnce_andFlagsTampering() {
        val m = direct(1, serverKind = "image")
        SealedKind.record(m.envelope!!, t = "file", kind = "viewonce") // what the sender sealed
        val log = captureLog {
            assertEquals("the sealed kind wins", "viewonce", m.kind)
            assertEquals("viewonce", m.kind) // read again: still one log line
        }
        assertEquals("the server's column is still there to inspect", "image", m.serverKind)
        assertTrue("a disagreement is tampering", m.kindTampered)
        assertEquals("logged once per message: $log", 1, log.size)
        assertTrue(log[0].contains("image") && log[0].contains("viewonce") && log[0].contains("1"))
        // Every copy the view model makes of the message keeps the verdict (the envelope travels with it).
        val read = m.copy(read = true, opened = true)
        assertEquals("viewonce", read.kind)
        assertTrue(read.kindTampered)
    }

    @Test
    fun groupMessages_getTheSameRule() {
        val g = group(2, serverKind = "image")
        SealedKind.record(g.envelope!!, t = "file", kind = "viewonce")
        captureLog { assertEquals("viewonce", g.kind) }
        assertTrue(g.kindTampered)
        assertEquals("image", g.serverKind)
    }

    // ---- the rule in full -------------------------------------------------------------------------------------

    @Test
    fun beforeOpening_theServerKindIsAllThereIs() {
        val m = direct(3, serverKind = "viewonce")
        assertEquals("viewonce", m.kind)
        assertFalse(m.kindTampered)
        val noEnvelope = json.decodeFromString(
            Message.serializer(),
            """{"id":4,"sender_id":"a","recipient_id":"b","kind":"image","created_at":"2026-12-18T09:00:00Z"}""",
        )
        assertEquals("image", noEnvelope.kind)
        assertFalse(noEnvelope.kindTampered)
    }

    @Test
    fun agreement_isNotTampering() {
        for (k in listOf("image", "video", "audio", "file", "viewonce")) {
            val m = direct(10L + k.length, serverKind = k, tag = "agree-$k")
            SealedKind.record(m.envelope!!, t = "file", kind = k)
            val log = captureLog { assertEquals(k, m.kind) }
            assertFalse(k, m.kindTampered)
            assertTrue("nothing logged for an honest message: $log", log.isEmpty())
        }
        val t = direct(20, serverKind = "text")
        SealedKind.record(t.envelope!!, t = "text", kind = null)
        assertEquals("text", t.kind)
        assertFalse(t.kindTampered)
    }

    @Test
    fun sealedWins_inEveryDirection() {
        // pure rule
        val vo = SealedKind.Fact("file", "viewonce")
        for (server in listOf("image", "text", "file", "video", "audio", "system", "")) {
            assertEquals(server, "viewonce", SealedKind.effective(server, vo))
            assertTrue(server, SealedKind.tampered(server, vo))
        }
        // a text the server calls a photo is a text
        assertEquals("text", SealedKind.effective("image", SealedKind.Fact("text", null)))
        // a photo the server calls view-once is an ordinary photo: the sender said so, and the sender decides
        assertEquals("image", SealedKind.effective("viewonce", SealedKind.Fact("file", "image")))
        assertTrue(SealedKind.tampered("viewonce", SealedKind.Fact("file", "image")))
        // a file kind this version doesn't know: a generic file, but never weaker than view-once if the server said so
        assertEquals("file", SealedKind.effective("image", SealedKind.Fact("file", "hologram")))
        assertEquals("viewonce", SealedKind.effective("viewonce", SealedKind.Fact("file", "hologram")))
        assertEquals("file", SealedKind.effective("image", SealedKind.Fact("file", null)))
        // not opened: nothing to compare
        assertEquals("image", SealedKind.effective("image", null))
        assertFalse(SealedKind.tampered("image", null))
    }

    @Test
    fun theLogLineCarriesNoContent() {
        val m = direct(30, serverKind = "image")
        SealedKind.record(m.envelope!!, t = "file", kind = "viewonce")
        val log = captureLog { m.kind }
        assertEquals(1, log.size)
        // only the message id and the two kinds: no envelope bytes, no sender, no attachment id
        for (secret in listOf("c-", "n-", "eph-", "att-30", "\"a\"")) assertFalse("$secret in ${log[0]}", log[0].contains(secret))
    }
}
