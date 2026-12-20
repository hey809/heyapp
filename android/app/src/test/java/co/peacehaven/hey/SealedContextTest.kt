package co.peacehaven.hey

import co.peacehaven.hey.crypto.SealedContext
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
    fun `a message from an older app, with neither field, is accepted anywhere`() {
        assertTrue(SealedContext.matches(to = null, g = null, recipientId = "bob", groupId = null))
        assertTrue(SealedContext.matches(to = null, g = null, recipientId = null, groupId = "family"))
    }
}
