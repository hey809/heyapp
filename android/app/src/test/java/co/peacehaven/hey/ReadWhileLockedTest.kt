package co.peacehaven.hey

import co.peacehaven.hey.net.ChatVisibility
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 2 — when a chat counts as READ (net/Visibility.kt).
 *
 * The bug: "is this chat open?" was `openChatId`, which stays set while the chat is anywhere in the navigation stack —
 * under the PIN screen after Hey locked itself, under a profile or the view-once viewer, or with Hey in the background
 * during a call. Coming back to a locked Hey reloaded the open chat and sent a read receipt for every new message to
 * the sender while the person was still looking at the PIN screen (and might never unlock: someone else may be
 * holding the phone). New messages in that chat also raised no notification and no unread count.
 */
class ReadWhileLockedTest {

    @Test
    fun `a chat is read only when it is the screen on top, Hey is in the foreground, and the app is unlocked`() {
        assertTrue(ChatVisibility.showing(onTop = true, inForeground = true, appOpen = true))
    }

    @Test
    fun `not behind the PIN screen`() {
        assertFalse(ChatVisibility.showing(onTop = true, inForeground = true, appOpen = false))
    }

    @Test
    fun `not with Hey in the background - a call keeps the live connection open there`() {
        assertFalse(ChatVisibility.showing(onTop = true, inForeground = false, appOpen = true))
    }

    @Test
    fun `not when another screen is on top of it - a profile, the line page, a view-once photo`() {
        assertFalse(ChatVisibility.showing(onTop = false, inForeground = true, appOpen = true))
    }
}
