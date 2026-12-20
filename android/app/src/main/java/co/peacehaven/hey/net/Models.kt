package co.peacehaven.hey.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import co.peacehaven.hey.crypto.Envelope
import java.time.Instant
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

// These mirror the server's JSON (hey-server/app/schemas.py).

@Serializable
data class Health(val ok: Boolean = false, val app: String = "", val version: String = "", @SerialName("demo_otp") val demoOtp: Boolean = false)

/** 7.3 §F: [intent] "login" | "signup" ([co.peacehaven.hey.net.AuthIntent]); absent = the pre-7.3 behaviour. */
@Serializable
data class StartIn(val phone: String, val intent: String? = null)

@Serializable
data class StartOut(val phone: String, @SerialName("is_new") val isNew: Boolean, @SerialName("demo_code") val demoCode: String? = null, val code: String? = null)

/** `GET /api/geo` — server-side geo detection of the client's country. */
@Serializable
data class GeoOut(val country: String? = null)

/** One entry from `GET /api/countries`. */
@Serializable
data class CountryInfo(val name: String, val code: String, @SerialName("dial_code") val dialCode: String)

/**
 * 8.0 §A: [termsVersion] is the version string of the Terms the person ticked the box for, from
 * `GET /api/legal/version`. NULL IS OMITTED from the body (`explicitNulls = false`), which matters: a server
 * before 8.0 forbids fields it doesn't know, so an unknown version must not be sent at all ([Terms.versionToSend]).
 */
@Serializable
data class VerifyIn(val phone: String, val code: String, @SerialName("terms_version") val termsVersion: String? = null)

@Serializable
data class Me(
    val id: String,
    val phone: String,
    val name: String = "",
    val username: String? = null,
    val headline: String = "",
    val bio: String = "",
    val company: String = "",
    val title: String = "",
    val location: String = "",
    val website: String = "",
    @SerialName("has_avatar") val hasAvatar: Boolean = false,
    @SerialName("face_verified") val faceVerified: Boolean = false,
    @SerialName("id_verified") val idVerified: Boolean = false,
    val verified: Boolean = false,
    @SerialName("profile_complete") val profileComplete: Boolean = false,
    @SerialName("read_receipts") val readReceipts: Boolean = true,
    val discoverable: Boolean = true,
    val alias: String? = null,
    @SerialName("alias_enabled") val aliasEnabled: Boolean = true,
    /** When an emergency wipe (FEATURES-5.1 §5) last ran for this account, or null. */
    @SerialName("sos_wiped_at") val sosWipedAt: String? = null,
    @SerialName("profile_photo_visibility") val profilePhotoVisibility: String = "everyone",
    @SerialName("last_seen_visibility") val lastSeenVisibility: String = "everyone",
    @SerialName("about_visibility") val aboutVisibility: String = "everyone",
    /** 7.1: date of birth, "YYYY-MM-DD" ([Dob]). Private: only ever returned for the signed-in account. Null until set. */
    val dob: String? = null,
    /**
     * 8.0 §A: has this account accepted the CURRENT version of the Terms? False puts the "We've updated our Terms"
     * screen in front of the app ([Terms.needsReconsent]). Null from a server before 8.0 — then nothing is asked.
     */
    @SerialName("terms_current") val termsCurrent: Boolean? = null,
)

@Serializable
data class AuthOut(val token: String, val user: Me)

@Serializable
data class MePatch(
    val name: String? = null,
    val username: String? = null,
    val headline: String? = null,
    val bio: String? = null,
    val company: String? = null,
    val title: String? = null,
    val location: String? = null,
    val website: String? = null,
    @SerialName("read_receipts") val readReceipts: Boolean? = null,
    val discoverable: Boolean? = null,
    @SerialName("profile_photo_visibility") val profilePhotoVisibility: String? = null,
    @SerialName("last_seen_visibility") val lastSeenVisibility: String? = null,
    @SerialName("about_visibility") val aboutVisibility: String? = null,
    /** 7.1: "YYYY-MM-DD"; the server refuses under 13 (422) and takes the ID seal away when it changes. */
    val dob: String? = null,
)

@Serializable
data class UsernameCheck(val username: String, val available: Boolean, val reason: String? = null)

@Serializable
data class Alias(val alias: String, val enabled: Boolean, @SerialName("qr_text") val qrText: String, @SerialName("rotated_at") val rotatedAt: String? = null)

@Serializable
data class AliasPatch(val enabled: Boolean)

/** relation: none | outgoing | incoming | connected | blocked */
@Serializable
data class Person(
    val id: String,
    val name: String,
    val username: String? = null,
    val headline: String = "",
    val company: String = "",
    val title: String = "",
    val verified: Boolean = false,
    @SerialName("has_avatar") val hasAvatar: Boolean = false,
    val online: Boolean = false,
    val relation: String = "none",
    @SerialName("request_id") val requestId: String? = null,
) {
    val first: String get() = name.trim().substringBefore(' ').ifBlank { "them" }
    val roleLine: String get() = listOf(title, company).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { headline }
}

@Serializable
data class Profile(
    val id: String,
    val name: String,
    val username: String? = null,
    val headline: String = "",
    val company: String = "",
    val title: String = "",
    val verified: Boolean = false,
    @SerialName("has_avatar") val hasAvatar: Boolean = false,
    val online: Boolean = false,
    val relation: String = "none",
    @SerialName("request_id") val requestId: String? = null,
    val bio: String = "",
    val location: String = "",
    val website: String = "",
    @SerialName("connected_at") val connectedAt: String? = null,
    @SerialName("member_since") val memberSince: String = "",
) {
    val first: String get() = name.trim().substringBefore(' ').ifBlank { "them" }
    val roleLine: String get() = listOf(title, company).filter { it.isNotBlank() }.joinToString(" · ")
    fun asPerson() = Person(id, name, username, headline, company, title, verified, hasAvatar, online, relation, requestId)
}

@Serializable
data class ConnRequest(val id: String, val person: Person, val via: String = "search", @SerialName("created_at") val createdAt: String)

@Serializable
data class Requests(val incoming: List<ConnRequest> = emptyList(), val outgoing: List<ConnRequest> = emptyList())

@Serializable
data class RequestIn(val to: String? = null, val alias: String? = null)

@Serializable
data class Policy(
    @SerialName("allow_messages") val allowMessages: Boolean = true,
    @SerialName("allow_images") val allowImages: Boolean = true,
    @SerialName("allow_files") val allowFiles: Boolean = true,
    @SerialName("allow_audio") val allowAudio: Boolean = true,
    @SerialName("allow_video") val allowVideo: Boolean = true,
    @SerialName("allow_voice_calls") val allowVoiceCalls: Boolean = true,
    @SerialName("allow_video_calls") val allowVideoCalls: Boolean = true,
    @SerialName("require_face") val requireFace: Boolean = false,
)

@Serializable
data class PolicyPatch(
    @SerialName("allow_messages") val allowMessages: Boolean? = null,
    @SerialName("allow_images") val allowImages: Boolean? = null,
    @SerialName("allow_files") val allowFiles: Boolean? = null,
    @SerialName("allow_audio") val allowAudio: Boolean? = null,
    @SerialName("allow_video") val allowVideo: Boolean? = null,
    @SerialName("allow_voice_calls") val allowVoiceCalls: Boolean? = null,
    @SerialName("allow_video_calls") val allowVideoCalls: Boolean? = null,
    @SerialName("require_face") val requireFace: Boolean? = null,
)

@Serializable
data class Permissions(val mine: Policy = Policy(), val theirs: Policy = Policy())

@Serializable
data class Contact(
    val id: String,
    val name: String,
    val username: String? = null,
    val headline: String = "",
    val company: String = "",
    val title: String = "",
    val verified: Boolean = false,
    @SerialName("has_avatar") val hasAvatar: Boolean = false,
    val online: Boolean = false,
    @SerialName("last_seen") val lastSeen: String? = null,
    @SerialName("connected_at") val connectedAt: String,
    val via: String = "search",
    val mine: Policy = Policy(),
    val theirs: Policy = Policy(),
) {
    val first: String get() = name.trim().substringBefore(' ').ifBlank { "them" }
    val roleLine: String get() = listOf(title, company).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { headline }
}

/**
 * kind: text | image | viewonce | file | audio | video. Since v5 there is no text: the content is in [envelope], the
 * encrypted copy for THIS device (null if none was made for it). The view model opens it (PROTOCOL.md §2).
 *
 * [kind] is what the message IS: once it has been opened, the kind sealed inside it, never the server's column
 * ([serverKind]); see [SealedKind] (SECURITY-AUDIT.md B1).
 */
@Serializable
data class Message(
    val id: Long,
    @SerialName("sender_id") val senderId: String,
    @SerialName("recipient_id") val recipientId: String,
    /** The server's plaintext `kind` column. Untrusted: read [kind]. Only "what the server sees" should show this. */
    @SerialName("kind") val serverKind: String,
    val envelope: Envelope? = null,
    @SerialName("attachment_id") val attachmentId: String? = null,
    val filename: String? = null,
    val size: Long = 0,
    @SerialName("duration_ms") val durationMs: Long = 0,
    @SerialName("created_at") val createdAt: String,
    val read: Boolean = false,
    val opened: Boolean = false,
    val deleted: Boolean = false,
    val flag: String? = null, // "camera": a phone was pointed at this view-once photo
    /** Disappearing messages (5.1 §1): the server deletes it at this time; the app hides it to the second. */
    @SerialName("expires_at") val expiresAt: String? = null,
    /** Scheduled (5.1 §7): only my own devices see it until [deliverAt]. */
    val scheduled: Boolean = false,
    @SerialName("deliver_at") val deliverAt: String? = null,
) {
    /** What this message is: the sealed kind once opened, the server's [serverKind] until then (B1). */
    val kind: String get() = SealedKind.kindOf("message", id, serverKind, envelope)

    /** True when the opened message says it is something other than what the server labelled it: tampering. */
    val kindTampered: Boolean get() = SealedKind.tampered(serverKind, SealedKind.factOf(envelope))
}

/**
 * SECURITY-AUDIT.md B1: what a message IS comes from inside the envelope, never from the server.
 *
 * The server stores `kind` in a plaintext column it controls, and the envelope's associated data does not bind it
 * (PROTOCOL.md §2). One `UPDATE messages SET kind='image'` used to turn a view-once photo into an ordinary one. The
 * sender seals `t` and `kind` inside the plaintext (§2.1), which the AEAD does authenticate, so after a message is
 * opened that sealed value is the only one that counts:
 *
 *  - sealed `t:"text"` → "text"; sealed `t:"file"` → its sealed `kind`, whatever the server says.
 *  - a sealed file kind this version doesn't know → "file", but never weaker than "viewonce" if the server said so.
 *  - not opened yet (or no envelope, or it didn't open) → the server's kind, the only thing there is. Such a message
 *    has no content to show anyway; every path that shows content opens it first, which records the sealed kind.
 *  - any opened message whose server kind differs is tampering: logged once (message id and the two kinds — no
 *    content), and [Message.kindTampered] says so.
 *
 * [E2ee.open][co.peacehaven.hey.crypto.E2ee.open] records each opened envelope's sealed `t`/`kind` here; [Message.kind]
 * and [GroupMessage.kind] read it, keyed by the message's own envelope (copies of a message keep their envelope, so
 * they keep the verdict). The app swaps in a Compose snapshot map ([useStore]) so a screen already showing a message
 * redraws the moment its sealed kind is known.
 */
object SealedKind {
    /** What one envelope's sealed plaintext said: `t` ("text" | "file") and, for a file, `kind`. */
    data class Fact(val t: String, val kind: String?)

    /** The file kinds this version knows (§2.1). */
    val FILE_KINDS: Set<String> = setOf("image", "video", "audio", "file", "viewonce")

    /** The kind to act on. [fact] null = not opened: only the server's word exists. */
    fun effective(serverKind: String, fact: Fact?): String = when {
        fact == null -> serverKind
        fact.t == "text" -> "text"
        fact.t == "file" -> when {
            fact.kind != null && fact.kind in FILE_KINDS -> fact.kind
            serverKind == "viewonce" -> "viewonce"
            else -> "file"
        }
        else -> serverKind // E2ee never records any other `t` (decode rejects it)
    }

    /** The opened message disagrees with the server's label. */
    fun tampered(serverKind: String, fact: Fact?): Boolean = fact != null && effective(serverKind, fact) != serverKind

    /** Where tampering is reported. No message content ever reaches it. */
    @Volatile var onTamper: (String) -> Unit = { System.err.println(it) }

    @Volatile private var facts: MutableMap<Envelope, Fact> = java.util.concurrent.ConcurrentHashMap()
    private val reported: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()

    /** Use [store] (thread-safe) for the facts from now on, keeping any already recorded. */
    fun useStore(store: MutableMap<Envelope, Fact>) {
        store.putAll(facts)
        facts = store
    }

    /** Called by E2ee for every envelope that opened. */
    fun record(env: Envelope, t: String, kind: String?) {
        val fact = Fact(t, kind)
        if (facts[env] != fact) facts[env] = fact
    }

    fun factOf(env: Envelope?): Fact? = env?.let { facts[it] }

    /** [effective] for one message, logging the first time a mismatch is seen for it. */
    fun kindOf(what: String, id: Long, serverKind: String, env: Envelope?): String {
        val fact = factOf(env)
        val kind = effective(serverKind, fact)
        if (fact != null && kind != serverKind && reported.add("$what:$id")) {
            onTamper("Hey: $what $id was relabelled by the server (server kind \"$serverKind\", sealed kind \"$kind\"); using the sealed kind")
        }
        return kind
    }
}

/** 7.3 §B: why a view-once photo was closed — "camera" | "screenshot". */
@Serializable
data class FlagIn(val reason: String = "camera")

// ---- linked devices ----

/** A signed-in device. [active] = certified by the account identity key; [signPk] = its own Ed25519 key (base64url). */
@Serializable
data class Device(
    val id: String,
    val name: String,
    val kind: String = "web",
    @SerialName("created_at") val createdAt: String,
    @SerialName("last_seen") val lastSeen: String? = null,
    val current: Boolean = false,
    val active: Boolean = false,
    val fingerprint: String? = null,
    @SerialName("sign_pk") val signPk: String? = null,
)

@Serializable
data class LinkApproveIn(val code: String)

/** What the phone needs to certify a newly linked browser (§4.2). */
@Serializable
data class LinkKeys(@SerialName("device_id") val deviceId: String, @SerialName("sign_pk") val signPk: String)

@Serializable
data class LinkApproveOut(val id: String, val name: String, val kind: String = "web", val keys: LinkKeys? = null)

// ---- end-to-end keys (PROTOCOL.md §4, §5.1) ----

@Serializable
data class DeviceKeysIn(
    val kind: String = "phone",
    val name: String? = null,
    @SerialName("sign_pk") val signPk: String,
    @SerialName("spk_id") val spkId: Int,
    @SerialName("spk_pk") val spkPk: String,
    @SerialName("spk_sig") val spkSig: String,
    val cert: String? = null,
)

@Serializable
data class DeviceRegisterOut(val device: Device, val token: String)

@Serializable
data class CertifyIn(@SerialName("device_id") val deviceId: String, val cert: String)

@Serializable
data class PrekeyIn(@SerialName("spk_id") val spkId: Int, @SerialName("spk_pk") val spkPk: String, @SerialName("spk_sig") val spkSig: String)

@Serializable
data class BundleDevice(
    @SerialName("device_id") val deviceId: String,
    val kind: String = "web",
    @SerialName("sign_pk") val signPk: String,
    val cert: String = "",
    @SerialName("spk_id") val spkId: Int,
    @SerialName("spk_pk") val spkPk: String,
    @SerialName("spk_sig") val spkSig: String,
)

/** `GET /api/keys/{user}`: the account identity (null until their phone registers) and its active devices. */
@Serializable
data class Bundle(
    @SerialName("user_id") val userId: String,
    @SerialName("identity_pk") val identityPk: String? = null,
    val devices: List<BundleDevice> = emptyList(),
)

// ---- groups & communities ----

@Serializable
data class GroupIn(val name: String, val description: String = "", val kind: String = "group", @SerialName("parent_id") val parentId: String? = null, val members: List<String> = emptyList())

@Serializable
data class GroupPatch(
    val name: String? = null,
    val description: String? = null,
    @SerialName("disappearing_seconds") val disappearingSeconds: Int? = null,
)

@Serializable
data class GroupMember(val id: String, val name: String, val username: String? = null, val verified: Boolean = false, @SerialName("has_avatar") val hasAvatar: Boolean = false, val role: String = "member", val online: Boolean = false)

@Serializable
data class GroupMessage(
    val id: Long,
    @SerialName("group_id") val groupId: String,
    @SerialName("sender_id") val senderId: String? = null,
    @SerialName("sender_name") val senderName: String = "",
    /** The server's plaintext `kind` column. Untrusted: read [kind] (B1, [SealedKind]). */
    @SerialName("kind") val serverKind: String,
    /** Only server-made `system` messages carry text; user messages are in [envelope]. */
    val text: String? = null,
    val envelope: Envelope? = null,
    @SerialName("attachment_id") val attachmentId: String? = null,
    val filename: String? = null,
    val size: Long = 0,
    @SerialName("duration_ms") val durationMs: Long = 0,
    @SerialName("created_at") val createdAt: String,
    val deleted: Boolean = false,
    @SerialName("expires_at") val expiresAt: String? = null,
    val scheduled: Boolean = false,
    @SerialName("deliver_at") val deliverAt: String? = null,
) {
    /** What this message is: the sealed kind once opened, the server's [serverKind] until then (B1). */
    val kind: String get() = SealedKind.kindOf("group message", id, serverKind, envelope)

    /** True when the opened message says it is something other than what the server labelled it: tampering. */
    val kindTampered: Boolean get() = SealedKind.tampered(serverKind, SealedKind.factOf(envelope))
}

@Serializable
data class Group(
    val id: String,
    val name: String,
    val description: String = "",
    val kind: String = "group",
    @SerialName("parent_id") val parentId: String? = null,
    @SerialName("has_avatar") val hasAvatar: Boolean = false,
    @SerialName("created_by") val createdBy: String = "",
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("member_count") val memberCount: Int = 0,
    @SerialName("my_role") val myRole: String? = null,
    val unread: Int = 0,
    @SerialName("last_message") val lastMessage: GroupMessage? = null,
    val groups: List<Group> = emptyList(),
    @SerialName("disappearing_seconds") val disappearingSeconds: Int = 0,
    @SerialName("pinned_message_id") val pinnedMessageId: Long? = null,
) {
    val isCommunity: Boolean get() = kind == "community"
    val isMember: Boolean get() = myRole != null
    val isAdmin: Boolean get() = myRole == "admin"
}

@Serializable
data class GroupMessageIn(
    val kind: String,
    @SerialName("attachment_id") val attachmentId: String? = null,
    val envelopes: List<Envelope>,
    /** ISO time for a scheduled message (5.1 §7); null = send now. */
    @SerialName("deliver_at") val deliverAt: String? = null,
    /** Night 2, wave 3: this message's own id, the same on every retry of it, so the server stores it once (net/SendAttempt.kt). */
    @SerialName("client_id") val clientId: String? = null,
)

@Serializable
data class MembersIn(val members: List<String>)

@Serializable
data class MessageIn(
    val to: String,
    val kind: String,
    @SerialName("attachment_id") val attachmentId: String? = null,
    val envelopes: List<Envelope>,
    /** ISO time for a scheduled message (5.1 §7); null = send now. */
    @SerialName("deliver_at") val deliverAt: String? = null,
    /** Night 2, wave 3: this message's own id, the same on every retry of it, so the server stores it once (net/SendAttempt.kt). */
    @SerialName("client_id") val clientId: String? = null,
)

@Serializable
data class ReadIn(@SerialName("with_user") val withUser: String, @SerialName("up_to") val upTo: Long)

@Serializable
data class Conversation(
    val contact: Contact,
    @SerialName("last_message") val lastMessage: Message? = null,
    val unread: Int = 0,
    @SerialName("disappearing_seconds") val disappearingSeconds: Int = 0,
    @SerialName("pinned_message_id") val pinnedMessageId: Long? = null,
)

@Serializable
data class UploadOut(val id: String, val size: Long = 0, val kind: String = "")

@Serializable
data class CallIn(val to: String, val kind: String)

/** status: ringing | connected | ended | missed | declined */
@Serializable
data class Call(
    val id: String,
    @SerialName("caller_id") val callerId: String,
    @SerialName("callee_id") val calleeId: String,
    val kind: String,
    val status: String,
    @SerialName("created_at") val createdAt: String,
    @SerialName("answered_at") val answeredAt: String? = null,
    @SerialName("ended_at") val endedAt: String? = null,
    val person: Person? = null,
    val incoming: Boolean = false,
) {
    val active: Boolean get() = status == "ringing" || status == "connected"
    val isVideo: Boolean get() = kind == "video"
}

// ---- 5.1: disappearing messages, emergency wipe, link check (FEATURES-5.1.md) ----

@Serializable
data class DisappearIn(val seconds: Int)

/** `GET/PUT /api/me/sos`. [afterSeconds] 0 = off. Times are ISO (UTC). */
@Serializable
data class Sos(
    @SerialName("after_seconds") val afterSeconds: Long = 0,
    @SerialName("last_sent_at") val lastSentAt: String? = null,
    @SerialName("wipe_at") val wipeAt: String? = null,
    val warned: Boolean = false,
)

@Serializable
data class SosIn(@SerialName("after_seconds") val afterSeconds: Long)

@Serializable
data class WipeNowIn(val confirm: String = "WIPE")

@Serializable
data class LinkResolveIn(val url: String)

/** What the server found when it followed a link (§9). [hops] is every URL in the chain, ending with [finalUrl]. */
@Serializable
data class LinkResolveOut(
    @SerialName("final_url") val finalUrl: String? = null,
    val hops: List<String> = emptyList(),
    val status: Int? = null,
    /** Set when the chain stopped early (redirect into a private address, too many redirects, no answer). */
    val error: String? = null,
)

/** `GET /api/messages/scheduled`: one of my pending messages. [chat] "direct" ([to] set) or "group" ([groupId] set). */
@Serializable
data class ScheduledOut(
    val id: Long,
    val chat: String = "direct",
    val to: String? = null,
    @SerialName("group_id") val groupId: String? = null,
    val kind: String = "text",
    val envelope: Envelope? = null,
    @SerialName("attachment_id") val attachmentId: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("deliver_at") val deliverAt: String? = null,
)

@Serializable
data class IceServer(val urls: List<String>, val username: String? = null, val credential: String? = null)

// ---- time helpers ---------------------------------------------------------------

/** Server times are ISO-8601 in UTC ("…Z" or "+00:00"; naive means UTC). */
fun parseTime(s: String?): Instant? {
    if (s.isNullOrBlank()) return null
    return runCatching { OffsetDateTime.parse(s).toInstant() }.getOrNull()
        ?: runCatching { LocalDateTime.parse(s).toInstant(ZoneOffset.UTC) }.getOrNull()
}

/**
 * Follows the phone's 12/24-hour setting (Settings > System > Date & time). Set from Android by HeyApplication at
 * start and by MainActivity on resume, since the setting can change while Hey runs. 8.1: times were always 24-hour,
 * so a phone showing "3:52" in its status bar showed "15:52" on the message beside it.
 */
object Clock24 {
    @Volatile var enabled: Boolean = true
    fun pattern(): String = if (enabled) "HH:mm" else "h:mm a"
    fun format(t: java.time.temporal.TemporalAccessor): String =
        DateTimeFormatter.ofPattern(pattern(), java.util.Locale.getDefault()).format(t)
}
private val DAY = DateTimeFormatter.ofPattern("d MMM")
private val DAY_YEAR = DateTimeFormatter.ofPattern("d MMM yyyy")

/** "14:05" today, "Yest." yesterday, otherwise "3 Nov". */
fun shortTime(s: String?): String {
    val t = parseTime(s) ?: return ""
    val zone = ZoneId.systemDefault()
    val d = t.atZone(zone)
    val today = java.time.LocalDate.now(zone)
    return when (d.toLocalDate()) {
        today -> Clock24.format(d)
        today.minusDays(1) -> "Yest."
        else -> d.format(DAY)
    }
}

fun clockTime(s: String?): String = parseTime(s)?.atZone(ZoneId.systemDefault())?.let { Clock24.format(it) } ?: ""

fun longDate(s: String?): String = parseTime(s)?.atZone(ZoneId.systemDefault())?.format(DAY_YEAR) ?: ""

/** "Today", "Yesterday" or "3 Nov" for the separators in a chat. */
fun dayLabel(s: String?): String {
    val t = parseTime(s) ?: return ""
    val zone = ZoneId.systemDefault()
    val day = t.atZone(zone).toLocalDate()
    val today = java.time.LocalDate.now(zone)
    return when (day) {
        today -> "Today"
        today.minusDays(1) -> "Yesterday"
        else -> day.format(DAY)
    }
}

fun lastSeenText(s: String?): String {
    val t = parseTime(s) ?: return "Offline"
    val mins = (Instant.now().epochSecond - t.epochSecond) / 60
    return when {
        mins < 1 -> "Last seen just now"
        mins < 60 -> "Last seen $mins min ago"
        else -> "Last seen " + shortTime(s).let { if (it.contains(':')) "today at $it" else it }
    }
}

fun durationText(ms: Long): String {
    val total = (ms / 1000).toInt()
    return "%d:%02d".format(total / 60, total % 60)
}

fun sizeText(bytes: Long): String = when {
    bytes >= 1_048_576 -> "%.1f MB".format(bytes / 1_048_576.0)
    bytes >= 1024 -> "${bytes / 1024} KB"
    else -> "$bytes B"
}

/** POST /api/push/register on Android: exactly these two fields — the server's model is strict. */
@Serializable
data class PushRegisterIn(val platform: String, val token: String)

/** [push] false: the server has no FCM credentials yet, so it accepted the token but will not push. */
@Serializable
data class PushRegisterOut(val ok: Boolean = false, val push: Boolean = false)
