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
         * Night 3 (SEC3): the extra that proves an intent came from one of Hey's OWN notifications. MainActivity is
         * exported (it is the launcher), so any app on the phone could start it with `open_chat` / `decline_call`
         * extras: decline a ringing call by id, or push a chat with any user id over whatever the person was doing.
         * Each notification's intent now carries this install's random secret (notify/HeyNotifications.kt `tapSecret`),
         * held in Hey's private storage. Other apps can't read it: a PendingIntent's extras are not visible to the apps
         * that can fire it (a notification listener can press the notification, which is the person's own tap anyway).
         */
        const val PROOF = "hey_tap"

        /** The extras carry [secret] (compared in constant time). A missing or blank secret proves nothing. */
        fun proven(extras: Map<String, String?>, secret: String?): Boolean {
            val given = extras[PROOF]?.trim().orEmpty()
            if (secret.isNullOrBlank() || given.isEmpty()) return false
            return java.security.MessageDigest.isEqual(given.toByteArray(), secret.toByteArray())
        }

        /**
         * Night 2: whether an intent's extras are a tap that just happened. Not when the activity is being RESTORED
         * ([restored]: process death, or a theme / font-size / language change — `configChanges` does not cover those):
         * getIntent() is then the original launch intent again, extras and all, because removeExtra() only changed the
         * old instance's copy. Not when it was opened from Recents ([fromHistory]) either: the same old intent, replayed.
         * Either way the old tap would be acted on a second time — a chat pushed again over wherever the person had
         * gone, or "Answer" sent again for a call already answered.
         */
        fun isFresh(restored: Boolean, fromHistory: Boolean): Boolean = !restored && !fromHistory

        /**
         * Night 5 (B3, N5-B3-4): what tells two of Hey's notification PendingIntents apart, for [kind] (one of the
         * extra names above) and the chat or call [id] it is about.
         *
         * Android treats two PendingIntents as the same one when the request code and the intent are equal, and the
         * intent's EXTRAS do not count. With FLAG_UPDATE_CURRENT the newer extras then replace the ones on the
         * notification already showing. Every Hey intent was the same bare launch of MainActivity, told apart only by
         * `id.hashCode()` (+1 for Answer, +2 for Decline), and call ids come from the server: a call id whose hash is
         * one below a chat's turned the "New message" notification for that chat into "Answer" for that call. Now each
         * kind of tap has its own intent ACTION (which Android does compare), so a call button can only ever replace
         * the same button, and a message tap another message tap.
         */
        fun pendingKey(kind: String, id: String?): TapKey = TapKey("co.peacehaven.hey.tap.$kind", id?.hashCode() ?: 0)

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

/**
 * Night 5 (B3): the identity of one notification PendingIntent ([Tap.pendingKey]): the intent's [action] and the
 * [requestCode]. Neither holds a secret; the proof stays in the extras ([Tap.PROOF]).
 */
data class TapKey(val action: String, val requestCode: Int)
