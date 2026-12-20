package co.peacehaven.hey

import co.peacehaven.hey.net.Clock24
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalTime
import java.util.Locale

class Clock24Test {
    private val before = Clock24.enabled
    private val beforeLocale = Locale.getDefault()

    @After fun restore() { Clock24.enabled = before; Locale.setDefault(beforeLocale) }

    @Test fun twentyFourHourPhoneShowsTwentyFourHourTime() {
        Clock24.enabled = true
        assertEquals("15:52", Clock24.format(LocalTime.of(15, 52)))
        assertEquals("09:05", Clock24.format(LocalTime.of(9, 5)))
    }

    @Test fun twelveHourPhoneShowsTwelveHourTime() {
        Locale.setDefault(Locale.US)
        Clock24.enabled = false
        assertEquals("3:52 PM", Clock24.format(LocalTime.of(15, 52)))
        assertEquals("9:05 AM", Clock24.format(LocalTime.of(9, 5)))
    }
}
