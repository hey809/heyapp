package co.peacehaven.hey.calls

import android.content.Context
import android.media.AudioManager
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import co.peacehaven.hey.net.IceServer
import co.peacehaven.hey.voice.CallVoiceMask
import co.peacehaven.hey.voice.VoiceStyle
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.webrtc.AudioSource
import org.webrtc.AudioTrack
import org.webrtc.Camera1Enumerator
import org.webrtc.Camera2Enumerator
import org.webrtc.CameraEnumerator
import org.webrtc.CameraVideoCapturer
import org.webrtc.DataChannel
import org.webrtc.DefaultVideoDecoderFactory
import org.webrtc.DefaultVideoEncoderFactory
import org.webrtc.EglBase
import org.webrtc.ExternalAudioProcessingFactory
import org.webrtc.IceCandidate
import org.webrtc.MediaConstraints
import org.webrtc.MediaStream
import org.webrtc.PeerConnection
import org.webrtc.PeerConnectionFactory
import org.webrtc.RtpReceiver
import org.webrtc.RtpTransceiver
import org.webrtc.SdpObserver
import org.webrtc.SessionDescription
import org.webrtc.SurfaceTextureHelper
import org.webrtc.VideoSource
import org.webrtc.VideoTrack

/**
 * One WebRTC call. The server only relays the signalling (offer / answer / ice) over the WebSocket;
 * audio and video go phone to phone (through STUN, or a TURN server if you add one in the server's .env).
 */
class CallManager(
    private val context: Context,
    private val sendSignal: (callId: String, signal: String, data: JsonObject) -> Unit,
    private val onConnectionLost: () -> Unit,
) {
    val eglBase: EglBase = EglBase.create()

    var localVideo by mutableStateOf<VideoTrack?>(null)
        private set
    var remoteVideo by mutableStateOf<VideoTrack?>(null)
        private set
    var muted by mutableStateOf(false)
        private set
    var speaker by mutableStateOf(false)
        private set
    var cameraOff by mutableStateOf(false)
        private set
    var state by mutableStateOf("Connecting…")
        private set
    /** True when the front camera is active (used for local preview mirror). */
    var isFrontCamera by mutableStateOf(true)
        private set

    // ---- live voice mask (FEATURES-5.1 §2) ----
    private val mask = CallVoiceMask()
    private var processing: ExternalAudioProcessingFactory? = null

    /** False when this phone's WebRTC couldn't load the audio hook: calls then carry the real voice. */
    var maskSupported by mutableStateOf(true)
        private set

    /** The style for this call (starts from the default in Settings; the call screen can change it). */
    var voiceStyle by mutableStateOf(VoiceStyle.OFF)
        private set

    fun applyVoiceStyle(style: VoiceStyle) {
        voiceStyle = style
        mask.style = style
    }

    /** True while the outgoing voice is really being masked (audio went through the mask in the last 1.5 s). */
    fun maskWorking(): Boolean = maskSupported && mask.workingWithin(1500L)

    private var factory: PeerConnectionFactory? = null
    private var pc: PeerConnection? = null
    private var audioSource: AudioSource? = null
    private var audioTrack: AudioTrack? = null
    private var videoSource: VideoSource? = null
    private var capturer: CameraVideoCapturer? = null
    private var surfaceHelper: SurfaceTextureHelper? = null
    private var callId: String = ""
    private var video = false
    private var remoteSet = false
    private val pendingIce = mutableListOf<IceCandidate>()
    private var pendingOffer: SessionDescription? = null
    private val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager

    /** Sets up the local media and the peer connection. Call after CAMERA / RECORD_AUDIO are granted. */
    fun prepare(callId: String, video: Boolean, ice: List<IceServer>) {
        this.callId = callId
        this.video = video
        if (factory == null) {
            PeerConnectionFactory.initialize(
                PeerConnectionFactory.InitializationOptions.builder(context.applicationContext).createInitializationOptions()
            )
            // The voice mask hooks into WebRTC's audio processing. If this build can't do it, calls stay real-voice
            // and the call screen says so (never a silent failure).
            val apf = try {
                ExternalAudioProcessingFactory().also { it.setCapturePostProcessing(mask) }
            } catch (t: Throwable) {
                Log.w("CallManager", "voice mask unavailable: $t")
                null
            }
            processing = apf
            maskSupported = apf != null
            val builder = PeerConnectionFactory.builder()
                .setVideoEncoderFactory(DefaultVideoEncoderFactory(eglBase.eglBaseContext, true, true))
                .setVideoDecoderFactory(DefaultVideoDecoderFactory(eglBase.eglBaseContext))
            if (apf != null) builder.setAudioProcessingFactory(apf)
            factory = builder.createPeerConnectionFactory()
        }
        val f = factory ?: return

        audioManager.mode = AudioManager.MODE_IN_COMMUNICATION
        routeAudio(video)

        val servers = ice.map { s ->
            val b = PeerConnection.IceServer.builder(s.urls)
            if (!s.username.isNullOrBlank()) b.setUsername(s.username)
            if (!s.credential.isNullOrBlank()) b.setPassword(s.credential)
            b.createIceServer()
        }
        val config = PeerConnection.RTCConfiguration(servers).apply {
            sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN
            continualGatheringPolicy = PeerConnection.ContinualGatheringPolicy.GATHER_CONTINUALLY
        }
        val connection = f.createPeerConnection(config, observer) ?: return
        pc = connection

        audioSource = f.createAudioSource(MediaConstraints())
        audioTrack = f.createAudioTrack("hey-audio", audioSource).also { connection.addTrack(it, listOf("hey-stream")) }

        if (video) startCamera(f, connection)

        pendingOffer?.let { offer ->
            pendingOffer = null
            handleOffer(offer)
        }
    }

    private fun startCamera(f: PeerConnectionFactory, connection: PeerConnection) {
        // Camera2Capturer misbehaves on phones whose camera2 HAL is LEGACY; WebRTC's own check picks the safe API.
        val enumerator: CameraEnumerator = if (Camera2Enumerator.isSupported(context)) Camera2Enumerator(context) else Camera1Enumerator(true)
        val name = enumerator.deviceNames.firstOrNull { enumerator.isFrontFacing(it) } ?: enumerator.deviceNames.firstOrNull() ?: return
        val cap = enumerator.createCapturer(name, null) ?: return
        val helper = SurfaceTextureHelper.create("hey-capture", eglBase.eglBaseContext)
        val source = f.createVideoSource(false)
        cap.initialize(helper, context, source.capturerObserver)
        cap.startCapture(640, 480, 24)
        capturer = cap
        surfaceHelper = helper
        videoSource = source
        localVideo = f.createVideoTrack("hey-video", source).also { connection.addTrack(it, listOf("hey-stream")) }
    }

    /** Caller side: once the other person answered, send them an offer. */
    fun makeOffer() {
        val connection = pc ?: return
        connection.createOffer(object : Sdp("createOffer") {
            override fun onCreateSuccess(sdp: SessionDescription) {
                connection.setLocalDescription(Sdp("setLocal"), sdp)
                sendSignal(callId, "offer", buildJsonObject { put("type", sdp.type.canonicalForm()); put("sdp", sdp.description) })
            }
        }, MediaConstraints())
    }

    /** A signalling message from the other phone, relayed by the server. */
    fun onSignal(signal: String, data: JsonObject?) {
        when (signal) {
            "offer" -> {
                val sdp = data?.get("sdp")?.jsonPrimitive?.content ?: return
                val offer = SessionDescription(SessionDescription.Type.OFFER, sdp)
                if (pc == null) pendingOffer = offer else handleOffer(offer)
            }
            "answer" -> {
                val sdp = data?.get("sdp")?.jsonPrimitive?.content ?: return
                val connection = pc ?: return
                connection.setRemoteDescription(object : Sdp("setRemote") {
                    override fun onSetSuccess() { remoteReady() }
                }, SessionDescription(SessionDescription.Type.ANSWER, sdp))
            }
            "ice" -> {
                val candidate = data?.get("candidate")?.jsonPrimitive?.content ?: return
                val mid = data["sdpMid"]?.jsonPrimitive?.content ?: ""
                val index = data["sdpMLineIndex"]?.jsonPrimitive?.intOrNull ?: 0
                val ice = IceCandidate(mid, index, candidate)
                // remoteReady() drains pendingIce on WebRTC's signalling thread while this runs on the main thread.
                synchronized(pendingIce) {
                    val connection = pc
                    if (connection == null || !remoteSet) pendingIce.add(ice) else connection.addIceCandidate(ice)
                }
            }
        }
    }

    private fun handleOffer(offer: SessionDescription) {
        val connection = pc ?: return
        connection.setRemoteDescription(object : Sdp("setRemote") {
            override fun onSetSuccess() {
                remoteReady()
                connection.createAnswer(object : Sdp("createAnswer") {
                    override fun onCreateSuccess(sdp: SessionDescription) {
                        connection.setLocalDescription(Sdp("setLocal"), sdp)
                        sendSignal(callId, "answer", buildJsonObject { put("type", sdp.type.canonicalForm()); put("sdp", sdp.description) })
                    }
                }, MediaConstraints())
            }
        }, offer)
    }

    private fun remoteReady() {
        synchronized(pendingIce) {
            remoteSet = true
            val connection = pc ?: return
            pendingIce.forEach { connection.addIceCandidate(it) }
            pendingIce.clear()
        }
    }

    // ---- controls ---------------------------------------------------------------------

    fun toggleMute() {
        muted = !muted
        audioTrack?.setEnabled(!muted)
    }

    fun toggleSpeaker() = routeAudio(!speaker)

    private fun routeAudio(on: Boolean) {
        speaker = on
        @Suppress("DEPRECATION")
        audioManager.isSpeakerphoneOn = on
    }

    fun toggleCamera() {
        cameraOff = !cameraOff
        localVideo?.setEnabled(!cameraOff)
    }

    fun switchCamera() {
        capturer?.switchCamera(object : CameraVideoCapturer.CameraSwitchHandler {
            override fun onCameraSwitchDone(newFront: Boolean) { isFrontCamera = newFront }
            override fun onCameraSwitchError(error: String?) {}
        })
    }

    /** Tears everything down. Safe to call more than once. */
    fun end() {
        runCatching { capturer?.stopCapture() }
        runCatching { capturer?.dispose() }
        capturer = null
        runCatching { surfaceHelper?.dispose() }
        surfaceHelper = null
        val localTrack = localVideo
        val micTrack = audioTrack
        localVideo = null
        remoteVideo = null
        audioTrack = null
        // dispose() closes the connection AND frees the native peer connection, senders and receivers
        // (close() alone leaks all of them, one set per call). The remote track is owned by its receiver.
        runCatching { pc?.dispose() }
        pc = null
        runCatching { localTrack?.dispose() }
        runCatching { micTrack?.dispose() }
        runCatching { videoSource?.dispose() }
        videoSource = null
        runCatching { audioSource?.dispose() }
        audioSource = null
        synchronized(pendingIce) {
            remoteSet = false
            pendingIce.clear()
        }
        pendingOffer = null
        audioManager.mode = AudioManager.MODE_NORMAL
        @Suppress("DEPRECATION")
        audioManager.isSpeakerphoneOn = false
        muted = false
        cameraOff = false
        isFrontCamera = true
        state = "Connecting…"
        mask.clear()
    }

    fun release() {
        end()
        runCatching { factory?.dispose() }
        factory = null
        runCatching { eglBase.release() }
    }

    // ---- WebRTC callbacks --------------------------------------------------------------

    private val observer = object : PeerConnection.Observer {
        override fun onSignalingChange(newState: PeerConnection.SignalingState) {}
        override fun onIceConnectionChange(newState: PeerConnection.IceConnectionState) {
            state = when (newState) {
                PeerConnection.IceConnectionState.CHECKING -> "Connecting…"
                PeerConnection.IceConnectionState.CONNECTED, PeerConnection.IceConnectionState.COMPLETED -> "Connected"
                PeerConnection.IceConnectionState.DISCONNECTED -> "Reconnecting…"
                PeerConnection.IceConnectionState.FAILED -> "Connection failed"
                PeerConnection.IceConnectionState.CLOSED -> "Ended"
                else -> state
            }
            if (newState == PeerConnection.IceConnectionState.FAILED) onConnectionLost()
        }
        override fun onIceConnectionReceivingChange(receiving: Boolean) {}
        override fun onIceGatheringChange(newState: PeerConnection.IceGatheringState) {}
        override fun onIceCandidate(candidate: IceCandidate) {
            sendSignal(callId, "ice", buildJsonObject {
                put("candidate", candidate.sdp); put("sdpMid", candidate.sdpMid); put("sdpMLineIndex", candidate.sdpMLineIndex)
            })
        }
        override fun onIceCandidatesRemoved(candidates: Array<out IceCandidate>) {}
        override fun onAddStream(stream: MediaStream) {}
        override fun onRemoveStream(stream: MediaStream) {}
        override fun onDataChannel(channel: DataChannel) {}
        override fun onRenegotiationNeeded() {}
        override fun onAddTrack(receiver: RtpReceiver, streams: Array<out MediaStream>) {}
        override fun onTrack(transceiver: RtpTransceiver) {
            val track = transceiver.receiver.track()
            if (track is VideoTrack) remoteVideo = track
        }
    }

    /** SdpObserver with logging defaults, so each use only overrides what it needs. */
    private open class Sdp(private val what: String) : SdpObserver {
        override fun onCreateSuccess(sdp: SessionDescription) {}
        override fun onSetSuccess() {}
        override fun onCreateFailure(error: String?) { Log.w("CallManager", "$what failed: $error") }
        override fun onSetFailure(error: String?) { Log.w("CallManager", "$what failed: $error") }
    }
}
