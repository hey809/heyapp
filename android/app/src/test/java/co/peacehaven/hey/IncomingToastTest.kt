package co.peacehaven.hey

import co.peacehaven.hey.notify.IncomingToast
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Night 2: the in-app "new message" pop-up (notify/IncomingToast.kt). */
class IncomingToastTest {

    @Test
    fun `it says who a message is from, or which group it is in`() {
        assertEquals("New message from Meera", IncomingToast.text(1, "Meera", isGroup = false, showNames = true))
        assertEquals("New message in Family", IncomingToast.text(1, "Family", isGroup = true, showNames = true))
        assertEquals("3 new messages from Meera", IncomingToast.text(3, "Meera", isGroup = false, showNames = true))
    }

    @Test
    fun `a burst from several chats has no single name`() {
        assertEquals("4 new messages", IncomingToast.text(4, null, isGroup = false, showNames = true))
    }

    @Test
    fun `with names hidden in Settings it never shows one`() {
        assertEquals("New message", IncomingToast.text(1, "Meera", isGroup = false, showNames = false))
        assertEquals("2 new messages", IncomingToast.text(2, "Family", isGroup = true, showNames = false))
    }

    @Test
    fun `not over the list whose row has just changed`() {
        assertFalse(IncomingToast.shown(listShowing = true))
        assertTrue(IncomingToast.shown(listShowing = false))
    }
}
