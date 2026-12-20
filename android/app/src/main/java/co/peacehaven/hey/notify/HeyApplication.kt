package co.peacehaven.hey.notify

import android.app.Application

/**
 * 8.0 wave 3: the app's Application class, which exists for one reason — to start push before anything else in the
 * process. When Hey has been killed, FCM starts a fresh process just to deliver a push to [HeyMessagingService];
 * no activity and no view model run then, so Firebase must be started here or not at all. With no Firebase values in
 * the build, [HeyPush.start] does nothing and returns at once.
 *
 * It lives in `notify/` because push is its only job. Keep it this small: it runs on every process start.
 */
class HeyApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        co.peacehaven.hey.net.Clock24.enabled = android.text.format.DateFormat.is24HourFormat(this)
        HeyPush.start(this)
    }
}
