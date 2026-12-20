package co.peacehaven.hey.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.io.IOException
import java.util.concurrent.TimeUnit

/** A problem the person should see, already worded for them. [retryAfterSeconds]: from a 429's Retry-After header. */
class ApiError(message: String, val code: Int = 0, val retryAfterSeconds: Long? = null, val next: String? = null) : Exception(message)

val json = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    coerceInputValues = true
    encodeDefaults = true
}

/**
 * Talks to the Hey server over HTTPS (REST) and a WebSocket (live events).
 * [base] is like "https://quiet-lake-1234.trycloudflare.com" (no trailing slash).
 */
class Api(var base: String, var token: String?) {

    /** Night 2: replies to requests made before [endSession] are dropped as cancellations (net/SessionGate.kt). */
    private val gate = SessionGate()

    /**
     * Sign-out: forgets the token and turns every reply still on its way into a cancellation, so nothing of the old
     * session lands in the next one. A request already built (the logout call) has its Authorization header already.
     */
    fun endSession() {
        gate.end()
        token = null
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .pingInterval(25, TimeUnit.SECONDS) // keeps the WebSocket alive through the tunnel
        .build()

    /** Face / ID checks run models on the laptop's CPU (OCR can take a while): same pool, longer waits. */
    private val slowClient: OkHttpClient by lazy {
        client.newBuilder().readTimeout(120, TimeUnit.SECONDS).writeTimeout(120, TimeUnit.SECONDS).build()
    }

    private val jsonType = "application/json; charset=utf-8".toMediaType()

    // ---- low level ---------------------------------------------------------------

    private fun url(path: String): String = base + path

    private fun request(path: String): Request.Builder {
        val b = Request.Builder().url(url(path))
        token?.let { b.header("Authorization", "Bearer $it") }
        return b
    }

    private suspend fun call(req: Request, http: OkHttpClient = client): String = fromThisSession {
        withContext(Dispatchers.IO) { callNow(req, http) }
    }

    /** Runs one request; its answer — a reply OR an error, a late 401 included — is dropped if [endSession] ran meanwhile. */
    private suspend fun <T> fromThisSession(block: suspend () -> T): T {
        val ticket = gate.current
        // The request was built just before this, with no suspension in between: this is the token it carries.
        val sentWith = token
        val result = runCatching { block() }
        gate.check(ticket)
        val e = result.exceptionOrNull()
        if (e is ApiError && gate.replacedTokenRefused(e.code, sentWith, token)) {
            throw kotlinx.coroutines.CancellationException("Sent with a token this phone has since replaced")
        }
        return result.getOrThrow()
    }

    private fun callNow(req: Request, http: OkHttpClient): String {
        val response: Response = try {
            http.newCall(req).execute()
        } catch (e: IOException) {
            throw ApiError("Can't reach the server. Check the server address and that the laptop is running.")
        } catch (e: IllegalArgumentException) {
            throw ApiError("The server address doesn't look right.")
        }
        response.use { r ->
            // Night 2: the body is read from the network too. A connection that drops or times out after the headers
            // threw a bare IOException from here, past every `catch (e: ApiError)` — and through vm.checkUsername,
            // which catches only ApiError, into a LaunchedEffect: a crash while typing a username on a bad network.
            val body = try {
                r.body?.string().orEmpty()
            } catch (e: IOException) {
                throw ApiError("Can't reach the server. Check the server address and that the laptop is running.")
            }
            if (!r.isSuccessful) throw ApiError(errorText(r.code, body), r.code, retryAfter(r), nextStep(r.code, body))
            return body
        }
    }

    /** 409 from /api/verify/face/pose: the step the server is on (`next`, top level or inside `detail`). */
    private fun nextStep(code: Int, body: String): String? {
        if (code != 409) return null
        return runCatching {
            val o = json.parseToJsonElement(body).jsonObject
            ((o["next"] ?: (o["detail"] as? JsonObject)?.get("next")) as? JsonPrimitive)?.takeIf { it.isString }?.content
        }.getOrNull()
    }

    /** Retry-After in seconds (the header can also be an HTTP date; then it's ignored). */
    private fun retryAfter(r: Response): Long? = if (r.code == 429) r.header("Retry-After")?.trim()?.toLongOrNull() else null

    private suspend fun callBytes(req: Request): ByteArray = fromThisSession { withContext(Dispatchers.IO) {
        val response = try {
            client.newCall(req).execute()
        } catch (e: IOException) {
            throw ApiError("Can't reach the server.")
        }
        response.use { r ->
            try {
                if (!r.isSuccessful) throw ApiError(errorText(r.code, r.body?.string().orEmpty()), r.code)
                r.body?.bytes() ?: ByteArray(0)
            } catch (e: IOException) {
                throw ApiError("Can't reach the server.") // Night 2: as in call() — a download cut off half-way
            }
        }
    } }

    private fun errorText(code: Int, body: String): String {
        val detail = runCatching { json.parseToJsonElement(body).jsonObject["detail"] }.getOrNull()
        val text = when (detail) {
            is JsonPrimitive -> detail.content
            is JsonArray -> detail.firstOrNull()?.let { runCatching { it.jsonObject["msg"]?.jsonPrimitive?.content }.getOrNull() }
            is JsonObject -> runCatching { ((detail["detail"] ?: detail["message"]) as? JsonPrimitive)?.content }.getOrNull()
            else -> null
        }
        return when {
            // Rate limits: one wording everywhere (the face / ID checks allow 5 tries a day).
            code == 429 -> "Too many attempts. Try again later."
            // Phone-only actions (verification, certifying a device) refused for a browser token.
            code == 403 && text.isNullOrBlank() -> "Only your phone can do this."
            !text.isNullOrBlank() -> text
            code == 404 -> "The server address is reachable but it isn't a Hey server."
            code == 502 || code == 503 || code == 530 -> "The tunnel is up but the Hey server isn't running on the laptop."
            else -> "Something went wrong (error $code). Try again."
        }
    }

    private suspend inline fun <reified T> get(path: String): T =
        json.decodeFromString(call(request(path).get().build()))

    private suspend inline fun <reified I, reified T> post(path: String, body: I): T =
        json.decodeFromString(call(request(path).post(json.encodeToString(body).toRequestBody(jsonType)).build()))

    private suspend inline fun <reified T> postEmpty(path: String): T =
        json.decodeFromString(call(request(path).post("{}".toRequestBody(jsonType)).build()))

    private suspend fun postIgnore(path: String) {
        call(request(path).post("{}".toRequestBody(jsonType)).build())
    }

    // ---- endpoints -------------------------------------------------------------------

    suspend fun health(): Health {
        val h: Health = get("/api/health")
        if (!h.ok) throw ApiError("That address answered, but it isn't a Hey server.")
        return h
    }

    private suspend fun delete(path: String): String = call(request(path).delete().build())

    private fun getWithQuery(path: String, vararg params: Pair<String, String>): Request {
        val u = (url(path).toHttpUrlOrNull() ?: throw ApiError("The server address doesn't look right.")).newBuilder()
        params.forEach { (k, v) -> u.addQueryParameter(k, v) }
        val b = Request.Builder().url(u.build())
        token?.let { b.header("Authorization", "Bearer $it") }
        return b.get().build()
    }

    // geo + country list (called before sign-in, no token needed)
    suspend fun geo(): GeoOut = get("/api/geo")
    suspend fun countries(): List<CountryInfo> = get("/api/countries")

    /**
     * 8.0 §A: the version string each legal page declares. No token needed — it is read before sign-in, to be sent
     * back with the code. A server before 8.0 answers 404; the caller treats that as "no version" and sends none.
     */
    suspend fun legalVersion(): LegalVersion = get("/api/legal/version")

    /**
     * 8.0 §A: records a new acceptance for an account that is already signed in — the way out of the
     * "We've updated our Terms" screen. Needs the token.
     */
    suspend fun acceptTerms(version: String): LegalAcceptOut = post("/api/legal/accept", LegalAcceptIn(version))

    // sign-in
    /** 7.3 §F: [intent] "login" | "signup", or null for the pre-7.3 behaviour. */
    suspend fun start(phone: String, intent: String? = null): StartOut = post("/api/auth/start", StartIn(phone, intent))
    suspend fun verify(body: VerifyIn): AuthOut = post("/api/auth/verify", body)
    suspend fun logout() = postIgnore("/api/auth/logout")

    // ---- push (8.0 wave 3; server/app/routers/notifications.py) --------------------------------------------------

    /** Gives the server this phone's FCM token. The answer says whether the server can actually push to Android. */
    suspend fun registerPush(token: String): PushRegisterOut = post("/api/push/register", PushRegisterIn(platform = "android", token = token))

    /** Stops pushes to this phone (sign-out). */
    suspend fun unregisterPush() { delete("/api/push/register") }

    // my profile
    suspend fun me(): Me = get("/api/me")
    suspend fun patchMe(patch: MePatch): Me =
        json.decodeFromString(call(request("/api/me").patch(json.encodeToString(patch).toRequestBody(jsonType)).build()))
    suspend fun checkUsername(u: String): UsernameCheck = json.decodeFromString(call(getWithQuery("/api/username/check", "u" to u)))
    suspend fun setAvatar(bytes: ByteArray): Me = json.decodeFromString(call(request("/api/me/avatar").post(photoBody(bytes)).build()))
    suspend fun removeAvatar(): Me = json.decodeFromString(delete("/api/me/avatar"))
    /** v5.2: deletes the account and everything about it (verification data included). Every token stops working. */
    suspend fun deleteAccount() {
        call(request("/api/me").delete(json.encodeToString(DeleteAccountIn()).toRequestBody(jsonType)).build())
    }
    suspend fun avatar(userId: String): ByteArray = callBytes(request("/api/users/$userId/avatar").get().build())

    private fun photoBody(bytes: ByteArray): MultipartBody = MultipartBody.Builder().setType(MultipartBody.FORM)
        .addFormDataPart("file", "photo.jpg", bytes.toRequestBody("image/jpeg".toMediaType()))
        .build()

    // my invite alias + QR
    suspend fun alias(): Alias = get("/api/alias")
    suspend fun rotateAlias(): Alias = postEmpty("/api/alias/rotate")
    suspend fun setAliasEnabled(enabled: Boolean): Alias =
        json.decodeFromString(call(request("/api/alias").patch(json.encodeToString(AliasPatch(enabled)).toRequestBody(jsonType)).build()))

    // people + requests
    suspend fun people(query: String): List<Person> = json.decodeFromString(call(getWithQuery("/api/people", "q" to query)))
    suspend fun profile(userId: String): Profile = get("/api/people/$userId")
    suspend fun requests(): Requests = get("/api/requests")
    suspend fun sendRequest(to: String): Person = post("/api/requests", RequestIn(to = to))
    suspend fun sendRequestByAlias(alias: String): Person = post("/api/requests", RequestIn(alias = alias))
    suspend fun accept(requestId: String): Person = postEmpty("/api/requests/$requestId/accept")
    suspend fun decline(requestId: String) = postIgnore("/api/requests/$requestId/decline")
    suspend fun cancel(requestId: String) = postIgnore("/api/requests/$requestId/cancel")
    suspend fun block(userId: String) = postIgnore("/api/users/$userId/block")
    suspend fun unblock(userId: String) = postIgnore("/api/users/$userId/unblock")
    suspend fun blocks(): List<Person> = get("/api/blocks")

    // contacts + permissions
    suspend fun conversations(): List<Conversation> = get("/api/conversations")
    suspend fun removeContact(userId: String) = postIgnore("/api/contacts/$userId/remove")
    suspend fun permissions(userId: String): Permissions = get("/api/contacts/$userId/permissions")
    suspend fun setPermissions(userId: String, patch: PolicyPatch): Permissions =
        json.decodeFromString(call(request("/api/contacts/$userId/permissions").patch(json.encodeToString(patch).toRequestBody(jsonType)).build()))

    // messages
    suspend fun messages(userId: String): List<Message> = get("/api/messages/$userId?limit=200")
    suspend fun send(body: MessageIn): Message = post("/api/messages", body)
    suspend fun markRead(withUser: String, upTo: Long) {
        call(request("/api/messages/read").post(json.encodeToString(ReadIn(withUser, upTo)).toRequestBody(jsonType)).build())
    }
    suspend fun markOpened(messageId: Long): Message = postEmpty("/api/messages/$messageId/opened")
    suspend fun deleteMessage(messageId: Long): Message = json.decodeFromString(delete("/api/messages/$messageId"))

    /**
     * Uploads an attachment for one contact. `kind`: image | viewonce | file | audio | video (the server checks their
     * permissions with it). Since v5 the bytes are the encrypted blob (§2.2): octet-stream, no real name or duration.
     */
    suspend fun upload(to: String, bytes: ByteArray, contentType: String, kind: String, filename: String, durationMs: Long = 0): UploadOut {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("to", to)
            .addFormDataPart("kind", kind)
            .addFormDataPart("duration_ms", durationMs.toString())
            .addFormDataPart("file", filename, bytes.toRequestBody(contentType.toMediaType()))
            .build()
        return json.decodeFromString(call(request("/api/attachments").post(body).build()))
    }

    suspend fun attachment(id: String): ByteArray = callBytes(request("/api/attachments/$id").get().build())

    /** 7.3 §B: [reason] is "camera" or "screenshot"; the server tells the sender live. */
    suspend fun flagMessage(messageId: Long, reason: String = "camera"): Message = post("/api/messages/$messageId/flag", FlagIn(reason))

    // linked devices
    suspend fun devices(): List<Device> = get("/api/devices")
    suspend fun approveLink(code: String): LinkApproveOut = post("/api/devices/link/approve", LinkApproveIn(code))
    /** This token's device (the phone once it registered its keys), or null. */
    suspend fun currentDevice(): Device? = json.decodeFromString<Device?>(call(request("/api/devices/current").get().build()))

    // end-to-end keys (PROTOCOL.md §4, §5.1)
    suspend fun registerDevice(body: DeviceKeysIn): DeviceRegisterOut = post("/api/keys/device", body)
    suspend fun certify(deviceId: String, cert: String): Device = post("/api/keys/certify", CertifyIn(deviceId, cert))
    suspend fun rotatePrekey(body: PrekeyIn): Device = post("/api/keys/prekey", body)
    suspend fun keys(userId: String): Bundle = get("/api/keys/$userId")
    suspend fun groupKeys(groupId: String): List<Bundle> = get("/api/groups/$groupId/keys")
    suspend fun revokeDevice(id: String) { delete("/api/devices/$id") }

    // groups & communities
    suspend fun groups(): List<Group> = get("/api/groups")
    suspend fun group(id: String): Group = get("/api/groups/$id")
    suspend fun createGroup(body: GroupIn): Group = post("/api/groups", body)
    suspend fun editGroup(id: String, patch: GroupPatch): Group =
        json.decodeFromString(call(request("/api/groups/$id").patch(json.encodeToString(patch).toRequestBody(jsonType)).build()))
    suspend fun groupMembers(id: String): List<GroupMember> = get("/api/groups/$id/members")
    suspend fun addGroupMembers(id: String, members: List<String>): List<GroupMember> = post("/api/groups/$id/members", MembersIn(members))
    suspend fun joinGroup(id: String): Group = postEmpty("/api/groups/$id/join")
    suspend fun leaveGroup(id: String) = postIgnore("/api/groups/$id/leave")
    suspend fun removeGroupMember(id: String, userId: String) = postIgnore("/api/groups/$id/members/$userId/remove")
    suspend fun makeGroupAdmin(id: String, userId: String) = postIgnore("/api/groups/$id/members/$userId/admin")
    suspend fun groupMessages(id: String): List<GroupMessage> = get("/api/groups/$id/messages?limit=200")
    suspend fun sendGroupMessage(id: String, body: GroupMessageIn): GroupMessage = post("/api/groups/$id/messages", body)
    suspend fun markGroupRead(id: String, upTo: Long) = postIgnore("/api/groups/$id/read?up_to=$upTo")
    suspend fun deleteGroupMessage(id: String, messageId: Long): GroupMessage = json.decodeFromString(delete("/api/groups/$id/messages/$messageId"))
    suspend fun groupAvatar(id: String): ByteArray = callBytes(request("/api/groups/$id/avatar").get().build())
    suspend fun setGroupAvatar(id: String, bytes: ByteArray): Group = json.decodeFromString(call(request("/api/groups/$id/avatar").post(photoBody(bytes)).build()))
    suspend fun groupAttachment(id: String, attId: String): ByteArray = callBytes(request("/api/groups/$id/attachments/$attId").get().build())
    suspend fun uploadGroupFile(id: String, bytes: ByteArray, contentType: String, kind: String, filename: String, durationMs: Long = 0): UploadOut {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("file", filename, bytes.toRequestBody(contentType.toMediaType()))
            .build()
        return json.decodeFromString(call(request("/api/groups/$id/attachments?kind=$kind&duration_ms=$durationMs").post(body).build()))
    }

    // ---- 5.1 (FEATURES-5.1.md) ----
    private suspend inline fun <reified I> putIgnore(path: String, body: I) {
        call(request(path).put(json.encodeToString(body).toRequestBody(jsonType)).build())
    }

    private suspend inline fun <reified I> postIgnoreBody(path: String, body: I) {
        call(request(path).post(json.encodeToString(body).toRequestBody(jsonType)).build())
    }

    // §1 disappearing messages (groups: [editGroup] with disappearing_seconds)
    suspend fun setDisappearing(userId: String, seconds: Int) = putIgnore("/api/conversations/$userId/disappearing", DisappearIn(seconds))

    // §4 pins (one per conversation)
    suspend fun pinMessage(messageId: Long) = postIgnore("/api/messages/$messageId/pin")
    suspend fun unpinMessage(messageId: Long) { delete("/api/messages/$messageId/pin") }
    suspend fun pinGroupMessage(groupId: String, messageId: Long) = postIgnore("/api/groups/$groupId/messages/$messageId/pin")
    suspend fun unpinGroupMessage(groupId: String, messageId: Long) { delete("/api/groups/$groupId/messages/$messageId/pin") }

    // §7 scheduled messages: created with deliver_at in [send] / [sendGroupMessage]
    /** My pending scheduled messages in every chat, soonest first. */
    suspend fun scheduled(): List<ScheduledOut> = get("/api/messages/scheduled")
    suspend fun sendNow(messageId: Long) = postIgnore("/api/messages/$messageId/send-now")
    suspend fun cancelScheduled(messageId: Long) { delete("/api/messages/$messageId") }
    suspend fun sendGroupNow(groupId: String, messageId: Long) = postIgnore("/api/groups/$groupId/messages/$messageId/send-now")
    suspend fun cancelGroupScheduled(groupId: String, messageId: Long) { delete("/api/groups/$groupId/messages/$messageId") }

    // §5 emergency wipe
    suspend fun sos(): Sos = get("/api/me/sos")
    suspend fun setSos(afterSeconds: Long): Sos =
        json.decodeFromString(call(request("/api/me/sos").put(json.encodeToString(SosIn(afterSeconds)).toRequestBody(jsonType)).build()))
    suspend fun sosCheckin() = postIgnore("/api/me/sos/checkin")
    suspend fun sosWipeNow() = postIgnoreBody("/api/me/sos/wipe-now", WipeNowIn())

    /**
     * Report a person (POST /api/reports → 201, server/app/routers/reports.py). [bodyJson] is the encoded
     * `ui/ReportActions.kt` ReportIn: taken as JSON text so this file does not depend on the ui package (the kc
     * harnesses type-check Api.kt without it).
     */
    suspend fun report(bodyJson: String) {
        call(request("/api/reports").post(bodyJson.toRequestBody(jsonType)).build())
    }

    // §9 link check: the user's own server follows the redirects
    suspend fun resolveLink(url: String): LinkResolveOut = post("/api/links/resolve", LinkResolveIn(url))

    // calls
    suspend fun iceServers(): List<IceServer> = get("/api/calls/ice")
    suspend fun callHistory(): List<Call> = get("/api/calls")
    suspend fun activeCall(): Call? = json.decodeFromString<Call?>(call(request("/api/calls/active").get().build()))
    suspend fun startCall(to: String, video: Boolean): Call = post("/api/calls", CallIn(to, if (video) "video" else "audio"))
    suspend fun answerCall(id: String): Call = postEmpty("/api/calls/$id/answer")
    suspend fun declineCall(id: String): Call = postEmpty("/api/calls/$id/decline")
    suspend fun endCall(id: String): Call = postEmpty("/api/calls/$id/end")

    // ---- 6.0 face + ID verification (prod/VERIFY-CONTRACT.md); phone tokens only ----
    suspend fun verifyConsent(): OkOut = post("/api/verify/consent", ConsentIn())
    suspend fun verifyStatus(): VerifyStatus = get("/api/verify/status")
    suspend fun faceStart(): FaceStartOut = postEmpty("/api/verify/face/start")

    /**
     * 6.0.1 guided challenge: one small unmirrored frame (≤ 320 px, ≤ 60 KB) for the step on screen. A step mismatch
     * is a 409 [ApiError] whose [ApiError.next] is the server's current step.
     */
    suspend fun facePose(sessionId: String, step: String, jpeg: ByteArray): PoseOut {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("session_id", sessionId)
            .addFormDataPart("step", step)
            .addFormDataPart("frame", "frame.jpg", jpeg.toRequestBody(jpegType))
            .build()
        return json.decodeFromString(call(request("/api/verify/face/pose").post(body).build()))
    }

    /** Enrols the face (passed → face_verified). [frames] in challenge order, 2–4 per step, at most 16. */
    suspend fun faceVerify(sessionId: String, frames: List<FaceFrame>): FaceResult =
        json.decodeFromString(call(request("/api/verify/face").post(faceBody(sessionId, frames)).build(), slowClient))

    /** Same body as [faceVerify] with a new session: compares with the stored template (face gate, new phone). */
    suspend fun faceCheck(sessionId: String, frames: List<FaceFrame>): FaceCheckOut =
        json.decodeFromString(call(request("/api/verify/face/check").post(faceBody(sessionId, frames)).build(), slowClient))

    /** [docType]: auto | aadhaar | passport | national_id | driving_licence. JPEGs ≤ 2000 px, ≤ 3 MB. */
    suspend fun idVerify(docType: String, front: ByteArray, back: ByteArray?): IdResult {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("doc_type", docType)
            .addFormDataPart("front", "front.jpg", front.toRequestBody(jpegType))
        if (back != null) body.addFormDataPart("back", "back.jpg", back.toRequestBody(jpegType))
        return json.decodeFromString(call(request("/api/verify/id").post(body.build()).build(), slowClient))
    }

    /**
     * 7.3 §D: the ID already verified another live account and everything agreed — this deletes that OLD account
     * completely and verifies this one. Same long timeouts as the ID check (it runs the whole check again).
     */
    suspend fun recoverIdentity(token: String): IdResult =
        json.decodeFromString(call(request("/api/verify/recover").post(json.encodeToString(RecoverIn(token)).toRequestBody(jsonType)).build(), slowClient))

    /** Only for a server that offers it ([VerifyStatus.canDelete]); not part of the 6.0 contract. */
    suspend fun deleteVerification() { delete("/api/verify") }

    private val jpegType = "image/jpeg".toMediaType()

    private fun faceBody(sessionId: String, frames: List<FaceFrame>): MultipartBody {
        val meta = FaceMeta(frames.map { FrameMeta(it.step) })
        val b = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("session_id", sessionId)
            .addFormDataPart("meta", json.encodeToString(meta))
        frames.forEachIndexed { i, f -> b.addFormDataPart("frame_$i", "frame_$i.jpg", f.jpeg.toRequestBody(jpegType)) }
        return b.build()
    }

    // ---- live events -------------------------------------------------------------------

    /** The token the last [openSocket] authenticated with (a refusal of an older one is not a sign-out). */
    @Volatile
    var lastSocketToken: String? = null
        private set

    fun openSocket(listener: WebSocketListener): WebSocket? {
        val t = token ?: return null
        val wsBase = when {
            base.startsWith("https://") -> "wss://" + base.removePrefix("https://")
            base.startsWith("http://") -> "ws://" + base.removePrefix("http://")
            else -> return null
        }
        // Night 2 (first audit M3, server 18d6c40): the token is no longer in the URL, where proxies, tunnels and server
        // logs keep it. It goes as a WebSocket subprotocol, `hey.token.<token>` beside `hey.v1`; the server answers
        // `hey.v1` only and never echoes the token. [lastSocketToken] remembers which token this socket used.
        lastSocketToken = t
        return runCatching {
            client.newWebSocket(
                Request.Builder().url("$wsBase/api/ws").header("Sec-WebSocket-Protocol", wsProtocols(t)).build(),
                listener,
            )
        }.getOrNull()
    }

    companion object {
        /**
         * Turns what the person typed into "https://host[:port]" (no path, no trailing slash), or "" when there is
         * no host in it at all. The rules live in [HeyAddress] so they can be unit-tested without OkHttp.
         */
        fun cleanAddress(input: String): String = HeyAddress.clean(input)

        /** The `Sec-WebSocket-Protocol` value for [token] (server/app/routers/ws.py SUBPROTOCOL, TOKEN_PROTOCOL_PREFIX). */
        fun wsProtocols(token: String): String = "hey.v1, hey.token.$token"

        fun event(text: String): JsonObject? = runCatching { json.parseToJsonElement(text).jsonObject }.getOrNull()
    }
}
