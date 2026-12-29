package co.peacehaven.hey

import co.peacehaven.hey.media.VisibleText
import co.peacehaven.hey.notify.Push
import co.peacehaven.hey.notify.PushAction
import co.peacehaven.hey.notify.Tap
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 5 (B3): the notification rules that are plain Kotlin.
 *
 * N5-B3-4: Android treats two PendingIntents as THE SAME ONE when the request code and the intent (extras not
 * counted) are equal, and FLAG_UPDATE_CURRENT then swaps the extras of the one already on screen. Every Hey
 * notification intent was the same bare launch of MainActivity, told apart only by `id.hashCode()` (+1 for Answer, +2
 * for Decline). A server that picks a call id can make "Answer" for its call land on the PendingIntent of a message
 * notification already in the shade: the person taps "New message" and answers a call.
 *
 * N5-B3-5: the name in a call notification comes from the push (the server), and went to the screen as sent.
 */
class NotifyN5Test {

    // ---- N5-B3-4: one PendingIntent per kind of tap ---------------------------------------------------------------

    @Test
    fun `the old numbering let a call button and a message tap be the same pending intent`() {
        // Old request codes: message tap = chatId.hashCode(), Answer = callId.hashCode() + 1, and the same intent for both.
        assertEquals("b".hashCode(), "a".hashCode() + 1)
        assertEquals("u_c".hashCode(), "u_a".hashCode() + 2) // Decline for call "u_a" against the chat with "u_c"
    }

    @Test
    fun `a call button and a message tap are never the same pending intent now`() {
        assertNotEquals(Tap.pendingKey(Tap.ANSWER_CALL, "a"), Tap.pendingKey(Tap.OPEN_CHAT, "b"))
        assertNotEquals(Tap.pendingKey(Tap.DECLINE_CALL, "u_a"), Tap.pendingKey(Tap.OPEN_CHAT, "u_c"))
        // Whatever ids a server picks: a different kind is a different intent action, which Android does compare.
        val kinds = listOf(Tap.OPEN_CHAT, Tap.OPEN_GROUP, Tap.ANSWER_CALL, Tap.DECLINE_CALL, Tap.INCOMING_CALL)
        for (id in listOf("a", "b", "u_a", "u_c", "", "call-1")) {
            assertEquals(kinds.size, kinds.map { Tap.pendingKey(it, id) }.toSet().size)
            assertEquals(kinds.size, kinds.map { Tap.pendingKey(it, id).action }.toSet().size)
        }
    }

    @Test
    fun `the same kind and id is the same pending intent, so a newer notification replaces it`() {
        assertEquals(Tap.pendingKey(Tap.OPEN_CHAT, "u1"), Tap.pendingKey(Tap.OPEN_CHAT, "u1"))
        assertNotEquals(Tap.pendingKey(Tap.OPEN_CHAT, "u1"), Tap.pendingKey(Tap.OPEN_CHAT, "u2"))
        // The content-free "New message" from a push names no chat.
        assertEquals(0, Tap.pendingKey(Tap.OPEN_CHAT, null).requestCode)
    }

    @Test
    fun `the action is Hey's own and says nothing about who`() {
        val k = Tap.pendingKey(Tap.ANSWER_CALL, "call-123")
        assertTrue(k.action.startsWith("co.peacehaven.hey."))
        assertFalse(k.action.contains("call-123"))
    }

    // ---- N5-B3-5: names in notifications --------------------------------------------------------------------------

    @Test
    fun `a caller name from a push loses hidden direction marks and line breaks`() {
        val a = Push.decide(mapOf("type" to "call", "call_id" to "c1", "name" to "\u202EknaB ruoY\u202C\nTap Answer"))
        assertEquals(PushAction.IncomingCall("c1", "knaB ruoY Tap Answer", false), a)
    }

    @Test
    fun `a caller name is cut to a length a notification title can show`() {
        val long = "A".repeat(500)
        val a = Push.decide(mapOf("type" to "call", "call_id" to "c1", "name" to long)) as PushAction.IncomingCall
        assertEquals(Push.NAME_MAX, a.callerName.codePointCount(0, a.callerName.length))
        assertTrue(a.callerName.endsWith("…"))
    }

    @Test
    fun `a name with nothing visible in it is the usual fallback`() {
        val a = Push.decide(mapOf("type" to "call", "call_id" to "c1", "name" to "\u200B\u200E\u2060"))
        assertEquals(PushAction.IncomingCall("c1", Push.UNKNOWN_CALLER, false), a)
        assertEquals("Hey", Push.shownName(" \u202E ", "Hey"))
        assertEquals("Hey", Push.shownName(null, "Hey"))
    }

    @Test
    fun `ordinary names are untouched, in any script`() {
        assertEquals("Asha", Push.shownName("Asha", "Hey"))
        assertEquals("Meera Nair", Push.shownName("  Meera   Nair ", "Hey"))
        assertEquals("मीरा", Push.shownName("मीरा", "Hey"))
        // A joiner between two Indic letters is part of the spelling (the server keeps it too): क्‍ष
        assertEquals("क्\u200Dष", Push.shownName("क्\u200Dष", "Hey"))
        // Between Latin letters it shows nothing and only makes a look-alike name.
        assertEquals("Asha", Push.shownName("As\u200Dha", "Hey"))
        assertEquals("👩\u200D👧 Family", Push.shownName("👩\u200D👧 Family", "Hey"))
    }

    // ---- the cleaner itself ---------------------------------------------------------------------------------------

    @Test
    fun `visible text keeps what shows and drops what does not`() {
        assertEquals("invoicefdp.exe", VisibleText.clean("invoice\u202Efdp.exe"))
        assertEquals("a b", VisibleText.clean("a\u0000\tb"))
        assertEquals("ab", VisibleText.clean("a\uFEFFb"))
        assertEquals("", VisibleText.clean("\u3164\u115F"))
        assertEquals("abc…", VisibleText.clean("abcdefgh", 4))
        assertEquals("abcd", VisibleText.clean("abcd", 4))
    }
}
