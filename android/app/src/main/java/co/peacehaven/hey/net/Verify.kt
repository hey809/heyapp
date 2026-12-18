package co.peacehaven.hey.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/*
 * Face + ID verification (6.0, prod/VERIFY-CONTRACT.md). The server runs every check and is the only one that can set
 * face_verified / id_verified; the app only collects consent and photos and shows the answer.
 */

/** Version of the consent text in [co.peacehaven.hey.ui.screens.ConsentScreen]; bump both together. */
const val VERIFY_CONSENT_VERSION = "2026-11"

@Serializable
data class ConsentIn(val version: String = VERIFY_CONSENT_VERSION)

@Serializable
data class OkOut(val ok: Boolean = false)

/** POST /api/verify/face/start: the steps to show, in order ("front" first, "blink" last). */
@Serializable
data class FaceStartOut(
    @SerialName("session_id") val sessionId: String,
    val challenges: List<String> = emptyList(),
    @SerialName("expires_in") val expiresIn: Int = 120,
)

/** One captured frame and the challenge step it belongs to. */
class FaceFrame(val step: String, val jpeg: ByteArray)

@Serializable
data class FrameMeta(val step: String)

@Serializable
data class FaceMeta(val frames: List<FrameMeta>)

/** POST /api/verify/face → status: passed | failed | retry. */
@Serializable
data class FaceResult(
    val status: String,
    val reason: String? = null,
    val liveness: Double = 0.0,
    val quality: Double = 0.0,
)

/**
 * POST /api/verify/face/pose (6.0.1): the server's live answer for one small frame. [ok]: this frame fits the step the
 * app is showing (keep its full-size twin). [progress] 0..1 through that step. [next]: the step to show now, when the
 * server moved on. [done]: every step is complete.
 */
@Serializable
data class PoseOut(
    val face: Boolean = false,
    val ok: Boolean = false,
    val progress: Double = 0.0,
    val hint: String? = null,
    val yaw: Double = 0.0,
    val pitch: Double = 0.0,
    val next: String? = null,
    val done: Boolean = false,
)

/** POST /api/verify/face/check: the new frames against the stored template. */
@Serializable
data class FaceCheckOut(val match: Boolean = false, val score: Double = 0.0, val reason: String? = null)

@Serializable
data class NameMatch(
    val result: String = "mismatch",
    val score: Double = 0.0,
    @SerialName("profile_name") val profileName: String = "",
)

/** 7.1: result is match | mismatch | unknown (the birth date on the ID couldn't be read). */
@Serializable
data class DobMatch(val result: String = "unknown")

@Serializable
data class FaceMatch(val result: String = "no_face", val score: Double = 0.0)

@Serializable
data class IdChecks(
    @SerialName("mrz_checksums") val mrzChecksums: Boolean? = null,
    @SerialName("aadhaar_signature") val aadhaarSignature: Boolean? = null,
    val expiry: String = "unknown",
)

/** POST /api/verify/id → status: verified | review | failed | retry. */
@Serializable
data class IdResult(
    val status: String,
    val reason: String? = null,
    @SerialName("doc_type") val docType: String? = null,
    val country: String? = null,
    @SerialName("name_on_id") val nameOnId: String? = null,
    @SerialName("name_match") val nameMatch: NameMatch? = null,
    @SerialName("face_match") val faceMatch: FaceMatch? = null,
    val checks: IdChecks? = null,
    /** 7.1: the birth date on the ID against the profile's. Null from an older server. */
    @SerialName("dob_match") val dobMatch: DobMatch? = null,
    /** 7.3: present with status "recover" — this ID already verified another live account ([Recovery]). */
    val recover: RecoverOut? = null,
)

/** GET /api/verify/status. face: none | passed | failed; id: none | verified | review | failed. */
@Serializable
data class VerifyStatus(
    val consented: Boolean = false,
    val face: String = "none",
    val id: String = "none",
    @SerialName("doc_type") val docType: String? = null,
    @SerialName("name_on_id") val nameOnId: String? = null,
    @SerialName("attempts_left") val attemptsLeft: Int = 0,
    @SerialName("updated_at") val updatedAt: String? = null,
    /** Not in the 6.0 contract: true only if a server offers DELETE /api/verify (the app hides the button otherwise). */
    @SerialName("can_delete") val canDelete: Boolean = false,
    /** 7.1: whether the account has a date of birth (the ID check needs one). Null from an older server. */
    @SerialName("dob_set") val dobSet: Boolean? = null,
)

/** The ID types the server knows, with the words the person sees. [twoSided]: ask for the back too. */
enum class DocType(val wire: String, val label: String, val twoSided: Boolean) {
    AADHAAR("aadhaar", "Aadhaar", true),
    PASSPORT("passport", "Passport", false),
    NATIONAL_ID("national_id", "National ID card", true),
    DRIVING_LICENCE("driving_licence", "Driving licence", true),
    AUTO("auto", "Other / not sure", false),
    ;

    companion object {
        fun of(wire: String?): DocType? = entries.firstOrNull { it.wire == wire }
    }
}

@Serializable
data class DeleteAccountIn(val confirm: String = "DELETE")

// ---- 7.1: date of birth + what to offer after a failed ID check (pure; tested in kc/work/PureTest.kt) ----

/** The date of birth: the wire value is "YYYY-MM-DD", people see "15 Jun 2005". The server checks all of it again. */
object Dob {
    const val MIN_AGE = 13

    /** The earliest year the date picker offers. */
    const val FIRST_YEAR = 1900

    private val shown = java.time.format.DateTimeFormatter.ofPattern("d MMM yyyy", java.util.Locale.ENGLISH)

    /** For PATCH /api/me: ISO, zero-padded. */
    fun wire(d: java.time.LocalDate): String = d.format(java.time.format.DateTimeFormatter.ISO_LOCAL_DATE)

    /** The wire value back to a date; null for nothing or anything that isn't a real "YYYY-MM-DD" day. */
    fun parse(s: String?): java.time.LocalDate? =
        if (s.isNullOrBlank()) null else runCatching { java.time.LocalDate.parse(s.trim()) }.getOrNull()

    fun display(d: java.time.LocalDate): String = d.format(shown)

    /** "15 Jun 2005" for a wire value, "" when there is none. */
    fun displayOf(wire: String?): String = parse(wire)?.let { display(it) } ?: ""

    /** Whole years on [today]. */
    fun age(d: java.time.LocalDate, today: java.time.LocalDate): Int = java.time.Period.between(d, today).years

    /** Why this date can't be used (shown under the field), or null when it is fine. */
    fun problem(d: java.time.LocalDate?, today: java.time.LocalDate): String? = when {
        d == null -> "Add your date of birth"
        d.isAfter(today) -> "Date of birth can't be in the future"
        age(d, today) < MIN_AGE -> "You must be at least $MIN_AGE to use Hey"
        else -> null
    }

    /** The Material date picker gives and takes the day as UTC-midnight milliseconds. */
    fun fromPickerMillis(ms: Long): java.time.LocalDate = java.time.LocalDate.ofEpochDay(Math.floorDiv(ms, 86_400_000L))

    fun toPickerMillis(d: java.time.LocalDate): Long = d.toEpochDay() * 86_400_000L

    /** Where the picker opens when nothing is chosen yet. */
    fun defaultPick(today: java.time.LocalDate): java.time.LocalDate = today.minusYears(18)

    /** Days the picker lets through: nothing after today. */
    fun pickable(ms: Long, today: java.time.LocalDate): Boolean = !fromPickerMillis(ms).isAfter(today)

    /**
     * Ask for the date of birth before the ID check? Yes when the profile has none and the server says so
     * (`dob_set` false). Status not known (not loaded, or a 7.0 server): don't block; the server's 409 decides ([needsDob]).
     */
    fun missing(meDob: String?, statusDobSet: Boolean?): Boolean = meDob.isNullOrBlank() && statusDobSet == false
}

/** A button on a failed ID result. */
enum class IdAction(val label: String) {
    EDIT_DOB("Edit date of birth"),
    EDIT_NAME("Edit name"),
    RETAKE("Retake"),
    DIFFERENT_ID("Use a different ID"),
}

/**
 * The buttons for a failed ID check, first = the main one. The server's [reason] is shown verbatim and decides;
 * [dobMatch] (`dob_match.result`) only when there is no reason.
 */
fun idActions(reason: String?, dobMatch: String? = null): List<IdAction> {
    val r = reason.orEmpty().lowercase()
    return when {
        "already linked" in r -> listOf(IdAction.DIFFERENT_ID)
        // 7.3 §C: this ID type is not one Hey takes (422). A sharper photo won't help; a different ID will.
        "isn't accepted" in r || "is not accepted" in r -> listOf(IdAction.DIFFERENT_ID)
        // 7.3 §C: the date of birth could not be READ. The profile's date is not in question — the photo is.
        // (This has to come before the "date of birth" test below, which that reason also matches.)
        unreadable(r) -> listOf(IdAction.RETAKE)
        "date of birth" in r || (r.isBlank() && dobMatch == "mismatch") -> listOf(IdAction.EDIT_DOB, IdAction.RETAKE)
        "expired" in r -> listOf(IdAction.RETAKE)
        "name" in r -> listOf(IdAction.EDIT_NAME, IdAction.RETAKE)
        else -> listOf(IdAction.RETAKE)
    }
}

/** A reason that says the server couldn't read the card, rather than that what it read was wrong. */
private fun unreadable(lowercased: String): Boolean =
    "couldn't read" in lowercased || "could not read" in lowercased || "sharper photo" in lowercased

/** The line under the server's reason. */
fun idHint(actions: List<IdAction>, reason: String? = null): String {
    val r = reason.orEmpty().lowercase()
    return when {
        // 7.3 §C: an ID type Hey doesn't take — say so, don't blame the photo.
        IdAction.DIFFERENT_ID in actions && ("isn't accepted" in r || "is not accepted" in r) ->
            "Hey takes an Aadhaar, a passport, a national ID card or a driving licence — an ID that carries your date of birth."
        IdAction.DIFFERENT_ID in actions -> "An ID can verify one Hey account only. Use a different ID of your own."
        IdAction.EDIT_DOB in actions -> "Change your date of birth to the one on your ID, or retake the photo if it was read wrongly."
        IdAction.EDIT_NAME in actions -> "Change your profile name to the name on your ID, or retake the photo if it was read wrongly."
        // 7.3 §C: the date of birth couldn't be read — the whole card, in focus, in good light.
        unreadable(r) -> "Lay the whole card flat in good light and fill the frame with it, so the small print is sharp."
        "expired" in r -> "Use an ID that is still valid."
        else -> "Retake the photo and try again."
    }
}

/** POST /api/verify/id answered 409 "Add your date of birth first": take the person to the date of birth field. */
fun needsDob(code: Int, message: String?): Boolean = code == 409 && message.orEmpty().contains("date of birth", ignoreCase = true)

/**
 * 7.3 §C: POST /api/verify/id answered 422 "This ID isn't accepted" — the ID TYPE is the problem, not the photo,
 * so the way out is a different kind of ID (one that carries a date of birth), never "Try again".
 */
fun needsDifferentId(code: Int, message: String?): Boolean = code == 422 && message.orEmpty().let {
    it.contains("isn't accepted", ignoreCase = true) || it.contains("is not accepted", ignoreCase = true)
}

// ---- 7.3 §D: identity recovery — the same person on a new number (pure; tested in kc/work/PureTest.kt) ----

/**
 * The old account this ID already verified. Sent with `status: "recover"` when the face, the name AND the date of
 * birth on the new account all agree with it. [token] is short-lived (15 minutes), single-use and signed.
 */
@Serializable
data class RecoverOut(
    @SerialName("masked_phone") val maskedPhone: String = "",
    @SerialName("created_at") val createdAt: String? = null,
    val token: String = "",
)

/** POST /api/verify/recover: deletes the OLD account completely, then verifies this one. */
@Serializable
data class RecoverIn(val token: String, val confirm: String = Recovery.CONFIRM)

object Recovery {
    /** The word the person has to type before the old account is deleted. */
    const val CONFIRM = "DELETE"

    /** What the old account loses, in the order the confirmation screen lists it. */
    val DELETES: List<String> = listOf(
        "Every chat and message on it",
        "Its groups and communities",
        "Its connections and invite code",
        "Its profile, photo and username",
        "Its face check and ID details",
    )

    /**
     * The recovery offer in an ID result, or null. Anything missing — a different status, no payload, no token —
     * is not an offer: the screen that deletes an account is never shown on a guess.
     */
    fun of(r: IdResult?): RecoverOut? {
        if (r == null || r.status != "recover") return null
        val rec = r.recover ?: return null
        return rec.takeIf { it.token.isNotBlank() && it.maskedPhone.isNotBlank() }
    }

    /** The typed confirmation: exactly DELETE (spaces around it forgiven), nothing else, case included. */
    fun confirmed(typed: String?): Boolean = typed?.trim() == CONFIRM

    /** "4 Mar 2026" — the day the old account was made, for the confirmation screen. "" if the server sent none. */
    fun whenMade(createdAt: String?): String = longDate(createdAt)
}

// ---- 7.3 §F: Log in / Create account (pure; tested in kc/work/PureTest.kt) ----

/** What the person chose on the first screen. Sent as `intent` with POST /api/auth/start. */
enum class AuthIntent(val wire: String, val title: String) {
    LOGIN("login", "Log in"),
    SIGNUP("signup", "Create account"),
}

/** The way out of a wrong-intent error: the server's words, and the other intent to offer. */
data class AuthOffer(val message: String, val switchTo: AuthIntent, val label: String)

/**
 * `/api/auth/start` refused because the number doesn't suit the stated intent: 404 while logging in (no account
 * here) → offer Create account; 409 while signing up (there already is one) → offer Log in. Any other code, or
 * the error for the intent that wasn't stated, is not an offer — the reply never says whether a number is
 * registered except for the intent the caller named (SEC-011).
 */
fun authOffer(code: Int, message: String?, intent: AuthIntent?): AuthOffer? = when {
    // A 404 is also what a wrong server address looks like, so the "no account here" offer is made ONLY when the
    // server's own detail really says that. Any other 404 keeps the "that isn't a Hey server" wording, because
    // telling someone to create an account on an address that isn't Hey sends them nowhere.
    code == 404 && intent == AuthIntent.LOGIN && saysNoAccount(message) ->
        AuthOffer(message.orEmpty(), AuthIntent.SIGNUP, AuthIntent.SIGNUP.title)
    // A 409 from /api/auth/start can only mean the number is taken, so it needs no such guard.
    code == 409 && intent == AuthIntent.SIGNUP -> AuthOffer(
        message?.takeIf { it.isNotBlank() } ?: "This number already has a Hey account. Log in instead.",
        AuthIntent.LOGIN, AuthIntent.LOGIN.title,
    )
    else -> null
}

/** Does the server's 404 detail actually say there is no account on this number (rather than "no such server")? */
private fun saysNoAccount(message: String?): Boolean {
    val m = message.orEmpty().lowercase()
    if (m.isBlank()) return false
    if ("no hey account" in m) return true
    return "account" in m && ("create one" in m || "create an account" in m || "not registered" in m || "isn't registered" in m)
}
