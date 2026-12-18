package co.peacehaven.hey.voice

import android.os.SystemClock
import org.webrtc.ExternalAudioProcessingFactory
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * The live voice mask for calls (FEATURES-5.1 §2), plugged into WebRTC as its capture post-processing step
 * ([ExternalAudioProcessingFactory.setCapturePostProcessing], stream-webrtc-android 1.3.8).
 *
 * What WebRTC passes (native `ExternalAudioProcessor::Process`, GetStream/webrtc): every 10 ms, a direct buffer over the
 * full-band first channel of the capture `AudioBuffer` — `numFrames` 32-bit floats in native byte order, on the 16-bit
 * scale (−32768…32767) — after the built-in echo cancelling / noise suppression and before the encoder. Changes made
 * in place are what the other person hears. Runs on WebRTC's audio thread: no allocation in the steady state, and no
 * exception may escape (it would cross JNI).
 */
class CallVoiceMask : ExternalAudioProcessingFactory.AudioProcessing {
    @Volatile var style: VoiceStyle = VoiceStyle.OFF
    @Volatile private var lastWorkedAt = 0L
    @Volatile private var channels = 1
    @Volatile var failed = false
        private set

    private var processor: VoiceProcessor? = null
    private var block = FloatArray(480)

    override fun initialize(sampleRateHz: Int, numChannels: Int) {
        channels = numChannels
        processor = null
    }

    override fun reset(newRate: Int) {
        processor = null
    }

    override fun process(numBands: Int, numFrames: Int, buffer: ByteBuffer) {
        try {
            val s = style
            if (s == VoiceStyle.OFF || numFrames <= 0 || failed) return
            val rate = numFrames * 100 // one call = 10 ms
            var p = processor
            if (p == null || p.style != s || p.sampleRate != rate) {
                p = VoiceProcessor(s, rate)
                processor = p
            }
            val samples = buffer.order(ByteOrder.nativeOrder()).asFloatBuffer()
            val n = minOf(numFrames, samples.limit())
            if (block.size < n) block = FloatArray(n)
            for (i in 0 until n) block[i] = samples.get(i) / 32768f
            p.process(block, n)
            for (i in 0 until n) samples.put(i, (block[i] * 32768f).coerceIn(-32768f, 32767f))
            lastWorkedAt = SystemClock.elapsedRealtime()
        } catch (t: Throwable) {
            failed = true
        }
    }

    /**
     * True only while the mask is really changing the outgoing voice: audio went through it within the last [ms] and
     * WebRTC captures a single channel (with two, the second one would leave unmasked).
     */
    fun workingWithin(ms: Long): Boolean =
        !failed && channels <= 1 && style != VoiceStyle.OFF && SystemClock.elapsedRealtime() - lastWorkedAt <= ms

    /** Between calls. */
    fun clear() {
        processor = null
        lastWorkedAt = 0L
    }
}
