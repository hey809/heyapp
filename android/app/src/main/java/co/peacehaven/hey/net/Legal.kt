package co.peacehaven.hey.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/*
 * 8.0 §A (prod/VERIFY-CONTRACT.md) — explicit consent.
 *
 * The sign-in screen carries an UNTICKED checkbox that blocks Continue until it is ticked, with "Terms" and
 * "Privacy Policy" as tappable links to the server's own pages. The acceptance is recorded with the code:
 * POST /api/auth/verify carries `terms_version`. When the server later says the stored version is not the current
 * one (`terms_current: false` on /api/me), the same checkbox comes back on a one-screen "We've updated our Terms"
 * before the app can be used.
 *
 * Everything here is plain Kotlin, so every rule is unit-tested (app/src/test/.../Terms80Test.kt).
 */

/** `GET /api/legal/version` (public, no token) → the version string each page declares. Empty = not served. */
@Serializable
data class LegalVersion(val terms: String = "", val privacy: String = "")

/**
 * `POST /api/legal/accept` (bearer token) — records a NEW acceptance for an account that is already signed in,
 * which is the only way out of the "We've updated our Terms" screen. At sign-in the acceptance goes with the code
 * instead ([VerifyIn.termsVersion]); that path runs once, so it cannot record a later version.
 */
@Serializable
data class LegalAcceptIn(@SerialName("terms_version") val termsVersion: String)

@Serializable
data class LegalAcceptOut(
    val ok: Boolean = false,
    @SerialName("terms_current") val termsCurrent: Boolean = false,
    val terms: String = "",
)

object Terms {

    /** The checkbox is never pre-ticked (§A), on any screen, for any account. */
    const val STARTS_TICKED = false

    /** The one line next to the box. The two names in it are the links; see [TERMS_LINK] / [PRIVACY_LINK]. */
    const val LABEL = "I agree to the Terms and Privacy Policy"
    const val TERMS_LINK = "Terms"
    const val PRIVACY_LINK = "Privacy Policy"

    /** What the re-consent screen says, when the version the account accepted is no longer the current one. */
    const val UPDATED_TITLE = "We've updated our Terms"
    const val UPDATED_BODY =
        "Our Terms and Privacy Policy have changed. Read them and agree to carry on using Hey. " +
            "Nothing in your account changes: your chats, groups and keys stay as they are."

    /**
     * Continue is live only when the box is ticked, nothing is in flight ([busy]) and the screen's own fields are
     * filled in ([ready]). The tick is the LAST thing checked for a reason: it is the only one a person can fix
     * without typing, so it must never be the silent reason a filled-in form won't go.
     */
    fun canContinue(accepted: Boolean, busy: Boolean, ready: Boolean): Boolean = accepted && !busy && ready

    /**
     * Why Continue is off, in words, or null when the box is not the problem. Only said when the rest of the screen
     * is ready — while a field is still empty its own error says so, and two complaints at once say less than one.
     */
    fun blockedReason(accepted: Boolean, ready: Boolean): String? =
        if (!accepted && ready) "Tick the box to agree to the Terms and Privacy Policy" else null

    /**
     * The version string to record with the acceptance, or null to send NO field at all. A server older than 8.0
     * has no `/api/legal/version` and its `/api/auth/verify` forbids fields it doesn't know (schemas.Strict →
     * 422), so an unknown version must be left out of the request rather than guessed at.
     */
    fun versionToSend(served: LegalVersion?): String? = served?.terms?.trim()?.takeIf { it.isNotEmpty() }

    /**
     * Does the accepted version differ from the current one? Only ever true when BOTH are known: a server that
     * declares no version can never put the app behind a consent screen.
     */
    fun outOfDate(accepted: String?, current: String?): Boolean {
        val now = current?.trim().orEmpty()
        if (now.isEmpty()) return false
        return accepted?.trim().orEmpty() != now
    }

    /**
     * Show the "We've updated our Terms" screen? The server decides with `terms_current` on /api/me
     * ([Me.termsCurrent]); null means a server that doesn't report it, and the app never blocks on a guess.
     *
     * [acceptedNow] is the version this install accepted during this session. It clears the screen even before
     * /api/me catches up, so a person who has just agreed is never asked twice — and is never trapped behind the
     * screen by a server that cannot record the acceptance yet.
     */
    fun needsReconsent(termsCurrent: Boolean?, acceptedNow: String?, current: String?): Boolean {
        if (termsCurrent != false) return false
        val accepted = acceptedNow?.trim().orEmpty()
        if (accepted.isEmpty()) return true
        val now = current?.trim().orEmpty()
        return if (now.isEmpty()) false else accepted != now
    }

    /** `<server>/legal/terms`, or null when there is no server address to open it on. */
    fun termsUrl(server: String): String? = page(server, "terms")

    /** `<server>/legal/privacy`, or null when there is no server address to open it on. */
    fun privacyUrl(server: String): String? = page(server, "privacy")

    /** Play requires a WEB page for account deletion (PLAYSTORE.md): `<server>/legal/delete-account`. */
    fun deleteAccountUrl(server: String): String? = page(server, "delete-account")

    private fun page(server: String, slug: String): String? =
        HeyAddress.clean(server).takeIf { it.isNotEmpty() }?.let { "$it/legal/$slug" }
}
