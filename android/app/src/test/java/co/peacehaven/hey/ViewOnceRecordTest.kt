package co.peacehaven.hey

import co.peacehaven.hey.net.Contact
import co.peacehaven.hey.net.Conversation
import co.peacehaven.hey.net.Message
import co.peacehaven.hey.net.ViewOnceRecord
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 8.0 wave 3 — this phone's own record of the view-once photos it has opened (net/ViewOnceRecord.kt).
 *
 * The attack: the server is what says `opened`. A hostile server can say `opened = false` again, hand back the
 * attachment id, and the photo can be viewed a second time. The record is the phone's own memory, so the server's
 * word stops mattering for any photo this phone has already shown.
 */
class ViewOnceRecordTest {

    private fun msg(id: Long, kind: String = "viewonce", opened: Boolean = false, attachment: String? = "att-$id") = Message(
        id = id, senderId = "them", recipientId = "me", serverKind = kind, attachmentId = attachment,
        createdAt = "2026-12-19T10:00:00Z", opened = opened,
    )

    // ---- the attack itself -------------------------------------------------------------------------------------

    @Test
    fun `a recorded photo the server calls unopened comes back opened with nothing to fetch`() {
        val reset = msg(7, opened = false, attachment = "att-7")
        val out = ViewOnceRecord.apply(reset, setOf(7L))
        assertTrue(out.opened)
        assertNull(out.attachmentId)
    }

    @Test
    fun `the record goes by id, so relabelling the message as an ordinary photo does not escape it`() {
        val relabelled = msg(7, kind = "image", attachment = "att-7")
        val out = ViewOnceRecord.apply(relabelled, setOf(7L))
        assertTrue(out.opened)
        assertNull(out.attachmentId)
    }

    @Test
    fun `messages that are not in the record are left exactly as the server sent them`() {
        val fresh = msg(8)
        assertSame(fresh, ViewOnceRecord.apply(fresh, setOf(7L)))
        assertSame(fresh, ViewOnceRecord.apply(fresh, emptySet()))
    }

    @Test
    fun `everything else about a recorded message is kept`() {
        val flagged = msg(7).copy(flag = "camera", read = true)
        val out = ViewOnceRecord.apply(flagged, setOf(7L))
        assertEquals("camera", out.flag)
        assertTrue(out.read)
        assertEquals(flagged.createdAt, out.createdAt)
    }

    @Test
    fun `whole lists and the chat list's last message are covered`() {
        val list = listOf(msg(1), msg(2), msg(3))
        val out = ViewOnceRecord.applyAll(list, setOf(2L))
        assertEquals(listOf(false, true, false), out.map { it.opened })
        assertEquals(listOf("att-1", null, "att-3"), out.map { it.attachmentId })

        val conv = Conversation(contact = Contact(id = "them", name = "Them", connectedAt = "2026-12-01T00:00:00Z"), lastMessage = msg(2))
        val c = ViewOnceRecord.applyConversation(conv, setOf(2L))
        assertTrue(c.lastMessage!!.opened)
        assertNull(c.lastMessage!!.attachmentId)
    }

    @Test
    fun `an empty record changes nothing and allocates nothing`() {
        val list = listOf(msg(1))
        assertSame(list, ViewOnceRecord.applyAll(list, emptySet()))
    }

    // ---- remembering -------------------------------------------------------------------------------------------

    @Test
    fun `adding keeps order, newest last, and does not duplicate`() {
        var ids = emptyList<Long>()
        ids = ViewOnceRecord.add(ids, 5)
        ids = ViewOnceRecord.add(ids, 9)
        ids = ViewOnceRecord.add(ids, 5)
        assertEquals(listOf(9L, 5L), ids)
    }

    @Test
    fun `the cap drops the oldest ids first`() {
        var ids = emptyList<Long>()
        for (i in 1L..6L) ids = ViewOnceRecord.add(ids, i, cap = 4)
        assertEquals(listOf(3L, 4L, 5L, 6L), ids)
    }

    @Test
    fun `the default cap is about five thousand`() {
        assertEquals(5000, ViewOnceRecord.CAP)
        var ids = (1L..5000L).toList()
        ids = ViewOnceRecord.add(ids, 5001)
        assertEquals(5000, ids.size)
        assertEquals(2L, ids.first())
        assertEquals(5001L, ids.last())
    }

    // ---- storing -----------------------------------------------------------------------------------------------

    @Test
    fun `encode and decode round-trip`() {
        val ids = listOf(1L, 42L, 9_000_000_000L)
        assertEquals(ids, ViewOnceRecord.decode(ViewOnceRecord.encode(ids)))
    }

    @Test
    fun `nothing stored decodes to an empty record`() {
        assertEquals(emptyList<Long>(), ViewOnceRecord.decode(null))
        assertEquals(emptyList<Long>(), ViewOnceRecord.decode(""))
    }

    @Test
    fun `a damaged entry is skipped, not fatal — the rest of the record still protects`() {
        assertEquals(listOf(1L, 3L), ViewOnceRecord.decode("1,x,3,"))
    }

    @Test
    fun `a stored record longer than the cap is trimmed to the newest on read`() {
        val stored = ViewOnceRecord.encode((1L..10L).toList())
        assertEquals(listOf(7L, 8L, 9L, 10L), ViewOnceRecord.decode(stored, cap = 4))
    }

    // ---- whose record ------------------------------------------------------------------------------------------

    @Test
    fun `the record only applies to the account it belongs to`() {
        assertTrue(ViewOnceRecord.belongsTo(owner = "u1", signedIn = "u1"))
        assertFalse(ViewOnceRecord.belongsTo(owner = "u1", signedIn = "u2"))
        assertFalse(ViewOnceRecord.belongsTo(owner = null, signedIn = "u1"))
        assertFalse(ViewOnceRecord.belongsTo(owner = "u1", signedIn = null))
    }
}
