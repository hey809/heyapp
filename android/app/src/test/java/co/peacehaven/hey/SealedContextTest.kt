package co.peacehaven.hey

import co.peacehaven.hey.crypto.SealedContext
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Night 2, SECURITY-AUDIT.md N2-M3: the sealed "to" / "g" (crypto/SealedContext.kt). */
class SealedContextTest {

    @Test
    fun `a one-to-one message opens in the chat it was written for`() {
        assertTrue(SealedContext.matches(to = "bob", g = null, recipientId = "bob", groupId = null))
    }

    @Test
    fun `a one-to-one message filed under another chat or in a group does not`() {
        assertFalse(SealedContext.matches(to = "bob", g = null, recipientId = "carol", groupId = null))
        assertFalse(SealedContext.matches(to = "bob", g = null, recipientId = null, groupId = "family"))
    }

    @Test
    fun `a group message moved into a one-to-one chat or another group does not open`() {
        assertTrue(SealedContext.matches(to = null, g = "family", recipientId = null, groupId = "family"))
        assertFalse(SealedContext.matches(to = null, g = "family", recipientId = "bob", groupId = null))
        assertFalse(SealedContext.matches(to = null, g = "family", recipientId = null, groupId = "work"))
    }

    @Test
    fun `night 3 S6 - a message with neither field opens nowhere (the context is required)`() {
        // Repro of SEC2 S6: Alice's context-less 1:1 "yes, I agree", moved by the server into a group, used to open.
        assertFalse(SealedContext.matches(to = null, g = null, recipientId = "bob", groupId = null))
        assertFalse(SealedContext.matches(to = null, g = null, recipientId = null, groupId = "family"))
    }

    @Test
    fun `night 3 S6 - both fields, or the wrong one for the kind of chat, never open`() {
        assertFalse(SealedContext.matches(to = "bob", g = "family", recipientId = "bob", groupId = null))
        assertFalse(SealedContext.matches(to = "bob", g = "family", recipientId = null, groupId = "family"))
        assertFalse(SealedContext.matches(to = null, g = "family", recipientId = "bob", groupId = null))
    }

    // ---- per sending device: once it seals a context, a message without one is stripped ---------------------------

    @Test
    fun `a device never seen sealing a context is an older app - accepted`() {
        assertFalse(SealedContext.contextlessIsTampered(sentAt = 5_000, firstWithContext = null))
    }

    @Test
    fun `after a device's first message with context, one without from the same time on is tampered`() {
        assertTrue(SealedContext.contextlessIsTampered(sentAt = 5_000, firstWithContext = 5_000))
        assertTrue(SealedContext.contextlessIsTampered(sentAt = 9_000, firstWithContext = 5_000))
    }

    @Test
    fun `its messages from before that are still accepted (sent by the old app)`() {
        assertFalse(SealedContext.contextlessIsTampered(sentAt = 4_999, firstWithContext = 5_000))
    }

    @Test
    fun `the first time is the earliest seen, whatever order messages open in`() {
        assertEquals(5_000L, SealedContext.firstWithContext(existing = null, sentAt = 5_000))
        assertEquals(3_000L, SealedContext.firstWithContext(existing = 5_000, sentAt = 3_000))
        assertEquals(5_000L, SealedContext.firstWithContext(existing = 5_000, sentAt = 8_000))
    }
}
