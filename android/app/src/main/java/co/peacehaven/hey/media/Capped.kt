package co.peacehaven.hey.media

import java.io.ByteArrayOutputStream
import java.io.InputStream

/**
 * Night 2 — reading a file the person picked, without ever holding more of it than Hey can send.
 *
 * `readBytes()` followed by a size check read a 2 GB video whole before refusing it: OutOfMemoryError, which is an
 * Error and not an Exception, so it went past launchSafe and crashed the app. [read] stops one buffer past [max].
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/CappedReadTest.kt, in run-unit.sh).
 */
object Capped {
    const val BUFFER = 64 * 1024

    /** All of [input], or null as soon as it turns out to be longer than [max] bytes. Does not close [input]. */
    fun read(input: InputStream, max: Long): ByteArray? {
        val out = ByteArrayOutputStream()
        val buf = ByteArray(BUFFER)
        var total = 0L
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            total += n
            if (total > max) return null
            out.write(buf, 0, n)
        }
        return out.toByteArray()
    }
}
