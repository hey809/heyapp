package co.peacehaven.hey.media

/**
 * Night 5 (B3): one line of text that SOMEONE ELSE wrote, made safe to put on the screen: a file name from inside a
 * sealed message, a caller's name from a push.
 *
 * The server cleans names it stores (server/app/schemas.py `clean_text`, N3-5), but it cannot clean what is sealed
 * end to end, and a hostile server would not clean anything. So the phone applies the same rule itself:
 * - hidden "format" characters go: the direction overrides (U+202A to U+202E, U+2066 to U+2069) that draw
 *   "invoice" + U+202E + "fdp.apk" as "invoicekpa.pdf", zero-width spaces and marks, the byte-order mark;
 * - control characters and every kind of space or line break become one plain space, runs of spaces become one;
 * - letters that show nothing (Hangul fillers, the braille blank) go;
 * - a joiner (U+200C, U+200D) stays only between two non-ASCII characters: Devanagari, Malayalam and other Indic
 *   scripts need it to spell a name, and emoji families are joined with it. Between Latin letters it shows nothing;
 * - tag characters stay only inside an emoji flag (after U+1F3F4).
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/NotifyN5Test.kt, ReceivedFileN5Test.kt).
 */
object VisibleText {

    private const val ZWNJ = 0x200C
    private const val ZWJ = 0x200D
    private const val BLACK_FLAG = 0x1F3F4
    private val TAGS = 0xE0020..0xE007F
    private val BLANK_LETTERS = setOf(0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800)
    private val SPACES = Regex(" {2,}")

    /** [value] cleaned as above; longer than [maxChars] characters (code points), it is cut and ends in "…". */
    fun clean(value: String, maxChars: Int = Int.MAX_VALUE): String {
        val cps = value.codePoints().toArray()
        val out = StringBuilder(value.length)
        var last = -1 // the last code point kept
        for (i in cps.indices) {
            val cp = cps[i]
            if (cp == ZWNJ || cp == ZWJ) {
                val next = if (i + 1 < cps.size) cps[i + 1] else -1
                if (last > 0x7F && next > 0x7F && !Character.isWhitespace(next)) { out.appendCodePoint(cp); last = cp }
                continue
            }
            if (cp in TAGS) {
                if (last == BLACK_FLAG || last in TAGS) { out.appendCodePoint(cp); last = cp }
                continue
            }
            if (cp in BLANK_LETTERS) continue
            val type = Character.getType(cp)
            if (type == Character.FORMAT.toInt() || type == Character.SURROGATE.toInt()) continue
            if (type == Character.CONTROL.toInt() || type == Character.SPACE_SEPARATOR.toInt() ||
                type == Character.LINE_SEPARATOR.toInt() || type == Character.PARAGRAPH_SEPARATOR.toInt()
            ) {
                out.append(' ')
                last = ' '.code
                continue
            }
            out.appendCodePoint(cp)
            last = cp
        }
        val text = out.toString().replace(SPACES, " ").trim()
        val count = text.codePointCount(0, text.length)
        if (maxChars < 1 || count <= maxChars) return text
        return text.substring(0, text.offsetByCodePoints(0, maxChars - 1)).trimEnd() + "…"
    }
}
