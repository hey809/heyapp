package co.peacehaven.hey.notify

/**
 * What the person tapped on a notification.
 *
 * 8.0: [HeyNotifications] had always put these extras on its intents ("open_chat", "answer_call", "decline_call",
 * "incoming_call") and nothing ever read them, so tapping a message notification opened the chat list and
 * "Answer" on a ringing call opened the app and left it ringing. MainActivity now turns the intent's extras into
 * a map and hands it here.
 *
 * Plain Kotlin (a map, not an Intent), so the routing is unit-tested (app/src/test/.../Bugs80Test.kt).
 */
sealed interface Tap {

    /** Open a conversation: a person ([group] false) or a group ([group] true). */
    data class OpenChat(val id: String, val group: Boolean) : Tap

    /** The "Answer" button on an incoming call. */
    data class Answer(val callId: String) : Tap

    /** The "Decline" button on an incoming call. */
    data class Decline(val callId: String) : Tap

    /** The body of an incoming-call notification (or its full-screen intent): just show the call. */
    data class ShowCall(val callId: String) : Tap

    companion object {
        const val OPEN_CHAT = "open_chat"
        const val OPEN_GROUP = "open_group"
        const val ANSWER_CALL = "answer_call"
        const val DECLINE_CALL = "decline_call"
        const val INCOMING_CALL = "incoming_call"

        /**
         * The one thing to do for these extras, or null for an ordinary launch. A call button wins over a chat:
         * it is the only thing the person can have pressed, whatever else the intent carries.
         */
        fun of(extras: Map<String, String?>): Tap? {
            fun value(key: String): String? = extras[key]?.trim()?.takeIf { it.isNotEmpty() }
            value(ANSWER_CALL)?.let { return Answer(it) }
            value(DECLINE_CALL)?.let { return Decline(it) }
            value(INCOMING_CALL)?.let { return ShowCall(it) }
            value(OPEN_CHAT)?.let { return OpenChat(it, group = value(OPEN_GROUP) != null) }
            return null
        }
    }
}
