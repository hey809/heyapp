package co.peacehaven.hey

import co.peacehaven.hey.media.MediaKey
import co.peacehaven.hey.media.ReceivedFile
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 5 (B3, N5-B3-2): a received file is opened as what its NAME says, and the name shown is the real one.
 *
 * The sender seals two things the receiver cannot check: `name` and `mime`. The bubble showed `name` as sent, and
 * "Open file" handed the file to other apps as `mime` whenever it had a slash in it. So a contact or any group
 * member could send "Invoice.pdf" with mime `application/vnd.android.package-archive` (the bubble says PDF, the
 * phone offers to install it), or `text/html` (a page of theirs opens in the browser from inside Hey's own storage).
 * A name with a hidden "right to left" mark ("invoice" + U+202E + "fdp.apk") was drawn as "invoicekpa.pdf".
 *
 * [byName] below is what Android's FileProvider answers for the cached file: the type of the name's extension, or
 * `application/octet-stream` when it knows none.
 */
class ReceivedFileN5Test {

    private val apk = "application/vnd.android.package-archive"
    private val unknown = "application/octet-stream"

    // ---- the type a file is opened with ---------------------------------------------------------------------------

    @Test
    fun `the name decides, not the sender's mime - the repro`() {
        // "Invoice.pdf" sealed with an installer's type, or a web page's.
        assertEquals("application/pdf", ReceivedFile.openType("application/pdf", apk, "file"))
        assertEquals("application/pdf", ReceivedFile.openType("application/pdf", "text/html", "file"))
        assertEquals("image/jpeg", ReceivedFile.openType("image/jpeg", "application/x-x509-ca-cert", "file"))
    }

    @Test
    fun `a name with no known ending never opens as something that installs or runs`() {
        assertEquals(unknown, ReceivedFile.openType(unknown, apk, "file"))
        assertEquals(unknown, ReceivedFile.openType(null, apk, "file"))
        assertEquals(unknown, ReceivedFile.openType(unknown, "text/html", "file"))
        assertEquals(unknown, ReceivedFile.openType(unknown, "image/svg+xml", "file"))
        assertEquals(unknown, ReceivedFile.openType(unknown, "application/x-pkcs12", "file"))
        assertEquals("video/*", ReceivedFile.openType(unknown, apk, "video"))
        assertEquals("audio/*", ReceivedFile.openType(unknown, "text/html", "audio"))
    }

    @Test
    fun `a name with no known ending still opens as the plain kinds of file`() {
        assertEquals("application/pdf", ReceivedFile.openType(unknown, "application/pdf", "file"))
        assertEquals("image/heic", ReceivedFile.openType(unknown, "image/heic", "file"))
        assertEquals("video/mp4", ReceivedFile.openType(unknown, "Video/MP4 ", "video"))
        assertEquals("audio/ogg", ReceivedFile.openType(null, "audio/ogg", "audio"))
        assertEquals("text/plain", ReceivedFile.openType(unknown, "text/plain", "file"))
    }

    @Test
    fun `the kind of the bubble holds the type to its family`() {
        // A "video" bubble plays a video: a mime from another family is not believed.
        assertEquals("video/*", ReceivedFile.openType(unknown, "application/pdf", "video"))
        assertEquals("audio/*", ReceivedFile.openType(unknown, "video/mp4", "audio"))
    }

    @Test
    fun `nothing usable at all`() {
        assertEquals(unknown, ReceivedFile.openType(null, null, "file"))
        assertEquals(unknown, ReceivedFile.openType("", "nonsense", "file"))
        assertEquals(unknown, ReceivedFile.openType("*/*", "a/b/c", null))
        assertEquals("video/*", ReceivedFile.openType(null, null, "video"))
    }

    @Test
    fun `when the name does say it is an app, the person can see that`() {
        // The name on screen ends in .apk (see the display tests), so this is not a disguise; Android asks before installing.
        assertEquals(apk, ReceivedFile.openType(apk, "application/pdf", "file"))
    }

    // ---- the name on screen ---------------------------------------------------------------------------------------

    @Test
    fun `a hidden direction mark cannot turn the ending round`() {
        // Drawn as "invoicekpa.pdf" before. The file Hey keeps is MediaKey.safeName(name) and really ends in .apk.
        val sent = "invoice\u202Efdp.apk"
        assertEquals("invoicefdp.apk", ReceivedFile.displayName(sent))
        assertTrue(MediaKey.safeName(sent).endsWith(".apk"))
    }

    @Test
    fun `a long name keeps its real ending on screen`() {
        val sent = "Quarterly report for the board and the auditors, signed and final version.pdf" + " ".repeat(30) + ".apk"
        val shown = ReceivedFile.displayName(sent)!!
        assertTrue(shown, shown.endsWith(".apk"))
        assertTrue(shown, shown.contains("…"))
        assertTrue(shown, shown.codePointCount(0, shown.length) <= ReceivedFile.NAME_MAX)
        assertTrue(shown, shown.startsWith("Quarterly report"))
    }

    @Test
    fun `ordinary names are shown as they are`() {
        assertEquals("photo.jpg", ReceivedFile.displayName("photo.jpg"))
        assertEquals("रिपोर्ट 2026.pdf", ReceivedFile.displayName("रिपोर्ट 2026.pdf"))
        assertEquals("notes (final).txt", ReceivedFile.displayName(" notes   (final).txt "))
    }

    @Test
    fun `no name, or nothing visible in it, is no name`() {
        assertNull(ReceivedFile.displayName(null))
        assertNull(ReceivedFile.displayName(""))
        assertNull(ReceivedFile.displayName("\u202E\u200B"))
    }
}
