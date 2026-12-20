package co.peacehaven.hey

import co.peacehaven.hey.media.MediaKey
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Night 2, SECURITY-AUDIT.md N2-M2 / N2-L5: attachment caches keyed by the sealed hash (media/MediaKey.kt). */
class MediaKeyTest {

    private val h1 = "q1w2e3r4t5y6u7i8o9p0-_ASDFGHJKLzxcvbnm12345" // 43 chars, base64url like a real 32-byte hash
    private val h2 = "Q1w2e3r4t5y6u7i8o9p0-_ASDFGHJKLzxcvbnm12345"
    private val k1 = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"
    private val k2 = "AQECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"

    @Test
    fun `two attachments with different sealed hashes never share a cache entry`() {
        assertNotEquals(MediaKey.of(h1, k1), MediaKey.of(h2, k1))
        assertEquals(MediaKey.of(h1, k1), MediaKey.of(h1, k1))
    }

    @Test
    fun `the same hash with another file key is another entry - a message must know the key to hit the cache`() {
        assertNotEquals(MediaKey.of(h1, k1), MediaKey.of(h1, k2))
    }

    @Test
    fun `the key is hex only - it cannot climb out of the cache folder`() {
        val k = MediaKey.of(h1, k1)!!
        assertTrue(k.all { it in 'a'..'f' || it in '0'..'9' })
        assertEquals(33, k.length)
    }

    @Test
    fun `no sealed hash or key, no cache`() {
        assertNull(MediaKey.of(null, k1))
        assertNull(MediaKey.of(h1, null))
        assertNull(MediaKey.of("", k1))
        assertNull(MediaKey.of("../../shared_prefs/x", k1))
    }

    @Test
    fun `file names from the message are made safe`() {
        assertEquals("photo.jpg", MediaKey.safeName("photo.jpg"))
        assertFalse(MediaKey.safeName("../../x").contains(".."))
        assertFalse(MediaKey.safeName("a/b\\c").contains('/'))
        assertEquals("file", MediaKey.safeName(null))
    }
}
