package co.peacehaven.hey

import co.peacehaven.hey.net.HeyAddress
import co.peacehaven.hey.net.HeyPrefs
import co.peacehaven.hey.notify.Tap
import co.peacehaven.hey.verify.ViewOnceChecks
import co.peacehaven.hey.verify.ViewOnceFlag
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 8.0: the bugs found while reading the app for the store, each pinned down here before it was fixed.
 * One test method per bug, named after it.
 */
class Bugs80Test {

    // ---- BUG 1: the screenshot row did not match the contract (or iOS) ----------------------------------
    //
    // VERIFY-CONTRACT.md §7.3 B names the two red rows word for word and says both apps must agree. Android said
    // "Screenshot detected — your photo was closed"; the contract and iOS say "Screenshot taken …". An unknown
    // reason from a newer server was also shown as a CAMERA detection, which claims something that didn't happen.

    @Test
    fun theSendersRedRowMatchesTheContract() {
        assertEquals("Camera detected — your photo was closed", ViewOnceFlag.CAMERA.senderRow)
        assertEquals("Screenshot taken — your photo was closed", ViewOnceFlag.SCREENSHOT.senderRow)
        // the 7.3 constant stays, as the camera row
        assertEquals(ViewOnceFlag.CAMERA.senderRow, ViewOnceChecks.SENDER_ROW)
    }

    @Test
    fun anUnknownReasonIsNotCalledACamera() {
        assertEquals("Camera detected — your photo was closed", ViewOnceFlag.senderRow("camera"))
        assertEquals("Screenshot taken — your photo was closed", ViewOnceFlag.senderRow("screenshot"))
        // no reason at all = a camera: the only thing older servers ever flagged
        assertEquals("Camera detected — your photo was closed", ViewOnceFlag.senderRow(null))
        assertEquals("Camera detected — your photo was closed", ViewOnceFlag.senderRow(""))
        // a reason this version doesn't know still says the photo closed — it does NOT invent a camera
        assertEquals("Your view-once photo was closed", ViewOnceFlag.senderRow("unchecked"))
    }

    @Test
    fun theChatListSaysWhyAPhotoWasDestroyed() {
        assertEquals("Camera detected on view-once photo", ViewOnceFlag.chatPreview("camera"))
        // BUG: a screenshot flag showed the ordinary "Photo · opened" preview, saying nothing
        assertEquals("Screenshot taken on view-once photo", ViewOnceFlag.chatPreview("screenshot"))
        assertEquals("View-once photo closed", ViewOnceFlag.chatPreview("unchecked"))
        // not flagged at all: the ordinary preview
        assertNull(ViewOnceFlag.chatPreview(null))
        assertNull(ViewOnceFlag.chatPreview(""))
    }

    // ---- BUG 2: state that survived a sign-out -----------------------------------------------------------
    //
    // signOut() cleared the account's lists but left the keys that belong to the ACCOUNT in SharedPreferences:
    // pinned chats, muted chats and what /clear had hidden. Sign out, sign in as somebody else on the same phone
    // (which is exactly what a store reviewer does with two test accounts) and the second account inherited them —
    // a chat cleared by the first person came up empty for the second.

    @Test
    fun signingOutClearsEverythingThatBelongsToTheAccount() {
        assertTrue("pinned" in HeyPrefs.ACCOUNT_KEYS)
        assertTrue("muted" in HeyPrefs.ACCOUNT_KEYS)
        assertTrue("cleared" in HeyPrefs.ACCOUNT_KEYS)
        assertTrue("token" in HeyPrefs.ACCOUNT_KEYS)
        assertTrue("me" in HeyPrefs.ACCOUNT_KEYS)
        assertTrue("verifyOffered" in HeyPrefs.ACCOUNT_KEYS)
        assertTrue("sosSeen" in HeyPrefs.ACCOUNT_KEYS)
    }

    @Test
    fun signingOutKeepsWhatBelongsToThePhone() {
        // The server address and the dial code are this PHONE's, not this account's: the next person to sign in on
        // the laptop's tunnel should not have to type the address again.
        assertTrue("server" in HeyPrefs.DEVICE_KEYS)
        assertTrue("cc" in HeyPrefs.DEVICE_KEYS)
        assertFalse("server" in HeyPrefs.ACCOUNT_KEYS)
        assertFalse("cc" in HeyPrefs.ACCOUNT_KEYS)
        // no key may be in both lists
        assertEquals(emptySet<String>(), HeyPrefs.ACCOUNT_KEYS.toSet() intersect HeyPrefs.DEVICE_KEYS.toSet())
    }

    @Test
    fun signingOutRemovesOnlyAccountKeys() {
        val stored = setOf("server", "cc", "token", "me", "pinned", "muted", "cleared", "blockScreenshots", "voiceMask")
        assertEquals(setOf("token", "me", "pinned", "muted", "cleared"), HeyPrefs.clearedOnSignOut(stored))
    }

    // ---- BUG 3: the address "https://" passed as a server address -------------------------------------------
    //
    // HeyAddress.clean("https://") returned "https://", which is not empty, so the welcome screen's
    // `if (cleanAddress(server).isEmpty())` guard let it through. The person then got a generic
    // "Can't reach the server" instead of being told to type the address.

    @Test
    fun aSchemeOnItsOwnIsNotAnAddress() {
        assertEquals("", HeyAddress.clean("https://"))
        assertEquals("", HeyAddress.clean("http://"))
        assertEquals("", HeyAddress.clean("https:///api"))
        assertEquals("", HeyAddress.clean("/"))
        assertEquals("", HeyAddress.clean("/legal/terms"))
        assertEquals("", HeyAddress.clean("   "))
        assertEquals("", HeyAddress.clean("://host"))
    }

    @Test
    fun realAddressesStillCleanUpTheSameWay() {
        assertEquals("https://quiet-lake-1234.trycloudflare.com", HeyAddress.clean("quiet-lake-1234.trycloudflare.com"))
        assertEquals("https://quiet-lake-1234.trycloudflare.com", HeyAddress.clean(" https://quiet-lake-1234.trycloudflare.com/api/health "))
        assertEquals("http://192.168.1.5:8000", HeyAddress.clean("192.168.1.5:8000"))
        assertEquals("http://localhost:8000", HeyAddress.clean("localhost:8000/"))
        assertEquals("https://hey.example.com:8443", HeyAddress.clean("https://hey.example.com:8443/legal/privacy?x=1"))
    }

    // ---- 8.0: the release build is https only -------------------------------------------------------------
    //
    // A store build permits no cleartext (res/xml/network_security_config.xml), so the Play listing's "Data is
    // encrypted in transit" is true of the transport too. A plain http:// address then cannot work — and must be
    // refused in words, up front, instead of failing later as an unexplained "can't reach the server".

    @Test
    fun aPlainHttpAddressIsRefusedWhenCleartextIsOff() {
        val lan = HeyAddress.clean("192.168.1.5:8000")
        assertEquals("http://192.168.1.5:8000", lan) // still what the person meant …
        assertEquals(
            "This build of Hey only connects over https. Use the https:// address shown on the laptop.",
            HeyAddress.cleartextProblem(lan, cleartextAllowed = false),
        )
        assertNull(HeyAddress.cleartextProblem(lan, cleartextAllowed = true)) // … and a debug build still allows it
    }

    @Test
    fun httpsAddressesAreNeverRefused() {
        val tunnel = HeyAddress.clean("quiet-lake-1234.trycloudflare.com")
        assertEquals("https://quiet-lake-1234.trycloudflare.com", tunnel)
        assertNull(HeyAddress.cleartextProblem(tunnel, cleartextAllowed = false))
        assertNull(HeyAddress.cleartextProblem(tunnel, cleartextAllowed = true))
        // localhost is still http (a laptop has no certificate), so it is refused the same way
        assertEquals("http://localhost:8000", HeyAddress.clean("localhost:8000"))
        assertTrue(HeyAddress.cleartextProblem(HeyAddress.clean("localhost:8000"), cleartextAllowed = false) != null)
        // nothing typed yet: the empty-address error says that, this one stays quiet
        assertNull(HeyAddress.cleartextProblem("", cleartextAllowed = false))
    }

    // ---- BUG 4: notification taps and the Answer / Decline buttons did nothing -------------------------------
    //
    // HeyNotifications put "open_chat" / "answer_call" / "decline_call" / "incoming_call" on the intents, and
    // MainActivity never read any of them. Tapping a message notification opened the chat list; "Answer" on a
    // ringing call opened the app and left it ringing.

    @Test
    fun aNotificationTapSaysWhatToOpen() {
        assertEquals(Tap.OpenChat("u1", group = false), Tap.of(mapOf("open_chat" to "u1")))
        assertEquals(Tap.OpenChat("g1", group = true), Tap.of(mapOf("open_chat" to "g1", "open_group" to "1")))
        assertEquals(Tap.Answer("c1"), Tap.of(mapOf("answer_call" to "c1")))
        assertEquals(Tap.Decline("c1"), Tap.of(mapOf("decline_call" to "c1")))
        assertEquals(Tap.ShowCall("c1"), Tap.of(mapOf("incoming_call" to "c1")))
        // an ordinary launch carries nothing
        assertNull(Tap.of(emptyMap()))
        assertNull(Tap.of(mapOf("open_chat" to "")))
        // the call buttons win over a chat (they are the only thing the person tapped)
        assertEquals(Tap.Answer("c1"), Tap.of(mapOf("open_chat" to "u1", "answer_call" to "c1")))
    }
}
