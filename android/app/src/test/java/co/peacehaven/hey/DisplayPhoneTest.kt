package co.peacehaven.hey

import co.peacehaven.hey.ui.displayPhone
import org.junit.Assert.assertEquals
import org.junit.Test

/** Wave 3: my number on My profile, code set apart — the iPhone's `displayPhone` rule (ui/DisplayPhone.kt). */
class DisplayPhoneTest {
    private val list = listOf("+91", "+1", "+44", "+971", "+7", "+358")

    @Test fun `india is grouped five and five`() {
        assertEquals("+91 90000 00002", displayPhone("+919000000002", list))
    }

    @Test fun `other countries keep their digits together after the code`() {
        assertEquals("+1 2025550123", displayPhone("+12025550123", list))
        assertEquals("+44 7700900123", displayPhone("+447700900123", list))
        assertEquals("+971 501234567", displayPhone("+971501234567", list))
    }

    @Test fun `the longest code that fits wins`() {
        // "+358…" must not be split as "+3 58…" or "+35 8…" — and +7 must not grab a +71… number it doesn't start.
        assertEquals("+358 401234567", displayPhone("+358401234567", list))
        assertEquals("+7 9161234567", displayPhone("+79161234567", list))
    }

    @Test fun `an Indian number of another length is not grouped`() {
        assertEquals("+91 900000000", displayPhone("+91900000000", list))
    }

    @Test fun `dial codes are read leniently`() {
        assertEquals("+91 90000 00002", displayPhone("+919000000002", listOf("91")))
        assertEquals("+1 2025550123", displayPhone("+12025550123", listOf("+1 ")))
    }

    @Test fun `unchanged when there is nothing to go on`() {
        assertEquals("+919000000002", displayPhone("+919000000002", emptyList()))        // no list yet
        assertEquals("+869000000002", displayPhone("+869000000002", list))                // no code matches
        assertEquals("919000000002", displayPhone("919000000002", list))                  // no "+"
        assertEquals("+91 9000000002", displayPhone("+91 9000000002", list))              // not all digits
        assertEquals("+91", displayPhone("+91", list))                                    // nothing after the code
        assertEquals("+", displayPhone("+", list))
        assertEquals("", displayPhone("", list))
    }
}
