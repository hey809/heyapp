package co.peacehaven.hey.net

/**
 * Night 2 — whether the person is looking at a chat right now: what decides that its new messages are READ (a read
 * receipt to the sender, the unread count cleared) and that they need no notification.
 *
 * It used to be "the chat is open somewhere" (HeyViewModel.openChatId), which stays true while the chat sits under
 * the PIN screen, under another screen, or with Hey in the background during a call. Coming back to a locked Hey
 * then sent read receipts for the open chat's new messages while the PIN screen was all that was showing.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/ReadWhileLockedTest.kt, in run-unit.sh).
 */
object ChatVisibility {
    /**
     * [onTop]: the chat is the top screen. [inForeground]: Hey is on screen. [appOpen]: not locked, no PIN to choose,
     * past sign-up (HeyViewModel.appOpen).
     */
    fun showing(onTop: Boolean, inForeground: Boolean, appOpen: Boolean): Boolean = onTop && inForeground && appOpen
}
