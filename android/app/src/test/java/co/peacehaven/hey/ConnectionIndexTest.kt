package co.peacehaven.hey

import co.peacehaven.hey.ui.screens.ConnectionIndex
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale

/** Day 4 (D3): My connections, A to Z with letter headers, and its search (ui/screens/ConnectionIndex.kt). */
class ConnectionIndexTest {
    private fun sections(vararg names: String) =
        ConnectionIndex.sections(names.toList(), { it }, Locale.ENGLISH).map { (letter, people) -> letter to people }

    @Test fun `sorted A to Z with one header per letter`() {
        assertEquals(
            listOf("A" to listOf("arjun", "Asha Rao"), "K" to listOf("Kiran"), "M" to listOf("Meera Iyer")),
            sections("Meera Iyer", "Kiran", "arjun", "Asha Rao"),
        )
        // case doesn't split a letter in two, and the order inside it is a phone book's
        assertEquals(listOf("A"), sections("arjun", "Asha").map { it.first })
        assertEquals(listOf("arjun", "Asha"), sections("Asha", "arjun").single().second)
    }

    @Test fun `an accent is filed under its letter, not after Z`() {
        val s = sections("Zoe", "Émile", "Eva")
        assertEquals(listOf("E", "Z"), s.map { it.first })
        assertEquals(listOf("Émile", "Eva"), s.first().second)
    }

    @Test fun `digits and symbols go under the hash, last`() {
        val s = sections("007 Bond", "Bea", "+Plus", "Ana")
        assertEquals(listOf("A", "B", "#"), s.map { it.first })
        assertEquals(2, s.last().second.size)
    }

    @Test fun `another script keeps its own first letter`() {
        assertEquals("अ", ConnectionIndex.letterOf("अमित"))
        assertEquals("#", ConnectionIndex.letterOf("  "))
        assertEquals("M", ConnectionIndex.letterOf("  meera"))
    }

    @Test fun `search by name, username or work, any case or accent`() {
        assertTrue(ConnectionIndex.matches("meera", "Meera Iyer", "meera.i"))
        assertTrue(ConnectionIndex.matches("@meera.i", "Meera Iyer", "meera.i"))
        assertTrue(ConnectionIndex.matches("emile", "Émile Zola", null))
        assertTrue(ConnectionIndex.matches("iyer design", "Meera Iyer", null, "Designer · Hey"))
        assertTrue(ConnectionIndex.matches("   ", "Anyone", null))
        assertFalse(ConnectionIndex.matches("kiran", "Meera Iyer", "meera.i"))
    }

    @Test fun `the count reads as words`() {
        assertEquals("1 connection", ConnectionIndex.countText(1))
        assertEquals("0 connections", ConnectionIndex.countText(0))
        assertEquals("12 connections", ConnectionIndex.countText(12))
    }
}
