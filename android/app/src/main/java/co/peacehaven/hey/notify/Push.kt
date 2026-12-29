package co.peacehaven.hey.notify

/*
 * 8.0 wave 3 — Android push, the plain-Kotlin half (unit-tested: app/src/test/java/co/peacehaven/hey/PushTest.kt,
 * in run-unit.sh). The Firebase half is notify/HeyPush.kt (start-up, token) and notify/HeyMessagingService.kt
 * (receiving). Payloads are exactly server/app/fcm.py's: data-only, never any message content.
 */

/**
 * The four Firebase values this build was given (app/build.gradle.kts → BuildConfig, from `hey.firebase.*` in
 * local.properties or gradle.properties). There is no google-services.json and no google-services plugin: the
 * values are handed to Firebase directly (FirebaseOptions), so a checkout with none of them still builds and runs —
 * with push off.
 */
data class PushConfig(val projectId: String, val appId: String, val apiKey: String, val senderId: String) {

    sealed interface Status {
        /** No values at all: push is off in this build. Normal until the owner sets Firebase up; nothing is logged. */
        data object Off : Status

        /** Some values, but not a usable set: push stays off, and [reason] says which value to fix (logged once). */
        data class Invalid(val reason: String) : Status

        data class On(val config: PushConfig) : Status
    }

    companion object {
        /** The property names, as the owner types them (PLAYSTORE.md, "Push notifications (Firebase)"). */
        const val KEY_PROJECT = "hey.firebase.projectId"
        const val KEY_APP = "hey.firebase.appId"
        const val KEY_API = "hey.firebase.apiKey"
        const val KEY_SENDER = "hey.firebase.senderId"

        fun status(projectId: String, appId: String, apiKey: String, senderId: String): Status {
            val values = linkedMapOf(KEY_PROJECT to projectId.trim(), KEY_APP to appId.trim(), KEY_API to apiKey.trim(), KEY_SENDER to senderId.trim())
            if (values.values.all { it.isEmpty() }) return Status.Off
            val missing = values.filterValues { it.isEmpty() }.keys
            if (missing.isNotEmpty()) return Status.Invalid("missing ${missing.joinToString()}")
            val app = values.getValue(KEY_APP)
            val sender = values.getValue(KEY_SENDER)
            // An Android app id is "1:<project number>:android:<hex>". The iOS or web app's id is a common paste.
            val parts = app.split(':')
            if (parts.size != 4 || parts[2] != "android") return Status.Invalid("$KEY_APP is not an Android app id (expected 1:<number>:android:<hex>)")
            if (sender.any { !it.isDigit() }) return Status.Invalid("$KEY_SENDER must be the project number (digits only)")
            if (parts[1] != sender) return Status.Invalid("$KEY_SENDER does not match the project number inside $KEY_APP")
            return Status.On(PushConfig(values.getValue(KEY_PROJECT), app, values.getValue(KEY_API), sender))
        }
    }
}

/** What one push should do. Deliberately holds nothing the server could use to put words on the screen. */
sealed interface PushAction {
    /** A message arrived: the existing content-free "Hey · New message" notification. [threadId] is opaque. */
    data class ShowMessage(val threadId: String?) : PushAction

    /** Ring: the existing incoming-call notification with Answer / Decline. */
    data class IncomingCall(val callId: String, val callerName: String, val video: Boolean) : PushAction

    /** The call stopped ringing (cancelled, timed out, declined elsewhere): take its notification down. */
    data class EndCall(val callId: String) : PushAction

    data class Ignore(val reason: String) : PushAction
}

object Push {

    /** The caller's name when the push has none — the same words the WebSocket path uses. */
    const val UNKNOWN_CALLER = "Hey call"

    /** Night 5 (B3, N5-B3-5): the longest name a notification title shows, in characters. */
    const val NAME_MAX = 60

    /**
     * Night 5 (B3, N5-B3-5): a caller's, sender's or group's name as a notification may show it. The name in a call
     * push is the one thing on a notification that comes from the server, and it went to the screen as sent: any
     * length, with line breaks and hidden direction marks. Now it is one line of visible text
     * (media/VisibleText.kt), at most [NAME_MAX] characters, and [fallback] when nothing visible is left.
     */
    fun shownName(raw: String?, fallback: String): String =
        raw?.let { co.peacehaven.hey.media.VisibleText.clean(it, NAME_MAX) }?.takeIf { it.isNotEmpty() } ?: fallback

    /**
     * One FCM data message → one action. `title` and `body` are never read: the notification's words are Hey's own
     * ("Hey", "New message"), so even a hostile server cannot make a notification say something.
     */
    fun decide(data: Map<String, String>): PushAction {
        fun value(key: String): String? = data[key]?.trim()?.takeIf { it.isNotEmpty() }
        return when (value("type")) {
            "message" -> PushAction.ShowMessage(threadId = value("thread_id"))
            "call" -> {
                val id = value("call_id") ?: return PushAction.Ignore("call without call_id")
                PushAction.IncomingCall(id, shownName(data["name"], UNKNOWN_CALLER), video = value("kind") == "video")
            }
            "call_end" -> PushAction.EndCall(value("call_id") ?: return PushAction.Ignore("call_end without call_id"))
            null -> PushAction.Ignore("no type")
            else -> PushAction.Ignore("unknown type")
        }
    }

    /**
     * Whether a `call_end` for [ended] should take down the call notification. Not when a different, newer call is
     * the one ringing. When nothing is known (the process was started just for this push) it is taken down.
     */
    fun shouldDismiss(ringing: String?, ended: String): Boolean = ringing == null || ringing == ended
}
