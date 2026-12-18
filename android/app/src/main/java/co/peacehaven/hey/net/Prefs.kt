package co.peacehaven.hey.net

/**
 * Which of Hey's stored settings belong to the signed-in ACCOUNT and which belong to the PHONE.
 *
 * 8.0: signing out used to clear the account's lists in memory but leave the account's keys in SharedPreferences,
 * so the next account signed in on the same phone inherited the first one's pinned chats, muted chats and — worst —
 * what `/clear` had hidden, which made chats it shared with the first account come up empty.
 *
 * Plain Kotlin, unit-tested (app/src/test/.../Bugs80Test.kt). The one place that decides this, so a new setting
 * cannot be added to one list and forgotten in the other.
 */
object HeyPrefs {

    /** Goes with the account: removed by [co.peacehaven.hey.HeyViewModel.signOut]. */
    val ACCOUNT_KEYS: List<String> = listOf(
        "token",            // this device's session
        "me",               // the cached profile
        "pinned",           // pinned chats, by user / group id
        "muted",            // muted chats, by user / group id
        "cleared",          // what /clear hid, by chat key
        "verifyOffered",    // the face + ID steps were offered to this account on this phone
        "sosSeen",          // the "your emergency wipe ran" notice this account has read
    )

    /**
     * Goes with the phone and survives a sign-out: the laptop's tunnel address (so the next person doesn't retype
     * it), the dial code the phone is in, and the choices that are about THIS PHONE rather than about an account.
     * The app-lock PIN is in its own store ("hey.lock") and is not touched by a sign-out at all.
     */
    val DEVICE_KEYS: List<String> = listOf(
        "server",
        "cc",
        "blockScreenshots",
        "notifyMode",
        "voiceMask",
        "flipHide",
        "decoyPkg",
        "decoyLabel",
        "sosHandled",       // the wipe this phone has already acted on — must outlive the sign-out it caused
    )

    /** Of the keys a phone currently has stored, the ones a sign-out takes away. */
    fun clearedOnSignOut(stored: Set<String>): Set<String> = stored.filter { it in ACCOUNT_KEYS }.toSet()
}
