package co.peacehaven.hey

import co.peacehaven.hey.crypto.GroupRecipients
import org.junit.Assert.assertEquals
import org.junit.Test

/** Night 2, SECURITY-AUDIT.md N2-M5: group messages are sealed only for the members the app shows. */
class GroupRecipientsTest {

    @Test
    fun `a key bundle for someone who is not in the member list gets no copy`() {
        val allowed = GroupRecipients.allowed(listOf("me", "alice", "bob", "server-spy"), setOf("me", "alice", "bob"), me = "me")
        assertEquals(setOf("me", "alice", "bob"), allowed)
    }

    @Test
    fun `my own other devices always get a copy`() {
        assertEquals(setOf("me", "alice"), GroupRecipients.allowed(listOf("me", "alice"), setOf("alice"), me = "me"))
    }

    @Test
    fun `a member without keys simply gets nothing - no one is added`() {
        assertEquals(setOf("alice"), GroupRecipients.allowed(listOf("alice"), setOf("alice", "carol"), me = null))
    }
}
