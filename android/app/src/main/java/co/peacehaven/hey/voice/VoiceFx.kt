package co.peacehaven.hey.voice

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.tanh

/*
 * On-device voice changer (FEATURES-5.1 §2). Plain DSP, no model: the same styles and parameters as Hey for web.
 * Pure Kotlin (no Android classes) so it runs in a JVM test and inside the WebRTC audio thread alike.
 */

/** The voice styles. [id] is what travels in the §2.1 plaintext (`"voice":"deep"`); OFF is never sent. */
enum class VoiceStyle(val id: String, val label: String, val detail: String) {
    OFF("off", "Off", "Your real voice"),
    DEEP("deep", "Deep", "5 semitones lower"),
    BRIGHT("bright", "Bright", "5 semitones higher"),
    ROBOT("robot", "Robot", "Metallic, slightly flattened"),
    RADIO("radio", "Radio", "Thin, like a walkie-talkie"),
    ;

    companion object {
        fun of(id: String?): VoiceStyle = entries.firstOrNull { it.id == id } ?: OFF
    }
}

/** The exact parameters. Change them here and in the web app together. */
object VoiceParams {
    const val DEEP_SEMITONES = -5.0
    const val BRIGHT_SEMITONES = 5.0
    /** "Slight pitch flatten" under the ring modulation. */
    const val ROBOT_SEMITONES = -1.0
    const val ROBOT_RING_HZ = 50.0
    const val RADIO_LOW_HZ = 300.0
    const val RADIO_HIGH_HZ = 3400.0
    /** Butterworth Q for both radio filters (what a Web Audio BiquadFilterNode uses by default for these types). */
    const val RADIO_Q = 0.7071
    /** Soft clip: y = tanh(drive·x) / tanh(drive). */
    const val RADIO_DRIVE = 2.0
    /** Grain length of the pitch shifter. */
    const val GRAIN_MS = 50.0

    fun ratio(semitones: Double): Double = 2.0.pow(semitones / 12.0)
}

/**
 * Real-time pitch shifter: a delay line read by two taps whose delay sweeps across one grain, cross-faded with sin²
 * windows that always sum to 1. The read position moves at [ratio] samples per input sample, so the pitch changes and
 * the length doesn't. Allocation-free after construction.
 */
class PitchShifter(private val ratio: Double, sampleRate: Int, grainMs: Double = VoiceParams.GRAIN_MS) {
    private val window = max(64, (sampleRate * grainMs / 1000.0).roundToInt())
    private val size = Integer.highestOneBit(window + 4) shl 1
    private val mask = size - 1
    private val line = FloatArray(size)
    private var write = 0
    private var phase = 0.0
    private val step = (1.0 - ratio) / window

    fun process(x: FloatArray, n: Int) {
        for (i in 0 until n) {
            line[write] = x[i]
            val p1 = phase
            var p2 = phase + 0.5
            if (p2 >= 1.0) p2 -= 1.0
            x[i] = (tap(p1) * fade(p1) + tap(p2) * fade(p2)).toFloat()
            phase += step
            if (phase >= 1.0) phase -= 1.0 else if (phase < 0.0) phase += 1.0
            write = (write + 1) and mask
        }
    }

    private fun fade(p: Double): Double {
        val s = sin(PI * p)
        return s * s
    }

    /** The delayed sample at grain position [p] (delay 1 … window+1 samples), linearly interpolated. */
    private fun tap(p: Double): Double {
        val pos = write - (1.0 + p * window)
        val base = floor(pos).toInt()
        val frac = pos - base
        val a = line[base and mask]
        val b = line[(base + 1) and mask]
        return a + (b - a) * frac
    }
}

/** RBJ biquad (Audio EQ Cookbook), direct form I. */
class Biquad private constructor(
    private val b0: Double,
    private val b1: Double,
    private val b2: Double,
    private val a1: Double,
    private val a2: Double,
) {
    private var x1 = 0.0
    private var x2 = 0.0
    private var y1 = 0.0
    private var y2 = 0.0

    fun run(x: Double): Double {
        val y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1; x1 = x
        y2 = y1; y1 = y
        return y
    }

    companion object {
        private fun make(highpass: Boolean, hz: Double, sampleRate: Int, q: Double): Biquad {
            val f = min(hz, sampleRate * 0.45)
            val w0 = 2.0 * PI * f / sampleRate
            val c = cos(w0)
            val alpha = sin(w0) / (2.0 * q)
            val a0 = 1.0 + alpha
            val b0: Double
            val b1: Double
            if (highpass) {
                b0 = (1.0 + c) / 2.0
                b1 = -(1.0 + c)
            } else {
                b0 = (1.0 - c) / 2.0
                b1 = 1.0 - c
            }
            return Biquad(b0 / a0, b1 / a0, b0 / a0, (-2.0 * c) / a0, (1.0 - alpha) / a0)
        }

        fun lowpass(hz: Double, sampleRate: Int, q: Double = VoiceParams.RADIO_Q) = make(false, hz, sampleRate, q)
        fun highpass(hz: Double, sampleRate: Int, q: Double = VoiceParams.RADIO_Q) = make(true, hz, sampleRate, q)
    }
}

/**
 * One style applied to a stream of mono samples in -1…1, in place, block by block (state carries over between blocks).
 * Used offline for voice notes and live for calls.
 */
class VoiceProcessor(val style: VoiceStyle, val sampleRate: Int) {
    private val shifter: PitchShifter? = when (style) {
        VoiceStyle.DEEP -> PitchShifter(VoiceParams.ratio(VoiceParams.DEEP_SEMITONES), sampleRate)
        VoiceStyle.BRIGHT -> PitchShifter(VoiceParams.ratio(VoiceParams.BRIGHT_SEMITONES), sampleRate)
        VoiceStyle.ROBOT -> PitchShifter(VoiceParams.ratio(VoiceParams.ROBOT_SEMITONES), sampleRate)
        else -> null
    }
    private val ringStep = 2.0 * PI * VoiceParams.ROBOT_RING_HZ / sampleRate
    private var ringPhase = 0.0
    private val highpass = Biquad.highpass(VoiceParams.RADIO_LOW_HZ, sampleRate)
    private val lowpass = Biquad.lowpass(VoiceParams.RADIO_HIGH_HZ, sampleRate)
    private val clipNorm = tanh(VoiceParams.RADIO_DRIVE)

    fun process(x: FloatArray, n: Int) {
        when (style) {
            VoiceStyle.OFF -> Unit
            VoiceStyle.DEEP, VoiceStyle.BRIGHT -> shifter?.process(x, n)
            VoiceStyle.ROBOT -> {
                shifter?.process(x, n)
                for (i in 0 until n) {
                    x[i] = (x[i] * sin(ringPhase)).toFloat()
                    ringPhase += ringStep
                    if (ringPhase >= 2.0 * PI) ringPhase -= 2.0 * PI
                }
            }
            VoiceStyle.RADIO -> for (i in 0 until n) {
                val band = lowpass.run(highpass.run(x[i].toDouble()))
                x[i] = (tanh(VoiceParams.RADIO_DRIVE * band) / clipNorm).toFloat()
            }
        }
    }
}

/** Offline processing of a whole recording and the WAV container it is sent in. */
object VoiceFx {
    private const val BLOCK = 1024

    /** [pcm] (16-bit mono at [sampleRate]) with [style] applied. Returns a new array; [pcm] is left as it was. */
    fun process(pcm: ShortArray, sampleRate: Int, style: VoiceStyle): ShortArray {
        val out = pcm.copyOf()
        if (style == VoiceStyle.OFF) return out
        val p = VoiceProcessor(style, sampleRate)
        val block = FloatArray(BLOCK)
        var i = 0
        while (i < out.size) {
            val n = min(BLOCK, out.size - i)
            for (k in 0 until n) block[k] = out[i + k] / 32768f
            p.process(block, n)
            for (k in 0 until n) out[i + k] = (block[k] * 32767f).roundToInt().coerceIn(-32768, 32767).toShort()
            i += n
        }
        return out
    }

    /** A 16-bit mono PCM WAV file (RIFF, little-endian) holding [pcm]. */
    fun wav(pcm: ShortArray, sampleRate: Int): ByteArray {
        val dataBytes = pcm.size * 2
        val out = ByteArray(44 + dataBytes)
        fun ascii(at: Int, s: String) { for (k in s.indices) out[at + k] = s[k].code.toByte() }
        fun le32(at: Int, v: Int) { for (k in 0 until 4) out[at + k] = (v ushr (8 * k)).toByte() }
        fun le16(at: Int, v: Int) { out[at] = v.toByte(); out[at + 1] = (v ushr 8).toByte() }
        ascii(0, "RIFF"); le32(4, 36 + dataBytes); ascii(8, "WAVE")
        ascii(12, "fmt "); le32(16, 16); le16(20, 1); le16(22, 1)
        le32(24, sampleRate); le32(28, sampleRate * 2); le16(32, 2); le16(34, 16)
        ascii(36, "data"); le32(40, dataBytes)
        var o = 44
        for (s in pcm) {
            val v = s.toInt()
            out[o] = v.toByte()
            out[o + 1] = (v ushr 8).toByte()
            o += 2
        }
        return out
    }
}
