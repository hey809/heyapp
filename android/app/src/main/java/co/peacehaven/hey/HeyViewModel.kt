package co.peacehaven.hey

import android.app.Application
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import android.provider.OpenableColumns
import android.util.LruCache
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import co.peacehaven.hey.calls.CallManager
import co.peacehaven.hey.notify.HeyNotifications
import co.peacehaven.hey.crypto.DeviceKeys
import co.peacehaven.hey.crypto.E2ee
import co.peacehaven.hey.crypto.Envelope
import co.peacehaven.hey.crypto.HeyCrypto
import co.peacehaven.hey.crypto.KeyStore
import co.peacehaven.hey.crypto.SealDecision
import co.peacehaven.hey.crypto.SealProof
import co.peacehaven.hey.crypto.SealRule
import co.peacehaven.hey.crypto.SealedContext
import co.peacehaven.hey.crypto.GroupNewcomers
import co.peacehaven.hey.crypto.KeyHold
import co.peacehaven.hey.crypto.LinkRules
import co.peacehaven.hey.media.UriGuard
import co.peacehaven.hey.net.AvatarEvent
import co.peacehaven.hey.net.SessionStore
import co.peacehaven.hey.net.Reconnect
import co.peacehaven.hey.security.BiometricKey
import co.peacehaven.hey.security.BiometricRule
import co.peacehaven.hey.security.LockTimer
import co.peacehaven.hey.crypto.Opened
import co.peacehaven.hey.crypto.Plain
import co.peacehaven.hey.crypto.VerifiedBundle
import co.peacehaven.hey.net.Alias
import co.peacehaven.hey.net.Api
import co.peacehaven.hey.net.ApiError
import co.peacehaven.hey.net.HeyAddress
import co.peacehaven.hey.net.Call
import co.peacehaven.hey.net.Contact
import co.peacehaven.hey.net.Conversation
import co.peacehaven.hey.net.Device
import co.peacehaven.hey.net.DeviceKeysIn
import co.peacehaven.hey.net.Group
import co.peacehaven.hey.net.GroupIn
import co.peacehaven.hey.net.GroupMember
import co.peacehaven.hey.net.GroupMessage
import co.peacehaven.hey.net.GroupMessageIn
import co.peacehaven.hey.net.GroupPatch
import co.peacehaven.hey.net.IceServer
import co.peacehaven.hey.net.LegalVersion
import co.peacehaven.hey.net.Me
import co.peacehaven.hey.net.MePatch
import co.peacehaven.hey.net.Message
import co.peacehaven.hey.net.ViewOnceRecord
import co.peacehaven.hey.notify.HeyPush
import co.peacehaven.hey.net.MessageIn
import co.peacehaven.hey.net.MessageOrder
import co.peacehaven.hey.net.Permissions
import co.peacehaven.hey.net.Person
import co.peacehaven.hey.net.PolicyPatch
import co.peacehaven.hey.net.PrekeyIn
import co.peacehaven.hey.net.Profile
import co.peacehaven.hey.net.Requests
import co.peacehaven.hey.net.Sos
import co.peacehaven.hey.net.Terms
import co.peacehaven.hey.net.HeyPrefs
import co.peacehaven.hey.net.VerifyIn
import co.peacehaven.hey.net.DocType
import co.peacehaven.hey.net.FaceCheckOut
import co.peacehaven.hey.net.FaceFrame
import co.peacehaven.hey.net.FaceResult
import co.peacehaven.hey.net.FaceStartOut
import co.peacehaven.hey.net.Dob
import co.peacehaven.hey.net.IdResult
import co.peacehaven.hey.net.PoseOut
import co.peacehaven.hey.net.VerifyStatus
import co.peacehaven.hey.net.json
import co.peacehaven.hey.net.longDate
import co.peacehaven.hey.net.parseTime
import co.peacehaven.hey.net.AuthIntent
import co.peacehaven.hey.net.RecoverOut
import co.peacehaven.hey.net.authOffer
import co.peacehaven.hey.verify.ViewOnceFlag
import co.peacehaven.hey.notify.Tap
import co.peacehaven.hey.notify.CallTapAct
import co.peacehaven.hey.notify.CallTaps
import co.peacehaven.hey.notify.IncomingToast
import co.peacehaven.hey.net.Live
import co.peacehaven.hey.net.SendAttempt
import co.peacehaven.hey.media.Capped
import co.peacehaven.hey.media.MediaKey
import co.peacehaven.hey.net.ChatVisibility
import co.peacehaven.hey.security.AppLock
import co.peacehaven.hey.security.Decoy
import co.peacehaven.hey.security.FlipDetector
import co.peacehaven.hey.security.Locator
import co.peacehaven.hey.security.PlaceLock
import co.peacehaven.hey.security.PlaceLocks
import co.peacehaven.hey.voice.VoiceStyle
import com.goterl.lazysodium.LazySodiumAndroid
import com.goterl.lazysodium.SodiumAndroid
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.Instant
import java.time.LocalDate

/**
 * Onboarding order (7.3): Log in / Create account → phone → code → profile (name, date of birth) → face → ID
 * (→ result) → app. Log in goes straight to the app; face and ID can be left for later.
 */
enum class Stage { WELCOME, PHONE, VERIFY, USERNAME, FACE, ID, APP }
enum class Tab { CHATS, CALLS, PEOPLE, GROUPS }

sealed interface Screen {
    data class Chat(val userId: String) : Screen
    data class FaceGate(val userId: String) : Screen
    data class Profile(val userId: String) : Screen
    data class Permissions(val userId: String) : Screen
    data class ViewOnce(val messageId: Long, val userId: String) : Screen
    data class GroupChat(val groupId: String) : Screen
    data class GroupInfo(val groupId: String) : Screen
    data class CreateGroup(val parentId: String?, val community: Boolean) : Screen
    data object Me : Screen
    data object Settings : Screen
    data object EditProfile : Screen
    data object MyCode : Screen
    /** mode: "alias" (someone's invite QR), "link" (link a web device) or "verify" ([target]'s verify QR, §1.3) */
    data class Scan(val mode: String = "alias", val target: String? = null) : Screen
    /** The sealed line with one person: pair alias, verify QR, both people's devices, what the server holds. */
    data class Line(val userId: String) : Screen
    /** Settings → Privacy & encryption. */
    data object Privacy : Screen
    data object Blocked : Screen
    data object LinkedDevices : Screen
    data object LockSettings : Screen
    /** Settings → Privacy & encryption → Emergency wipe (5.1 §5). */
    data object Sos : Screen
    /** Settings → Privacy → Flip to hide (5.1 §6). */
    data object FlipHide : Screen
    /** Settings → Scheduled messages (5.1 §7). */
    data object Scheduled : Screen
    /** Settings → Verification (6.0): face + ID status, retry, what is stored. */
    data object Verification : Screen
    /** The face check (consent + live challenge), opened from Settings → Verification. */
    data object VerifyFace : Screen
    /** The ID check, opened from Settings → Verification. */
    data object VerifyId : Screen
    /** Day 4 (D3): My connections, everyone you are connected with, A to Z (ui/screens/MyConnections.kt). */
    data object Connections : Screen
}

/** One conversation: a one-to-one chat ([userId]) or a group ([groupId]). [key] names it in local stores ("u:…" / "g:…"). */
data class ChatRef(val userId: String? = null, val groupId: String? = null) {
    val key: String get() = if (groupId != null) "g:$groupId" else "u:${userId.orEmpty()}"
    val isGroup: Boolean get() = groupId != null
}

/**
 * A system pill inside a chat that the server doesn't store (e.g. "Aarav turned on disappearing messages").
 * [danger]: Hey's danger red instead of the quiet grey — 7.3 §B uses it for "Camera detected".
 */
data class ChatNotice(val at: Long, val text: String, val danger: Boolean = false)

/** A pending scheduled message for Settings → Scheduled (5.1 §7). */
data class ScheduledItem(val ref: ChatRef, val id: Long, val deliverAt: String?, val chatName: String, val preview: String)

/** The disappearing-message timer values (5.1 §1), seconds → label. */
val DisappearOptions: List<Pair<Int, String>> = listOf(0 to "Off", 300 to "5 minutes", 3600 to "1 hour", 86_400 to "24 hours", 604_800 to "7 days")

fun disappearLabel(seconds: Int): String = DisappearOptions.firstOrNull { it.first == seconds }?.second
    ?: if (seconds <= 0) "Off" else if (seconds % 86_400 == 0) "${seconds / 86_400} days" else if (seconds % 3600 == 0) "${seconds / 3600} hours" else "${seconds / 60} minutes"

class HeyViewModel(app: Application) : AndroidViewModel(app) {

    private val prefs = app.getSharedPreferences("hey", Context.MODE_PRIVATE)
    // Night 3 (SEC3): the token is read from the Keystore-encrypted store (net/SessionStore.kt; moved there on first read).
    private val api = Api(savedOrBuiltInServer(), SessionStore.read(app))

    /** True while the app is visible on screen. Used to decide between in-app toast and system notification. */
    var isInForeground = false
        private set

    init {
        // Create notification channels on first run (safe to call multiple times)
        HeyNotifications.createChannels(app)
        forgetRoomCheckSetting()
        // The debug crypto self-check starts from the LAST init block of this class (see there), not from here.
    }

    /**
     * 8.0, debug builds only: one seal/open round-trip through the real `libsodium.so` at startup, so that a
     * broken native library is loud instead of silent.
     *
     * 8.0 moved lazysodium-android and JNA for Play's 16 KB page-size rule. `./gradlew test` cannot see a problem
     * there — it runs against the desktop libsodium — and on a phone the symptom would be every message quietly
     * failing to open, which looks like a server problem. [HeyProtocolAndroidTest] is the real check (it asserts
     * every protocol vector against this same binary); this is the cheap one that runs whenever the owner opens
     * the app, before anything has been encrypted for real.
     *
     * Debug only, and off the main thread: it must cost a release build nothing at all.
     */
    private fun checkCryptoOnce() {
        viewModelScope.launch(Dispatchers.Default) {
            val result = runCatching {
                val sender = crypto.signKeypair()
                val receiver = crypto.signKeypair()
                val prekey = crypto.boxKeypair()
                val to = DeviceKeys("dev_check", "phone", receiver.pk, crypto.idxFromSign(receiver).pk, 1, prekey.pk)
                val plain = HeyCrypto.utf8("""{"v":1,"t":"text","text":"startup check","sent_at":1}""")
                val sealed = crypto.encryptEnvelope("dev_check_from", crypto.idxFromSign(sender).sk, to, plain)
                val back = crypto.decryptEnvelope(
                    sealed.envelope, "dev_check", crypto.idxFromSign(receiver).sk,
                    { if (it == 1) prekey.sk else null }, crypto.idxFromSign(sender).pk,
                )
                back != null && back.contentEquals(plain)
            }
            if (result.getOrDefault(false)) return@launch
            android.util.Log.e(
                "HeyCrypto",
                "STARTUP CRYPTO CHECK FAILED: this build cannot seal and open its own messages. " +
                    "libsodium.so is not working (check the lazysodium-android / JNA versions, and run " +
                    "HeyProtocolAndroidTest). Nothing sent by this build will be readable.",
                result.exceptionOrNull(),
            )
            withContext(Dispatchers.Main) { showToast("Encryption check failed on this phone. See the log. Debug build only.") }
        }
    }

    /**
     * 7.3 §A: deletes the stored value of the withdrawn "Room check for view-once" switch. A phone upgrading from
     * 7.2 may have it saved as false; nothing reads it any more, but it is removed so no later version can read it
     * back and so the phone keeps no record of a choice the app no longer offers.
     */
    private fun forgetRoomCheckSetting() {
        if (prefs.contains("roomCheck")) prefs.edit().remove("roomCheck").apply()
    }

    // ---- app lock (PIN + fingerprint / face from the phone) ---------------------------------
    val lock = AppLock(app)
    var locked by mutableStateOf(lock.hasPin)
        private set
    var needsPinSetup by mutableStateOf(!lock.hasPin)
        private set
    /** Night 3 (SEC3): SystemClock.elapsedRealtime() when Hey left the screen; 0 = it hasn't (security/LockRules.kt LockTimer). */
    private var backgroundedAt = 0L

    /** Night 3 (SEC3): ties fingerprint / face unlock to the biometrics enrolled when Hey's PIN was last entered. */
    private val bioKey = BiometricKey(app)

    /** Night 3 (SEC3): the Hey PIN was just entered or chosen: biometrics enrolled now are the person's (BiometricRule). */
    private fun renewBiometricKey() {
        val app = getApplication<Application>()
        viewModelScope.launch(Dispatchers.Default) {
            val enrolled = runCatching {
                androidx.biometric.BiometricManager.from(app)
                    .canAuthenticate(androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG) ==
                    androidx.biometric.BiometricManager.BIOMETRIC_SUCCESS
            }.getOrDefault(false)
            runCatching { bioKey.renewAfterPin(enrolled) }
        }
    }

    /**
     * Night 3 (SEC3): would a fingerprint / face success unlock Hey right now? False after a biometric was added to the
     * phone, until Hey's PIN is entered once. The lock screen can use it to skip the prompt (request to the UI owner).
     */
    val biometricUsable: Boolean get() = lock.biometrics && BiometricRule.allow(bioKey.state())

    /**
     * Night 3 (AU2's request): why fingerprint / face unlock is off right now, BEFORE any attempt — null when it works
     * or the person turned it off. For the lock screen to say instead of offering a prompt that would be refused.
     */
    val biometricNotice: String?
        get() {
            if (!lock.biometrics) return null
            val state = bioKey.state()
            return if (BiometricRule.allow(state)) null else BiometricRule.refusedMessage(state)
        }

    fun setPin(pin: String) {
        lock.setPin(pin)
        needsPinSetup = false
        locked = false
        renewBiometricKey()
        afterOpened()
    }

    fun unlockWithPin(pin: String): Boolean {
        val ok = lock.checkPin(pin)
        if (ok) { lockNotice = null; locked = false; renewBiometricKey(); afterOpened() }
        return ok
    }

    /**
     * A fingerprint / face success on the lock screen. Night 3 (SEC3): it unlocks only if the biometric key is still
     * valid ([BiometricRule]) — a fingerprint added to the phone since Hey's PIN was last entered, e.g. by a thief who
     * knows the phone's own screen-lock PIN, no longer walks past Hey's lock. Refused: Hey stays locked and says why.
     */
    fun unlocked() {
        if (!lock.biometrics) return
        val state = bioKey.state()
        if (!BiometricRule.allow(state)) { lockNotice = BiometricRule.refusedMessage(state); return }
        lockNotice = null
        locked = false
        afterOpened()
    }

    /**
     * Night 3 (SEC3): why a fingerprint / face success did not unlock, for the lock screen to show (toasts are not drawn
     * over the lock screen). Request to the UI owner: show it under the PIN dots in ui/screens/Lock.kt LockScreen.
     */
    var lockNotice by mutableStateOf<String?>(null)
        private set

    fun changePin(pin: String) { lock.setPin(pin); renewBiometricKey(); showToast("PIN changed") }

    // ---- sign-in -----------------------------------------------------------------------
    var server by mutableStateOf(savedOrBuiltInServer())

    /** The address this phone last used, else the one built into this build (`hey.serverUrl`), else blank. */
    private fun savedOrBuiltInServer(): String =
        prefs.getString("server", "")?.takeIf { it.isNotBlank() } ?: BuildConfig.SERVER_URL
    var countryCode by mutableStateOf(prefs.getString("cc", "+91") ?: "+91")
    var phone by mutableStateOf("")
    var demoCode by mutableStateOf<String?>(null)
    var isNewAccount by mutableStateOf(false)

    /** 7.3 §F: what the person chose on the welcome screen — sent as `intent` with POST /api/auth/start. */
    var authIntent by mutableStateOf<AuthIntent?>(null)
        private set

    /**
     * 7.3 §F: the way out of a wrong-intent refusal — 404 while logging in, or 409 while signing up. The server's
     * words plus the other intent to offer; null whenever there is nothing to offer.
     */
    var signInOffer by mutableStateOf<co.peacehaven.hey.net.AuthOffer?>(null)
        private set

    /** The welcome screen's Log in / Create account. */
    fun chooseIntent(intent: AuthIntent) {
        authIntent = intent
        error = null
        signInOffer = null
        stage = Stage.PHONE
    }

    /** The button under a 404 / 409: take the number over to the other intent and ask for a code again. */
    fun switchIntent() {
        val to = signInOffer?.switchTo ?: return
        authIntent = to
        signInOffer = null
        error = null
        startSignIn()
    }

    fun backToWelcome() {
        error = null
        signInOffer = null
        demoCode = null
        // 8.0 §A: the tick is never carried back to a screen the person has left.
        termsAccepted = Terms.STARTS_TICKED
        stage = Stage.WELCOME
    }

    // ---- 8.0 §A: explicit consent (prod/VERIFY-CONTRACT.md) --------------------------------------
    //
    // An UNTICKED checkbox on the sign-in screen blocks Continue. The version the person agreed to goes with the
    // code (POST /api/auth/verify). When the server says the stored version is no longer the current one
    // (`terms_current` false on /api/me), the "We've updated our Terms" screen stands in front of the app.

    /**
     * Is the box ticked? Never pre-ticked, never stored: it starts false on every app start and is cleared by a
     * sign-out and by stepping back to the welcome screen (§A).
     */
    var termsAccepted by mutableStateOf(Terms.STARTS_TICKED)
        private set

    fun tickTerms(on: Boolean) {  // not setTermsAccepted: that is the JVM setter of `termsAccepted` (declaration clash)
        termsAccepted = on
        if (on) error = null
    }

    /** `GET /api/legal/version` for this server, or null (not fetched yet, or a server before 8.0). */
    var legalVersion by mutableStateOf<LegalVersion?>(null)
        private set
    private var legalVersionLoaded = false

    /** The version this install accepted during this session — clears the re-consent screen at once (§A). */
    var termsAcceptedNow by mutableStateOf<String?>(null)
        private set

    /** True while the "We've updated our Terms" screen must stand in front of the app. */
    val needsTermsReconsent: Boolean
        get() = Terms.needsReconsent(me?.termsCurrent, termsAcceptedNow, legalVersion?.terms)

    /** `<server>/legal/terms` and `/legal/privacy`, or null before there is a server address. */
    fun termsUrl(): String? = Terms.termsUrl(server)
    fun privacyUrl(): String? = Terms.privacyUrl(server)

    /** Reads the version of the legal pages once per server. Quiet: a server before 8.0 simply declares none. */
    fun loadLegalVersion() {
        if (legalVersionLoaded || api.base.isBlank()) return
        legalVersionLoaded = true
        viewModelScope.launch {
            try {
                legalVersion = api.legalVersion()
            } catch (e: CancellationException) {
                legalVersionLoaded = false
                throw e
            } catch (_: Exception) {
                // 404 (no such endpoint) or offline: no version is recorded, and none is sent (Terms.versionToSend)
                legalVersionLoaded = false
            }
        }
    }

    /**
     * The re-consent screen's Continue: records this version against the account (`POST /api/legal/accept` — the
     * sign-in path's `terms_version` runs once and so can never record a later version) and lets the app through.
     *
     * A server that doesn't have the endpoint yet (404 / 422) must not lock the person out of their own account:
     * the acceptance is kept for this session instead and the screen closes.
     */
    fun acceptUpdatedTerms() {
        val version = Terms.versionToSend(legalVersion)
        if (version == null) { termsAcceptedNow = null; me = me?.copy(termsCurrent = true); return }
        if (busy) return
        busy = true
        error = null
        viewModelScope.launch {
            try {
                val out = api.acceptTerms(version)
                termsAcceptedNow = version
                termsAccepted = Terms.STARTS_TICKED
                me = me?.copy(termsCurrent = out.termsCurrent)
                me?.let { saveMe(it) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError) {
                when (e.code) {
                    // this server doesn't have /api/legal/accept yet: keep the acceptance here, don't trap anyone
                    404, 405, 422 -> { termsAcceptedNow = version; termsAccepted = Terms.STARTS_TICKED }
                    401 -> sessionEnded()
                    else -> error = e.message
                }
            } catch (e: Exception) {
                error = "Can't reach the server. Check your internet and try again."
            } finally {
                busy = false
            }
        }
    }
    var busy by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)

    /** Country list from the server (cached for the session). */
    var countries by mutableStateOf<List<co.peacehaven.hey.net.CountryInfo>>(emptyList())
        private set
    private var countriesLoaded = false

    /** Whether the server address has been validated (health check passed). */
    var serverValidated by mutableStateOf(false)
        private set

    /**
     * 8.0: does THIS build allow a plain-http connection? Asked of the platform, so it matches the manifest the
     * app was built with — false in a release build (`res/xml/network_security_config.xml` permits no cleartext),
     * true in a debug build, which keeps LAN testing working.
     */
    private val cleartextAllowed: Boolean by lazy {
        runCatching { android.security.NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted }.getOrDefault(true)
    }

    /**
     * Why this address can't be used at all, or null. Checked before every call that reaches for the server, so a
     * plain-http address in a store build is refused in words instead of timing out with nothing to act on.
     */
    private fun addressProblem(address: String): String? = when {
        address.isEmpty() -> "Enter the server address shown on the laptop."
        else -> HeyAddress.cleartextProblem(address, cleartextAllowed)
    }

    /** The same check for the welcome screen's Log in / Create account buttons. */
    fun serverAddressProblem(): String? = addressProblem(Api.cleanAddress(server))

    /** Called when the server address changes, to require re-validation. */
    fun invalidateServer() {
        serverValidated = false
        // The legal pages' versions belong to the server, so a new address means they must be read again.
        legalVersion = null
        legalVersionLoaded = false
    }

    /**
     * Loads the country list from the server once.
     *
     * 8.0 fix: the "once" latch used to be set BEFORE the request, so one failed fetch (a slow tunnel on first
     * launch) left the country picker empty for the rest of the session — and since the picker is the only way to
     * change the dial code, the person was stuck on +91 with no way out and nothing on screen to say why. The
     * latch is now only kept when the list actually arrived.
     */
    fun loadCountries() {
        if (countriesLoaded || countriesLoading || api.base.isBlank()) return
        countriesLoading = true
        viewModelScope.launch {
            try {
                countries = api.countries()
                countriesLoaded = true
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // offline or not a Hey server: leave the latch off so the picker's "Try again" can ask once more
            } finally {
                countriesLoading = false
            }
        }
    }

    /** True while the country list is being fetched (the picker says so instead of looking empty). */
    var countriesLoading by mutableStateOf(false)
        private set

    /** Calls GET /api/geo to auto-detect country, then pre-selects it in the picker. */
    fun detectCountry() {
        if (api.base.isBlank()) return
        viewModelScope.launch {
            try {
                val geo = api.geo()
                val code = geo.country
                if (code != null) {
                    // Find the dial code for the detected country code
                    val match = countries.firstOrNull { it.code.equals(code, ignoreCase = true) }
                    if (match != null) {
                        countryCode = match.dialCode
                        prefs.edit().putString("cc", match.dialCode).apply()
                    }
                }
            } catch (_: Exception) {
                // Fall back to current selection (default +91)
            }
        }
    }

    /** Validates the server address (health check) and loads countries + geo. */
    fun validateServer() {
        if (busy) return
        val address = Api.cleanAddress(server)
        addressProblem(address)?.let { error = it; return }
        server = address
        error = null
        busy = true
        viewModelScope.launch {
            try {
                api.base = address
                api.token = null
                api.health()
                prefs.edit().putString("server", address).apply()
                serverValidated = true
                loadCountries()
                detectCountry()
                loadLegalVersion()
            } catch (e: ApiError) {
                error = e.message
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = "Can't reach the server. Check the address and your internet."
            } finally {
                busy = false
            }
        }
    }

    /** Validates the server first, then immediately sends the OTP — one "Continue" press does both. */
    fun validateServerThenSignIn() {
        if (busy) return
        val address = Api.cleanAddress(server)
        addressProblem(address)?.let { error = it; return }
        val digits = phone.filter { it.isDigit() }
        if (digits.length < 6) { error = "Enter your phone number."; return }
        server = address
        error = null
        busy = true
        viewModelScope.launch {
            try {
                api.base = address
                api.token = null
                api.health()
                prefs.edit().putString("server", address).apply()
                serverValidated = true
                loadCountries()
                detectCountry()
                loadLegalVersion()
                // Server is good — now send the OTP immediately
                val out = api.start(fullPhone, authIntent?.wire)
                prefs.edit().putString("cc", countryCode).apply()
                demoCode = out.demoCode ?: out.code
                isNewAccount = out.isNew
                stage = Stage.VERIFY
            } catch (e: ApiError) {
                signInOffer = authOffer(e.code, e.message, authIntent)
                error = when {
                    signInOffer != null -> null
                    e.code == 422 -> "Enter a valid phone number."
                    e.code == 429 -> "Too many attempts. Try again later."
                    e.code == 503 -> "SMS isn't set up on the server yet."
                    else -> e.message
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: java.io.IOException) {
                error = "Can't reach the server. Check the address and your internet."
            } catch (e: Exception) {
                error = "Something went wrong. Try again."
            } finally {
                busy = false
            }
        }
    }

    /** Whether the notification permission prompt should be shown after sign-in. */
    var showNotificationPrompt by mutableStateOf(false)

    var me by mutableStateOf<Me?>(prefs.getString("me", null)?.let { runCatching { json.decodeFromString<Me>(it) }.getOrNull() })
        private set

    var stage by mutableStateOf(me?.takeIf { api.token != null }?.let { nextStage(it) } ?: Stage.WELCOME)

    /** dial_code + local_number, no spaces. */
    val fullPhone: String get() = countryCode + phone.filter { it.isDigit() }
    val initials: String get() = initialsOf(me?.name ?: "")
    val serverAddress: String get() = api.base

    /**
     * Which sign-up step is still missing for this account. The name comes first (the ID check compares it with the
     * name on the ID); face and ID are offered once and can be left for later (Settings → Verification).
     */
    private fun nextStage(u: Me): Stage = when {
        !u.profileComplete -> Stage.USERNAME
        verifyOffered(u.id) -> Stage.APP
        !u.faceVerified -> Stage.FACE
        !u.idVerified -> Stage.ID
        else -> Stage.APP
    }

    /** True once this account went through (or chose to skip) the face + ID steps on this phone. */
    private fun verifyOffered(userId: String): Boolean = prefs.getString(VERIFY_OFFERED, null) == userId

    private fun markVerifyOffered() {
        me?.id?.let { prefs.edit().putString(VERIFY_OFFERED, it).apply() }
    }

    /** Step 1: check the server, then ask it for a sign-in code. */
    fun startSignIn() {
        if (busy) return
        error = null
        signInOffer = null
        val address = Api.cleanAddress(server)
        val digits = phone.filter { it.isDigit() }
        addressProblem(address)?.let { error = it; return }
        if (digits.length < 6) { error = "Enter a valid phone number"; return }
        server = address
        busy = true
        viewModelScope.launch {
            try {
                api.base = address
                api.token = null
                api.health()
                // 7.3 §F: the intent goes with it, so the server can say "no account here" / "there already is one".
                val out = api.start(fullPhone, authIntent?.wire)
                prefs.edit().putString("server", address).putString("cc", countryCode).apply()
                // Twilio mode: server sends the SMS itself, no code in response.
                // Demo mode: server returns `code` or `demo_code` for on-screen display.
                demoCode = out.demoCode ?: out.code
                isNewAccount = out.isNew
                stage = Stage.VERIFY
            } catch (e: ApiError) {
                // 7.3 §F: a wrong-intent refusal is offered a way out instead of being a dead end.
                signInOffer = authOffer(e.code, e.message, authIntent)
                error = when {
                    signInOffer != null -> null // the offer card says it, with the button
                    e.code == 429 -> "Too many attempts. Try again later."
                    else -> e.message
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: java.io.IOException) {
                error = "Check your internet connection"
            } catch (e: Exception) {
                error = "Check your internet connection"
            } finally {
                busy = false
            }
        }
    }

    /** Step 2: check the code (or skip with the test code). The ticked box is recorded with it (8.0 §A). */
    fun verify(code: String) {
        // Only on the code step: a late second send of a used code would put "Wrong code" on the next step (seen on
        // iOS, 20 Dec, where the hidden code field re-fired after "Fill in").
        if (busy || stage != Stage.VERIFY) return
        // 8.0 §A: the box must be ticked before an account is created or entered. The screens disable Continue, so
        // this is the backstop (a stale "Skip for now", a resend, a race) rather than the thing the person sees.
        if (!termsAccepted) { error = Terms.blockedReason(accepted = false, ready = true); return }
        error = null
        busy = true
        val acceptedVersion = Terms.versionToSend(legalVersion)
        viewModelScope.launch {
            try {
                val out = api.verify(VerifyIn(fullPhone, code.trim(), acceptedVersion))
                api.token = out.token
                termsAcceptedNow = acceptedVersion
                // An emergency wipe that ran while this phone was offline: erase what is still here before anything
                // else, so new keys are made and registered (5.1 §5).
                if (out.user.sosWipedAt != null && out.user.sosWipedAt != prefs.getString(SOS_HANDLED, null)) {
                    wipeLocalData()
                    prefs.edit().putString(SOS_HANDLED, out.user.sosWipedAt).apply()
                }
                saveMe(out.user)
                SessionStore.write(getApplication(), out.token)
                // Show notification permission prompt on Android 13+ after sign-in
                if (android.os.Build.VERSION.SDK_INT >= 33) {
                    showNotificationPrompt = true
                }
                moveOn()
            } catch (e: ApiError) {
                error = when {
                    e.code == 429 -> "Too many attempts. Try again later."
                    e.code == 400 || e.code == 401 -> "Wrong code"
                    else -> e.message
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: java.io.IOException) {
                error = "Check your internet connection"
            } catch (e: Exception) {
                error = "Check your internet connection"
            } finally {
                busy = false
            }
        }
    }

    /** Dismiss the notification permission prompt. */
    fun dismissNotificationPrompt() {
        showNotificationPrompt = false
    }

    /**
     * 8.0: what the person tapped on a notification ([Tap], routed by MainActivity). Until now the extras
     * HeyNotifications put on its intents were never read, so a message notification opened the chat list and
     * "Answer" on a ringing call opened the app and left it ringing.
     *
     * Nothing here runs while the app is locked or still in sign-up: the lock screen is in front, and the tap is
     * dropped rather than queued — the person is already looking at Hey and can choose for themselves.
     */
    fun onNotificationTap(tap: Tap) {
        // Night 2: a call button is decided by CallTaps — the call may not be known here yet (it rang by push while the
        // live connection was closed), and Decline must work behind the lock screen too (notify/CallTaps.kt).
        if (tap is Tap.Answer || tap is Tap.Decline || tap is Tap.ShowCall) {
            if (api.token == null) return // signed out on this phone: there is no call to act on
            val ringingHere = activeCall?.takeIf { it.incoming && it.status == "ringing" }?.id
            val known = if (tap is Tap.ShowCall) activeCall?.id else ringingHere
            actOnCallTap(callTaps.onTap(tap, known, appOpen, System.currentTimeMillis()))
            return
        }
        if (!appOpen) return
        when (tap) {
            is Tap.OpenChat -> {
                if (tap.group) {
                    if (group(tap.id) == null) refreshGroups()
                    if ((top as? Screen.GroupChat)?.groupId != tap.id) open(Screen.GroupChat(tap.id))
                } else {
                    if ((top as? Screen.Chat)?.userId != tap.id) open(Screen.Chat(tap.id))
                }
            }
            is Tap.Answer, is Tap.Decline, is Tap.ShowCall -> Unit // handled above
        }
    }

    /** Night 2: what the person pressed on call notifications (notify/CallTaps.kt). Main thread. */
    private val callTaps = CallTaps()

    /** The app is showing its own screens: not locked, no PIN to choose, signed in and past sign-up. */
    private val appOpen: Boolean get() = !locked && !needsPinSetup && stage == Stage.APP

    private fun actOnCallTap(act: CallTapAct) {
        when (act) {
            is CallTapAct.Answer -> if (activeCall?.id == act.callId) answerCall()
            is CallTapAct.Decline -> declineById(act.callId)
            CallTapAct.DropNotification -> HeyNotifications.cancelCallNotification(getApplication())
            CallTapAct.Nothing -> Unit
        }
    }

    /**
     * Declines [callId] with the server whether or not this phone has it as [activeCall] yet (it may have rung by push
     * only). The ringing notification goes at once, before the request.
     */
    private fun declineById(callId: String) {
        HeyNotifications.cancelCallNotification(getApplication())
        if (activeCall?.id == callId) { declineCall(); return }
        viewModelScope.launch { runCatching { api.declineCall(callId) } }
    }

    /** The lock screen or the PIN set-up went away: an Answer pressed behind it goes ahead now (CallTaps.onOpened). */
    private fun afterOpened() {
        if (!appOpen) return
        markVisibleRead() // the chat that was under the PIN screen is seen now — and only now (net/Visibility.kt)
        val ringingHere = activeCall?.takeIf { it.incoming && it.status == "ringing" }?.id
        actOnCallTap(callTaps.onOpened(ringingHere, System.currentTimeMillis()))
    }

    /** Goes to the next missing sign-up step, or into the app. */
    private fun moveOn() {
        val u = me ?: return
        val next = nextStage(u)
        stage = next
        if (next == Stage.APP) enterApp()
    }

    // ---- 6.0 face + ID verification (the server decides; prod/VERIFY-CONTRACT.md) ----------------

    /** Last GET /api/verify/status (null = not fetched yet or the server has no verification). */
    var verifyStatus by mutableStateOf<VerifyStatus?>(null)
        private set

    /**
     * Runs one verification call. A 401 (session gone, e.g. after a server reset) signs out to the phone step and
     * rethrows, so the screen stops; every other [ApiError] is for the screen to show.
     */
    private suspend fun <T> verifyCall(block: suspend () -> T): T = try {
        block()
    } catch (e: ApiError) {
        if (e.code == 401) sessionEnded()
        throw e
    }

    suspend fun loadVerifyStatus(): VerifyStatus = verifyCall { api.verifyStatus() }.also { verifyStatus = it }

    fun refreshVerifyStatus() = launchSafe {
        try {
            loadVerifyStatus()
        } catch (e: ApiError) {
            if (e.code == 401) throw e
            // quiet: an older server simply has no verification
        }
    }

    suspend fun giveVerifyConsent() {
        verifyCall { api.verifyConsent() }
        verifyStatus = verifyStatus?.copy(consented = true)
    }

    suspend fun startFaceSession(): FaceStartOut = verifyCall { api.faceStart() }

    /** 6.0.1: the server's live verdict on one small frame for the step on screen. */
    suspend fun facePose(sessionId: String, step: String, jpeg: ByteArray): PoseOut = verifyCall { api.facePose(sessionId, step, jpeg) }

    /** Uploads the challenge frames; on "passed" the server has set face_verified (re-read /api/me for the badge). */
    suspend fun submitFace(sessionId: String, frames: List<FaceFrame>): FaceResult {
        val r = verifyCall { api.faceVerify(sessionId, frames) }
        refreshMeAndStatus()
        return r
    }

    suspend fun checkFace(sessionId: String, frames: List<FaceFrame>): FaceCheckOut = verifyCall { api.faceCheck(sessionId, frames) }

    suspend fun submitId(docType: DocType, front: ByteArray, back: ByteArray?): IdResult {
        val r = verifyCall { api.idVerify(docType.wire, front, back) }
        refreshMeAndStatus()
        return r
    }

    /**
     * 7.3 §D: the same person on a new number. Deletes the OLD account completely — chats, messages, groups,
     * connections, everything, exactly like Delete account — and then verifies this one. The token is
     * single-use and lives 15 minutes; a stale one comes back as an error the screen shows.
     */
    suspend fun recoverIdentity(offer: RecoverOut): IdResult {
        val r = verifyCall { api.recoverIdentity(offer.token) }
        refreshMeAndStatus()
        return r
    }

    private suspend fun refreshMeAndStatus() {
        try {
            verifyCall { saveMe(api.me()) }
            loadVerifyStatus()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // the result on screen already says what happened; the badge catches up on the next refresh
        }
    }

    /** Only when the server offers it ([VerifyStatus.canDelete]). */
    fun deleteVerificationData() = launchSafe {
        verifyCall { api.deleteVerification() }
        refreshMeAndStatus()
        showToast("Verification data deleted")
    }

    /** Onboarding: the face check passed → the ID step (or into the app when the ID is already verified). */
    fun faceStepDone() {
        val u = me
        if (u != null && !u.idVerified) stage = Stage.ID else verificationFinished()
    }

    /** Onboarding: the ID step ended (any result) or the person chose "Verify later". */
    fun verificationFinished() {
        markVerifyOffered()
        stage = Stage.APP
        enterApp()
    }

    /** "Edit name" on an ID result: onboarding goes back to the profile step, in the app to Edit profile. */
    fun editNameForId() {
        if (stage == Stage.ID) stage = Stage.USERNAME else open(Screen.EditProfile)
    }

    /** 7.1: saves the date of birth on its own (asked for right before the ID check). Throws [ApiError] for the screen to show. */
    suspend fun saveDob(dob: LocalDate) {
        Dob.problem(dob, LocalDate.now())?.let { throw ApiError(it) }
        verifyCall { saveMe(api.patchMe(MePatch(dob = Dob.wire(dob)))) }
        verifyStatus = verifyStatus?.copy(dobSet = true)
    }

    /** Step 3: name + username + date of birth (+ optional headline). The ID check compares the name and the date of birth. */
    fun submitProfileBasics(name: String, username: String, headline: String, dob: LocalDate?) {
        if (busy) return
        error = Dob.problem(dob, LocalDate.now())
        if (dob == null || error != null) return
        busy = true
        launchSafe {
            try {
                saveMe(api.patchMe(MePatch(name = name.trim(), username = username.trim(), headline = headline.trim(), dob = Dob.wire(dob))))
                verifyStatus = verifyStatus?.copy(dobSet = true)
                moveOn()
            } catch (e: ApiError) {
                error = e.message
            } finally {
                busy = false
            }
        }
    }

    /** Onboarding back from the face step → the profile step; from the ID step → the face step. */
    fun faceBack() { stage = Stage.USERNAME }
    fun idBack() { stage = Stage.FACE }

    /** True once the app was entered on this phone during this run. */
    var signedInBefore = false

    private fun saveMe(user: Me) {
        me = user
        prefs.edit().putString("me", json.encodeToString(user)).apply()
        val wiped = user.sosWipedAt
        if (wiped != null && wiped != prefs.getString(SOS_SEEN, null)) sosNotice = wiped
    }

    /**
     * Signs out and leaves NOTHING of this account behind on the phone — in memory or in SharedPreferences.
     *
     * 8.0: the stored keys that belong to the account ([HeyPrefs.ACCOUNT_KEYS] — pinned, muted, what /clear hid,
     * the verification offer, the wipe notice) used to survive, so the next account signed in on the same phone
     * inherited them; a chat the first person had cleared came up empty for the second. The caches of decrypted
     * photos, avatars and contact names used to survive too.
     *
     * What stays is this PHONE's ([HeyPrefs.DEVICE_KEYS]): the laptop's address, the dial code, the screenshot and
     * notification choices — and the app-lock PIN, which lives in its own store and locks the phone, not an account.
     */
    fun signOut(message: String? = null) {
        val token = api.token
        // Stop pushes to this phone. Its own Api with the old token: api.token is cleared just below.
        if (token != null && HeyPush.started) {
            val base = api.base
            viewModelScope.launch { runCatching { Api(base, token).unregisterPush() } }
        }
        if (token != null) viewModelScope.launch { runCatching { api.logout() } }
        endCallLocally()
        stopLive()
        // Night 2 (lead's request 1, as on iPhone): not just `token = null` — every reply still on its way from this
        // session is dropped (net/SessionGate.kt), so the old account's chat list cannot land in front of the next
        // account and a late 401 cannot say "Your session ended" on the sign-in screen. The logout request above was
        // already built — Main.immediate runs it up to its first suspension — so it does carry the token.
        api.endSession()
        prefs.edit().apply { HeyPrefs.ACCOUNT_KEYS.forEach { remove(it) } }.apply()
        SessionStore.clear(getApplication())
        deleteDecryptedMedia()
        me = null
        conversations = emptyList(); threads.clear(); requests = Requests(); people = emptyList()
        profiles.clear(); permissions.clear(); callHistory = emptyList(); blocked = emptyList(); alias = null
        groups = emptyList(); groupThreads.clear(); groupMembers.clear(); devices = emptyList(); openGroupId = null
        online.clear(); typing.clear(); stack.clear(); tab = Tab.CHATS
        opened.clear(); lines.clear(); lineDevices.clear(); e2ee.bundles.invalidate(); deviceReady = false
        chatNotices.clear(); sos = null; sosWarningAt = null; scheduledItems = emptyList(); stopTicker()
        demoCode = null; phone = ""; error = message
        signedInBefore = false; serverValidated = false; countriesLoaded = false; countries = emptyList()
        showNotificationPrompt = false
        authIntent = null; signInOffer = null
        // 8.0: everything else this account left behind on the phone.
        openChatId = null; known.clear(); lastMarked.clear()
        images.evictAll(); avatars.clear(); groupAvatars.clear(); avatarVersion++
        verifyStatus = null; sosNotice = null; isNewAccount = false
        scheduledItems = emptyList(); scheduledLoaded = false
        seenCalls.clear(); typingJobs.values.forEach { it.cancel() }; typingJobs.clear(); callTaps.clear()
        shownNow.clear() // this session's view-once ids belong to the account signing out (the stored record stays with the keys)
        pinned.clear(); muted.clear(); clearedUpTo.clear()
        termsAccepted = Terms.STARTS_TICKED; termsAcceptedNow = null
        stage = Stage.WELCOME
    }

    // ---- navigation ----------------------------------------------------------------------
    var tab by mutableStateOf(Tab.CHATS)
    val stack = mutableStateListOf<Screen>()
    val top: Screen? get() = stack.lastOrNull()

    fun open(screen: Screen) {
        if (screen is Screen.Chat) { openChat(screen.userId); return }
        if (screen is Screen.Profile) loadProfile(screen.userId)
        if (screen is Screen.Permissions) loadPermissions(screen.userId)
        if (screen is Screen.GroupChat) { openGroupId = screen.groupId; loadGroupThread(screen.groupId) }
        if (screen is Screen.GroupInfo) loadGroup(screen.groupId)
        stack.add(screen)
    }

    fun back(): Boolean {
        if (stack.isEmpty()) return false
        val gone = stack.removeAt(stack.lastIndex)
        if (gone is Screen.Chat) openChatId = (top as? Screen.Chat)?.userId
        if (gone is Screen.GroupChat) openGroupId = (top as? Screen.GroupChat)?.groupId
        markVisibleRead() // Night 2: back on a chat (from a profile, the line page, a view-once photo): it is seen now
        return true
    }

    /** Night 2: the person is looking at this chat right now (net/Visibility.kt): on top, Hey on screen, unlocked. */
    private fun lookingAtChat(userId: String): Boolean =
        ChatVisibility.showing((top as? Screen.Chat)?.userId == userId, isInForeground, appOpen)

    private fun lookingAtGroup(groupId: String): Boolean =
        ChatVisibility.showing((top as? Screen.GroupChat)?.groupId == groupId, isInForeground, appOpen)

    /** Marks the chat on top as read, if the person can see it. */
    private fun markVisibleRead() {
        when (val t = top) {
            is Screen.Chat -> markRead(t.userId)
            is Screen.GroupChat -> markGroupRead(t.groupId)
            else -> Unit
        }
    }

    fun popTo(predicate: (Screen) -> Boolean) {
        while (stack.isNotEmpty() && !predicate(stack.last())) back()
    }

    // ---- data from the server --------------------------------------------------------------
    var conversations by mutableStateOf<List<Conversation>>(emptyList())
        private set
    val threads = mutableStateMapOf<String, List<Message>>()
    val online = mutableStateMapOf<String, Boolean>()
    val typing = mutableStateMapOf<String, Boolean>()
    var requests by mutableStateOf(Requests())
        private set
    var people by mutableStateOf<List<Person>>(emptyList())
        private set
    var peopleQuery by mutableStateOf("")
    var peopleLoading by mutableStateOf(false)
        private set
    val profiles = mutableStateMapOf<String, Profile>()
    val permissions = mutableStateMapOf<String, Permissions>()
    var blocked by mutableStateOf<List<Person>>(emptyList())
        private set
    var alias by mutableStateOf<Alias?>(null)
        private set
    var live by mutableStateOf(false)
        private set
    var loaded by mutableStateOf(false)
        private set

    /** Remembers people we've chatted with, so a chat still has a name after the connection ends. */
    private val known = mutableStateMapOf<String, Contact>()
    private var openChatId: String? = null

    fun contact(userId: String): Contact? =
        conversations.firstOrNull { it.contact.id == userId }?.contact ?: known[userId] ?: if (isSelf(userId)) selfContact() else null
    fun isConnected(userId: String): Boolean = isSelf(userId) || conversations.any { it.contact.id == userId }

    /**
     * Day 4 (D3): the people you are connected with, for My connections. Every connection has a conversation (the
     * server lists one per contact), so this is that list without yourself, and without a chat locked to a place
     * the phone isn't in (it stays hidden here too, as in Chats).
     */
    val myConnections: List<Contact>
        get() = conversations.map { it.contact }.filter { !isSelf(it.id) && !lockedOut("u:${it.id}") }

    /** "Message yourself" (like WhatsApp): a chat with your own account for notes, links and files. */
    fun isSelf(userId: String): Boolean = me?.id == userId

    fun selfContact(): Contact? = me?.let {
        Contact(
            id = it.id, name = it.name.ifBlank { "You" }, username = it.username, headline = "Message yourself",
            company = it.company, title = it.title, verified = it.verified, hasAvatar = it.hasAvatar, online = true,
            connectedAt = "", via = "self",
        )
    }

    // ---- pin / mute (kept on this phone) ----------------------------------------------------------
    val pinned = mutableStateListOf<String>().apply { addAll(prefs.getStringSet("pinned", emptySet()).orEmpty()) }
    val muted = mutableStateListOf<String>().apply { addAll(prefs.getStringSet("muted", emptySet()).orEmpty()) }

    fun togglePin(id: String) {
        if (id in pinned) pinned.remove(id) else { if (pinned.size >= 3) { showToast("You can pin up to 3 chats"); return }; pinned.add(id) }
        prefs.edit().putStringSet("pinned", pinned.toSet()).apply()
    }

    fun toggleMute(id: String) {
        val nowMuted = id !in muted
        if (nowMuted) muted.add(id) else muted.remove(id)
        prefs.edit().putStringSet("muted", muted.toSet()).apply()
        showToast(if (nowMuted) "Muted. No pop-ups for this chat." else "Unmuted")
    }

    /** Chats in display order: pinned first (in pin order), then most recent. */
    val orderedConversations: List<Conversation>
        get() {
            val shown = conversations.filter { !lockedOut("u:${it.contact.id}") }
            val pins = pinned.mapNotNull { id -> shown.firstOrNull { it.contact.id == id } }
            return pins + shown.filter { it.contact.id !in pinned }
        }
    fun isOnline(c: Contact): Boolean = online[c.id] ?: c.online
    fun isOnline(p: Person): Boolean = online[p.id] ?: p.online
    val unreadTotal: Int get() = conversations.filter { !lockedOut("u:${it.contact.id}") }.sumOf { it.unread }
    val missedCalls: Int get() = callHistory.count { it.incoming && it.status == "missed" && it.id !in seenCalls }
    private val seenCalls = mutableStateListOf<String>()

    private fun enterApp() {
        signedInBefore = true
        tab = Tab.CHATS
        startApp()
    }

    /**
     * Registers this phone's keys first when needed (§4.1, the token changes then), and only then loads data and opens
     * the live connection: messages fetched with the new token carry this phone's envelopes.
     */
    private fun startApp() {
        launchSafe {
            try {
                ensureDevice()
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError) {
                if (e.code == 401) throw e // signs out (launchSafe)
                showToast(e.message ?: "Couldn't set up encryption on this phone yet")
            } catch (e: Exception) {
                showToast("Couldn't set up encryption on this phone. ${humanError(e)}")
            }
            refreshAll()
            // Night 2: ensureDevice is network round trips. If Hey went to the background meanwhile, onBackground has
            // already run: opening the socket now would leave it open in the background, and the server does not push
            // to a device it thinks is online (net/Live.kt). The next onForeground opens it.
            if (Live.wanted(isInForeground, activeCall != null)) {
                startLive()
                startTicker()
            }
            registerPush() // after ensureDevice: registering the device can change the session token
        }
    }

    /**
     * Gives the server this phone's FCM token (POST /api/push/register), so messages and calls reach it while Hey is
     * not open. Does nothing at all when push is off in this build (no Firebase values — notify/HeyPush.kt). A
     * failure is silent: the WebSocket still works, and the next start tries again.
     */
    private fun registerPush() {
        HeyPush.token { t -> viewModelScope.launch { runCatching { api.registerPush(t) } } }
    }

    fun refreshAll() {
        if (api.token == null) return
        val startedAt = System.currentTimeMillis()
        // a message that didn't open because a lookup failed (offline) gets another try
        opened.keys.filter { opened[it] == Opened.Failed }.forEach { opened.remove(it) }
        // Night 3 (DO5): it counts as covering a drop (net/Reconnect.kt) only once it actually reached the server.
        launchSafe { saveMe(api.me()); lastRefreshStartedAt = maxOf(lastRefreshStartedAt, startedAt) }
        refreshConversations()
        refreshRequests()
        refreshCalls()
        refreshGroups()
        refreshSos()
        searchPeople(peopleQuery, debounce = false)
        openChatId?.let { loadThread(it) }
        openGroupId?.let { loadGroupThread(it) }
        launchSafe {
            val c = api.activeCall()
            if (c != null && c.active) {
                if (activeCall == null) onCallEvent("incoming", c)
            } else if (activeCall == null) {
                // Night 2: no call any more. A ringing notification posted by a push whose `call_end` never came would
                // otherwise stay up (it is ongoing): tapping it no longer takes it down while the call is unknown.
                HeyNotifications.cancelCallNotification(getApplication())
            }
        }
    }

    fun refreshConversations() = launchSafe {
        val seen = viewOnceOpened()
        // The phone's own record overrides the server on view-once photos already shown here (ViewOnceRecord).
        val list = api.conversations().map { ViewOnceRecord.applyConversation(it, seen) }
        list.forEach { known[it.contact.id] = it.contact; online.remove(it.contact.id) }
        conversations = list
        loaded = true
        openAll(list.mapNotNull { it.lastMessage })
    }

    fun refreshRequests() = launchSafe { requests = api.requests() }
    fun refreshCalls() = launchSafe { callHistory = api.callHistory() }
    fun refreshBlocked() = launchSafe { blocked = api.blocks() }
    fun refreshAlias() = launchSafe { alias = api.alias() }

    private var searchJob: Job? = null

    fun searchPeople(query: String, debounce: Boolean = true) {
        peopleQuery = query
        searchJob?.cancel()
        searchJob = launchSafe {
            if (debounce) delay(350)
            peopleLoading = true
            try {
                people = api.people(query.trim())
            } finally {
                peopleLoading = false
            }
        }
    }

    fun loadProfile(userId: String) = launchSafe {
        try {
            profiles[userId] = api.profile(userId)
        } catch (e: ApiError) {
            if (e.code == 404) {
                showToast("This profile isn't available")
                popTo { it !is Screen.Profile }
            } else throw e
        }
    }

    // ---- profile ----------------------------------------------------------------------------
    fun saveProfile(patch: MePatch, done: () -> Unit = {}) = launchSafe {
        val wasIdVerified = me?.idVerified == true
        val dobChanged = patch.dob != null && patch.dob != me?.dob
        val saved = api.patchMe(patch)
        saveMe(saved)
        done()
        // 6.0: a new name is checked again against the name on the ID; a mismatch takes the badge away.
        // 7.1: a new date of birth always does (the ID has to be verified again).
        if (wasIdVerified && !saved.idVerified) {
            showToast(if (dobChanged) "Date of birth changed. Verify your ID again." else "Your name no longer matches your ID")
            refreshVerifyStatus()
        } else {
            if (dobChanged) refreshVerifyStatus()
            showToast("Profile saved")
        }
    }

    fun setAvatar(uri: Uri) = launchSafe {
        requireForeignUri(uri)
        val bytes = withContext(Dispatchers.IO) { compressSquare(uri, 512, 85) } ?: throw ApiError("Couldn't read that photo.")
        saveMe(api.setAvatar(bytes))
        avatars.remove(me?.id ?: "")
        avatarVersion++
        showToast("Profile photo updated")
    }

    fun removeAvatar() = launchSafe {
        saveMe(api.removeAvatar())
        avatars.remove(me?.id ?: "")
        avatarVersion++
    }

    /**
     * Day 4 (D3): a profile photo taken with Hey's own camera (Profile.kt, AvatarCamera). [jpeg] was made on this
     * phone from a CameraX frame (ui/Camera.kt takePhoto), so no other app hands Hey a URI to read. Centre-cropped to
     * a square, like a picked photo.
     */
    fun setAvatarPhoto(jpeg: ByteArray) = launchSafe {
        val bytes = withContext(Dispatchers.Default) { squareJpeg(jpeg, 512, 85) } ?: throw ApiError("Couldn't use that photo.")
        saveMe(api.setAvatar(bytes))
        avatars.remove(me?.id ?: "")
        avatarVersion++
        showToast("Profile photo updated")
    }

    private fun squareJpeg(jpeg: ByteArray, max: Int, quality: Int): ByteArray? {
        val bmp = runCatching { BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) }.getOrNull() ?: return null
        val side = minOf(bmp.width, bmp.height)
        if (side <= 0) return null
        val square = Bitmap.createBitmap(bmp, (bmp.width - side) / 2, (bmp.height - side) / 2, side, side)
        return jpegOf(square, max, 0f, quality)
    }

    suspend fun checkUsername(u: String): Pair<Boolean, String?> = try {
        val r = api.checkUsername(u)
        r.available to r.reason
    } catch (e: CancellationException) {
        throw e
    } catch (e: ApiError) {
        false to e.message
    } catch (e: Exception) {
        // Night 2: called from a LaunchedEffect (Profile.kt) — anything escaping here (an answer that isn't the
        // expected JSON) crashed the app while the person typed.
        false to "Couldn't check that username right now."
    }

    // ---- my invite alias + QR --------------------------------------------------------------
    fun rotateAlias() = launchSafe {
        alias = api.rotateAlias()
        saveMe(api.me())
        showToast("New code. The old one no longer works.")
    }

    fun setAliasEnabled(on: Boolean) = launchSafe {
        alias = api.setAliasEnabled(on)
        showToast(if (on) "People can use your code again" else "Your code is paused")
    }

    /**
     * Typed or scanned someone's code: sends them a connection request. A SCANNED invite QR (`hey://invite/<alias>/<pk>`)
     * also carries their identity key: it is recorded as verified, so the line is sealed from the first message (§1.3).
     *
     * Night 2, SECURITY-AUDIT.md N2-H3: only when [scannedInPerson] — the camera read their screen. The default is
     * false, so the "type a code" box (and anything else that is text) can never seal a line: a pasted code is text a
     * server may have rewritten. A typed code whose key differs from the one held still warns.
     */
    fun joinWithAlias(code: String, scannedInPerson: Boolean = false, done: () -> Unit) = launchSafe {
        ensureDevice() // the key table belongs to this account: it must exist before a key is recorded in it
        val url = HeyCrypto.parseHeyUrl(code)
        val alias = if (url != null && url.type == "invite") url.alias ?: code else code.trim().removePrefix("hey://invite/")
        val p = api.sendRequestByAlias(alias)
        val pk = url?.pk
        if (pk != null && !isSelf(p.id)) {
            val proof = if (scannedInPerson) SealProof.SCANNED_IN_PERSON else SealProof.NOT_IN_PERSON
            val held = keyStore.line(p.id)?.pk
            when (SealRule.decide(proof, held, HeyCrypto.b64(pk))) {
                SealDecision.SEAL -> if (keyStore.markVerified(p.id, HeyCrypto.b64(pk), proof)) refreshLine(p.id)
                SealDecision.KEY_MISMATCH ->
                    showToast("${p.first}'s code doesn't match the key this phone holds. Verify the line before trusting it.")
                SealDecision.NOT_ALLOWED -> if (held != null && held != HeyCrypto.b64(pk)) {
                    showToast("${p.first}'s code doesn't match the key this phone holds. Verify the line before trusting it.")
                }
            }
        }
        done()
        refreshRequests()
        if (p.relation == "connected") {
            refreshConversations()
            showToast("You and ${p.first} are connected")
            open(Screen.Chat(p.id))
        } else {
            showToast("Request sent to ${p.first}. You can chat once they accept.")
        }
    }

    // ---- connection requests -----------------------------------------------------------------
    fun connect(p: Person) = launchSafe {
        val updated = api.sendRequest(p.id)
        replacePerson(updated)
        refreshRequests()
        if (updated.relation == "connected") {
            refreshConversations()
            showToast("You and ${p.first} are connected")
        } else {
            showToast("Request sent to ${p.first}")
        }
    }

    fun accept(requestId: String, name: String) = launchSafe {
        replacePerson(api.accept(requestId))
        refreshRequests()
        refreshConversations()
        showToast("You and ${firstOf(name)} are connected. Say hey!")
    }

    fun decline(requestId: String) = launchSafe {
        api.decline(requestId)
        refreshRequests()
        searchPeople(peopleQuery, debounce = false)
    }

    fun cancelRequest(requestId: String, name: String) = launchSafe {
        api.cancel(requestId)
        refreshRequests()
        searchPeople(peopleQuery, debounce = false)
        showToast("Request to ${firstOf(name)} cancelled")
    }

    private fun replacePerson(p: Person) {
        people = people.map { if (it.id == p.id) p else it }
        if (profiles.containsKey(p.id)) loadProfile(p.id)
    }

    fun removeContact(userId: String) = launchSafe {
        val name = contact(userId)?.name ?: "them"
        api.removeContact(userId)
        stack.clear()
        openChatId = null
        refreshConversations()
        searchPeople(peopleQuery, debounce = false)
        showToast("Disconnected. ${firstOf(name)} can't message you any more")
    }

    fun block(userId: String, name: String) = launchSafe {
        api.block(userId)
        stack.clear()
        openChatId = null
        profiles.remove(userId)
        refreshConversations()
        refreshRequests()
        refreshBlocked()
        searchPeople(peopleQuery, debounce = false)
        showToast("${firstOf(name)} is blocked")
    }

    fun unblock(userId: String, name: String) = launchSafe {
        api.unblock(userId)
        refreshBlocked()
        searchPeople(peopleQuery, debounce = false)
        showToast("${firstOf(name)} is unblocked")
    }

    /**
     * Report a person (Play's user-generated-content rule; android-ui's ui/ReportActions.kt builds [body] from what this
     * phone decrypted). [onSent] / [onError] run on the main thread; [onError] gets words for the sheet.
     */
    fun report(body: co.peacehaven.hey.ui.ReportIn, onSent: () -> Unit, onError: (String) -> Unit) {
        viewModelScope.launch {
            try {
                api.report(json.encodeToString(co.peacehaven.hey.ui.ReportIn.serializer(), body))
                onSent()
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError) {
                when {
                    e.code == 401 && api.token != null -> { onError(e.message ?: "Your session ended."); sessionEnded() }
                    e.code == 429 -> onError("You've sent a lot of reports. Try again later.")
                    else -> onError(e.message ?: "Couldn't send the report. Try again.")
                }
            } catch (e: Exception) {
                onError("Couldn't send the report. Try again.")
            }
        }
    }

    // ---- permissions -------------------------------------------------------------------------
    fun loadPermissions(userId: String) = launchSafe { permissions[userId] = api.permissions(userId) }

    fun setPermission(userId: String, patch: PolicyPatch) = launchSafe {
        permissions[userId] = api.setPermissions(userId, patch)
        refreshConversations()
    }

    // ---- chat ------------------------------------------------------------------------------
    /** Opens a chat. If this person asked for a face check each time, the face gate comes first. */
    private fun openChat(userId: String) {
        val c = contact(userId)
        if (c != null && !isSelf(userId) && c.theirs.requireFace) {
            stack.add(Screen.FaceGate(userId))
            return
        }
        stack.add(Screen.Chat(userId))
        openChatId = userId
        loadThread(userId)
    }

    /** The face gate passed: open the chat for real. */
    fun faceGatePassed(userId: String) {
        if (top is Screen.FaceGate) stack.removeAt(stack.lastIndex)
        stack.add(Screen.Chat(userId))
        openChatId = userId
        loadThread(userId)
    }

    private fun loadThread(userId: String) = launchSafe {
        // The phone's own record overrides the server on view-once photos already shown here (ViewOnceRecord).
        val list = ViewOnceRecord.applyAll(api.messages(userId), viewOnceOpened()).sortedWith(byTime)
        threads[userId] = list
        markRead(userId)
        openAll(list)
        loadLine(userId, fresh = true)
    }

    private val lastMarked = mutableMapOf<String, Long>()

    private fun markRead(userId: String) {
        // Night 2: only what the person is actually looking at (net/Visibility.kt) — not a chat under the PIN screen.
        if (!lookingAtChat(userId)) return
        val newest = threads[userId].orEmpty().filter { it.senderId == userId && it.kind != "viewonce" }.maxOfOrNull { it.id } ?: return
        if ((lastMarked[userId] ?: 0L) >= newest && (conversation(userId)?.unread ?: 0) == 0) return
        lastMarked[userId] = newest
        updateConversation(userId) { it.copy(unread = unopenedCount(userId)) }
        launchSafe { api.markRead(userId, newest) }
    }

    private fun unopenedCount(userId: String): Int =
        threads[userId].orEmpty().count { it.senderId == userId && it.kind == "viewonce" && !it.opened && !it.deleted }

    private fun conversation(userId: String) = conversations.firstOrNull { it.contact.id == userId }

    private fun updateConversation(userId: String, change: (Conversation) -> Conversation) {
        conversations = conversations.map { if (it.contact.id == userId) change(it) else it }
    }

    private fun addMessage(raw: Message) {
        val my = me?.id ?: return
        // The phone's own record overrides the server on view-once photos already shown here (ViewOnceRecord).
        val m = ViewOnceRecord.apply(raw, viewOnceOpened())
        openAll(listOf(m))
        val other = if (m.senderId == my) m.recipientId else m.senderId
        threads[other]?.let { list ->
            threads[other] = (if (list.any { it.id == m.id }) list.map { if (it.id == m.id) m else it } else list + m).sortedWith(byTime)
        }
        val conv = conversation(other)
        if (m.scheduled) {
            // only my devices see it until it's delivered; the chat row stays as it is
        } else if (conv == null) {
            refreshConversations()
        } else {
            val incoming = m.senderId == other && other != my
            val bump = if (incoming && !lookingAtChat(other) && conv.lastMessage?.id != m.id) 1 else 0
            val last = conv.lastMessage
            val newer = last == null || last.id == m.id || millisOf(last.createdAt) <= millisOf(m.createdAt)
            val updated = conv.copy(lastMessage = if (newer) m else last, unread = conv.unread + bump)
            conversations = listOf(updated) + conversations.filter { it.contact.id != other }
        }
        if (m.senderId == other && other != my) {
            // a message from someone this phone thought wasn't on the new Hey: their keys exist now
            if (lineDevices[other]?.isEmpty() == true) loadLine(other, fresh = true)
            typing[other] = false
            if (lookingAtChat(other)) markRead(other)
        }
    }

    private fun updateMessage(userId: String, test: (Message) -> Boolean, change: (Message) -> Message) {
        threads[userId]?.let { list -> threads[userId] = list.map { if (test(it)) change(it) else it } }
        conversation(userId)?.lastMessage?.let { last ->
            if (test(last)) updateConversation(userId) { it.copy(lastMessage = change(last)) }
        }
    }

    /**
     * 8.0: [onFailed] gets the text back when the send didn't happen. Hey has no outbox — a message that fails is
     * not queued and not retried — and the composer is cleared the moment Send is pressed, so without this the
     * person's words were simply gone, with a toast where their message should have been.
     */
    fun sendText(userId: String, text: String, silent: Boolean = false, onFailed: ((String) -> Unit)? = null) {
        val value = text.trim()
        if (value.isEmpty()) return
        launchSafe({ onFailed?.invoke(value) }) { sendSealed(userId, "text", null, textPlain(value, silent)) }
    }

    private fun textPlain(value: String, silent: Boolean) =
        Plain(v = 1, t = "text", text = value, sentAt = System.currentTimeMillis(), silent = if (silent) true else null)

    /**
     * Seals [plain] for every certified device of [userId] and of me (my other devices read it too; for "Message
     * yourself" just mine), sends it, and shows it. A changed device list (400 "Missing a device") is fetched again
     * and the message sealed and sent once more (§5.2). There is no `text` in the request: the server never sees it.
     */
    private suspend fun sendSealed(userId: String, kind: String, attachmentId: String?, unsealed: Plain, deliverAt: String? = null): Message {
        // Night 2, N2-M3: the chat it is for is sealed too ("to"), so a server cannot refile it (crypto/SealedContext.kt).
        val plain = withDeliverAt(unsealed, deliverAt).copy(to = userId, g = null)
        ensureDevice()
        val my = me?.id ?: throw ApiError("Sign in again to send messages.")
        val attempt = SendAttempt() // Night 2, wave 3: one client_id for this message, kept across its retries
        var retry = false
        while (true) {
            val targets = if (userId == my) listOf(e2ee.bundle(my, fresh = retry))
            else listOf(e2ee.bundle(userId, fresh = retry), e2ee.bundle(my, fresh = retry))
            if (userId != my) {
                lineDevices[userId] = targets[0].devices
                if (targets[0].devices.isEmpty()) throw ApiError("${contact(userId)?.first ?: "They"} hasn't opened the new Hey yet.")
                // Night 3 (SEC3, S4): fetching the bundle may just have recorded a key change on a VERIFIED line. Then
                // nothing is sealed to the new key until the person accepts it (KeyHold) — it may be the server's.
                if (keyStore.line(userId)?.held == true) { refreshLine(userId); throw ApiError(KeyHold.heldMessage(contact(userId)?.first ?: "Their")) }
            }
            val envelopes = withContext(Dispatchers.Default) { e2ee.sealAll(plain, targets) }
            try {
                val m = api.send(MessageIn(userId, kind, attachmentId, envelopes, deliverAt, clientId = attempt.clientId))
                opened["m:${m.id}"] = Opened.Ok(plain)
                addMessage(m)
                return m
            } catch (e: ApiError) {
                if (e.code == 400 && e.message.orEmpty().contains("hasn't opened the new Hey")) lineDevices[userId] = emptyList()
                when (attempt.afterFailure(e.code, keysOutdated(e))) {
                    SendAttempt.Next.GIVE_UP -> throw e
                    SendAttempt.Next.REFRESH_KEYS -> { retry = true; e2ee.bundles.invalidate() }
                    SendAttempt.Next.SAME_ID -> delay(SEND_RETRY_MS)
                    SendAttempt.Next.NEW_ID -> Unit
                }
            }
        }
    }

    /** The server's answer when the devices a message was sealed for aren't the current ones (§5.2). */
    private fun keysOutdated(e: ApiError): Boolean {
        val text = e.message.orEmpty()
        return e.code == 400 && (text.startsWith("Missing a device") || text.contains("refresh keys"))
    }

    /**
     * §2.2: the file is encrypted once on this phone, the blob is uploaded as octet-stream (no real name, type or
     * length on the server), and the key, nonce, hash, name and type travel inside the sealed message.
     */
    private suspend fun sendFile(userId: String, bytes: ByteArray, mime: String, name: String, kind: String, durationMs: Long, voice: String? = null) {
        ensureDevice()
        if (bytes.size > HeyCrypto.MAX_FILE_BYTES) throw ApiError("Files can be up to 60 MB.")
        val enc = withContext(Dispatchers.Default) { crypto.encryptFile(bytes) }
        val att = api.upload(userId, enc.blob, "application/octet-stream", kind, "blob")
        rememberSent(MediaKey.of(HeyCrypto.b64(enc.hash), HeyCrypto.b64(enc.key)), kind, bytes, name)
        sendSealed(userId, kind, att.id, filePlain(kind, enc, name, mime, bytes.size.toLong(), durationMs, voice))
    }

    private fun filePlain(kind: String, enc: co.peacehaven.hey.crypto.FileCipher, name: String, mime: String, size: Long, durationMs: Long, voice: String? = null) = Plain(
        v = 1, t = "file", kind = kind, key = HeyCrypto.b64(enc.key), nonce = HeyCrypto.b64(enc.nonce), hash = HeyCrypto.b64(enc.hash),
        name = name, mime = mime, size = size, durationMs = durationMs.takeIf { it > 0 }, sentAt = System.currentTimeMillis(),
        voice = voice?.takeIf { it != VoiceStyle.OFF.id },
    )

    /** What I just sent opens from the phone's own cache, without a download (never for view-once). */
    private suspend fun rememberSent(cacheKey: String?, kind: String, bytes: ByteArray, name: String) {
        val key = cacheKey ?: return // Night 2, N2-M2: cached under the sealed hash + key (media/MediaKey.kt)
        when (kind) {
            "viewonce" -> Unit
            "image" -> decode(bytes, 1400)?.let { images.put(key, it) }
            else -> withContext(Dispatchers.IO) { runCatching { mediaFile(key, name).writeBytes(bytes) } }
        }
    }

    /** "photo" | "file" | "voice note" | "video" while an upload is running, else null. */
    var sending by mutableStateOf<String?>(null)
        private set

    /** Sends a photo (optionally view-once), a file or a video picked from the phone. */
    fun sendFromUri(userId: String, uri: Uri, kind: String) {
        if (!isForeignUri(uri)) { showToast(FOREIGN_URI_ONLY); return }
        sending = when (kind) { "image", "viewonce" -> "photo"; "video" -> "video"; else -> "file" }
        launchSafe {
            try {
                val resolver = getApplication<Application>().contentResolver
                val (bytes, contentType, name) = withContext(Dispatchers.IO) {
                    if (kind == "image" || kind == "viewonce") {
                        Triple(compress(uri, 1600) ?: throw ApiError("Couldn't read that photo. Try another one."), "image/jpeg", "photo.jpg")
                    } else {
                        val type = resolver.getType(uri) ?: if (kind == "video") "video/mp4" else "application/octet-stream"
                        val fname = fileName(uri) ?: if (kind == "video") "video.mp4" else "file"
                        // Night 2: never more than the limit in memory (media/Capped.kt) — readBytes() then a size check
                        // read a 2 GB video whole and crashed with OutOfMemoryError, which launchSafe does not catch.
                        val data = resolver.openInputStream(uri)?.use { Capped.read(it, HeyCrypto.MAX_FILE_BYTES) ?: throw ApiError("Files can be up to 60 MB.") }
                            ?: throw ApiError("Couldn't read that file.")
                        Triple(data, type, fname)
                    }
                }
                sendFile(userId, bytes, contentType, name, kind, 0)
                if (kind == "viewonce") showToast("Sent as view once")
            } finally {
                sending = null
            }
        }
    }

    /** Sends a recorded voice note (an .m4a file in the cache). */
    fun sendVoiceNote(userId: String, file: File, durationMs: Long) {
        sending = "voice note"
        launchSafe {
            try {
                val bytes = withContext(Dispatchers.IO) { file.readBytes() }
                if (bytes.isEmpty()) throw ApiError("The recording is empty.")
                sendFile(userId, bytes, "audio/mp4", "voice-note.m4a", "audio", durationMs)
            } finally {
                sending = null
                file.delete()
            }
        }
    }

    /**
     * A voice note recorded with a voice style (5.1 §2): [pcm] is the raw 16 kHz recording, held in memory only. The style
     * is applied here, the original is zeroed, and only the processed WAV is encrypted and sent.
     */
    fun sendMaskedVoiceNote(ref: ChatRef, pcm: ShortArray, durationMs: Long, style: VoiceStyle) {
        sending = "voice note"
        launchSafe {
            try {
                val wav = withContext(Dispatchers.Default) {
                    val masked = co.peacehaven.hey.voice.VoiceFx.process(pcm, co.peacehaven.hey.voice.MaskedRecorder.RATE, style)
                    pcm.fill(0)
                    co.peacehaven.hey.voice.VoiceFx.wav(masked, co.peacehaven.hey.voice.MaskedRecorder.RATE).also { masked.fill(0) }
                }
                val gid = ref.groupId
                val uid = ref.userId
                if (gid != null) sendGroupFile(gid, wav, "audio/wav", "voice-note.wav", "audio", durationMs, style.id)
                else if (uid != null) sendFile(uid, wav, "audio/wav", "voice-note.wav", "audio", durationMs, style.id)
            } finally {
                sending = null
            }
        }
    }

    fun deleteMessage(userId: String, messageId: Long) = launchSafe {
        api.deleteMessage(messageId)
        updateMessage(userId, { it.id == messageId }) { it.copy(deleted = true, envelope = null, attachmentId = null) }
        opened.remove("m:$messageId")
    }

    private fun fileName(uri: Uri): String? {
        val resolver = getApplication<Application>().contentResolver
        return runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0) else null
            }
        }.getOrNull() ?: uri.lastPathSegment
    }

    /** Shrinks a photo to at most [max] px, keeps it upright, and re-encodes it as JPEG (drops location data). */
    private fun compress(uri: Uri, max: Int): ByteArray? {
        val resolver = getApplication<Application>().contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        if (bounds.outWidth <= 0) return null
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= max) sample *= 2
        val bmp = resolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample })
        } ?: return null
        val degrees = runCatching {
            resolver.openInputStream(uri)?.use {
                when (androidx.exifinterface.media.ExifInterface(it).getAttributeInt(androidx.exifinterface.media.ExifInterface.TAG_ORIENTATION, 1)) {
                    6 -> 90f; 3 -> 180f; 8 -> 270f; else -> 0f
                }
            } ?: 0f
        }.getOrDefault(0f)
        return jpegOf(bmp, max, degrees)
    }

    /** Shrinks, centre-crops to square, and re-encodes as JPEG. Used for avatar uploads (always 1:1). */
    private fun compressSquare(uri: Uri, max: Int, quality: Int = 85): ByteArray? {
        val resolver = getApplication<Application>().contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        if (bounds.outWidth <= 0) return null
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= max) sample *= 2
        val bmp = resolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample })
        } ?: return null
        val degrees = runCatching {
            resolver.openInputStream(uri)?.use {
                when (androidx.exifinterface.media.ExifInterface(it).getAttributeInt(androidx.exifinterface.media.ExifInterface.TAG_ORIENTATION, 1)) {
                    6 -> 90f; 3 -> 180f; 8 -> 270f; else -> 0f
                }
            } ?: 0f
        }.getOrDefault(0f)
        // Rotate first, then centre-crop to square
        val rotated = if (degrees != 0f) {
            val m = Matrix().apply { postRotate(degrees) }
            Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
        } else bmp
        val side = minOf(rotated.width, rotated.height)
        val x = (rotated.width - side) / 2
        val y = (rotated.height - side) / 2
        val square = Bitmap.createBitmap(rotated, x, y, side, side)
        return jpegOf(square, max, 0f, quality)
    }

    private var lastTypingSent = 0L

    fun typingTo(userId: String) {
        val now = System.currentTimeMillis()
        if (now - lastTypingSent < 3000) return
        lastTypingSent = now
        socket?.send("""{"type":"typing","to":"$userId"}""")
    }

    // ---- photos / files ----------------------------------------------------------------------
    private val images = object : LruCache<String, ImageBitmap>((Runtime.getRuntime().maxMemory() / 8).toInt().coerceAtLeast(4 * 1024 * 1024)) {
        override fun sizeOf(key: String, value: ImageBitmap): Int = value.width * value.height * 4
    }
    private val avatars = mutableMapOf<String, ImageBitmap?>()
    var avatarVersion by mutableStateOf(0)
        private set

    /** A photo in a chat: downloaded, checked against its hash, decrypted, cached on this phone. Null if it can't be shown. */
    suspend fun image(m: Message): ImageBitmap? {
        val id = m.attachmentId ?: return null
        val plain = (openNow(m) as? Opened.Ok)?.plain ?: return null
        // Once opened, `kind` is the SEALED kind (B1). A view-once photo the server relabelled as "image" would
        // otherwise be fetched here with persist = true and written to this phone — so ordinary photos only.
        if (m.kind != "image") return null
        // Night 2, N2-M2: the cache is keyed by the SEALED hash, never by the server's attachment id — a server could
        // otherwise point this message at another photo already on this phone and have it shown as this one.
        val key = MediaKey.of(plain.hash, plain.key) ?: return null
        images.get(key)?.let { return it }
        val bytes = runCatching { attachmentBytes(plain, persist = true) { api.attachment(id) } }.getOrNull() ?: return null
        val bmp = decode(bytes, 1400) ?: return null
        images.put(key, bmp)
        return bmp
    }

    /** Someone's profile photo (cached; null if they have none). */
    suspend fun avatar(userId: String): ImageBitmap? {
        if (avatars.containsKey(userId)) return avatars[userId]
        // Night 2 (lead's request 3): "no photo" is remembered only when the server SAID so (404). Offline, a 5xx or
        // a timeout used to be cached as "no photo" too, so the initials stayed for the rest of the session.
        val bytes = photoBytes { api.avatar(userId) } ?: return null
        val bmp = if (bytes.isEmpty()) null else runCatching { decode(bytes, 400) }.getOrNull()
        avatars[userId] = bmp
        return bmp
    }

    /** The photo's bytes; an EMPTY array when the server answered 404 (there is none); null when unknown (try again). */
    private suspend fun photoBytes(fetch: suspend () -> ByteArray): ByteArray? = try {
        fetch()
    } catch (e: CancellationException) {
        throw e
    } catch (e: ApiError) {
        if (e.code == 404) ByteArray(0) else null
    } catch (e: Exception) {
        null
    }

    /** A view-once photo: fetched once, decrypted in memory only, never written anywhere. Throws ApiError with the reason if it's gone. */
    suspend fun viewOncePhoto(m: Message): ImageBitmap {
        // Already shown on this phone: refused whatever the server now says about it (ViewOnceRecord).
        if (m.id in viewOnceOpened()) throw ApiError("You've already opened this photo. View-once photos open once.")
        val id = m.attachmentId ?: throw ApiError("This photo is no longer available.")
        val plain = (openNow(m) as? Opened.Ok)?.plain ?: throw ApiError("Couldn't open this photo.")
        val bytes = attachmentBytes(plain, persist = false) { api.attachment(id) }
        return decode(bytes, 1400) ?: throw ApiError("This photo couldn't be shown.")
    }

    /**
     * Night 3 (SEC3, media/UriGuard.kt): a URI another app handed back (a picker, the crop screen) is read only if it is
     * someone else's `content://` — never a `file://` path or Hey's own provider, which would let that app have Hey
     * upload or send one of Hey's private files.
     */
    private fun isForeignUri(uri: Uri): Boolean =
        UriGuard.isForeignContent(uri.scheme, uri.authority, getApplication<Application>().packageName)

    private fun requireForeignUri(uri: Uri) {
        if (!isForeignUri(uri)) throw ApiError(FOREIGN_URI_ONLY)
    }

    /** A file / voice note / video: downloaded, checked, decrypted into the app's private cache, and returned. */
    suspend fun download(m: Message): File {
        val id = m.attachmentId ?: throw ApiError("This file is no longer available.")
        val plain = (openNow(m) as? Opened.Ok)?.plain ?: throw ApiError("Couldn't open this file.")
        return decryptedFile(plain) { api.attachment(id) }
    }

    /** The name a received file gets on this phone (from inside the sealed message, never from the server). */
    fun fileName(m: Message): String? = ((opened["m:${m.id}"] as? Opened.Ok)?.plain)?.name

    /**
     * The decrypted copy's place in the private cache. Night 2, N2-M2 / N2-L5: named by [key] — MediaKey.of(the
     * sealed hash), letters and digits only — and no longer by the server's raw attachment id, which chose what the
     * cache returned and could even climb out of the folder ("../").
     */
    private fun mediaFile(key: String, filename: String?): File {
        val dir = File(getApplication<Application>().cacheDir, "files").apply { mkdirs() }
        return File(dir, "$key-${MediaKey.safeName(filename)}")
    }

    private fun mediaFile(plain: Plain): File =
        mediaFile(MediaKey.of(plain.hash, plain.key) ?: throw ApiError("Couldn't open this file."), plain.name)

    private suspend fun decryptedFile(plain: Plain, fetch: suspend () -> ByteArray): File {
        val f = mediaFile(plain)
        if (!f.exists() || f.length() == 0L) {
            val bytes = attachmentBytes(plain, persist = false, fetch = fetch)
            withContext(Dispatchers.IO) { f.writeBytes(bytes) }
        }
        return f
    }

    /**
     * The plaintext of an attachment (§2.2): the downloaded blob must hash to the value inside the sealed message, then it
     * is decrypted with the key from the message. [persist]: keep the decrypted bytes in the private cache (not view-once).
     */
    private suspend fun attachmentBytes(plain: Plain, persist: Boolean, fetch: suspend () -> ByteArray): ByteArray {
        val cached = mediaFile(plain)
        if (persist && cached.exists() && cached.length() > 0) withContext(Dispatchers.IO) { runCatching { cached.readBytes() }.getOrNull() }?.let { return it }
        val key = HeyCrypto.unb64(plain.key) ?: throw ApiError("Couldn't open this file.")
        val nonce = HeyCrypto.unb64(plain.nonce) ?: throw ApiError("Couldn't open this file.")
        val hash = HeyCrypto.unb64(plain.hash) ?: throw ApiError("Couldn't open this file.")
        val blob = fetch()
        val bytes = withContext(Dispatchers.Default) { crypto.decryptFile(blob, key, nonce, hash) }
            ?: throw ApiError("This file doesn't match what was sent, so it wasn't opened.")
        if (persist) withContext(Dispatchers.IO) { runCatching { cached.writeBytes(bytes) } }
        return bytes
    }

    private suspend fun decode(bytes: ByteArray, max: Int): ImageBitmap? = withContext(Dispatchers.Default) {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= max) sample *= 2
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })?.asImageBitmap()
    }

    fun message(userId: String, messageId: Long): Message? = threads[userId]?.firstOrNull { it.id == messageId }

    // ---- end-to-end encryption (PROTOCOL.md) ------------------------------------------------------------------
    private val crypto: HeyCrypto by lazy { HeyCrypto(LazySodiumAndroid(SodiumAndroid())) }
    private val keyStore: KeyStore by lazy { KeyStore(getApplication(), crypto) }
    val e2ee: E2ee by lazy {
        E2ee(crypto, keyStore, api).also { e ->
            e.onLineSeen = { userId, seen -> viewModelScope.launch { lineSeen(userId, seen) } }
        }
    }

    /** What happened when this phone tried to open each message: "m:<id>" (chats) and "g:<id>" (groups). Absent = not yet. */
    val opened = mutableStateMapOf<String, Opened>()
    private val opening = mutableSetOf<String>()

    /** Contacts' lines as this phone knows them (mirror of the TOFU table, so the UI recomposes). */
    val lines = mutableStateMapOf<String, KeyStore.Line>()

    /** Each person's certified devices from their last bundle (absent = not fetched yet; empty = no new Hey yet). */
    val lineDevices = mutableStateMapOf<String, List<DeviceKeys>>()

    /** True once this phone's keys are registered for the signed-in account (checked once per app start). */
    var deviceReady by mutableStateOf(false)
        private set
    private val deviceLock = Mutex()

    /**
     * §4.1 + §4.3: this phone has keys for the signed-in account and the server has them (registers when it doesn't —
     * the token is then replaced and the live connection reopened); the prekey is rotated when a week old.
     */
    private suspend fun ensureDevice() {
        val user = me ?: return
        deviceLock.withLock {
            if (deviceReady && keyStore.owner == user.id) return
            val fresh = withContext(Dispatchers.Default) { keyStore.ensureKeys(user.id) }
            val mine = keyStore.identity() ?: throw ApiError("Couldn't make this phone's keys.")
            val pk = HeyCrypto.b64(mine.pk)
            val current = if (fresh) null else try {
                api.currentDevice()
            } catch (e: ApiError) {
                if (e.code == 401) throw e
                null
            }
            val registered = current != null && current.id == user.id && current.active && current.signPk == pk
            if (!registered) {
                val spkPk = keyStore.currentSpkPk() ?: throw ApiError("Couldn't make this phone's keys.")
                val spkSig = keyStore.currentSpkSig() ?: throw ApiError("Couldn't make this phone's keys.")
                val out = api.registerDevice(
                    DeviceKeysIn(
                        kind = "phone", name = phoneName(), signPk = pk, spkId = keyStore.currentSpkId(),
                        spkPk = HeyCrypto.b64(spkPk), spkSig = HeyCrypto.b64(spkSig),
                        cert = HeyCrypto.b64(crypto.makeCert(mine.sk, user.id, mine.pk)),
                    ),
                )
                api.token = out.token
                SessionStore.write(getApplication(), out.token)
                keyStore.markRegistered(user.id)
                e2ee.bundles.invalidate(user.id)
                // the live connection is per device: reopen it with the new token so this phone's envelopes arrive
                if (socket != null) {
                    stopLive()
                    startLive()
                }
            }
            if (keyStore.prekeyDue()) {
                keyStore.newPrekey()?.let { p ->
                    val ok = runCatching {
                        api.rotatePrekey(PrekeyIn(p.id, HeyCrypto.b64(p.keys.pk), HeyCrypto.b64(p.sig)))
                    }.isSuccess
                    if (ok) {
                        keyStore.commitPrekey(p)
                        e2ee.bundles.invalidate(user.id)
                    }
                }
            }
            deviceReady = true
            lines.putAll(keyStore.lines()) // seals in the chat list from the first frame after start
        }
    }

    private fun phoneName(): String =
        listOf(android.os.Build.MANUFACTURER, android.os.Build.MODEL).filter { !it.isNullOrBlank() }.joinToString(" ").take(80).ifBlank { "Phone" }

    /** Opens messages in the background; the UI shows them as they open. */
    private fun openAll(list: List<Message>) {
        val todo = list.filter { !it.deleted && "m:${it.id}" !in opened && "m:${it.id}" !in opening }
        if (todo.isEmpty()) return
        todo.forEach { opening.add("m:${it.id}") }
        viewModelScope.launch {
            try {
                for (m in todo) {
                    opened["m:${m.id}"] = openIn(m.envelope, m.senderId, recipientId = m.recipientId, groupId = null, messageId = m.id)
                }
            } finally {
                todo.forEach { opening.remove("m:${it.id}") }
            }
        }
    }

    /** Opens one message now (or returns what it already opened to). Never throws. */
    suspend fun openNow(m: Message): Opened {
        opened["m:${m.id}"]?.let { return it }
        val o = openIn(m.envelope, m.senderId, recipientId = m.recipientId, groupId = null, messageId = m.id)
        opened["m:${m.id}"] = o
        return o
    }

    private fun openAllGroup(list: List<GroupMessage>) {
        val todo = list.filter { !it.deleted && it.kind != "system" && it.senderId != null && "g:${it.id}" !in opened && "g:${it.id}" !in opening }
        if (todo.isEmpty()) return
        todo.forEach { opening.add("g:${it.id}") }
        viewModelScope.launch {
            try {
                for (m in todo) {
                    val sender = m.senderId ?: continue
                    opened["g:${m.id}"] = openIn(m.envelope, sender, recipientId = null, groupId = m.groupId, messageId = m.id)
                }
            } finally {
                todo.forEach { opening.remove("g:${it.id}") }
            }
        }
    }

    suspend fun openNow(m: GroupMessage): Opened {
        opened["g:${m.id}"]?.let { return it }
        val sender = m.senderId ?: return Opened.Failed
        val o = openIn(m.envelope, sender, recipientId = null, groupId = m.groupId, messageId = m.id)
        opened["g:${m.id}"] = o
        return o
    }

    /**
     * Opens one envelope filed under a one-to-one chat with [recipientId] or under group [groupId]. Never throws.
     * Night 2, SECURITY-AUDIT.md N2-M3: a message whose sealed "to" / "g" names a different conversation than the one the
     * server filed it under does not open (it was moved by the server); one with neither (an older app) opens as before.
     */
    private suspend fun openIn(env: Envelope?, senderId: String, recipientId: String?, groupId: String?, messageId: Long): Opened {
        val o = runCatching { e2ee.open(env, senderId) }.getOrDefault(Opened.Failed)
        if (o !is Opened.Ok) return o
        val p = o.plain
        if (!SealedContext.matches(p.to, p.g, recipientId, groupId)) {
            android.util.Log.w("HeyE2ee", "A message was filed under a conversation it was not written for; it was not opened.")
            return Opened.Failed
        }
        // Night 3 (SEC3, S6): the context is required now, so SealedContext.matches above already refused a message
        // with neither "to" nor "g"; the night-2 per-device rule for context-less messages has nothing left to decide.
        // Night 3 (SEC3, S7): the same envelope again under another message id is a replay by the server — after
        // "Clear chat", outside the loaded page, or a view-once photo shown again. It does not open (crypto/NonceLedger).
        if (env != null) {
            val messageKey = if (groupId != null) "g:$messageId" else "m:$messageId"
            if (runCatching { keyStore.isReplay(env.fromDev, env.n, messageKey) }.getOrDefault(false)) {
                android.util.Log.w("HeyE2ee", "A message the server sent again under another id was not opened (replay).")
                return Opened.Failed
            }
        }
        return o
    }

    fun openedOf(m: Message): Opened? = opened["m:${m.id}"]
    fun openedOf(m: GroupMessage): Opened? = opened["g:${m.id}"]

    /**
     * The messages to show: a second message from the same sender with the same `sent_at` is a replay and is dropped (§2.1).
     */
    fun visible(list: List<Message>): List<Message> {
        val seen = HashSet<String>()
        val now = System.currentTimeMillis()
        val other = list.firstOrNull()?.let { if (it.senderId == me?.id) it.recipientId else it.senderId }
        val cleared = other?.let { clearedUpTo["u:$it"] } ?: 0L
        val (pending, sent) = list.filter { m ->
            if (!m.scheduled && cleared > 0 && millisOf(m.createdAt) <= cleared) return@filter false
            if (expired(m.expiresAt, now)) return@filter false
            val sentAt = (opened["m:${m.id}"] as? Opened.Ok)?.plain?.sentAt ?: return@filter true
            seen.add("${m.senderId}|$sentAt")
        }.let { kept -> MessageOrder.sorted(kept, { it.id }) { orderKey((opened["m:${it.id}"] as? Opened.Ok)?.plain, it.scheduled, it.deliverAt, it.createdAt) } }
            .partition { it.scheduled }
        return sent + pending
    }

    fun visibleGroup(list: List<GroupMessage>): List<GroupMessage> {
        val seen = HashSet<String>()
        val now = System.currentTimeMillis()
        val cleared = list.firstOrNull()?.let { clearedUpTo["g:${it.groupId}"] } ?: 0L
        val (pending, sent) = list.filter { m ->
            if (!m.scheduled && cleared > 0 && millisOf(m.createdAt) <= cleared) return@filter false
            if (expired(m.expiresAt, now)) return@filter false
            val sentAt = (opened["g:${m.id}"] as? Opened.Ok)?.plain?.sentAt ?: return@filter true
            seen.add("${m.senderId}|$sentAt")
        }.let { kept -> MessageOrder.sorted(kept, { it.id }) { orderKey((opened["g:${it.id}"] as? Opened.Ok)?.plain, it.scheduled, it.deliverAt, it.createdAt) } }
            .partition { it.scheduled }
        return sent + pending
    }

    private fun millisOf(iso: String?): Long = parseTime(iso)?.toEpochMilli() ?: 0L

    /**
     * M1: where a message goes on screen (net/MessageOrder.kt) — its sealed time once it is open, the server's until
     * then. One still waiting to be delivered (mine, scheduled) is placed by when it is due.
     */
    private fun orderKey(plain: Plain?, scheduled: Boolean, deliverAt: String?, createdAt: String): Long =
        MessageOrder.key(plain?.sentAt, plain?.deliverAt) { millisOf(if (scheduled) deliverAt ?: createdAt else createdAt) }

    /** M1: a scheduled message seals the time it is due, so it can keep its delivery position (net/MessageOrder.kt). */
    private fun withDeliverAt(plain: Plain, deliverAt: String?): Plain =
        parseTime(deliverAt)?.toEpochMilli()?.let { plain.copy(deliverAt = it) } ?: plain

    /**
     * The order threads are STORED in: the server's (delivery time, then id). The order SHOWN is `visible` /
     * `visibleGroup`, which re-sorts by the sealed time as messages open (M1, net/MessageOrder.kt).
     */
    private val byTime: Comparator<Message> = compareBy<Message>({ millisOf(it.createdAt) }, { it.id })
    private val byTimeGroup: Comparator<GroupMessage> = compareBy<GroupMessage>({ millisOf(it.createdAt) }, { it.id })

    private fun expired(expiresAt: String?, now: Long): Boolean {
        val t = parseTime(expiresAt) ?: return false
        return t.toEpochMilli() <= now
    }

    /** One line of text for a message (chat list, notifications): the decrypted text, or what the message is. */
    fun previewText(o: Opened?, kind: String): String = when (o) {
        null -> "Message"
        Opened.NoEnvelope -> "Sent before this phone was set up"
        Opened.Failed -> "Couldn't open this message"
        is Opened.Ok -> {
            val p = o.plain
            val caption = p.text?.takeIf { it.isNotBlank() }
            when (kind) {
                "text" -> p.text.orEmpty()
                "viewonce" -> "Photo · view once"
                "image" -> caption?.let { "Photo · $it" } ?: "Photo"
                "audio" -> "Voice note"
                "video" -> caption?.let { "Video · $it" } ?: "Video"
                else -> p.name ?: "File"
            }
        }
    }

    // ---- sealed lines (§1.3, §6) ----

    private fun lineSeen(userId: String, seen: KeyStore.Seen) {
        refreshLine(userId)
        if (seen == KeyStore.Seen.CHANGED) {
            showToast("⟳ ${contact(userId)?.first ?: "Someone"}'s line was re-issued. Verify it again.")
        }
    }

    private fun refreshLine(userId: String) {
        val line = keyStore.line(userId)
        if (line == null) lines.remove(userId) else lines[userId] = line
    }

    /** Fetches [userId]'s keys (and mine) for the chat's lock line, the seal and the line page. Quiet on failure. */
    fun loadLine(userId: String, fresh: Boolean = false) = viewModelScope.launch {
        val my = me?.id ?: return@launch
        try {
            if (!deviceReady) ensureDevice()
            lineDevices[userId] = e2ee.bundle(userId, fresh).devices
            if (userId != my) lineDevices[my] = e2ee.bundle(my, fresh).devices
            refreshLine(userId)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // offline or not allowed: the lock line and line page simply stay as they were
        }
    }

    fun lineVerified(userId: String): Boolean = !isSelf(userId) && lines[userId]?.verified == true
    fun lineReissued(userId: String): Boolean = !isSelf(userId) && lines[userId]?.reissued == true
    fun dismissReissued(userId: String) { keyStore.clearReissued(userId); refreshLine(userId) }

    /**
     * Night 3 (SEC3, S4): sending to [userId] is held because their verified line's key changed. True until the person
     * taps "Accept new key" ([acceptNewKey]) or verifies the line again in person. Request to the UI owner: show it on
     * the re-issued pill in Chat.kt / Line.kt with an "Accept new key" button.
     */
    fun lineHeld(userId: String): Boolean = !isSelf(userId) && lines[userId]?.held == true

    /** Night 3 (SEC3, S4): "Accept new key": messages to [userId] are sealed to the new key from now on (not sealed). */
    fun acceptNewKey(userId: String) { keyStore.acceptNewKey(userId); refreshLine(userId) }

    /** The pair alias of my line with [userId], computed on this phone (§1.3); null until both identity keys are known. */
    fun pairAlias(userId: String): String? {
        if (isSelf(userId)) return null
        val mine = runCatching { keyStore.identity()?.pk }.getOrNull() ?: return null
        val theirs = HeyCrypto.unb64(lines[userId]?.pk)?.takeIf { it.size == 32 } ?: return null
        return crypto.pairAlias(mine, theirs)
    }

    /** My verify QR text: `hey://verify/<my id>/<my key>`. */
    fun myVerifyQr(): String? {
        val id = me?.id ?: return null
        val pk = runCatching { keyStore.identity()?.pk }.getOrNull() ?: return null
        return HeyCrypto.verifyUrl(id, pk)
    }

    /** My invite QR text with my key in it (§1.3), so whoever scans it starts with a sealed line. */
    fun myInviteQr(alias: String): String {
        val pk = runCatching { keyStore.identity()?.pk }.getOrNull() ?: return "hey://invite/$alias"
        return HeyCrypto.inviteUrl(alias, pk)
    }

    /** "a1b2 c3d4 e5f6 a7b8 c9d0" for an identity / device key (base64url). */
    fun fingerprintShort(pkB64: String?): String? {
        val pk = HeyCrypto.unb64(pkB64)?.takeIf { it.size == 32 } ?: return null
        return runCatching { crypto.fingerprintShort(pk) }.getOrNull()
    }

    fun myIdentityPk(): String? = runCatching { keyStore.identity()?.pk }.getOrNull()?.let { HeyCrypto.b64(it) }

    /**
     * A scanned code on the line page. The key in their verify QR must be the key this phone holds for them: then the line
     * is sealed on this phone. Anything else is said plainly and nothing changes.
     */
    fun verifyScanned(userId: String, text: String, scannedInPerson: Boolean = false) = launchSafe {
        val name = contact(userId)?.first ?: "them"
        val url = HeyCrypto.parseHeyUrl(text)
        val pk = url?.pk
        if (url == null || pk == null) { showToast("That isn't a Hey verify code."); return@launchSafe }
        if (url.type == "verify" && url.userId != userId) { showToast("That code belongs to someone else."); return@launchSafe }
        if (lines[userId] == null) runCatching { e2ee.bundle(userId, fresh = true) }
        refreshLine(userId)
        val held = lines[userId]?.pk
        when {
            held == null -> showToast("$name hasn't opened the new Hey yet. Try again later.")
            held != HeyCrypto.b64(pk) -> showToast("The code doesn't match the key this phone holds for $name. Don't trust this line until it does.")
            // Night 2, N2-H3: a code that did not come through this phone's camera never seals (SealProof).
            !scannedInPerson -> showToast("Scan $name's code with the camera to seal the line.")
            keyStore.markVerified(userId, held, SealProof.SCANNED_IN_PERSON) -> { refreshLine(userId); showToast("Line sealed. You and $name compared codes.") }
        }
    }

    private val pretty = Json { prettyPrint = true }

    /** "What the server sees" for one message: everything it stores and sends for it to this phone. */
    fun serverView(m: Message): String = pretty.encodeToString(
        JsonObject.serializer(),
        JsonObject(
            buildMap<String, JsonElement> {
                put("id", JsonPrimitive(m.id))
                put("sender_id", JsonPrimitive(m.senderId))
                put("recipient_id", JsonPrimitive(m.recipientId))
                put("kind", JsonPrimitive(m.serverKind)) // the server's own, untrusted label (B1) — not the sealed kind
                m.attachmentId?.let { put("attachment_id", JsonPrimitive(it)) }
                if (m.size > 0) put("size", JsonPrimitive(m.size))
                put("created_at", JsonPrimitive(m.createdAt))
                put("text", JsonNull)
                put("envelope", m.envelope?.let { json.encodeToJsonElement(Envelope.serializer(), it) } ?: JsonNull)
            },
        ),
    )

    fun serverView(m: GroupMessage): String = pretty.encodeToString(
        JsonObject.serializer(),
        JsonObject(
            buildMap<String, JsonElement> {
                put("id", JsonPrimitive(m.id))
                put("group_id", JsonPrimitive(m.groupId))
                put("sender_id", m.senderId?.let { JsonPrimitive(it) } ?: JsonNull)
                put("kind", JsonPrimitive(m.serverKind)) // the server's own, untrusted label (B1) — not the sealed kind
                m.attachmentId?.let { put("attachment_id", JsonPrimitive(it)) }
                if (m.size > 0) put("size", JsonPrimitive(m.size))
                put("created_at", JsonPrimitive(m.createdAt))
                put("text", m.text?.let { JsonPrimitive(it) } ?: JsonNull)
                put("envelope", m.envelope?.let { json.encodeToJsonElement(Envelope.serializer(), it) } ?: JsonNull)
            },
        ),
    )

    /** "What the server holds for this line": the raw record of the last message in the chat, or null. */
    fun lastServerView(userId: String): String? = threads[userId]?.lastOrNull { !it.deleted }?.let { serverView(it) }

    /**
     * View-once photos this account has opened on this phone (net/ViewOnceRecord.kt, stored with the keys). Empty
     * until the key store belongs to the signed-in account — just after a sign-in it can still be another account's.
     */
    private fun viewOnceOpened(): Set<Long> =
        if (ViewOnceRecord.belongsTo(keyStore.owner, me?.id)) keyStore.openedViewOnce() + shownNow else emptySet()

    /**
     * Shown in this session, added on the main thread the instant the photo appears. The disk write below runs on IO
     * and takes a moment; without this, a server message arriving in that moment would be judged by the old record.
     */
    private val shownNow = HashSet<Long>()

    /**
     * A view-once photo has just gone on screen. Recorded at once — before it is closed and before the server is told
     * — so a server that later says "not opened" cannot get it shown again. Written off the main thread, synchronously
     * to disk (KeyStore.recordViewOnceOpened).
     */
    fun viewOnceShown(messageId: Long) {
        if (!ViewOnceRecord.belongsTo(keyStore.owner, me?.id)) return
        shownNow.add(messageId)
        viewModelScope.launch(Dispatchers.IO) { runCatching { keyStore.recordViewOnceOpened(messageId) } }
    }

    /** Tell the server a view-once photo was seen; it deletes the file for good. */
    fun markOpened(userId: String, messageId: Long) {
        updateMessage(userId, { it.id == messageId }) { it.copy(opened = true, attachmentId = null) }
        updateConversation(userId) { it.copy(unread = unopenedCount(userId)) }
        launchSafe { api.markOpened(messageId) }
    }

    // ---- calls ---------------------------------------------------------------------------------
    var callHistory by mutableStateOf<List<Call>>(emptyList())
        private set
    var activeCall by mutableStateOf<Call?>(null)
        private set
    private var iceServers: List<IceServer> = emptyList()

    val calls: CallManager by lazy {
        CallManager(
            getApplication(),
            sendSignal = { id, signal, data ->
                val event = JsonObject(mapOf("type" to JsonPrimitive("signal"), "call_id" to JsonPrimitive(id), "signal" to JsonPrimitive(signal), "data" to data))
                socket?.send(json.encodeToString(JsonObject.serializer(), event))
            },
            onConnectionLost = { viewModelScope.launch { if (activeCall?.status == "connected") endCall() } },
        )
    }
    private var mediaReady = false

    private fun personFor(userId: String): Person? =
        contact(userId)?.let { c -> Person(c.id, c.name, c.username, c.headline, c.company, c.title, c.verified, c.hasAvatar, c.online, "connected") }

    fun startCall(userId: String, video: Boolean) = launchSafe {
        if (activeCall != null) { showToast("You're already in a call"); return@launchSafe }
        val c = api.startCall(userId, video)
        activeCall = c.copy(person = c.person ?: personFor(userId))
        iceServers = runCatching { api.iceServers() }.getOrDefault(emptyList())
    }

    /** Call screen: permissions granted, start local media (the caller waits for the answer before offering). */
    fun callMediaReady() {
        val c = activeCall ?: return
        if (mediaReady) return
        mediaReady = true
        calls.applyVoiceStyle(voiceStyle)
        calls.prepare(c.id, c.isVideo, iceServers.ifEmpty { listOf(IceServer(listOf("stun:stun.l.google.com:19302"))) })
        if (c.status == "connected" && !c.incoming) calls.makeOffer()
    }

    /** The incoming call this phone is answering (another linked device, e.g. the web, may answer instead). */
    private var answeringId: String? = null

    fun answerCall() = launchSafe {
        val c = activeCall ?: return@launchSafe
        answeringId = c.id
        iceServers = runCatching { api.iceServers() }.getOrDefault(iceServers)
        val answered = api.answerCall(c.id).copy(person = c.person)
        activeCall = answered
        // Night 2: the ringing notification (ongoing, with Answer / Decline) used to stay up for the whole call —
        // and its Decline then ended a call already in progress.
        HeyNotifications.cancelCallNotification(getApplication())
        // Night 2: answered from the NOTIFICATION, the call screen never saw its own Accept button, so it never
        // started this phone's media (CallScreen starts it on Accept) — a "connected" call with no sound. With the
        // permissions already granted, start it here; callMediaReady() runs once per call, so the in-app Accept
        // path, which also calls it, is unaffected.
        if (activeCall?.id == answered.id && hasCallPermissions(answered.isVideo)) callMediaReady()
    }

    private fun hasCallPermissions(video: Boolean): Boolean {
        val app = getApplication<Application>()
        fun granted(p: String) = androidx.core.content.ContextCompat.checkSelfPermission(app, p) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED
        return granted(android.Manifest.permission.RECORD_AUDIO) && (!video || granted(android.Manifest.permission.CAMERA))
    }

    fun declineCall() = launchSafe {
        val c = activeCall ?: return@launchSafe
        endCallLocally()
        runCatching { api.declineCall(c.id) }
        refreshCalls()
    }

    fun endCall() = launchSafe {
        val c = activeCall ?: return@launchSafe
        endCallLocally()
        runCatching { api.endCall(c.id) }
        refreshCalls()
    }

    private fun endCallLocally() {
        if (activeCall == null && !mediaReady) return
        activeCall?.id?.let { callTaps.onCallGone(it) }
        activeCall = null
        mediaReady = false
        runCatching { calls.end() }
        HeyNotifications.cancelCallNotification(getApplication())
        // Night 2: the socket was kept open in the background only for this call (onBackground). Left open, the server
        // keeps treating this phone as online and sends it no pushes (net/Live.kt).
        if (!Live.wanted(isInForeground, inCall = false)) stopLive()
    }

    private fun onCallEvent(event: String, call: Call) {
        val current = activeCall
        when (event) {
            "incoming" -> {
                // A call I started on another device (e.g. Hey for web) is not this phone's call.
                if (current == null && !call.incoming) return
                if (current == null) {
                    answeringId = null
                    val person = call.person ?: personFor(if (call.incoming) call.callerId else call.calleeId)
                    activeCall = call.copy(person = person)
                    launchSafe { iceServers = api.iceServers() }
                    // Night 2: Answer / Decline may already have been pressed on the push's notification (CallTaps).
                    if (call.incoming && call.status == "ringing") {
                        when (callTaps.onRinging(call.id, appOpen, System.currentTimeMillis())) {
                            is CallTapAct.Answer -> { answerCall(); return }
                            is CallTapAct.Decline -> { declineCall(); return }
                            else -> Unit
                        }
                    }
                    // Show system notification for incoming calls (especially in background)
                    if (call.incoming) {
                        HeyNotifications.showCallNotification(
                            getApplication(), person?.name ?: "Hey call", call.id, call.isVideo,
                        )
                    }
                } else if (current.id == call.id) {
                    activeCall = call.copy(person = current.person)
                }
            }
            "answered" -> if (current != null && current.id == call.id) {
                if (call.incoming && answeringId != call.id) {
                    // Picked up on another linked device: stop ringing here.
                    endCallLocally()
                    showToast("Answered on another device")
                    refreshCalls()
                    return
                }
                activeCall = call.copy(person = current.person)
                if (mediaReady && !call.incoming) calls.makeOffer()
            }
            "ended" -> if (current != null && current.id == call.id) {
                endCallLocally()
                showToast(
                    when (call.status) {
                        "declined" -> "Call declined"
                        "missed" -> if (call.incoming) "Missed call" else "No answer"
                        else -> "Call ended"
                    }
                )
                refreshCalls()
            }
        }
    }

    fun markCallsSeen() { callHistory.forEach { if (it.id !in seenCalls) seenCalls.add(it.id) } }

    // ---- settings ----------------------------------------------------------------------------
    /*
     * 7.3 §A: the 7.2 "Room check for view-once" switch is GONE, and its stored value is deleted on first run
     * (see [forgetRoomCheckSetting]). It belonged to the person RECEIVING a photo, so it let them turn off the
     * protection the SENDER had chosen — which is the whole of what view-once is for. The checks are not
     * optional any more, and there is no replacement switch.
     */
    var blockScreenshots by mutableStateOf(prefs.getBoolean("blockScreenshots", true))
        private set

    fun setBlockScreenshotsOn(on: Boolean) { blockScreenshots = on; prefs.edit().putBoolean("blockScreenshots", on).apply() }

    fun setReadReceipts(on: Boolean) {
        me?.let { me = it.copy(readReceipts = on) }
        launchSafe { saveMe(api.patchMe(MePatch(readReceipts = on))) }
    }

    fun setDiscoverable(on: Boolean) {
        me?.let { me = it.copy(discoverable = on) }
        launchSafe { saveMe(api.patchMe(MePatch(discoverable = on))); showToast(if (on) "You appear in search again" else "Private account: hidden from search") }
    }

    fun setProfilePhotoVisibility(v: String) {
        me?.let { me = it.copy(profilePhotoVisibility = v) }
        launchSafe { runCatching { saveMe(api.patchMe(MePatch(profilePhotoVisibility = v))) } }
    }

    fun setLastSeenVisibility(v: String) {
        me?.let { me = it.copy(lastSeenVisibility = v) }
        launchSafe { runCatching { saveMe(api.patchMe(MePatch(lastSeenVisibility = v))) } }
    }

    fun setAboutVisibility(v: String) {
        me?.let { me = it.copy(aboutVisibility = v) }
        launchSafe { runCatching { saveMe(api.patchMe(MePatch(aboutVisibility = v))) } }
    }

    /**
     * 7.3 §A: a view-once photo closed because one of the three checks failed. Everything that matters is done
     * before this returns — the photo is out of this phone's state and the screen can go. The server is told
     * afterwards, in the background ([launchSafe]), so leaving the viewer never waits on the network.
     * [flagReason] is "camera" when the sender has to be warned (7.3 §B), and null for darkness or a missing
     * face: the owner's decision is that only a camera is ever reported, with no penalty for the viewer.
     */
    fun viewOnceClosed(userId: String, messageId: Long, flagReason: String?) {
        updateMessage(userId, { it.id == messageId }) {
            it.copy(opened = true, attachmentId = null, flag = flagReason ?: it.flag)
        }
        updateConversation(userId) { it.copy(unread = unopenedCount(userId)) }
        opened.remove("m:$messageId") // drop the decrypted copy this phone was holding
        launchSafe {
            if (flagReason != null) api.flagMessage(messageId, flagReason) else api.markOpened(messageId)
        }
    }

    /** The room check saw a phone pointed at a view-once photo: the photo is destroyed and the sender is warned. */
    fun cameraDetected(userId: String, messageId: Long) = viewOnceClosed(userId, messageId, "camera")

    // ---- linked devices -----------------------------------------------------------------------
    var devices by mutableStateOf<List<Device>>(emptyList())
        private set

    fun refreshDevices() = launchSafe { devices = api.devices() }

    /** §4.2: the phone approves the link, then certifies the browser's key with the account identity key. */
    fun approveLink(code: String) = launchSafe {
        ensureDevice()
        // Night 3 (SEC3, S1): the browser may put a hash of its own key after '#' (LinkRules). The server never sees it,
        // so when it is there the key the server hands back must match it. Only the part before '#' goes to the server.
        val (secret, binding) = LinkRules.split(code)
        val d = api.approveLink(secret)
        val k = d.keys
        if (k == null) {
            refreshDevices()
            showToast("${d.name} is linked but can't read messages. Reload Hey for web and link it again.")
            return@launchSafe
        }
        if (!LinkRules.mayLink(binding, linkKeyHash(k.signPk))) {  // night 5 (G7): one rule, with the flag-day switch
            refreshDevices()
            throw ApiError("This browser's key doesn't match its QR code. Don't link it: remove it in Linked devices.")
        }
        certifyDevice(k.deviceId, k.signPk, d.kind)
        showToast("${d.name} is linked")
    }

    /**
     * After a reinstall the browsers' certs are void: Linked devices offers "Confirm". Night 3 (SEC3, S2): a row in that
     * list comes from the server, and one tap used to certify whatever key it carried — even one filed as this
     * account's own phone. Confirm now needs the browser's QR scanned with the camera ([confirmDeviceScanned]); from
     * the list alone it only says so. Request to the UI owner: route Confirm to the scanner.
     */
    fun confirmDevice(d: Device) {
        showToast("Open Hey for web on ${d.name} and scan the QR code it shows to confirm it.")
    }

    /** Night 3 (SEC3, S2): Confirm for [d], with the QR code read from the browser's screen by the camera. */
    fun confirmDeviceScanned(d: Device, code: String) = launchSafe {
        ensureDevice()
        val signPk = d.signPk ?: throw ApiError("${d.name} was linked without keys. Remove it and link it again.")
        val (_, binding) = LinkRules.split(code)
        if (!LinkRules.bindingMatches(binding, linkKeyHash(signPk))) {
            throw ApiError("That QR code isn't from ${d.name}, or this Hey for web is too old to confirm. Remove it and link it again.")
        }
        certifyDevice(d.id, signPk, d.kind)
        showToast("${d.name} can read new messages")
    }

    /** Night 3 (SEC3, S1/S2): b64url(H20("HeyLink/v1" || sign_pk)) — what a browser shows after '#' in its link QR. */
    private fun linkKeyHash(signPkB64: String): String {
        val pk = HeyCrypto.unb64(signPkB64)?.takeIf { it.size == 32 } ?: return ""
        return HeyCrypto.b64(crypto.hash20(HeyCrypto.concat(HeyCrypto.utf8(LinkRules.DOMAIN), pk)))
    }

    private suspend fun certifyDevice(deviceId: String, signPkB64: String, kind: String?) {
        val mine = keyStore.identity() ?: throw ApiError("This phone's keys aren't ready yet. Try again.")
        // Night 3 (SEC3, S2): never this phone's own slot, never a "phone" — only a linked browser gets a certificate.
        if (!LinkRules.mayCertify(deviceId, kind, keyStore.owner ?: me?.id)) {
            throw ApiError("Hey won't confirm that device: the server listed it as this phone. Don't trust it, and remove it.")
        }
        val pk = HeyCrypto.unb64(signPkB64)?.takeIf { it.size == 32 } ?: throw ApiError("That device's key isn't valid. Link it again.")
        api.certify(deviceId, HeyCrypto.b64(crypto.makeCert(mine.sk, deviceId, pk)))
        me?.id?.let { e2ee.bundles.invalidate(it) }
        refreshDevices()
    }

    fun revokeDevice(d: Device) = launchSafe {
        api.revokeDevice(d.id)
        // Night 3 (SEC3, S5): remembered here, so my own messages skip it even if the server keeps listing it.
        runCatching { keyStore.recordRevoked(d.id, d.signPk?.let { HeyCrypto.unb64(it) }?.let { HeyCrypto.b64(it) }) }
        me?.id?.let { e2ee.bundles.invalidate(it) }
        refreshDevices()
        showToast("${d.name} signed out")
    }

    // ---- groups & communities -------------------------------------------------------------------
    var groups by mutableStateOf<List<Group>>(emptyList())
        private set
    val groupThreads = mutableStateMapOf<String, List<GroupMessage>>()
    val groupMembers = mutableStateMapOf<String, List<GroupMember>>()
    private var openGroupId: String? = null
    val groupUnreadTotal: Int
        get() = groups.filter { !lockedOut("g:${it.id}") }.sumOf { it.unread + it.groups.filter { g -> !lockedOut("g:${g.id}") }.sumOf { g -> g.unread } }

    fun group(groupId: String): Group? = groups.firstOrNull { it.id == groupId } ?: groups.flatMap { it.groups }.firstOrNull { it.id == groupId }

    fun refreshGroups() = launchSafe {
        val list = api.groups()
        groups = list
        openAllGroup(list.flatMap { g -> listOfNotNull(g.lastMessage) + g.groups.mapNotNull { it.lastMessage } })
    }

    fun loadGroup(groupId: String) = launchSafe {
        groupMembers[groupId] = api.groupMembers(groupId).also { m ->
            // Night 3 (SEC3, S10): what group info SHOWS is what later sends are compared with.
            runCatching { keyStore.recordShownMembers(groupId, m.map { it.id }.toSet()) }
        }
        val g = api.group(groupId)
        groups = if (groups.any { it.id == g.id }) groups.map { if (it.id == g.id) g else it }
        else groups.map { c -> if (c.groups.any { it.id == g.id }) c.copy(groups = c.groups.map { if (it.id == g.id) g else it }) else c }
    }

    fun createGroup(name: String, description: String, community: Boolean, parentId: String?, members: List<String>, done: (Group) -> Unit) = launchSafe {
        val g = api.createGroup(GroupIn(name.trim(), description.trim(), if (community) "community" else "group", parentId, members))
        refreshGroups()
        done(g)
    }

    fun editGroup(groupId: String, name: String, description: String) = launchSafe {
        api.editGroup(groupId, GroupPatch(name.trim(), description.trim()))
        refreshGroups(); loadGroup(groupId)
        showToast("Saved")
    }

    fun setGroupPhoto(groupId: String, uri: Uri) = launchSafe {
        requireForeignUri(uri)
        val bytes = withContext(Dispatchers.IO) { compress(uri, 900) } ?: throw ApiError("Couldn't read that photo.")
        api.setGroupAvatar(groupId, bytes)
        groupAvatars.remove(groupId); avatarVersion++
        refreshGroups()
    }

    fun addGroupMembers(groupId: String, ids: List<String>) = launchSafe {
        groupMembers[groupId] = api.addGroupMembers(groupId, ids).also { m ->
            runCatching { keyStore.recordShownMembers(groupId, m.map { it.id }.toSet()) } // added by me: known (S10)
        }
        refreshGroups()
        showToast("Added")
    }

    fun joinGroup(groupId: String) = launchSafe {
        api.joinGroup(groupId)
        refreshGroups()
        if ((top as? Screen.GroupChat)?.groupId == groupId) loadGroupThread(groupId) else open(Screen.GroupChat(groupId))
    }

    fun leaveGroup(groupId: String) = launchSafe {
        api.leaveGroup(groupId)
        popTo { it !is Screen.GroupChat && it !is Screen.GroupInfo }
        refreshGroups()
        showToast("You left the group")
    }

    fun removeGroupMember(groupId: String, userId: String) = launchSafe { api.removeGroupMember(groupId, userId); loadGroup(groupId) }
    fun makeGroupAdmin(groupId: String, userId: String) = launchSafe { api.makeGroupAdmin(groupId, userId); loadGroup(groupId) }

    private fun loadGroupThread(groupId: String) = launchSafe {
        val list = api.groupMessages(groupId).sortedWith(byTimeGroup)
        groupThreads[groupId] = list
        markGroupRead(groupId)
        openAllGroup(list)
    }

    private fun markGroupRead(groupId: String) {
        if (!lookingAtGroup(groupId)) return // Night 2: as markRead
        val newest = groupThreads[groupId].orEmpty().filter { !it.scheduled }.maxOfOrNull { it.id } ?: return
        val g = group(groupId)
        if (g != null && g.unread > 0) {
            groups = groups.map { c -> if (c.id == groupId) c.copy(unread = 0) else c.copy(groups = c.groups.map { if (it.id == groupId) it.copy(unread = 0) else it }) }
        }
        launchSafe { api.markGroupRead(groupId, newest) }
    }

    private fun addGroupMessage(m: GroupMessage) {
        openAllGroup(listOf(m))
        groupThreads[m.groupId]?.let { list ->
            groupThreads[m.groupId] = (if (list.any { it.id == m.id }) list.map { if (it.id == m.id) m else it } else list + m).sortedWith(byTimeGroup)
        }
        if (m.scheduled) return // only my devices see it until it's delivered
        val mine = m.senderId == me?.id
        val bump = if (!mine && !lookingAtGroup(m.groupId) && m.kind != "system") 1 else 0
        groups = groups.map { c ->
            if (c.id == m.groupId) c.copy(lastMessage = m, unread = c.unread + bump)
            else c.copy(groups = c.groups.map { if (it.id == m.groupId) it.copy(lastMessage = m, unread = it.unread + bump) else it })
        }
        if (lookingAtGroup(m.groupId) && !mine) markGroupRead(m.groupId)
        if (!mine && !lookingAtGroup(m.groupId) && m.kind != "system" && m.groupId !in muted && !lockedOut("g:${m.groupId}")) {
            viewModelScope.launch {
                // Never the text (5.1 §3); nothing at all for /silent.
                val silent = ((openNow(m) as? Opened.Ok)?.plain?.silent) == true
                if (!silent) notifyIncoming(group(m.groupId)?.name ?: "Group", chatId = m.groupId, isGroup = true)
            }
        }
    }

    /** [onFailed]: as [sendText] — the text comes back to the composer when the send didn't happen. */
    fun sendGroupText(groupId: String, text: String, silent: Boolean = false, onFailed: ((String) -> Unit)? = null) {
        val value = text.trim()
        if (value.isEmpty()) return
        launchSafe({ onFailed?.invoke(value) }) { sendGroupSealed(groupId, "text", null, textPlain(value, silent)) }
    }

    /** §3: one envelope per certified device of every current member (mine included), fetched fresh for each send. */
    private suspend fun sendGroupSealed(groupId: String, kind: String, attachmentId: String?, unsealed: Plain, deliverAt: String? = null): GroupMessage {
        val plain = withDeliverAt(unsealed, deliverAt).copy(g = groupId, to = null) // Night 2, N2-M3: as sendSealed
        ensureDevice()
        val attempt = SendAttempt() // Night 2, wave 3: as sendSealed
        while (true) {
            // Night 2, N2-M5: sealed only for the members this phone shows — the list is fetched fresh, kept for the
            // group info screen, and any key the server lists for someone else gets no copy.
            val list = api.groupMembers(groupId).also { groupMembers[groupId] = it }
            val members = list.map { it.id }.toSet()
            // Night 3 (SEC3, S10): someone in this answer that this phone has never shown for the group — a server can
            // add a reader to ONE answer and nowhere else. Say so in the chat (written by this phone, not the server) and
            // hold this send once; the next one goes to them, now that they are on record and announced.
            val newcomers = GroupNewcomers.newcomers(members, keyStore.shownMembers(groupId), me?.id)
            keyStore.recordShownMembers(groupId, members)
            if (newcomers.isNotEmpty()) {
                val names = list.filter { it.id in newcomers }.map { it.name.ifBlank { "Someone" } }
                addNotice("g:$groupId", GroupNewcomers.notice(names), danger = true)
                throw ApiError(GroupNewcomers.HELD)
            }
            // Night 3 (SEC3, S4): members whose verified line has a changed key get nothing until it is accepted.
            val all: List<VerifiedBundle> = e2ee.groupBundles(groupId, members)
            val held = all.filter { it.userId != me?.id && keyStore.line(it.userId)?.held == true }
            held.forEach { b ->
                refreshLine(b.userId)
                addNotice("g:$groupId", "Not sent to ${list.firstOrNull { it.id == b.userId }?.name ?: "a member"}: their security key changed. Accept it on their line first.", danger = true)
            }
            val targets: List<VerifiedBundle> = all - held.toSet()
            val envelopes = withContext(Dispatchers.Default) { e2ee.sealAll(plain, targets) }
            try {
                val m = api.sendGroupMessage(groupId, GroupMessageIn(kind, attachmentId, envelopes, deliverAt, clientId = attempt.clientId))
                opened["g:${m.id}"] = Opened.Ok(plain)
                addGroupMessage(m)
                return m
            } catch (e: ApiError) {
                when (attempt.afterFailure(e.code, keysOutdated(e))) {
                    SendAttempt.Next.GIVE_UP -> throw e
                    SendAttempt.Next.SAME_ID -> delay(SEND_RETRY_MS)
                    SendAttempt.Next.REFRESH_KEYS, SendAttempt.Next.NEW_ID -> Unit // the member list and keys are fetched fresh each time round
                }
            }
        }
    }

    private suspend fun sendGroupFile(groupId: String, bytes: ByteArray, mime: String, name: String, kind: String, durationMs: Long, voice: String? = null) {
        ensureDevice()
        if (bytes.size > HeyCrypto.MAX_FILE_BYTES) throw ApiError("Files can be up to 60 MB.")
        val enc = withContext(Dispatchers.Default) { crypto.encryptFile(bytes) }
        val att = api.uploadGroupFile(groupId, enc.blob, "application/octet-stream", kind, "blob")
        rememberSent(MediaKey.of(HeyCrypto.b64(enc.hash), HeyCrypto.b64(enc.key)), kind, bytes, name)
        sendGroupSealed(groupId, kind, att.id, filePlain(kind, enc, name, mime, bytes.size.toLong(), durationMs, voice))
    }

    fun sendGroupFromUri(groupId: String, uri: Uri, kind: String) {
        if (!isForeignUri(uri)) { showToast(FOREIGN_URI_ONLY); return }
        sending = when (kind) { "image" -> "photo"; "video" -> "video"; else -> "file" }
        launchSafe {
            try {
                val resolver = getApplication<Application>().contentResolver
                val (bytes, contentType, name) = withContext(Dispatchers.IO) {
                    if (kind == "image") Triple(compress(uri, 1600) ?: throw ApiError("Couldn't read that photo."), "image/jpeg", "photo.jpg")
                    else {
                        val type = resolver.getType(uri) ?: if (kind == "video") "video/mp4" else "application/octet-stream"
                        val fname = fileName(uri) ?: if (kind == "video") "video.mp4" else "file"
                        // Night 2: never more than the limit in memory (media/Capped.kt) — readBytes() then a size check
                        // read a 2 GB video whole and crashed with OutOfMemoryError, which launchSafe does not catch.
                        val data = resolver.openInputStream(uri)?.use { Capped.read(it, HeyCrypto.MAX_FILE_BYTES) ?: throw ApiError("Files can be up to 60 MB.") }
                            ?: throw ApiError("Couldn't read that file.")
                        Triple(data, type, fname)
                    }
                }
                sendGroupFile(groupId, bytes, contentType, name, kind, 0)
            } finally {
                sending = null
            }
        }
    }

    fun sendGroupVoiceNote(groupId: String, file: File, durationMs: Long) {
        sending = "voice note"
        launchSafe {
            try {
                val bytes = withContext(Dispatchers.IO) { file.readBytes() }
                if (bytes.isEmpty()) throw ApiError("The recording is empty.")
                sendGroupFile(groupId, bytes, "audio/mp4", "voice-note.m4a", "audio", durationMs)
            } finally {
                sending = null
                file.delete()
            }
        }
    }

    fun deleteGroupMessage(groupId: String, messageId: Long) = launchSafe {
        api.deleteGroupMessage(groupId, messageId)
        groupThreads[groupId]?.let { list -> groupThreads[groupId] = list.map { if (it.id == messageId) it.copy(deleted = true, text = null, envelope = null, attachmentId = null) else it } }
        opened.remove("g:$messageId")
    }

    private val groupAvatars = mutableMapOf<String, ImageBitmap?>()

    suspend fun groupAvatar(groupId: String): ImageBitmap? {
        if (groupAvatars.containsKey(groupId)) return groupAvatars[groupId]
        val bytes = photoBytes { api.groupAvatar(groupId) } ?: return null // Night 2: as avatar()
        val bmp = if (bytes.isEmpty()) null else runCatching { decode(bytes, 400) }.getOrNull()
        groupAvatars[groupId] = bmp
        return bmp
    }

    suspend fun groupImage(groupId: String, m: GroupMessage): ImageBitmap? {
        val id = m.attachmentId ?: return null
        val plain = (openNow(m) as? Opened.Ok)?.plain ?: return null
        // As in image(m): a relabelled view-once photo must never be fetched with persist = true. Ordinary photos only.
        if (m.kind != "image") return null
        val key = MediaKey.of(plain.hash, plain.key) ?: return null // Night 2, N2-M2: as image(m)
        images.get(key)?.let { return it }
        val bytes = runCatching { attachmentBytes(plain, persist = true) { api.groupAttachment(groupId, id) } }.getOrNull() ?: return null
        val bmp = decode(bytes, 1400) ?: return null
        images.put(key, bmp)
        return bmp
    }

    suspend fun downloadGroupFile(groupId: String, m: GroupMessage): File {
        val id = m.attachmentId ?: throw ApiError("This file is no longer available.")
        val plain = (openNow(m) as? Opened.Ok)?.plain ?: throw ApiError("Couldn't open this file.")
        return decryptedFile(plain) { api.groupAttachment(groupId, id) }
    }

    // ---- live events (WebSocket) --------------------------------------------------------------
    private var socket: WebSocket? = null
    /** Night 2: the token each socket authenticated with (a 4401 for an old one after keys were registered is not a sign-out). */
    private val socketTokens = java.util.concurrent.ConcurrentHashMap<WebSocket, String>()
    private var wantLive = false
    private var retryJob: Job? = null
    private var attempts = 0
    /** Night 3 (DO5): when the live connection last dropped, and when the last full refresh started (net/Reconnect.kt). */
    private var droppedAt = 0L
    private var lastRefreshStartedAt = 0L
    private var catchUpJob: Job? = null

    /** Called when the app comes to the foreground. */
    fun onForeground() {
        isInForeground = true
        // Night 3 (SEC3): time since boot, not the wall clock — setting the date back no longer stops Hey locking.
        if (LockTimer.shouldLock(lock.hasPin, backgroundedAt, android.os.SystemClock.elapsedRealtime(), lock.lockAfterSeconds)) locked = true
        backgroundedAt = 0
        // 8.0: the person is looking at Hey, so the "New message" notifications have done their job. They used to
        // stay in the shade (and on the icon) until 49 more arrived.
        if (!locked) HeyNotifications.clearMessageNotifications(getApplication())
        if (stage != Stage.APP || api.token == null) return
        if (!signedInBefore) signedInBefore = true
        startApp()
    }

    /** Called when the app goes to the background: go offline (unless a call is running). */
    fun onBackground() {
        isInForeground = false
        backgroundedAt = android.os.SystemClock.elapsedRealtime().coerceAtLeast(1L)
        if (!Live.wanted(inForeground = false, inCall = activeCall != null)) stopLive()
        stopTicker()
    }

    private fun startLive() {
        wantLive = true
        if (socket != null) return
        socket = api.openSocket(listener)?.also { ws -> api.lastSocketToken?.let { socketTokens[ws] = it } }
    }

    private fun stopLive() {
        wantLive = false
        retryJob?.cancel()
        socket?.close(1000, null)
        socket = null
        live = false
    }

    private fun retryLater() {
        if (!wantLive || stage != Stage.APP) return
        retryJob?.cancel()
        retryJob = viewModelScope.launch {
            // Night 3 (DO5 load test): full jitter, so phones that dropped together don't come back together (net/Reconnect.kt).
            delay(Reconnect.delayMs(attempts) { bound -> kotlin.random.Random.nextLong(bound + 1) })
            attempts++
            if (wantLive && socket == null) socket = api.openSocket(listener)?.also { ws -> api.lastSocketToken?.let { socketTokens[ws] = it } }
        }
    }

    private val listener = object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            viewModelScope.launch {
                if (webSocket !== socket) return@launch
                live = true
                // catch up on anything missed while offline — Night 3 (DO5): only if no refresh started since the drop,
                // after a random spread, and never more than one pending (net/Reconnect.kt)
                if (attempts > 0 && Reconnect.catchUpNeeded(lastRefreshStartedAt, droppedAt) && catchUpJob?.isActive != true) {
                    catchUpJob = viewModelScope.launch {
                        delay(Reconnect.catchUpDelayMs { bound -> kotlin.random.Random.nextLong(bound + 1) })
                        if (Reconnect.catchUpNeeded(lastRefreshStartedAt, droppedAt)) refreshAll()
                    }
                }
                attempts = 0
            }
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            val event = Api.event(text) ?: return
            viewModelScope.launch { if (webSocket === socket) handle(event) }
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            webSocket.close(1000, null)
        }

        // Night 2 (lead's request 2): every form of "token refused" in both callbacks (net/Live.kt) — each used to check
        // only one (4401 here, 403 there), so a 401 on the upgrade or a 4403 after it just retried forever.
        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) =
            dropped(webSocket, Live.refused(httpCode = null, closeCode = code))

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) =
            dropped(webSocket, Live.refused(httpCode = response?.code, closeCode = null))

        private fun dropped(webSocket: WebSocket, rejected: Boolean) {
            val socketToken = socketTokens.remove(webSocket)
            viewModelScope.launch {
                if (webSocket !== socket) return@launch
                socket = null
                live = false
                droppedAt = System.currentTimeMillis()
                if (!rejected) { retryLater(); return@launch }
                // Refused a token this phone has since replaced (keys registered: ensureDevice reopened the socket with
                // the new one): not a sign-out — the same rule as SessionGate.replacedTokenRefused for requests.
                if (socketToken != null && socketToken != api.token) { retryLater(); return@launch }
                // Ask the API whether the token is really gone: a 401 signs out (launchSafe). A 403 (a suspended
                // account) is said once, with no reconnect loop putting the same toast up every few seconds.
                launchSafe {
                    try {
                        api.me()
                    } catch (e: ApiError) {
                        if (e.code == 401 || e.code == 403) throw e
                    }
                    retryLater() // offline, or the refusal has passed: keep trying as for any drop
                }
            }
        }
    }

    private val typingJobs = mutableMapOf<String, Job>()

    private fun handle(e: JsonObject) {
        fun str(key: String): String? = (e[key] as? JsonPrimitive)?.takeIf { it.isString }?.content
        when (str("type")) {
            "message" -> e["message"]?.let { runCatching { json.decodeFromJsonElement(Message.serializer(), it) }.getOrNull() }?.let { m ->
                addMessage(m)
                val my = me?.id
                if (!m.scheduled && m.senderId != my && !lookingAtChat(m.senderId) && m.senderId !in muted && !lockedOut("u:${m.senderId}")) {
                    val who = contact(m.senderId)?.name ?: "Someone"
                    viewModelScope.launch {
                        // Never the text (5.1 §3); nothing at all for /silent.
                        val silent = ((openNow(m) as? Opened.Ok)?.plain?.silent) == true
                        if (!silent) notifyIncoming(who, chatId = m.senderId)
                    }
                }
            }
            "read" -> {
                val who = str("by") ?: return
                val upTo = e["up_to"]?.jsonPrimitive?.longOrNull ?: return
                updateMessage(who, { it.recipientId == who && it.id <= upTo && it.kind != "viewonce" }) { it.copy(read = true) }
            }
            "opened" -> {
                val who = str("by") ?: return
                val id = e["id"]?.jsonPrimitive?.longOrNull ?: return
                updateMessage(who, { it.id == id }) { it.copy(opened = true, read = true) }
            }
            "deleted" -> {
                val id = e["id"]?.jsonPrimitive?.longOrNull ?: return
                val sender = str("sender_id") ?: return
                val recipient = str("recipient_id") ?: return
                val other = if (sender == me?.id) recipient else sender
                if (threads[other]?.any { it.id == id && it.scheduled } == true) {
                    removeMessages(other, setOf(id)) // a cancelled scheduled message (5.1 §7)
                    scheduledItems = scheduledItems.filter { it.id != id }
                    return
                }
                updateMessage(other, { it.id == id }) { it.copy(deleted = true, envelope = null, attachmentId = null) }
                opened.remove("m:$id")
            }
            "flagged" -> {
                val id = e["id"]?.jsonPrimitive?.longOrNull ?: return
                val who = str("by") ?: return
                val reason = str("reason") ?: "camera"
                updateMessage(who, { it.id == id }) { it.copy(opened = true, read = true, flag = reason) }
                // 7.3 §B: a red system row in the chat, which stays there to be read — never only a toast, which
                // can be missed. The message itself also turns into the red card (Chat.kt). The wording for each
                // reason is the contract's, word for word, and an unknown reason never claims a camera.
                val row = ViewOnceFlag.senderRow(reason)
                addNotice("u:$who", row, danger = true)
                showToast(
                    if (notifyMode == NOTIFY_SENDER) "⚠ ${contact(who)?.first ?: "They"} · $row"
                    else "⚠ $row",
                )
            }
            "group_message" -> e["message"]?.let { runCatching { json.decodeFromJsonElement(GroupMessage.serializer(), it) }.getOrNull() }?.let { addGroupMessage(it) }
            "group_deleted" -> {
                val gid = str("group_id") ?: return
                val id = e["id"]?.jsonPrimitive?.longOrNull ?: return
                if (groupThreads[gid]?.any { it.id == id && it.scheduled } == true) {
                    removeGroupMessages(gid, setOf(id)) // a cancelled scheduled message (5.1 §7)
                    scheduledItems = scheduledItems.filter { it.id != id }
                    return
                }
                groupThreads[gid]?.let { list -> groupThreads[gid] = list.map { if (it.id == id) it.copy(deleted = true, text = null, envelope = null, attachmentId = null) else it } }
                opened.remove("g:$id")
            }
            "groups_changed" -> {
                refreshGroups()
                groupMembers.keys.toList().forEach { loadGroup(it) }
            }
            "devices_changed" -> {
                refreshDevices()
                me?.id?.let { e2ee.bundles.invalidate(it) }
            }
            "typing" -> {
                val from = str("from") ?: return
                typing[from] = true
                typingJobs[from]?.cancel()
                typingJobs[from] = viewModelScope.launch { delay(4500); typing[from] = false }
            }
            "presence" -> {
                val user = str("user") ?: return
                online[user] = e["online"]?.jsonPrimitive?.booleanOrNull ?: false
                if (online[user] == false) typing[user] = false
            }
            // Day 4 (D3): someone changed or removed their photo (net/AvatarEvent.kt). Connections also get
            // "contacts_changed" (which clears every photo); a group co-member gets only this. Drop that one photo,
            // update the cached flags, and bump avatarVersion so every version-keyed AvatarImage fetches it again.
            "avatar_changed" -> {
                val c = AvatarEvent.parse(e) ?: return
                avatars.remove(c.userId)
                c.hasAvatar?.let { has -> profiles[c.userId]?.let { pr -> if (pr.hasAvatar != has) profiles[c.userId] = pr.copy(hasAvatar = has) } }
                groupMembers.keys.toList().forEach { gid ->
                    val list = groupMembers[gid] ?: return@forEach
                    val next = AvatarEvent.applyToMembers(list, c)
                    if (next !== list) groupMembers[gid] = next
                }
                avatarVersion++
            }
            "contacts_changed" -> {
                e2ee.bundles.invalidate()
                // Clear avatar cache so updated profile photos are re-fetched
                avatars.clear()
                avatarVersion++
                refreshConversations()
                searchPeople(peopleQuery, debounce = false)
                permissions.keys.toList().forEach { loadPermissions(it) }
                profiles.keys.toList().forEach { loadProfile(it) }
            }
            "requests_changed" -> {
                refreshRequests()
                searchPeople(peopleQuery, debounce = false)
                str("name")?.let { showToast(if (notifyMode == NOTIFY_SENDER) "${firstOf(it)} wants to connect with you" else "New connection request") }
            }
            "call" -> {
                val event = str("event") ?: return
                val call = e["call"]?.let { runCatching { json.decodeFromJsonElement(Call.serializer(), it) }.getOrNull() } ?: return
                onCallEvent(event, call)
            }
            "signal" -> {
                val callId = str("call_id") ?: return
                if (activeCall?.id != callId) return
                val signal = str("signal") ?: return
                calls.onSignal(signal, e["data"] as? JsonObject)
            }
            // ---- 5.1 ----
            "expired" -> {
                val ids = (e["ids"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.longOrNull }?.toSet() ?: return
                threads.keys.toList().forEach { removeMessages(it, ids) }
                if (conversations.any { it.lastMessage?.id in ids }) refreshConversations()
            }
            "group_expired" -> {
                val gid = str("group_id") ?: return
                val ids = (e["ids"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.longOrNull }?.toSet() ?: return
                removeGroupMessages(gid, ids)
                if (group(gid)?.lastMessage?.id in ids) refreshGroups()
            }
            "disappearing" -> {
                val seconds = (e["seconds"] as? JsonPrimitive)?.intOrNull ?: 0
                val by = str("by")
                val gid = str("group_id")
                if (gid != null) {
                    setGroupField(gid) { it.copy(disappearingSeconds = seconds) }
                    addNotice("g:$gid", disappearNotice(by, seconds))
                } else {
                    val other = otherOf(str("with") ?: return, by)
                    updateConversation(other) { it.copy(disappearingSeconds = seconds) }
                    addNotice("u:$other", disappearNotice(by, seconds))
                }
            }
            "pinned" -> {
                val id = (e["message_id"] as? JsonPrimitive)?.longOrNull
                val gid = str("group_id")
                if (gid != null) setGroupField(gid) { it.copy(pinnedMessageId = id) }
                else updateConversation(otherOf(str("with") ?: return, str("by"))) { it.copy(pinnedMessageId = id) }
            }
            "sos_warning" -> {
                sosWarningAt = str("wipe_at") ?: sos?.wipeAt ?: ""
                refreshSos()
            }
            "sos_wiped" -> onSosWiped()
        }
    }


    // =================================================================================================================
    // 5.1 — hey-server/FEATURES-5.1.md. Everything that needs content runs here, on the phone.
    // =================================================================================================================

    private fun otherOf(with: String, by: String?): String {
        val my = me?.id
        return if (with == my && by != null && by != my) by else with
    }

    private fun setGroupField(gid: String, change: (Group) -> Group) {
        groups = groups.map { c -> if (c.id == gid) change(c) else c.copy(groups = c.groups.map { if (it.id == gid) change(it) else it }) }
    }

    /** System pills the server doesn't store, per chat key ("u:…" / "g:…"), newest last. */
    val chatNotices = mutableStateMapOf<String, List<ChatNotice>>()

    private fun addNotice(key: String, text: String, danger: Boolean = false) {
        val now = System.currentTimeMillis()
        val list = chatNotices[key].orEmpty()
        if (list.any { it.text == text && now - it.at < 15_000 }) return // my own change, then the server's event for it
        chatNotices[key] = (list + ChatNotice(now, text, danger)).takeLast(20)
    }

    private fun memberFirstName(userId: String): String? =
        contact(userId)?.first ?: groupMembers.values.asSequence().flatten().firstOrNull { it.id == userId }?.name?.let { firstOf(it) }

    // ---- §1 disappearing messages ----------------------------------------------------------------------------------

    fun disappearingOf(ref: ChatRef): Int {
        val gid = ref.groupId
        val uid = ref.userId
        return when {
            gid != null -> group(gid)?.disappearingSeconds ?: 0
            uid != null -> conversation(uid)?.disappearingSeconds ?: 0
            else -> 0
        }
    }

    private fun disappearNotice(by: String?, seconds: Int): String {
        val who = when {
            by == null -> "Someone"
            by == me?.id -> "You"
            else -> memberFirstName(by) ?: "Someone"
        }
        return if (seconds > 0) "$who turned on disappearing messages · ${disappearLabel(seconds)}" else "$who turned off disappearing messages"
    }

    /** 1:1: either person. Groups: admins only (the server checks too). */
    fun setDisappearing(ref: ChatRef, seconds: Int) = launchSafe {
        val gid = ref.groupId
        val uid = ref.userId
        if (gid != null) {
            if (group(gid)?.isAdmin != true) {
                showToast("Only admins can change disappearing messages")
                return@launchSafe
            }
            api.editGroup(gid, GroupPatch(disappearingSeconds = seconds))
            setGroupField(gid) { it.copy(disappearingSeconds = seconds) }
        } else if (uid != null) {
            api.setDisappearing(uid, seconds)
            updateConversation(uid) { it.copy(disappearingSeconds = seconds) }
        } else {
            return@launchSafe
        }
        addNotice(ref.key, disappearNotice(me?.id, seconds))
    }

    /** Drops messages from a chat and every decrypted copy of them on this phone (text in memory, photos, files). */
    private fun removeMessages(userId: String, ids: Set<Long>) {
        val list = threads[userId] ?: return
        val gone = list.filter { it.id in ids }
        if (gone.isEmpty()) return
        threads[userId] = list.filter { it.id !in ids }
        gone.forEach { purgeLocal("m:${it.id}", it.attachmentId) }
    }

    private fun removeGroupMessages(groupId: String, ids: Set<Long>) {
        val list = groupThreads[groupId] ?: return
        val gone = list.filter { it.id in ids }
        if (gone.isEmpty()) return
        groupThreads[groupId] = list.filter { it.id !in ids }
        gone.forEach { purgeLocal("g:${it.id}", it.attachmentId) }
    }

    private fun purgeLocal(key: String, attachmentId: String?) {
        // Night 2, N2-M2: the decrypted copies are filed under the sealed hash, which only the opened message knows.
        val media = (opened[key] as? Opened.Ok)?.plain?.let { MediaKey.of(it.hash, it.key) }
        opened.remove(key)
        if (attachmentId == null || media == null) return
        images.remove(media)
        val dir = File(getApplication<Application>().cacheDir, "files")
        viewModelScope.launch(Dispatchers.IO) {
            runCatching { dir.listFiles()?.filter { it.name.startsWith("$media-") }?.forEach { it.delete() } }
        }
    }

    /** Hides (and forgets) everything past its `expires_at`, to the second, before the server's sweeper gets to it. */
    private fun sweepExpired() {
        val now = System.currentTimeMillis()
        for (uid in threads.keys.toList()) {
            val ids = threads[uid].orEmpty().filter { expired(it.expiresAt, now) }.map { it.id }.toSet()
            if (ids.isNotEmpty()) removeMessages(uid, ids)
        }
        for (gid in groupThreads.keys.toList()) {
            val ids = groupThreads[gid].orEmpty().filter { expired(it.expiresAt, now) }.map { it.id }.toSet()
            if (ids.isNotEmpty()) removeGroupMessages(gid, ids)
        }
        val staleChats = conversations.filter { c -> c.lastMessage?.let { expired(it.expiresAt, now) } == true }
        for (c in staleChats) {
            c.lastMessage?.let { purgeLocal("m:${it.id}", it.attachmentId) }
            updateConversation(c.contact.id) { x -> x.copy(lastMessage = threads[c.contact.id]?.lastOrNull { !it.scheduled }) }
        }
        val staleGroups = (groups + groups.flatMap { it.groups }).filter { g -> g.lastMessage?.let { expired(it.expiresAt, now) } == true }
        for (g in staleGroups) {
            g.lastMessage?.let { purgeLocal("g:${it.id}", it.attachmentId) }
            setGroupField(g.id) { x -> x.copy(lastMessage = groupThreads[g.id]?.lastOrNull { !it.scheduled }) }
        }
    }

    private var tickJob: Job? = null
    private var lastPlaceCheck = 0L

    /** Once a second while Hey is on screen: disappearing messages; every 60 s: location locks. */
    private fun startTicker() {
        if (tickJob?.isActive == true) return
        tickJob = viewModelScope.launch {
            while (true) {
                sweepExpired()
                val now = System.currentTimeMillis()
                if (placeLocks.isNotEmpty() && now - lastPlaceCheck >= 60_000L) {
                    lastPlaceCheck = now
                    checkPlaces()
                }
                delay(1000)
            }
        }
    }

    private fun stopTicker() {
        tickJob?.cancel()
        tickJob = null
        lastPlaceCheck = 0L
    }

    // ---- §2 voice masking ------------------------------------------------------------------------------------------

    /** The default voice style for voice notes and calls ("Voice mask" in Settings → Privacy). Kept on this phone. */
    var voiceStyle by mutableStateOf(VoiceStyle.of(prefs.getString(VOICE_MASK, null)))
        private set

    fun setVoiceMask(style: VoiceStyle) {
        voiceStyle = style
        prefs.edit().putString(VOICE_MASK, style.id).apply()
        showToast(if (style == VoiceStyle.OFF) "Voice mask off" else "Voice mask: ${style.label}")
    }

    /** The mask on the call screen: changes this call only. */
    fun setCallVoiceStyle(style: VoiceStyle) {
        calls.applyVoiceStyle(style)
    }

    // ---- §3 private notifications ----------------------------------------------------------------------------------

    /** [NOTIFY_HIDDEN] (default): "New message" only. [NOTIFY_SENDER]: the sender or group name too. Never the text. */
    var notifyMode by mutableStateOf(prefs.getString(NOTIFY_MODE, NOTIFY_HIDDEN) ?: NOTIFY_HIDDEN)
        private set

    fun chooseNotifyMode(mode: String) {
        notifyMode = if (mode == NOTIFY_SENDER) NOTIFY_SENDER else NOTIFY_HIDDEN
        prefs.edit().putString(NOTIFY_MODE, notifyMode).apply()
    }

    private var burstCount = 0
    private var burstName: String? = null
    private var burstJob: Job? = null

    /** The in-app pop-up for a new message from [name] (a person or a group): "New message" / "3 new messages". */
    private fun notifyIncoming(name: String, chatId: String? = null, isGroup: Boolean = false) {
        burstName = if (burstCount == 0 || burstName == name) name else null
        burstCount++
        burstJob?.cancel()
        burstJob = viewModelScope.launch {
            delay(4000)
            burstCount = 0
            burstName = null
        }
        val sender = burstName
        val displayTitle = if (notifyMode == NOTIFY_SENDER && sender != null) sender else "Hey"

        if (isInForeground) {
            // Night 2 (notify/IncomingToast.kt): says who it is from when names are allowed, and stays away while the
            // list holding that chat is on screen — its row has already changed there.
            val listShowing = stack.isEmpty() && tab == (if (isGroup) Tab.GROUPS else Tab.CHATS)
            if (IncomingToast.shown(listShowing)) {
                val shownName = sender?.let { if (isGroup) it else firstOf(it) }
                showToast(IncomingToast.text(burstCount, shownName, isGroup, showNames = notifyMode == NOTIFY_SENDER))
            }
        } else {
            // System notification for background
            HeyNotifications.showMessageNotification(getApplication(), displayTitle, chatId, isGroup)
        }
        // Update badge
        HeyNotifications.updateBadge(getApplication(), unreadTotal + groupUnreadTotal)
    }

    // ---- §4 pins -----------------------------------------------------------------------------------------------------

    fun pinnedMessageId(ref: ChatRef): Long? {
        val gid = ref.groupId
        val uid = ref.userId
        return when {
            gid != null -> group(gid)?.pinnedMessageId
            uid != null -> conversation(uid)?.pinnedMessageId
            else -> null
        }
    }

    fun pinMessage(ref: ChatRef, messageId: Long) = launchSafe {
        val gid = ref.groupId
        val uid = ref.userId
        if (gid != null) {
            api.pinGroupMessage(gid, messageId)
            setGroupField(gid) { it.copy(pinnedMessageId = messageId) }
        } else if (uid != null) {
            api.pinMessage(messageId)
            updateConversation(uid) { it.copy(pinnedMessageId = messageId) }
        }
        showToast("Message pinned")
    }

    fun unpin(ref: ChatRef) = launchSafe {
        val id = pinnedMessageId(ref)
        if (id == null) {
            showToast("Nothing is pinned in this chat")
            return@launchSafe
        }
        val gid = ref.groupId
        val uid = ref.userId
        if (gid != null) {
            api.unpinGroupMessage(gid, id)
            setGroupField(gid) { it.copy(pinnedMessageId = null) }
        } else if (uid != null) {
            api.unpinMessage(id)
            updateConversation(uid) { it.copy(pinnedMessageId = null) }
        }
        showToast("Unpinned")
    }

    /** /pin: there is no reply-to yet, so the last message in the chat is pinned. */
    fun pinLast(ref: ChatRef) {
        val gid = ref.groupId
        val uid = ref.userId
        val id = when {
            gid != null -> visibleGroup(groupThreads[gid].orEmpty()).lastOrNull { !it.deleted && !it.scheduled && it.kind != "system" }?.id
            uid != null -> visible(threads[uid].orEmpty()).lastOrNull { !it.deleted && !it.scheduled }?.id
            else -> null
        }
        if (id == null) showToast("There's no message to pin yet") else pinMessage(ref, id)
    }

    // ---- §5 emergency wipe -------------------------------------------------------------------------------------------

    var sos by mutableStateOf<Sos?>(null)
        private set

    /** Set when the server warned that the wipe is near: the blocking banner shows until "I'm here". "" = time unknown. */
    var sosWarningAt by mutableStateOf<String?>(null)
        private set

    /** "Your emergency wipe ran on {date}": the time it ran, until the person closes the notice. */
    var sosNotice by mutableStateOf<String?>(null)
        private set

    /** Quiet: a server without 5.1 simply has no emergency wipe. */
    fun refreshSos() = launchSafe {
        val s = try {
            api.sos()
        } catch (e: ApiError) {
            if (e.code == 401) throw e
            return@launchSafe
        }
        sos = s
        sosWarningAt = if (s.afterSeconds > 0 && s.warned) s.wipeAt ?: "" else null
    }

    fun setSosPeriod(seconds: Long) = launchSafe {
        sos = api.setSos(seconds)
        sosWarningAt = null
        showToast(if (seconds > 0) "Emergency wipe is on" else "Emergency wipe is off")
    }

    fun sosCheckin() = launchSafe {
        api.sosCheckin()
        sosWarningAt = null
        sos = runCatching { api.sos() }.getOrNull() ?: sos
        showToast("Thanks. The emergency wipe clock starts again.")
    }

    /** "Wipe everything now": runs only if [pin] is this phone's app-lock PIN. False = wrong PIN, nothing happened. */
    fun sosWipeNow(pin: String): Boolean {
        if (!lock.checkPin(pin)) return false
        launchSafe {
            api.sosWipeNow()
            onSosWiped()
        }
        return true
    }

    fun dismissSosNotice() {
        sosNotice?.let { prefs.edit().putString(SOS_SEEN, it).apply() }
        sosNotice = null
    }

    fun sosNoticeText(at: String): String = longDate(at).let { if (it.isBlank()) "Your emergency wipe ran." else "Your emergency wipe ran on $it." }

    /** The server wiped this account (`sos_wiped`): erase everything here and go back to sign-in. */
    private fun onSosWiped() {
        if (api.token == null) return // already done (the API answer and the live event both land here)
        wipeLocalData()
        signOut("Your emergency wipe ran. Everything Hey kept on this phone was erased.")
    }

    /**
     * Night 3 (SEC3): the decrypted copies of photos, videos, files and voice notes in the private cache, and the
     * profile-photo crop. They used to outlive a sign-out — readable plaintext of the old account's chats on the phone
     * for as long as the cache lasted. A later sign-in downloads and decrypts again what it needs.
     */
    private fun deleteDecryptedMedia() {
        val cache = getApplication<Application>().cacheDir
        viewModelScope.launch(Dispatchers.IO) {
            runCatching { File(cache, "files").deleteRecursively() }
            runCatching { File(cache, "voice").deleteRecursively() }
            runCatching { File(cache, "crop_avatar.jpg").delete() }
        }
    }

    /**
     * Night 3 (SEC3): copies a message (or anything from a chat) to the clipboard marked as SENSITIVE. Android 13+ then
     * hides it in the "copied" preview, and keyboards that honour the flag keep it out of their clipboard history and
     * suggestions — a decrypted message used to sit in plain sight there. For the UI owner: use this instead of
     * LocalClipboardManager.setText for message text (ui/screens/Chat.kt, Groups.kt).
     */
    fun copySensitive(text: String) {
        val app = getApplication<Application>()
        val cm = app.getSystemService(Context.CLIPBOARD_SERVICE) as? android.content.ClipboardManager ?: return
        val clip = android.content.ClipData.newPlainText("Hey", text)
        runCatching {
            clip.description.extras = android.os.PersistableBundle().apply {
                // ClipDescription.EXTRA_IS_SENSITIVE (API 33); the same key, spelled out, is what keyboards read below that.
                putBoolean("android.content.extra.IS_SENSITIVE", true)
            }
        }
        runCatching { cm.setPrimaryClip(clip) }
    }

    /** Keys, encrypted stores, decrypted media, caches and local settings. The server address and the app PIN stay. */
    private fun wipeLocalData() {
        endCallLocally()
        runCatching { keyStore.wipe() }
        runCatching { places.wipe() }
        placeLocks.clear(); placesInside.clear()
        images.evictAll(); avatars.clear(); groupAvatars.clear()
        val app = getApplication<Application>()
        runCatching { File(app.cacheDir, "files").deleteRecursively() }
        runCatching { File(app.cacheDir, "voice").deleteRecursively() }
        val server = prefs.getString("server", "") ?: ""
        val cc = prefs.getString("cc", "+91") ?: "+91"
        val handled = prefs.getString(SOS_HANDLED, null)
        runCatching { SessionStore.clear(app) } // Night 3 (SEC3): the token lives in its own encrypted store now
        val edit = prefs.edit().clear().putString("server", server).putString("cc", cc)
        if (handled != null) edit.putString(SOS_HANDLED, handled)
        edit.commit()
        pinned.clear(); muted.clear(); clearedUpTo.clear(); chatNotices.clear()
        opened.clear(); lines.clear(); lineDevices.clear(); threads.clear(); groupThreads.clear()
        e2ee.bundles.invalidate(); deviceReady = false
        voiceStyle = VoiceStyle.OFF; notifyMode = NOTIFY_HIDDEN
        flipEnabled = false; decoyPackage = null; decoyLabel = null; updateFlip()
        scheduledItems = emptyList()
    }

    // ---- §6 flip to hide -----------------------------------------------------------------------------------------------

    var flipEnabled by mutableStateOf(prefs.getBoolean(FLIP_HIDE, false))
        private set
    var decoyPackage by mutableStateOf(prefs.getString(DECOY_PKG, null))
        private set
    var decoyLabel by mutableStateOf(prefs.getString(DECOY_LABEL, null))
        private set
    private var resumed = false
    private val flip: FlipDetector by lazy { FlipDetector(getApplication()) { onFlipDown() } }

    /**
     * Day 4: true from the moment Hey hides (flip or /hide) until it is opened again. MainActivity draws a plain cover
     * over everything while it is set and keeps Hey out of the Recents thumbnail, so nothing of the chat shows in the
     * moment before the decoy opens or in the app switcher. Cleared by MainActivity on the next resume (or a tap).
     */
    var hideCover by mutableStateOf(false)
        private set

    fun clearHideCover() { hideCover = false }

    /**
     * Day 4: the phone was turned face down. Not during a call: laying the phone face down on a table is how people
     * take a call on speaker, and hiding then would lock the screen over the call controls.
     */
    private fun onFlipDown() {
        if (!flipEnabled || !resumed) return
        if (activeCall != null) return
        hideNow()
    }

    val flipAvailable: Boolean get() = flip.available

    fun setFlipHide(on: Boolean) {
        flipEnabled = on
        prefs.edit().putBoolean(FLIP_HIDE, on).apply()
        updateFlip()
    }

    fun setDecoy(packageName: String?, label: String?) {
        decoyPackage = packageName
        decoyLabel = label
        prefs.edit().putString(DECOY_PKG, packageName).putString(DECOY_LABEL, label).apply()
    }

    suspend fun decoyApps(): List<co.peacehaven.hey.security.DecoyApp> =
        withContext(Dispatchers.IO) { runCatching { Decoy.apps(getApplication()) }.getOrDefault(emptyList()) }

    /** MainActivity: Hey is (not) in the foreground. The flip sensor only listens while it is. */
    fun onResumed() { resumed = true; updateFlip() }
    fun onPaused() { resumed = false; updateFlip() }

    private fun updateFlip() {
        if (resumed && flipEnabled) flip.start() else flip.stop()
    }

    /** /hide and flip to hide: lock Hey (the PIN is needed to come back) and open the decoy app, or the home screen. */
    fun hideNow() {
        if (lock.hasPin) locked = true
        hideCover = true
        Decoy.launch(getApplication(), decoyPackage)
    }

    // ---- §7 scheduled messages -----------------------------------------------------------------------------------------

    /** Encrypts [text] now (for the devices active now) and asks the server to deliver it at [at]. */
    fun scheduleText(ref: ChatRef, text: String, at: Instant) {
        val value = text.trim()
        if (value.isEmpty()) { showToast("Write the message first"); return }
        val now = Instant.now()
        if (at.isBefore(now.plusSeconds(55))) { showToast("Pick a time at least a minute from now"); return }
        if (at.isAfter(now.plusSeconds(7L * 86_400 + 60))) { showToast("You can schedule up to 7 days ahead"); return }
        val iso = at.toString()
        launchSafe {
            val gid = ref.groupId
            val uid = ref.userId
            if (gid != null) sendGroupSealed(gid, "text", null, textPlain(value, false), iso)
            else if (uid != null) sendSealed(uid, "text", null, textPlain(value, false), iso)
            showToast("Scheduled · ${scheduleLabel(iso)}")
            if (scheduledItems.isNotEmpty()) refreshScheduled()
        }
    }

    fun sendScheduledNow(ref: ChatRef, messageId: Long) = launchSafe {
        val gid = ref.groupId
        val uid = ref.userId
        if (gid != null) {
            api.sendGroupNow(gid, messageId)
            loadGroupThread(gid)
        } else if (uid != null) {
            api.sendNow(messageId)
            loadThread(uid)
            refreshConversations()
        }
        scheduledItems = scheduledItems.filter { it.id != messageId }
        showToast("Sent")
    }

    fun cancelScheduled(ref: ChatRef, messageId: Long) = launchSafe {
        val gid = ref.groupId
        val uid = ref.userId
        if (gid != null) {
            api.cancelGroupScheduled(gid, messageId)
            removeGroupMessages(gid, setOf(messageId))
        } else if (uid != null) {
            api.cancelScheduled(messageId)
            removeMessages(uid, setOf(messageId))
        }
        scheduledItems = scheduledItems.filter { it.id != messageId }
        showToast("Scheduled message cancelled")
    }

    var scheduledItems by mutableStateOf<List<ScheduledItem>>(emptyList())
        private set
    var scheduledLoaded by mutableStateOf(false)
        private set

    /** Settings → Scheduled: my pending messages in every chat, decrypted here for the preview. */
    fun refreshScheduled() = launchSafe {
        val my = me?.id ?: return@launchSafe
        val items = ArrayList<ScheduledItem>()
        for (o in api.scheduled()) {
            // sealed by me: the copy for this phone opens with my own keys
            val key = (if (o.groupId != null) "g:" else "m:") + o.id
            val plain = opened[key] ?: openIn(o.envelope, my, recipientId = o.to, groupId = o.groupId, messageId = o.id).also { opened[key] = it }
            val preview = previewText(plain, o.kind)
            val gid = o.groupId
            val to = o.to
            if (o.chat == "group" && gid != null) {
                items.add(ScheduledItem(ChatRef(groupId = gid), o.id, o.deliverAt, group(gid)?.name ?: "Group", preview))
            } else if (to != null) {
                val name = if (isSelf(to)) "You" else contact(to)?.name ?: "Contact"
                items.add(ScheduledItem(ChatRef(userId = to), o.id, o.deliverAt, name, preview))
            }
        }
        scheduledItems = items.sortedBy { parseTime(it.deliverAt)?.toEpochMilli() ?: Long.MAX_VALUE }
        scheduledLoaded = true
    }

    // ---- §8 location lock -----------------------------------------------------------------------------------------------

    private val places: PlaceLocks by lazy { PlaceLocks(getApplication()) }
    val locator: Locator by lazy { Locator(getApplication()) }

    /** The chats locked to a place on this phone, by chat key. */
    val placeLocks = mutableStateMapOf<String, PlaceLock>()

    /** Last check: is the phone inside each lock's circle? Absent = not checked yet (= locked). */
    val placesInside = mutableStateMapOf<String, Boolean>()

    var placeChecking by mutableStateOf(false)
        private set

    init {
        // Read before the first frame, so a locked chat never flashes in the list.
        runCatching { places.all() }.getOrNull()?.let { placeLocks.putAll(it) }
        // Reopened in the middle of sign-up with a saved token: check it is still good (after a server reset it isn't;
        // the 401 then signs out cleanly to the phone step). In the app, startApp() does the same through ensureDevice.
        if (api.token != null && stage != Stage.APP && stage != Stage.PHONE && stage != Stage.WELCOME) launchSafe { saveMe(api.me()) }
    }

    /** True when [key]'s chat is locked to a place and the phone isn't there (or its location is unknown). */
    fun lockedOut(key: String): Boolean = placeLocks.containsKey(key) && placesInside[key] != true

    fun checkPlaces() {
        if (placeLocks.isEmpty() || placeChecking) return
        viewModelScope.launch {
            placeChecking = true
            val loc = try {
                locator.current()
            } finally {
                placeChecking = false
            }
            for ((k, l) in placeLocks.toMap()) placesInside[k] = loc != null && l.contains(loc.latitude, loc.longitude)
        }
    }

    fun lockToHere(ref: ChatRef, radiusM: Int) = viewModelScope.launch {
        if (!locator.allowed()) { showToast("Allow location to lock this chat to a place"); return@launch }
        placeChecking = true
        val loc = try {
            locator.current(maxAgeMs = 30_000L)
        } finally {
            placeChecking = false
        }
        if (loc == null) { showToast("Couldn't find where you are. Turn on location and try again."); return@launch }
        val lock = PlaceLock(loc.latitude, loc.longitude, radiusM)
        if (runCatching { places.put(ref.key, lock) }.isFailure) { showToast("Couldn't save the lock on this phone"); return@launch }
        placeLocks[ref.key] = lock
        placesInside[ref.key] = true
        showToast("Locked to this place · ${radiusLabel(radiusM)}")
    }

    /** Only from inside the circle. */
    fun removePlaceLock(ref: ChatRef) = viewModelScope.launch {
        val lock = placeLocks[ref.key] ?: return@launch
        placeChecking = true
        val loc = try {
            locator.current(maxAgeMs = 30_000L)
        } finally {
            placeChecking = false
        }
        val inside = loc != null && lock.contains(loc.latitude, loc.longitude)
        placesInside[ref.key] = inside
        if (!inside) { showToast("You can remove this lock only at the place you chose."); return@launch }
        runCatching { places.remove(ref.key) }
        placeLocks.remove(ref.key)
        placesInside.remove(ref.key)
        showToast("Location lock removed")
    }

    // ---- §9 link check ---------------------------------------------------------------------------------------------------

    /** "Reveal real destination": the user's own server follows the redirects (it says so in the sheet). */
    suspend fun resolveLink(url: String): co.peacehaven.hey.net.LinkResolveOut = api.resolveLink(url)

    // ---- /clear: this phone only -----------------------------------------------------------------------------------------

    private val clearedUpTo = mutableStateMapOf<String, Long>().apply {
        prefs.getStringSet(CLEARED, emptySet()).orEmpty().forEach { e ->
            val v = e.substringAfterLast('=').toLongOrNull()
            if (v != null) put(e.substringBeforeLast('='), v)
        }
    }

    /** True when [createdAt] falls before what /clear hid in chat [key] ("u:…" / "g:…"). */
    fun clearedBefore(key: String, createdAt: String?): Boolean {
        val upTo = clearedUpTo[key] ?: return false
        return millisOf(createdAt) <= upTo
    }

    fun clearChat(ref: ChatRef) {
        val gid = ref.groupId
        val uid = ref.userId
        val upTo: Long = when {
            gid != null -> {
                val list = groupThreads[gid].orEmpty().filter { !it.scheduled }
                list.forEach { purgeLocal("g:${it.id}", it.attachmentId) }
                (list.map { it.createdAt } + listOfNotNull(group(gid)?.lastMessage?.createdAt)).maxOfOrNull { millisOf(it) }
            }
            uid != null -> {
                val list = threads[uid].orEmpty().filter { !it.scheduled }
                list.forEach { purgeLocal("m:${it.id}", it.attachmentId) }
                (list.map { it.createdAt } + listOfNotNull(conversation(uid)?.lastMessage?.createdAt)).maxOfOrNull { millisOf(it) }
            }
            else -> null
        } ?: run { showToast("This chat is already empty"); return }
        clearedUpTo[ref.key] = maxOf(upTo, clearedUpTo[ref.key] ?: 0L)
        prefs.edit().putStringSet(CLEARED, clearedUpTo.map { (k, v) -> "$k=$v" }.toSet()).apply()
        chatNotices.remove(ref.key)
        showToast("Chat cleared on this phone")
    }

    // ---- helpers ------------------------------------------------------------------------------
    /**
     * Runs [block], turning anything that goes wrong into one toast (and a 401 into a clean sign-out).
     * [onError] runs first for the few callers that have something to undo — a message whose send failed has to
     * go back into the composer rather than vanish.
     */
    private fun launchSafe(onError: (() -> Unit)? = null, block: suspend () -> Unit): Job = viewModelScope.launch {
        try {
            block()
        } catch (e: CancellationException) {
            throw e
        } catch (e: ApiError) {
            onError?.invoke()
            when {
                // The session is gone (signed out elsewhere, or the server was reset): sign out once, quietly after that.
                e.code == 401 && api.token != null && stage != Stage.WELCOME && stage != Stage.PHONE && stage != Stage.VERIFY -> sessionEnded()
                e.code == 401 && api.token == null -> Unit
                else -> showToast(e.message ?: "Something went wrong")
            }
        } catch (e: Exception) {
            onError?.invoke()
            showToast(humanError(e))
        }
    }

    /**
     * 8.0: anything that isn't an [ApiError] used to reach the person as
     * "Something went wrong: SocketTimeoutException". A name from a stack trace tells them nothing and tells them
     * nothing to do; these say what happened and what to try.
     */
    private fun humanError(e: Exception): String = when (e) {
        is java.net.UnknownHostException -> "Can't find that server. Check the address and your internet."
        is java.net.SocketTimeoutException -> "The server took too long to answer. Try again."
        is javax.net.ssl.SSLException -> "Hey couldn't make a secure connection to that address."
        is java.io.IOException -> "Can't reach the server. Check your internet."
        is kotlinx.serialization.SerializationException -> "That server answered with something Hey couldn't read. It may be running a different version."
        else -> "Something went wrong. Try again."
    }

    /**
     * The server no longer accepts this phone's token (signed out elsewhere, account deleted, or the server's database
     * was reset): back to the phone step. This phone's keys stay; the next sign-in registers them again (§4.1).
     */
    private fun sessionEnded() {
        if (api.token == null) return
        signOut("Your session ended. Sign in again.")
    }

    /** Settings → Delete account: everything on the server (verification data included), then this phone's data. */
    fun deleteAccount() = launchSafe {
        api.deleteAccount()
        api.token = null // the token died with the account: no logout call
        wipeLocalData()
        signOut("Your account was deleted.")
    }

    var toast by mutableStateOf<String?>(null)
        private set
    private var toastJob: Job? = null

    fun showToast(text: String) {
        toast = text
        toastJob?.cancel()
        toastJob = viewModelScope.launch {
            delay(2800)
            toast = null
        }
    }

    init {
        // Night 2: this used to run from the FIRST init block, at the top of the class. It launches on
        // Dispatchers.Default — another thread, at once — and its first line reads `crypto`, a `by lazy` property
        // whose delegate field is assigned ~1500 lines further down, while this constructor is still busy with the
        // properties in between (the PIN store, the cached profile's JSON). The other thread then read a null delegate:
        // NullPointerException, caught by runCatching, logged as "STARTUP CRYPTO CHECK FAILED" with a toast — a
        // false alarm on a debug build whose libsodium was fine, which is exactly the signal this check exists to give.
        // Init blocks run in source order, so from here every property it touches already exists.
        if (BuildConfig.DEBUG) checkCryptoOnce()
    }

    override fun onCleared() {
        endCallLocally()
        stopLive()
        stopTicker()
        runCatching { flip.stop() }
        super.onCleared()
    }

    companion object {
        // These names are also listed in [HeyPrefs], which decides what a sign-out takes away and what the phone
        // keeps. Change a name here and change it there — Bugs80Test pins the strings down.
        const val NOTIFY_HIDDEN = "hidden"
        /** Night 3 (SEC3): a URI Hey won't read (UriGuard). */
        private const val FOREIGN_URI_ONLY = "Couldn't read that. Pick it again from your photos or files."
        const val NOTIFY_SENDER = "sender"
        private const val NOTIFY_MODE = "notifyMode"
        private const val VOICE_MASK = "voiceMask"
        private const val FLIP_HIDE = "flipHide"
        private const val DECOY_PKG = "decoyPkg"
        private const val DECOY_LABEL = "decoyLabel"
        private const val CLEARED = "cleared"
        private const val SOS_SEEN = "sosSeen"
        private const val SOS_HANDLED = "sosHandled"
        private const val VERIFY_OFFERED = "verifyOffered"
        /** Night 2, wave 3: the pause before resending a message whose answer was lost (same client_id). */
        private const val SEND_RETRY_MS = 1_500L
    }
}

/** "Today 18:30", "Tomorrow 09:00", "Fri 21 Nov 18:30" for a scheduled time. */
fun scheduleLabel(iso: String?): String {
    val t = parseTime(iso) ?: return ""
    val zone = java.time.ZoneId.systemDefault()
    val d = t.atZone(zone)
    val today = java.time.LocalDate.now(zone)
    val clock = co.peacehaven.hey.net.Clock24.format(d)
    return when (d.toLocalDate()) {
        today -> "Today $clock"
        today.plusDays(1) -> "Tomorrow $clock"
        else -> d.format(java.time.format.DateTimeFormatter.ofPattern("EEE d MMM")) + " " + clock
    }
}

/** 100 → "100 m", 2000 → "2 km". */
fun radiusLabel(m: Int): String = if (m >= 1000 && m % 1000 == 0) "${m / 1000} km" else "$m m"

fun firstOf(name: String): String = name.trim().substringBefore(' ').ifBlank { "them" }

fun initialsOf(name: String): String =
    name.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }.take(2)
        .joinToString("") { it.first().uppercase() }.ifEmpty { "?" }

/** Scales a bitmap to at most [max] px on its long side, rotates it by [degrees], and encodes it as JPEG. */
fun jpegOf(bmp: Bitmap, max: Int, degrees: Float = 0f, quality: Int = 82): ByteArray {
    val scale = minOf(1f, max.toFloat() / maxOf(bmp.width, bmp.height))
    val matrix = Matrix().apply { postScale(scale, scale); postRotate(degrees) }
    val sized = if (scale < 1f || degrees != 0f) Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, matrix, true) else bmp
    val out = ByteArrayOutputStream()
    sized.compress(Bitmap.CompressFormat.JPEG, quality, out)
    return out.toByteArray()
}
