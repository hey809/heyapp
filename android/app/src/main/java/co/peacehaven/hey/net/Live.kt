package co.peacehaven.hey.net

/**
 * Night 2 — when the live connection (WebSocket) may be open.
 *
 * While a device has a live connection the server treats it as online and does NOT push to it (server/app/fcm.py
 * pushes only to devices with no socket). So a socket left open while Hey is in the background means missed
 * notifications: nothing is pushed, and the app's own notification needs a process Android is about to freeze.
 *
 * Two ways it was left open: the start-up work (HeyViewModel.startApp) opened the socket after its network round
 * trips even when Hey had gone to the background in the meantime, and a call that ended while Hey was in the
 * background kept the socket it had needed.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/CallTapsTest.kt, in run-unit.sh).
 */
object Live {
    /** Open while Hey is on screen, or while a call needs the signalling channel; closed otherwise. */
    fun wanted(inForeground: Boolean, inCall: Boolean): Boolean = inForeground || inCall

    /**
     * Night 2 (lead's request 2): the server refused this connection's token. Before the upgrade the server closes
     * without accepting, which reaches OkHttp as an HTTP [httpCode] (401, or 403 for a suspended account); after it,
     * as close code [closeCode] 4401 / 4403 (server/app/routers/ws.py, realtime.close_user). Each listener callback
     * used to check only one of these.
     */
    fun refused(httpCode: Int?, closeCode: Int?): Boolean =
        httpCode == 401 || httpCode == 403 || closeCode == 4401 || closeCode == 4403
}
