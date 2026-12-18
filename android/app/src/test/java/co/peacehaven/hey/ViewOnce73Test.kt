package co.peacehaven.hey

import co.peacehaven.hey.net.AuthIntent
import co.peacehaven.hey.net.DocType
import co.peacehaven.hey.net.FlagIn
import co.peacehaven.hey.net.IdAction
import co.peacehaven.hey.net.IdResult
import co.peacehaven.hey.net.RecoverIn
import co.peacehaven.hey.net.Recovery
import co.peacehaven.hey.net.StartIn
import co.peacehaven.hey.net.authOffer
import co.peacehaven.hey.net.idActions
import co.peacehaven.hey.net.idHint
import co.peacehaven.hey.net.needsDifferentId
import co.peacehaven.hey.verify.FaceBox
import co.peacehaven.hey.verify.FrameMath
import co.peacehaven.hey.verify.Luma
import co.peacehaven.hey.verify.ViewOnceBlock
import co.peacehaven.hey.verify.ViewOnceChecks
import co.peacehaven.hey.verify.ViewOnceFail
import co.peacehaven.hey.verify.ViewOnceGate
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 7.3 (prod/VERIFY-CONTRACT.md §7.3): the strict view-once gate (A), the flag reason (B), the ID rules without
 * PAN (C), identity recovery (D) and the Log in / Create account split (F).
 */
class ViewOnce73Test {

    private val json = Json { ignoreUnknownKeys = true; explicitNulls = false; coerceInputValues = true; encodeDefaults = true }

    private val LIT = 120.0
    private val DIM = 20.0
    private val middle = FaceBox(160f, 160f, 120f, 150f)
    private val tiny = FaceBox(160f, 160f, 20f, 20f)

    private fun plane(w: Int, h: Int, value: Int): Luma =
        Luma(ByteArray(w * h) { value.toByte() }, w, h, w)

    // ---- A1. darkness: the Y plane only, never the model ----

    @Test
    fun darknessComesFromTheYPlaneAlone() {
        assertEquals(55.0, ViewOnceChecks.DARK_LUMA, 0.0)
        assertTrue(ViewOnceChecks.tooDark(54.9))
        assertFalse(ViewOnceChecks.tooDark(55.0))
        assertTrue(ViewOnceChecks.tooDark(FrameMath.meanLuma(plane(320, 240, 20))))
        assertFalse(ViewOnceChecks.tooDark(FrameMath.meanLuma(plane(320, 240, 120))))
    }

    @Test
    fun aDarkFrameNeverReachesTheModel() {
        assertFalse(ViewOnceGate().darkFrame(DIM).runModel)
        assertTrue(ViewOnceGate().darkFrame(LIT).runModel)
        // passing the darkness check is not on its own a reason to draw the photo
        assertFalse(ViewOnceGate().darkFrame(LIT).show)
    }

    // ---- A2. face >= 80% visible, from the detector's box ----

    @Test
    fun aFaceMustBeFoundBigEnoughAndBarelyClipped() {
        assertEquals(0.18f, ViewOnceChecks.FACE_MIN_HEIGHT, 0f)
        assertEquals(0.20f, ViewOnceChecks.FACE_MAX_CLIPPED, 0f)
        assertEquals(2, ViewOnceChecks.BAD_FRAMES)
        assertTrue(ViewOnceChecks.faceVisible(middle, 320, 320))
        assertFalse(ViewOnceChecks.faceVisible(null, 320, 320))
        // (c) height at least 18% of the frame
        assertTrue(ViewOnceChecks.faceVisible(FaceBox(160f, 160f, 50f, 57.6f), 320, 320))
        assertFalse(ViewOnceChecks.faceVisible(FaceBox(160f, 160f, 50f, 57.5f), 320, 320))
        // (b) at most 20% of the area clipped
        assertEquals(0.0, ViewOnceChecks.clippedFraction(FaceBox(160f, 160f, 100f, 100f), 320, 320), 1e-9)
        assertEquals(0.5, ViewOnceChecks.clippedFraction(FaceBox(0f, 160f, 100f, 100f), 320, 320), 1e-6)
        assertEquals(0.64, ViewOnceChecks.clippedFraction(FaceBox(10f, 10f, 100f, 100f), 320, 320), 1e-6)
        assertTrue(ViewOnceChecks.faceVisible(FaceBox(290f, 160f, 100f, 100f), 320, 320))
        assertFalse(ViewOnceChecks.faceVisible(FaceBox(291f, 160f, 100f, 100f), 320, 320))
        assertFalse(ViewOnceChecks.faceVisible(FaceBox(160f, 318f, 100f, 100f), 320, 320))
        // the box phone_detector.onnx really returns for a portrait (measured, confidence 0.76)
        assertTrue(ViewOnceChecks.faceVisible(FaceBox(146.5f, 163f, 137.4f, 185.7f), 320, 320))
    }

    // ---- A3. the debounce and the messages ----

    @Test
    fun allThreePassingDrawsThePhoto() {
        val g = ViewOnceGate()
        assertTrue(g.darkFrame(LIT).runModel)
        val v = g.modelFrame(phoneSeen = false, face = middle)
        assertTrue(v.show)
        assertFalse(v.close)
        assertNull(v.fail)
    }

    @Test
    fun darknessNeedsTwoBadFramesInARow() {
        val g = ViewOnceGate()
        val first = g.darkFrame(DIM)
        assertFalse(first.show)
        assertFalse(first.close)
        assertEquals(ViewOnceFail.DARK, first.fail)
        assertTrue(g.darkFrame(DIM).close)
        assertEquals("Move somewhere brighter to view this", ViewOnceFail.DARK.message)
    }

    @Test
    fun aPassingFrameMustNotLetItClose() {
        val g = ViewOnceGate()
        g.darkFrame(DIM)
        g.darkFrame(LIT)
        assertFalse(g.darkFrame(DIM).close)
    }

    @Test
    fun theFaceNeedsTwoBadFramesTooAndHasItsOwnCount() {
        val g = ViewOnceGate()
        g.darkFrame(LIT)
        val first = g.modelFrame(false, tiny)
        assertFalse(first.show)
        assertFalse(first.close)
        assertEquals(ViewOnceFail.FACE, first.fail)
        assertEquals("Show your face to view this", ViewOnceFail.FACE.message)
        g.darkFrame(LIT)
        assertTrue(g.modelFrame(false, null).close)

        val g2 = ViewOnceGate()
        g2.darkFrame(LIT); g2.modelFrame(false, null)
        g2.darkFrame(LIT); g2.modelFrame(false, middle)
        g2.darkFrame(LIT)
        assertFalse(g2.modelFrame(false, null).close)
    }

    @Test
    fun aCameraClosesOnTheFirstFrame() {
        val g = ViewOnceGate()
        g.darkFrame(LIT)
        val v = g.modelFrame(phoneSeen = true, face = middle)
        assertTrue(v.close)
        assertFalse(v.show)
        assertEquals(ViewOnceFail.CAMERA, v.fail)
        // and it is answered even when the face has gone as well
        val g2 = ViewOnceGate()
        g2.darkFrame(LIT)
        assertEquals(ViewOnceFail.CAMERA, g2.modelFrame(true, null).fail)
    }

    @Test
    fun onlyACameraIsEverReportedToTheSender() {
        assertEquals("camera", ViewOnceFail.CAMERA.flagReason)
        assertNull(ViewOnceFail.DARK.flagReason)
        assertNull(ViewOnceFail.FACE.flagReason)
    }

    @Test
    fun feedRunsBothStepsAndResetClearsTheCounts() {
        assertEquals(ViewOnceFail.DARK, ViewOnceGate().feed(DIM, false, middle).fail)
        assertTrue(ViewOnceGate().feed(LIT, false, middle).show)
        assertTrue(ViewOnceGate().feed(LIT, true, middle).close)
        val g = ViewOnceGate()
        g.darkFrame(DIM)
        g.reset()
        assertFalse(g.darkFrame(DIM).close)
    }

    // ---- A4. no switch can skip the checks, and a phone that can't check never opens the photo ----

    @Test
    fun thePhotoShowsOnlyWhenEveryConditionHolds() {
        // mayShow() takes no "skip" of any kind: the sender chose view once, so the recipient has no way off.
        assertTrue(ViewOnceChecks.mayShow(null, passing = true, photoReady = true, inForeground = true))
        assertFalse(ViewOnceChecks.mayShow(null, passing = false, photoReady = true, inForeground = true))
        assertFalse(ViewOnceChecks.mayShow(null, passing = true, photoReady = false, inForeground = true))
        assertFalse(ViewOnceChecks.mayShow(null, passing = true, photoReady = true, inForeground = false))
        for (b in ViewOnceBlock.entries) {
            assertFalse(ViewOnceChecks.mayShow(b, passing = true, photoReady = true, inForeground = true))
        }
    }

    @Test
    fun aPhoneThatCannotCheckTellsTheSenderNothingAndLeavesItUnopened() {
        for (b in ViewOnceBlock.entries) {
            assertNull(b.flagReason)      // not a camera detection
            assertFalse(b.marksOpened)    // still openable on a phone that works — no denying delivery
            assertTrue(b.title.isNotBlank())
            assertTrue(b.message.isNotBlank())
        }
        assertTrue(ViewOnceBlock.NO_MODEL.message.contains("this phone"))
    }

    @Test
    fun whyThisPhoneCannotCheck() {
        assertNull(ViewOnceChecks.blockedBy(granted = true, cameraFailed = false, modelMissing = false))
        assertEquals(ViewOnceBlock.NO_PERMISSION, ViewOnceChecks.blockedBy(granted = false, cameraFailed = false, modelMissing = false))
        assertEquals(ViewOnceBlock.NO_CAMERA, ViewOnceChecks.blockedBy(granted = true, cameraFailed = true, modelMissing = false))
        assertEquals(ViewOnceBlock.NO_MODEL, ViewOnceChecks.blockedBy(granted = true, cameraFailed = false, modelMissing = true))
        // permission first: it is the one the viewer can actually fix
        assertEquals(ViewOnceBlock.NO_PERMISSION, ViewOnceChecks.blockedBy(granted = false, cameraFailed = true, modelMissing = true))
    }

    // ---- B. the sender's red row and the flag reason ----

    @Test
    fun theSenderIsToldInRed() {
        assertEquals("Camera detected — your photo was closed", ViewOnceChecks.SENDER_ROW)
        assertEquals("""{"reason":"camera"}""", json.encodeToString(FlagIn()))
        assertEquals("""{"reason":"screenshot"}""", json.encodeToString(FlagIn("screenshot")))
    }

    // ---- C. no PAN; an unreadable date of birth is a retake ----

    @Test
    fun panIsGone() {
        assertNull(DocType.of("pan"))
        assertTrue(DocType.entries.none { it.wire == "pan" })
        assertEquals(listOf("aadhaar", "passport", "national_id", "driving_licence", "auto"), DocType.entries.map { it.wire })
    }

    @Test
    fun anUnreadableDateOfBirthIsARetakeNotAnEdit() {
        val unread = "We couldn't read the date of birth on this ID. Take a sharper photo of the whole card."
        assertEquals(listOf(IdAction.RETAKE), idActions(unread))
        assertEquals(listOf(IdAction.RETAKE), idActions(unread, dobMatch = "unknown"))
        assertTrue(idHint(idActions(unread), unread).contains("whole card"))
        // a real mismatch is still an edit
        assertEquals(listOf(IdAction.EDIT_DOB, IdAction.RETAKE), idActions("Date of birth doesn't match your profile"))
    }

    @Test
    fun anIdTypeHeyDoesNotTake() {
        assertEquals(listOf(IdAction.DIFFERENT_ID), idActions("This ID isn't accepted"))
        assertTrue(idHint(idActions("This ID isn't accepted"), "This ID isn't accepted").contains("date of birth"))
        // the same answer as a 422 error rather than a result: retrying the same photo is a dead end
        assertTrue(needsDifferentId(422, "This ID isn't accepted"))
        assertTrue(needsDifferentId(422, "This ID is not accepted"))
        assertFalse(needsDifferentId(422, "Enter a valid photo"))
        assertFalse(needsDifferentId(409, "This ID isn't accepted"))
        assertFalse(needsDifferentId(422, null))
    }

    // ---- D. identity recovery ----

    @Test
    fun theRecoveryOfferDecodes() {
        val r = json.decodeFromString<IdResult>(
            """{"status":"recover","reason":"You already have a Hey account on +91••••1234.",""" +
                """"recover":{"masked_phone":"+91••••1234","created_at":"2026-03-04T09:12:00Z","token":"rt_abc123"}}""",
        )
        assertEquals("recover", r.status)
        assertEquals("+91••••1234", r.recover?.maskedPhone)
        assertEquals("rt_abc123", r.recover?.token)
        assertEquals("rt_abc123", Recovery.of(r)?.token)
    }

    @Test
    fun aRecoveryScreenIsNeverShownOnAGuess() {
        assertNull(Recovery.of(null))
        assertNull(Recovery.of(json.decodeFromString<IdResult>("""{"status":"failed","reason":"This ID is already linked to another account."}""")))
        assertNull(Recovery.of(json.decodeFromString<IdResult>("""{"status":"recover"}""")))
        assertNull(Recovery.of(json.decodeFromString<IdResult>("""{"status":"recover","recover":{"masked_phone":"+91x","token":""}}""")))
    }

    @Test
    fun deleteHasToBeTyped() {
        assertTrue(Recovery.confirmed("DELETE"))
        assertTrue(Recovery.confirmed(" DELETE "))
        assertFalse(Recovery.confirmed("delete"))
        assertFalse(Recovery.confirmed("Delete"))
        assertFalse(Recovery.confirmed("DELET"))
        assertFalse(Recovery.confirmed("DELETE!"))
        assertFalse(Recovery.confirmed(""))
        assertFalse(Recovery.confirmed(null))
        assertEquals("""{"token":"rt_abc123","confirm":"DELETE"}""", json.encodeToString(RecoverIn("rt_abc123")))
    }

    @Test
    fun theScreenSaysWhatTheOldAccountLoses() {
        assertTrue(Recovery.DELETES.size >= 4)
        assertTrue(Recovery.DELETES.any { it.contains("chat", ignoreCase = true) })
        assertTrue(Recovery.DELETES.any { it.contains("group", ignoreCase = true) })
        assertTrue(Recovery.whenMade("2026-03-04T09:12:00Z").isNotBlank())
        assertEquals("", Recovery.whenMade(null))
        assertEquals("", Recovery.whenMade("junk"))
    }

    // ---- F. Log in / Create account ----

    @Test
    fun theIntentGoesOnTheWireOnlyWhenThereIsOne() {
        assertEquals("login", AuthIntent.LOGIN.wire)
        assertEquals("signup", AuthIntent.SIGNUP.wire)
        assertEquals("""{"phone":"+919000000000"}""", json.encodeToString(StartIn("+919000000000")))
        assertEquals("""{"phone":"+919000000000","intent":"login"}""", json.encodeToString(StartIn("+919000000000", "login")))
        assertEquals("""{"phone":"+919000000000","intent":"signup"}""", json.encodeToString(StartIn("+919000000000", "signup")))
    }

    @Test
    fun theTwoNewErrorsOfferTheOtherWay() {
        val noAccount = authOffer(404, "No Hey account on this number. Create one instead.", AuthIntent.LOGIN)
        assertEquals(AuthIntent.SIGNUP, noAccount?.switchTo)
        assertEquals("Create account", noAccount?.label)
        assertEquals("No Hey account on this number. Create one instead.", noAccount?.message)

        val already = authOffer(409, "This number already has a Hey account. Log in instead.", AuthIntent.SIGNUP)
        assertEquals(AuthIntent.LOGIN, already?.switchTo)
        assertEquals("Log in", already?.label)

        // a server that sends no words of its own: a 409 can only mean one thing, so it still says it plainly
        assertEquals("This number already has a Hey account. Log in instead.", authOffer(409, null, AuthIntent.SIGNUP)?.message)
    }

    @Test
    fun aWrongServerAddressIsNotAMissingAccount() {
        // A 404 is also what a wrong address looks like, so only a 404 whose detail really says "no account"
        // may become the Create account offer. Everything else keeps the wrong-server wording.
        assertNull(authOffer(404, null, AuthIntent.LOGIN))
        assertNull(authOffer(404, "", AuthIntent.LOGIN))
        assertNull(authOffer(404, "The server address is reachable but it isn't a Hey server.", AuthIntent.LOGIN))
        assertNull(authOffer(404, "Not Found", AuthIntent.LOGIN))
        assertEquals(AuthIntent.SIGNUP, authOffer(404, "no hey account on this number", AuthIntent.LOGIN)?.switchTo)
        assertEquals(AuthIntent.SIGNUP, authOffer(404, "This number is not registered. Create an account instead.", AuthIntent.LOGIN)?.switchTo)
    }

    @Test
    fun theReplyNeverLeaksWhetherANumberIsRegistered() {
        assertNull(authOffer(404, "x", AuthIntent.SIGNUP))
        assertNull(authOffer(409, "x", AuthIntent.LOGIN))
        assertNull(authOffer(404, "x", null))
        assertNull(authOffer(409, "x", null))
        assertNull(authOffer(429, "Too many attempts. Try again later.", AuthIntent.LOGIN))
        assertNull(authOffer(422, "x", AuthIntent.SIGNUP))
    }
}
