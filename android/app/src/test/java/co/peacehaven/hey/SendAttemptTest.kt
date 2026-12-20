package co.peacehaven.hey

import co.peacehaven.hey.net.SendAttempt
import co.peacehaven.hey.net.SendAttempt.Next
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Night 2, wave 3: idempotent sends (net/SendAttempt.kt). */
class SendAttemptTest {

    private fun ids(): () -> String { var n = 0; return { "client-id-${++n}" } }

    @Test
    fun `the id is a UUID without dashes, which the server's pattern accepts`() {
        val id = SendAttempt.uuid()
        assertEquals(32, id.length)
        assertTrue(id.matches(Regex("^[A-Za-z0-9_-]{8,64}$")))
        assertNotEquals(id, SendAttempt.uuid())
    }

    @Test
    fun `a lost answer is retried once with the SAME id - the server then returns what it stored, not a second copy`() {
        val a = SendAttempt(ids())
        val first = a.clientId
        assertEquals(Next.SAME_ID, a.afterFailure(code = 0, keysOutdated = false))
        assertEquals(first, a.clientId)
        assertEquals(Next.GIVE_UP, a.afterFailure(code = 0, keysOutdated = false))
    }

    @Test
    fun `out-of-date keys are refreshed once, keeping the id`() {
        val a = SendAttempt(ids())
        val first = a.clientId
        assertEquals(Next.REFRESH_KEYS, a.afterFailure(code = 400, keysOutdated = true))
        assertEquals(first, a.clientId)
        assertEquals(Next.GIVE_UP, a.afterFailure(code = 400, keysOutdated = true))
    }

    @Test
    fun `a 409 on the id gets a new id, once`() {
        val a = SendAttempt(ids())
        val first = a.clientId
        assertEquals(Next.NEW_ID, a.afterFailure(code = 409, keysOutdated = false))
        assertNotEquals(first, a.clientId)
        assertEquals(Next.GIVE_UP, a.afterFailure(code = 409, keysOutdated = false))
    }

    @Test
    fun `other refusals are final`() {
        val a = SendAttempt(ids())
        assertEquals(Next.GIVE_UP, a.afterFailure(code = 403, keysOutdated = false))
        assertEquals(Next.GIVE_UP, SendAttempt(ids()).afterFailure(code = 429, keysOutdated = false))
    }

    @Test
    fun `the three kinds of retry are counted separately`() {
        val a = SendAttempt(ids())
        assertEquals(Next.REFRESH_KEYS, a.afterFailure(400, true))
        assertEquals(Next.SAME_ID, a.afterFailure(0, false))
        assertEquals(Next.NEW_ID, a.afterFailure(409, false))
        assertEquals(Next.GIVE_UP, a.afterFailure(0, false))
    }
}
