package co.peacehaven.hey.notify

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import androidx.core.app.NotificationCompat
import co.peacehaven.hey.MainActivity
import co.peacehaven.hey.R

/**
 * Hey's notifications for messages and calls — the ONE notification path. Fed by the WebSocket while Hey runs, and
 * by FCM pushes when it does not (HeyMessagingService, 8.0 wave 3).
 */
object HeyNotifications {

    const val CHANNEL_MESSAGES = "hey_messages"
    const val CHANNEL_CALLS = "hey_calls"
    const val CHANNEL_GROUPS = "hey_groups"

    /**
     * Night 2: the status-bar icon. It was R.mipmap.ic_launcher — on API 26+ that is the ADAPTIVE icon
     * (mipmap-anydpi-v26/ic_launcher.xml). Android 8.0 cannot draw an adaptive icon as a notification's small icon:
     * the first notification crashes System UI, over and over (fixed in 8.1; minSdk here is 26). On every later
     * version it shows as a solid blob, because the status bar draws only the icon's alpha. ic_launcher_mono is the
     * white-on-transparent glyph already made for Android 13 themed icons — exactly what a small icon has to be.
     */
    private val SMALL_ICON = R.drawable.ic_launcher_mono

    private const val NOTIFY_ID_MESSAGE = 1001
    private const val NOTIFY_ID_CALL = 2001
    private const val NOTIFY_ID_GROUP = 3001

    /** A little over the server's 45-second ring (RING_SECONDS), for clock and delivery slack. */
    private const val CALL_RING_MAX_MS = 55_000L

    /** How many ids each kind rotates through, so several messages stack instead of replacing each other. */
    private const val ROTATING_IDS = 50
    private var messageCounter = 0
    private var groupCounter = 0

    /**
     * Night 3 (SEC3): this install's random secret, put on every notification intent as [Tap.PROOF] so MainActivity
     * acts only on taps that came from Hey's own notifications (see Tap.PROOF). Kept in Hey's private storage so it
     * outlives the process (a notification can be tapped after Hey was killed); made once.
     */
    @Synchronized
    fun tapSecret(context: Context): String {
        val prefs = context.getSharedPreferences("hey.tap", Context.MODE_PRIVATE)
        prefs.getString("secret", null)?.takeIf { it.length >= 32 }?.let { return it }
        val bytes = ByteArray(16).also { java.security.SecureRandom().nextBytes(it) }
        val secret = bytes.joinToString("") { "%02x".format(it) }
        prefs.edit().putString("secret", secret).commit()
        return secret
    }

    /** A launch of Hey from one of its notifications, carrying the proof. */
    private fun tapIntent(context: Context): Intent = Intent(context, MainActivity::class.java).apply {
        flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        putExtra(Tap.PROOF, tapSecret(context))
    }

    /** Create the notification channels on app start. Safe to call multiple times. */
    fun createChannels(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

        val msgSound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
        val ringSound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
        val audioAttr = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_NOTIFICATION)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build()
        val ringAttr = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build()

        // Messages channel
        val messages = NotificationChannel(CHANNEL_MESSAGES, "Messages", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "New message notifications"
            setSound(msgSound, audioAttr)
            enableVibration(true)
        }
        nm.createNotificationChannel(messages)

        // Calls channel
        // IMPORTANCE_HIGH, not IMPORTANCE_MAX: MAX is documented as unused and is not a valid channel importance
        // (lint WrongConstant). HIGH is the top level a channel can have — heads-up, sound, full-screen call UI.
        val calls = NotificationChannel(CHANNEL_CALLS, "Calls", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Incoming call notifications"
            setSound(ringSound, ringAttr)
            enableVibration(true)
        }
        nm.createNotificationChannel(calls)

        // Groups channel
        val groups = NotificationChannel(CHANNEL_GROUPS, "Groups", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Group message notifications"
            setSound(msgSound, audioAttr)
            enableVibration(true)
        }
        nm.createNotificationChannel(groups)
    }

    /**
     * Show a message notification. [title] is the sender name (or "Hey" for private notifications).
     * The body is always "New message" — never the message content.
     * [chatUserId] is used to open the right chat when tapped.
     */
    fun showMessageNotification(context: Context, title: String, chatId: String?, isGroup: Boolean = false) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

        // Night 5 (N5-B3-4): each kind of tap has its own intent action, so a call button's PendingIntent can never
        // replace a message's (Android compares action and request code, never the extras). Tap.pendingKey.
        val key = Tap.pendingKey(Tap.OPEN_CHAT, chatId)
        val intent = tapIntent(context).apply {
            action = key.action
            if (chatId != null) {
                putExtra(Tap.OPEN_CHAT, chatId)
                // 8.0: groups are opened by the same extra; this says which kind of chat the id is.
                if (isGroup) putExtra(Tap.OPEN_GROUP, "1")
            }
        }
        val pending = PendingIntent.getActivity(
            context, key.requestCode,
            intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val channel = if (isGroup) CHANNEL_GROUPS else CHANNEL_MESSAGES
        val id = if (isGroup) NOTIFY_ID_GROUP + (groupCounter++ % ROTATING_IDS) else NOTIFY_ID_MESSAGE + (messageCounter++ % ROTATING_IDS)

        val builder = NotificationCompat.Builder(context, channel)
            .setSmallIcon(SMALL_ICON)
            .setContentTitle(title)
            .setContentText("New message")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(pending)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            // Night 3 (SEC3): with "Show sender's name" on, the title is a person or group name. On a lock screen set to
            // hide sensitive content, Android shows this public version instead: no name, ever.
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(
                NotificationCompat.Builder(context, channel)
                    .setSmallIcon(SMALL_ICON)
                    .setContentTitle("Hey")
                    .setContentText("New message")
                    .setCategory(NotificationCompat.CATEGORY_MESSAGE)
                    .build(),
            )

        nm.notify(id, builder.build())
    }

    /**
     * Show an incoming call notification with full-screen intent for ringing.
     * On API 31+ uses CallStyle; otherwise a high-priority notification.
     */
    fun showCallNotification(context: Context, callerName: String, callId: String, isVideo: Boolean) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        ringingCallId = callId

        val showKey = Tap.pendingKey(Tap.INCOMING_CALL, callId)  // night 5 (N5-B3-4), as for messages above
        val fullScreenIntent = tapIntent(context).apply {
            action = showKey.action
            putExtra(Tap.INCOMING_CALL, callId)
        }
        val fullScreenPending = PendingIntent.getActivity(
            context, showKey.requestCode,
            fullScreenIntent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val answerKey = Tap.pendingKey(Tap.ANSWER_CALL, callId)
        val answerIntent = tapIntent(context).apply {
            action = answerKey.action
            putExtra(Tap.ANSWER_CALL, callId)
        }
        val answerPending = PendingIntent.getActivity(
            context, answerKey.requestCode,
            answerIntent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val declineKey = Tap.pendingKey(Tap.DECLINE_CALL, callId)
        val declineIntent = tapIntent(context).apply {
            action = declineKey.action
            putExtra(Tap.DECLINE_CALL, callId)
        }
        val declinePending = PendingIntent.getActivity(
            context, declineKey.requestCode,
            declineIntent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val kind = if (isVideo) "video" else "voice"

        val builder = NotificationCompat.Builder(context, CHANNEL_CALLS)
            .setSmallIcon(SMALL_ICON)
            .setContentTitle(callerName)
            .setContentText("Incoming $kind call")
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setCategory(NotificationCompat.CATEGORY_CALL)
            .setAutoCancel(true)
            .setOngoing(true)
            .setFullScreenIntent(fullScreenPending, true)
            // Night 3 (SEC3): who is calling is not shown on a lock screen set to hide sensitive content.
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(
                NotificationCompat.Builder(context, CHANNEL_CALLS)
                    .setSmallIcon(SMALL_ICON)
                    .setContentTitle("Hey")
                    .setContentText("Incoming $kind call")
                    .setCategory(NotificationCompat.CATEGORY_CALL)
                    .build(),
            )
            .addAction(0, "Decline", declinePending)
            .addAction(0, "Answer", answerPending)
            // Night 2: the server stops ringing after 45 s (server/app/routers/calls.py RING_SECONDS) and sends a
            // `call_end` push. If that push is lost, this ongoing notification — which a swipe cannot remove — used to
            // stay up for good, its Answer button pointing at a call long gone. Now it removes itself shortly after.
            .setTimeoutAfter(CALL_RING_MAX_MS)

        // Night 2: ring like a phone, until answered, declined or ended. Without FLAG_INSISTENT the channel's ringtone
        // played ONCE — a few seconds for most ringtones — and a call that came by push was easy to miss.
        val notification = builder.build().apply { flags = flags or android.app.Notification.FLAG_INSISTENT }
        nm.notify(NOTIFY_ID_CALL, notification)
    }

    /** Cancel the call notification (call ended or answered). */
    fun cancelCallNotification(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.cancel(NOTIFY_ID_CALL)
        ringingCallId = null
    }

    /**
     * The call whose notification is up, so a push `call_end` for an OLDER call leaves a newer ringing call alone
     * (Push.shouldDismiss). In memory: null after the process restarts, and then a `call_end` takes the notification down.
     */
    @Volatile
    var ringingCallId: String? = null
        private set

    /**
     * The launcher badge follows the notifications that are showing, so "nothing unread" has to mean "no message
     * notifications left".
     *
     * 8.0 fix: message notifications are posted at NOTIFY_ID_MESSAGE + 0…49 (and groups at NOTIFY_ID_GROUP + 0…49),
     * but this only ever cancelled the first id of the message range — so after reading the chats, up to 49 message
     * notifications and every group notification stayed in the shade with a badge on the icon.
     */
    fun updateBadge(context: Context, count: Int) {
        if (count > 0) return
        clearMessageNotifications(context)
    }

    /** Takes down every message / group notification (the call notification has its own life). */
    fun clearMessageNotifications(context: Context) {
        runCatching {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            for (i in 0 until ROTATING_IDS) {
                nm.cancel(NOTIFY_ID_MESSAGE + i)
                nm.cancel(NOTIFY_ID_GROUP + i)
            }
            messageCounter = 0
            groupCounter = 0
        }
    }
}
