package co.peacehaven.hey

import co.peacehaven.hey.notify.Push
import co.peacehaven.hey.notify.PushAction
import co.peacehaven.hey.notify.PushConfig
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 8.0 wave 3 — Android push (notify/Push.kt): whether push is on in this build, and what each FCM data message does.
 * Payloads are server/app/fcm.py's, field for field. Everything here is plain Kotlin; the Firebase and notification
 * calls that act on it live in notify/HeyPush.kt and notify/HeyMessagingService.kt.
 */
class PushTest {

    private val project = "hey-prod"
    private val app = "1:123456789012:android:0a1b2c3d4e5f6789"
    private val key = "AIzaSyFAKE-not-a-real-key-000000000000"
    private val sender = "123456789012"

    // ---- is push on in this build? ------------------------------------------------------------------------------

    @Test
    fun `no values at all means push is simply off, with nothing to report`() {
        assertEquals(PushConfig.Status.Off, PushConfig.status("", "", "", ""))
        assertEquals(PushConfig.Status.Off, PushConfig.status(" ", "\t", "", " "))
    }

    @Test
    fun `all four good values turn push on`() {
        val s = PushConfig.status(project, app, key, sender)
        assertTrue(s is PushConfig.Status.On)
        val c = (s as PushConfig.Status.On).config
        assertEquals(project, c.projectId); assertEquals(app, c.appId); assertEquals(key, c.apiKey); assertEquals(sender, c.senderId)
    }

    @Test
    fun `values are trimmed`() {
        val s = PushConfig.status(" $project ", " $app", "$key ", " $sender ")
        assertEquals(project, (s as PushConfig.Status.On).config.projectId)
    }

    @Test
    fun `some values but not all is a setup mistake that names what is missing`() {
        val s = PushConfig.status(project, app, "", sender)
        assertTrue(s is PushConfig.Status.Invalid)
        assertTrue((s as PushConfig.Status.Invalid).reason.contains("hey.firebase.apiKey"))
    }

    @Test
    fun `an iOS or web app id is refused — it must be the Android app's`() {
        val s = PushConfig.status(project, "1:123456789012:ios:0a1b2c3d4e5f6789", key, sender)
        assertTrue(s is PushConfig.Status.Invalid)
        assertTrue((s as PushConfig.Status.Invalid).reason.contains("hey.firebase.appId"))
    }

    @Test
    fun `a sender id that is not a number is refused`() {
        assertTrue(PushConfig.status(project, app, key, "my-sender") is PushConfig.Status.Invalid)
    }

    @Test
    fun `the sender id must be the one inside the app id`() {
        val s = PushConfig.status(project, app, key, "999999999999")
        assertTrue(s is PushConfig.Status.Invalid)
        assertTrue((s as PushConfig.Status.Invalid).reason.contains("hey.firebase.senderId"))
    }

    // ---- what each push does --------------------------------------------------------------------------------------

    @Test
    fun `a message push becomes the content-free message notification`() {
        val a = Push.decide(mapOf("type" to "message", "title" to "Hey", "body" to "New message", "thread_id" to "t1", "badge" to "3"))
        assertEquals(PushAction.ShowMessage(threadId = "t1"), a)
    }

    @Test
    fun `a message push without a thread id still notifies`() {
        assertEquals(PushAction.ShowMessage(threadId = null), Push.decide(mapOf("type" to "message")))
    }

    @Test
    fun `nothing the server puts in title or body is ever shown`() {
        // The server sends "Hey" / "New message" today; a hostile one could send anything. The action carries neither.
        val a = Push.decide(mapOf("type" to "message", "title" to "Bob", "body" to "the secret text", "thread_id" to "t1"))
        assertEquals(PushAction.ShowMessage(threadId = "t1"), a)
        assertFalse(a.toString().contains("secret"))
        assertFalse(a.toString().contains("Bob"))
    }

    @Test
    fun `a call push rings, with the caller's name and the kind`() {
        assertEquals(
            PushAction.IncomingCall(callId = "c1", callerName = "Asha", video = true),
            Push.decide(mapOf("type" to "call", "call_id" to "c1", "from" to "u9", "name" to "Asha", "kind" to "video")),
        )
        assertEquals(
            PushAction.IncomingCall(callId = "c2", callerName = "Asha", video = false),
            Push.decide(mapOf("type" to "call", "call_id" to "c2", "name" to "Asha", "kind" to "audio")),
        )
    }

    @Test
    fun `a call push with no name still rings, as the WebSocket path does`() {
        assertEquals(PushAction.IncomingCall("c1", "Hey call", false), Push.decide(mapOf("type" to "call", "call_id" to "c1", "name" to " ")))
    }

    @Test
    fun `a call push with no call id is ignored — there would be nothing to answer`() {
        assertTrue(Push.decide(mapOf("type" to "call", "name" to "Asha")) is PushAction.Ignore)
    }

    @Test
    fun `call_end dismisses that call`() {
        assertEquals(PushAction.EndCall("c1"), Push.decide(mapOf("type" to "call_end", "call_id" to "c1")))
        assertTrue(Push.decide(mapOf("type" to "call_end")) is PushAction.Ignore)
    }

    @Test
    fun `unknown or missing types are ignored`() {
        assertTrue(Push.decide(mapOf("type" to "surprise")) is PushAction.Ignore)
        assertTrue(Push.decide(emptyMap()) is PushAction.Ignore)
    }

    @Test
    fun `a call_end only takes down the call it is about`() {
        assertTrue(Push.shouldDismiss(ringing = "c1", ended = "c1"))
        assertFalse(Push.shouldDismiss(ringing = "c2", ended = "c1")) // a newer call is ringing: leave it
        assertTrue(Push.shouldDismiss(ringing = null, ended = "c1"))  // process restarted, nothing known: take it down
    }
}
