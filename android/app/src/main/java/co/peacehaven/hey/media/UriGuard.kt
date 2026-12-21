package co.peacehaven.hey.media

/**
 * Night 3 (SEC3): which URIs handed to Hey by ANOTHER app Hey may read and upload or send.
 *
 * Settings → profile photo starts the phone's "crop" screen with an implicit intent
 * (`com.android.camera.action.CROP`, ui/screens/Profile.kt). Any installed app can answer that intent, and whatever
 * URI it returns was read by Hey with HEY's own rights and uploaded as the profile photo. A malicious "cropper" could
 * return `file:///data/data/co.peacehaven.hey/…` or `content://co.peacehaven.hey.files/…` (Hey's own FileProvider,
 * where decrypted photos received in chats are kept) and so have Hey publish one of its private files — a classic
 * confused deputy. The same goes for any picker result that is not the system's.
 *
 * Accepted: `content://` from someone else's provider (the photo picker, Files, Downloads, a gallery, a cropper's own
 * output). Refused: `file://` (Hey's private folders are file paths), any other scheme, no authority, and Hey's own
 * authorities (the package name, or anything under it, such as `co.peacehaven.hey.files`).
 *
 * Plain Kotlin, unit-tested (app/src/test/.../SecurityN3Test.kt).
 */
object UriGuard {
    fun isForeignContent(scheme: String?, authority: String?, ownPackage: String): Boolean {
        if (!scheme.equals("content", ignoreCase = true)) return false
        val a = authority?.trim()?.lowercase()?.substringAfterLast('@')?.substringBefore(':') ?: return false
        if (a.isEmpty()) return false
        val own = ownPackage.lowercase()
        return a != own && !a.startsWith("$own.")
    }
}
