package co.peacehaven.hey

import co.peacehaven.hey.media.Capped
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.InputStream

/**
 * Night 2 — reading a picked file (media/Capped.kt).
 *
 * The bug: sendFromUri / sendGroupFromUri read the WHOLE file into memory (`readBytes()`) and only then checked the
 * 60 MB limit. A long phone video is hundreds of MB to a few GB: the read died with OutOfMemoryError — an Error, not
 * an Exception, so launchSafe did not catch it, and Hey crashed instead of saying "Files can be up to 60 MB."
 */
class CappedReadTest {

    @Test
    fun `a file up to the limit is read whole`() {
        val data = ByteArray(1000) { it.toByte() }
        assertArrayEquals(data, Capped.read(ByteArrayInputStream(data), max = 1000))
        assertArrayEquals(ByteArray(0), Capped.read(ByteArrayInputStream(ByteArray(0)), max = 1000))
    }

    @Test
    fun `one byte over the limit is refused`() {
        assertNull(Capped.read(ByteArrayInputStream(ByteArray(1001)), max = 1000))
    }

    @Test
    fun `an enormous file is refused after reading just past the limit, not after reading all of it`() {
        var served = 0L
        val endless = object : InputStream() {
            override fun read(): Int { served++; return 7 }
            override fun read(b: ByteArray, off: Int, len: Int): Int { b.fill(7, off, off + len); served += len; return len }
        }
        assertNull(Capped.read(endless, max = 5L * 1024 * 1024))
        // stopped within one buffer of the limit
        assertEquals(true, served <= 5L * 1024 * 1024 + Capped.BUFFER)
    }

    @Test
    fun `short reads from a slow stream are put together correctly`() {
        val data = ByteArray(300_000) { (it % 251).toByte() }
        val trickle = object : InputStream() {
            var pos = 0
            override fun read(): Int = if (pos < data.size) data[pos++].toInt() and 0xFF else -1
            override fun read(b: ByteArray, off: Int, len: Int): Int {
                if (pos >= data.size) return -1
                val n = minOf(len, 777, data.size - pos)
                System.arraycopy(data, pos, b, off, n); pos += n; return n
            }
        }
        assertArrayEquals(data, Capped.read(trickle, max = 60L * 1024 * 1024))
    }
}
