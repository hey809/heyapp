package co.peacehaven.hey.notify

/** What the view model does about a tap on a call notification, as decided by [CallTaps]. */
sealed interface CallTapAct {
    data object Nothing : CallTapAct

    /** Answer [callId] now: it is ringing on this phone and the app is open (not locked, not in sign-up). */
    data class Answer(val callId: String) : CallTapAct

    /** Tell the server [callId] is declined and stop it ringing here — whether or not this phone knows the call yet. */
    data class Decline(val callId: String) : CallTapAct

    /** Take the call notification down: it is for a call other than the one ringing here. */
    data object DropNotification : CallTapAct
}

/**
 * Night 2 — the Answer / Decline buttons on a call notification, made to work when the call is not known yet.
 *
 * Hey closes its WebSocket in the background (HeyViewModel.onBackground), so a call that rings while Hey is not on
 * screen arrives by PUSH (HeyMessagingService). The view model only learns of it a moment after the tap, from the
 * catch-up request when the app comes up (refreshAll → /api/calls/active). The tap used to be checked against
 * `activeCall` right away — null at that moment — and dropped: "Answer" opened the app and left it ringing,
 * "Decline" opened the app and it rang again. Behind the lock screen both were dropped outright.
 *
 * Now:
 * - **Decline** is acted on at once, by call id, locked or not: it shows nothing and it is what the person pressed.
 *   If the catch-up still finds that call ringing a moment later, it is dropped instead of rung again.
 * - **Answer** goes ahead when the call is ringing here AND the app is open. Otherwise it is held — for that call
 *   only, for [holdMs] — until the call turns up ([onRinging]) or the lock screen goes ([onOpened]).
 * - **The notification body** takes the notification down only when a *different* call is the one ringing; while the
 *   call is not known yet it stays up (it used to be cancelled, silencing the ring, then posted again).
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/CallTapsTest.kt, in run-unit.sh). Main thread only.
 */
class CallTaps(private val holdMs: Long = HOLD_MS) {

    private var answer: String? = null
    private var answerAt = 0L
    private var declined: String? = null
    private var declinedAt = 0L

    /**
     * A notification was tapped. [ringing]: the call this phone currently has (null = none known yet). [open]: the app
     * is showing its own screens — not locked, no PIN to choose, signed in and past sign-up.
     */
    fun onTap(tap: Tap, ringing: String?, open: Boolean, now: Long): CallTapAct = when (tap) {
        is Tap.Answer -> if (ringing == tap.callId && open) {
            answer = null
            CallTapAct.Answer(tap.callId)
        } else {
            answer = tap.callId
            answerAt = now
            CallTapAct.Nothing
        }
        is Tap.Decline -> {
            if (answer == tap.callId) answer = null
            declined = tap.callId
            declinedAt = now
            CallTapAct.Decline(tap.callId)
        }
        is Tap.ShowCall -> if (ringing != null && ringing != tap.callId) CallTapAct.DropNotification else CallTapAct.Nothing
        is Tap.OpenChat -> CallTapAct.Nothing
    }

    /** Call [callId] has just started ringing on this phone (a live event, or the catch-up after the app came up). */
    fun onRinging(callId: String, open: Boolean, now: Long): CallTapAct {
        if (declined == callId && now - declinedAt < holdMs) return CallTapAct.Decline(callId)
        return due(callId, open, now)
    }

    /** The lock screen / PIN set-up is out of the way: an Answer held for the call ringing now goes ahead. */
    fun onOpened(ringing: String?, now: Long): CallTapAct = if (ringing == null) CallTapAct.Nothing else due(ringing, true, now)

    /** [callId] ended (here, elsewhere, or by the other person): nothing held for it applies any more. */
    fun onCallGone(callId: String) {
        if (answer == callId) answer = null
    }

    /** Sign-out: nothing carries over to the next account. */
    fun clear() {
        answer = null
        declined = null
    }

    private fun due(callId: String, open: Boolean, now: Long): CallTapAct {
        if (answer != callId) return CallTapAct.Nothing
        if (now - answerAt >= holdMs) {
            answer = null
            return CallTapAct.Nothing
        }
        if (!open) return CallTapAct.Nothing
        answer = null
        return CallTapAct.Answer(callId)
    }

    companion object {
        /** About as long as a call rings (the server gives up after a minute). */
        const val HOLD_MS = 60_000L
    }
}
