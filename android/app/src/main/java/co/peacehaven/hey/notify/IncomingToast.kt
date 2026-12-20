package co.peacehaven.hey.notify

/**
 * Night 2 — the in-app pop-up for new messages while Hey is open (HeyViewModel.notifyIncoming).
 *
 * It said only "New message", in the middle of whatever screen was open (the emulator walk caught it over the People
 * tab), and it also popped up over the chat list, whose row had already changed in front of the person.
 * - It says who it is from — "New message from Meera", "New message in Family", "3 new messages from Meera" — when
 *   the person's notification setting allows names (Settings → Notifications: "Show sender"). With the default
 *   ("Hide everything") it stays "New message": that setting is a promise not to put names on the screen.
 * - It is not shown while the list that holds that chat is on screen: the chat list for a person, the groups list
 *   for a group.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/IncomingToastTest.kt, in run-unit.sh).
 */
object IncomingToast {

    /** [count] messages in this burst; [name]: the one person's first name or the one group's name, null when mixed. */
    fun text(count: Int, name: String?, isGroup: Boolean, showNames: Boolean): String {
        val what = if (count <= 1) "New message" else "$count new messages"
        if (!showNames || name.isNullOrBlank()) return what
        return if (isGroup) "$what in $name" else "$what from $name"
    }

    /** Shown unless the list that holds this chat is what is on screen ([listShowing]). */
    fun shown(listShowing: Boolean): Boolean = !listShowing
}
