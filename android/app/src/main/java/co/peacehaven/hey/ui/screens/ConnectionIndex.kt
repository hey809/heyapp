package co.peacehaven.hey.ui.screens

import java.text.Collator
import java.text.Normalizer
import java.util.Locale

/**
 * Day 4 (D3): the A to Z index behind My connections (MyConnections.kt). Pure Kotlin, so it is unit tested
 * (app/src/test/.../ConnectionIndexTest.kt) without a phone.
 *
 * - People are sorted by name the way a phone book sorts them (a Collator: case and accents don't change the order,
 *   so "émile" sits with the E's, not after the Z's).
 * - Each group is headed by the first letter of the name without its accent ("É" goes under "E"). A name in another
 *   script (Devanagari, Arabic…) is headed by its own first letter. A name that starts with a digit or a symbol goes
 *   under "#", which is always last, as in the phone's own contacts.
 */
object ConnectionIndex {
    const val OTHER = "#"

    /** The header a name is filed under: "A".."Z", another script's first letter, or [OTHER]. */
    fun letterOf(name: String): String {
        val first = name.trim().firstOrNull() ?: return OTHER
        if (!first.isLetter()) return OTHER
        val base = Normalizer.normalize(first.toString(), Normalizer.Form.NFD).firstOrNull { it.isLetter() } ?: first
        return base.uppercase(Locale.ROOT)
    }

    /** [items] in A to Z order, cut into lettered groups; [OTHER] last. */
    fun <T> sections(items: List<T>, name: (T) -> String, locale: Locale = Locale.getDefault()): List<Pair<String, List<T>>> {
        val collator = Collator.getInstance(locale).apply { strength = Collator.SECONDARY }
        val sorted = items.sortedWith { a, b ->
            val c = collator.compare(name(a).trim(), name(b).trim())
            if (c != 0) c else name(a).compareTo(name(b))
        }
        val groups = LinkedHashMap<String, MutableList<T>>()
        sorted.forEach { groups.getOrPut(letterOf(name(it))) { mutableListOf() }.add(it) }
        val letters = groups.keys.filter { it != OTHER }.sortedWith { a, b -> collator.compare(a, b) }
        return letters.map { it to groups.getValue(it).toList() } + (groups[OTHER]?.let { listOf(OTHER to it.toList()) } ?: emptyList())
    }

    /** Lower case without accents, for matching what was typed. */
    fun fold(s: String): String =
        Normalizer.normalize(s, Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "").lowercase(Locale.ROOT)

    /**
     * True when every word typed appears in the name, the @username or the work line. A leading "@" is ignored, so
     * "@meera" finds the username "meera". A blank query matches everyone.
     */
    fun matches(query: String, name: String, username: String?, role: String = ""): Boolean {
        val terms = fold(query).split(Regex("\\s+")).map { it.removePrefix("@") }.filter { it.isNotBlank() }
        if (terms.isEmpty()) return true
        val hay = fold(listOf(name, username.orEmpty(), role).joinToString(" "))
        return terms.all { it in hay }
    }

    /** "1 connection", "12 connections". */
    fun countText(n: Int): String = if (n == 1) "1 connection" else "$n connections"
}
