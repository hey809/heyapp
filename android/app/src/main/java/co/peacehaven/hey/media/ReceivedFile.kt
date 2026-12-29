package co.peacehaven.hey.media

/**
 * Night 5 (B3, N5-B3-2): how a file that arrived in a chat is NAMED on screen and what it is OPENED as.
 *
 * Both come from inside the sealed message, so the sender chooses them and nobody else can check them: `name` and
 * `mime`. They used to be used separately: the bubble drew `name` exactly as sent, and "Open file" handed the file
 * to the phone's other apps as `mime`. A contact, or any member of a group, could therefore send:
 * - "Invoice.pdf" with mime `application/vnd.android.package-archive`: the bubble says PDF, the tap offers to
 *   install an app; or with `text/html`: the tap opens their page in a browser from Hey's own storage;
 * - a name with a hidden "right to left" mark, "invoice" + U+202E + "fdp.apk", drawn as "invoicekpa.pdf".
 *
 * Now there is one truth, the name:
 * - [displayName] is the name with nothing hidden in it ([VisibleText]), and a long name keeps its real ending;
 * - [openType] is the type of the NAME's ending (what Android's FileProvider answers for the cached file, which
 *   Hey names with [MediaKey.safeName]). The sender's `mime` is only believed when the name has no known ending,
 *   and then only for the plain kinds of file: pictures, sound, video, plain text, PDF.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/ReceivedFileN5Test.kt).
 */
object ReceivedFile {

    /** The longest name drawn in a bubble or a chat-list row, in characters. */
    const val NAME_MAX = 48

    /** How much of the END of a long name always stays on screen: the ending is what says what the file is. */
    private const val TAIL = 12

    private const val UNKNOWN = "application/octet-stream"

    /** What FileProvider and other apps say when they do not know: no information. */
    private val NO_TYPE = setOf("", UNKNOWN, "*/*", "application/unknown", "binary/octet-stream")

    private val MIME = Regex("^[a-z0-9][a-z0-9!#$&^_.+-]{0,100}/[a-z0-9][a-z0-9!#$&^_.+-]{0,100}$")

    /**
     * The name to SHOW for a received file, or null when there is none (the caller then says "File" or "Video").
     * Never use the raw sealed name on screen.
     */
    fun displayName(sealedName: String?): String? {
        val clean = VisibleText.clean(sealedName ?: return null)
        if (clean.isEmpty()) return null
        val count = clean.codePointCount(0, clean.length)
        if (count <= NAME_MAX) return clean
        val head = clean.substring(0, clean.offsetByCodePoints(0, NAME_MAX - TAIL - 1))
        val tail = clean.substring(clean.offsetByCodePoints(0, count - TAIL))
        return "$head…$tail"
    }

    /**
     * The MIME type to open a received file with.
     * [typeByName]: `contentResolver.getType(uri)` for the cached file (its name's ending; `application/octet-stream`
     * when Android knows none). [sealedMime]: the sender's claim. [kind]: the bubble's kind (file | video | audio).
     */
    fun openType(typeByName: String?, sealedMime: String?, kind: String?): String {
        val byName = typeByName?.trim()?.lowercase().orEmpty()
        if (byName !in NO_TYPE && MIME.matches(byName)) return byName
        val claimed = sealedMime?.trim()?.lowercase().orEmpty()
        val family = when (kind) { "video" -> "video/"; "audio" -> "audio/"; else -> null }
        if (MIME.matches(claimed) && passive(claimed) && (family == null || claimed.startsWith(family))) return claimed
        return when (kind) { "video" -> "video/*"; "audio" -> "audio/*"; else -> UNKNOWN }
    }

    /** Types that only show or play something. Not a page, a script, an app, a certificate or a settings file. */
    private fun passive(mime: String): Boolean = when {
        mime == "image/svg+xml" -> false // a picture that can carry script
        mime.startsWith("image/") || mime.startsWith("audio/") || mime.startsWith("video/") -> true
        else -> mime == "text/plain" || mime == "application/pdf"
    }
}
