package co.peacehaven.hey

import co.peacehaven.hey.net.Dob
import co.peacehaven.hey.net.IdAction
import co.peacehaven.hey.net.IdResult
import co.peacehaven.hey.net.Me
import co.peacehaven.hey.net.MePatch
import co.peacehaven.hey.net.VerifyStatus
import co.peacehaven.hey.net.idActions
import co.peacehaven.hey.net.needsDob
import java.time.LocalDate
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 7.1 (prod/VERIFY-CONTRACT.md): date of birth rules, the new JSON fields, and the buttons on a failed ID result. */
class VerifyRulesTest {

    private val json = Json { ignoreUnknownKeys = true; explicitNulls = false; coerceInputValues = true; encodeDefaults = true }
    private val today: LocalDate = LocalDate.of(2026, 12, 3)

    @Test
    fun dobIsSentAsIsoAndShownShort() {
        assertEquals("2005-06-15", Dob.wire(LocalDate.of(2005, 6, 15)))
        assertEquals("15 Jun 2005", Dob.display(LocalDate.of(2005, 6, 15)))
        assertEquals("9 Jan 1987", Dob.displayOf("1987-01-09"))
        assertEquals("", Dob.displayOf(null))
        assertNull(Dob.parse("15/06/2005"))
        assertNull(Dob.parse("2005-02-30"))
    }

    @Test
    fun dobMustBeSetNotInTheFutureAndThirteen() {
        assertEquals("Add your date of birth", Dob.problem(null, today))
        assertEquals("Date of birth can't be in the future", Dob.problem(today.plusDays(1), today))
        assertEquals("You must be at least 13 to use Hey", Dob.problem(LocalDate.of(2013, 12, 4), today))
        assertEquals("You must be at least 13 to use Hey", Dob.problem(today, today))
        assertNull(Dob.problem(LocalDate.of(2013, 12, 3), today)) // 13th birthday
        assertNull(Dob.problem(LocalDate.of(1900, 1, 1), today))
    }

    @Test
    fun datePickerDays() {
        val d = LocalDate.of(2005, 6, 15)
        assertEquals(1118793600000L, Dob.toPickerMillis(d))
        assertEquals(d, Dob.fromPickerMillis(1118793600000L))
        assertEquals(LocalDate.of(1900, 1, 1), Dob.fromPickerMillis(Dob.toPickerMillis(LocalDate.of(1900, 1, 1))))
        assertEquals(LocalDate.of(2008, 12, 3), Dob.defaultPick(today))
        assertTrue(Dob.pickable(Dob.toPickerMillis(today), today))
        assertFalse(Dob.pickable(Dob.toPickerMillis(today.plusDays(1)), today))
    }

    @Test
    fun newFieldsDecode() {
        assertEquals("2005-06-15", json.decodeFromString<Me>("""{"id":"u1","phone":"+911","dob":"2005-06-15"}""").dob)
        assertNull(json.decodeFromString<Me>("""{"id":"u1","phone":"+911"}""").dob)
        assertEquals("""{"dob":"2005-06-15"}""", json.encodeToString(MePatch(dob = "2005-06-15")))
        assertEquals(false, json.decodeFromString<VerifyStatus>("""{"consented":true,"dob_set":false}""").dobSet)
        assertNull(json.decodeFromString<VerifyStatus>("""{"consented":true}""").dobSet)
        val r = json.decodeFromString<IdResult>("""{"status":"failed","reason":"Date of birth doesn't match your profile","dob_match":{"result":"mismatch"}}""")
        assertEquals("mismatch", r.dobMatch?.result)
        assertEquals(listOf(IdAction.EDIT_DOB, IdAction.RETAKE), idActions(r.reason, r.dobMatch?.result))
    }

    @Test
    fun askForDobBeforeTheIdCheck() {
        assertTrue(Dob.missing(null, false))
        assertFalse(Dob.missing("2005-06-15", false))
        assertFalse(Dob.missing(null, true))
        assertFalse(Dob.missing(null, null)) // older server: its 409 decides
        assertTrue(needsDob(409, "Add your date of birth first"))
        assertFalse(needsDob(409, "This session has moved on"))
        assertFalse(needsDob(422, "Add your date of birth first"))
    }

    @Test
    fun reasonDecidesTheButtons() {
        assertEquals(listOf(IdAction.EDIT_DOB, IdAction.RETAKE), idActions("Date of birth doesn't match your profile"))
        assertEquals(listOf(IdAction.DIFFERENT_ID), idActions("This ID is already linked to another account"))
        assertEquals(listOf(IdAction.EDIT_NAME, IdAction.RETAKE), idActions("Name doesn't match your profile"))
        assertEquals(listOf(IdAction.RETAKE), idActions("This ID has expired"))
        assertEquals(listOf(IdAction.RETAKE), idActions(null))
        assertEquals(listOf("Edit date of birth", "Edit name", "Retake", "Use a different ID"), IdAction.entries.map { it.label })
    }
}
