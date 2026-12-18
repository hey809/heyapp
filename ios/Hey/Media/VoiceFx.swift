import Foundation

/*
 * On-device voice changer (FEATURES-5.1 §2): a line-by-line port of Android's voice/VoiceFx.kt, with the same styles
 * and EXACT parameters as Android and Hey for web (src/voice/dsp-core.js). Plain DSP, no model, no network.
 * Pure Swift (Foundation only), allocation-free in the steady state, so it can run offline on a recording and,
 * one day, inside a real-time audio callback.
 */

/// The exact parameters. Change them here, in Android's VoiceParams and in the web's dsp-core.js together.
enum VoiceParams {
    static let deepSemitones = -5.0
    static let brightSemitones = 5.0
    /// "Slight pitch flatten" under the ring modulation.
    static let robotSemitones = -1.0
    static let robotRingHz = 50.0
    static let radioLowHz = 300.0
    static let radioHighHz = 3400.0
    /// Butterworth Q for both radio filters.
    static let radioQ = 0.7071
    /// Soft clip: y = tanh(drive·x) / tanh(drive).
    static let radioDrive = 2.0
    /// Grain length of the pitch shifter.
    static let grainMs = 50.0

    /// 2^(semitones / 12).
    static func ratio(_ semitones: Double) -> Double { pow(2.0, semitones / 12.0) }
}

extension VoiceStyle {
    /// One line under the style name ("5 semitones lower"), as on Android.
    var detail: String {
        switch self {
        case .off: return "Your real voice"
        case .deep: return "5 semitones lower"
        case .bright: return "5 semitones higher"
        case .robot: return "Metallic, slightly flattened"
        case .radio: return "Thin, like a walkie-talkie"
        }
    }
}

/// Largest power of two ≤ `v` (Java's Integer.highestOneBit), for v ≥ 1.
@inline(__always) private func highestOneBit(_ v: Int) -> Int {
    guard v > 0 else { return 0 }
    return 1 << (Int.bitWidth - 1 - v.leadingZeroBitCount)
}

/**
 * Real-time pitch shifter: a delay line read by two taps whose delay sweeps across one grain, cross-faded with sin²
 * windows that always sum to 1. The read position moves at `ratio` samples per input sample, so the pitch changes and
 * the length doesn't.
 */
final class PitchShifter {
    private let window: Int
    private let mask: Int
    private var line: [Float]
    private var write = 0
    private var phase = 0.0
    private let step: Double

    init(ratio: Double, sampleRate: Int, grainMs: Double = VoiceParams.grainMs) {
        // Kotlin roundToInt (half up) == floor(x + 0.5) for these positive values.
        let w = max(64, Int((Double(sampleRate) * grainMs / 1000.0 + 0.5).rounded(.down)))
        window = w
        let size = highestOneBit(w + 4) << 1
        mask = size - 1
        line = [Float](repeating: 0, count: size)
        step = (1.0 - ratio) / Double(w)
    }

    /// Processes `n` samples of `x` in place.
    func process(_ x: UnsafeMutablePointer<Float>, _ n: Int) {
        line.withUnsafeMutableBufferPointer { buf in
            guard let l = buf.baseAddress else { return }
            for i in 0..<n {
                l[write] = x[i]
                let p1 = phase
                var p2 = phase + 0.5
                if p2 >= 1.0 { p2 -= 1.0 }
                x[i] = Float(tap(l, p1) * fade(p1) + tap(l, p2) * fade(p2))
                phase += step
                if phase >= 1.0 { phase -= 1.0 } else if phase < 0.0 { phase += 1.0 }
                write = (write + 1) & mask
            }
        }
    }

    @inline(__always) private func fade(_ p: Double) -> Double {
        let s = sin(Double.pi * p)
        return s * s
    }

    /// The delayed sample at grain position `p` (delay 1 … window+1 samples), linearly interpolated.
    @inline(__always) private func tap(_ l: UnsafeMutablePointer<Float>, _ p: Double) -> Double {
        let pos = Double(write) - (1.0 + p * Double(window))
        let fl = pos.rounded(.down)
        let base = Int(fl)
        let frac = pos - fl
        let a = l[base & mask]
        let b = l[(base + 1) & mask]
        return Double(a) + Double(b - a) * frac
    }
}

/// RBJ biquad (Audio EQ Cookbook), direct form I.
final class Biquad {
    private let b0: Double, b1: Double, b2: Double, a1: Double, a2: Double
    private var x1 = 0.0, x2 = 0.0, y1 = 0.0, y2 = 0.0

    private init(b0: Double, b1: Double, b2: Double, a1: Double, a2: Double) {
        self.b0 = b0; self.b1 = b1; self.b2 = b2; self.a1 = a1; self.a2 = a2
    }

    @inline(__always) func run(_ x: Double) -> Double {
        let y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1; x1 = x
        y2 = y1; y1 = y
        return y
    }

    private static func make(highpass: Bool, hz: Double, sampleRate: Int, q: Double) -> Biquad {
        let f = min(hz, Double(sampleRate) * 0.45)
        let w0 = 2.0 * Double.pi * f / Double(sampleRate)
        let c = cos(w0)
        let alpha = sin(w0) / (2.0 * q)
        let a0 = 1.0 + alpha
        let b0: Double
        let b1: Double
        if highpass {
            b0 = (1.0 + c) / 2.0
            b1 = -(1.0 + c)
        } else {
            b0 = (1.0 - c) / 2.0
            b1 = 1.0 - c
        }
        return Biquad(b0: b0 / a0, b1: b1 / a0, b2: b0 / a0, a1: (-2.0 * c) / a0, a2: (1.0 - alpha) / a0)
    }

    static func lowpass(_ hz: Double, sampleRate: Int, q: Double = VoiceParams.radioQ) -> Biquad {
        make(highpass: false, hz: hz, sampleRate: sampleRate, q: q)
    }

    static func highpass(_ hz: Double, sampleRate: Int, q: Double = VoiceParams.radioQ) -> Biquad {
        make(highpass: true, hz: hz, sampleRate: sampleRate, q: q)
    }
}

/// One style applied to a stream of mono samples in -1…1, in place, block by block (state carries over between blocks).
final class VoiceProcessor {
    let style: VoiceStyle
    let sampleRate: Int
    private let shifter: PitchShifter?
    private let ringStep: Double
    private var ringPhase = 0.0
    private let highpass: Biquad
    private let lowpass: Biquad
    private let clipNorm = tanh(VoiceParams.radioDrive)

    init(style: VoiceStyle, sampleRate: Int) {
        self.style = style
        self.sampleRate = sampleRate
        switch style {
        case .deep: shifter = PitchShifter(ratio: VoiceParams.ratio(VoiceParams.deepSemitones), sampleRate: sampleRate)
        case .bright: shifter = PitchShifter(ratio: VoiceParams.ratio(VoiceParams.brightSemitones), sampleRate: sampleRate)
        case .robot: shifter = PitchShifter(ratio: VoiceParams.ratio(VoiceParams.robotSemitones), sampleRate: sampleRate)
        case .off, .radio: shifter = nil
        }
        ringStep = 2.0 * Double.pi * VoiceParams.robotRingHz / Double(sampleRate)
        highpass = Biquad.highpass(VoiceParams.radioLowHz, sampleRate: sampleRate)
        lowpass = Biquad.lowpass(VoiceParams.radioHighHz, sampleRate: sampleRate)
    }

    /// Processes `n` samples of `x` in place.
    func process(_ x: UnsafeMutablePointer<Float>, _ n: Int) {
        switch style {
        case .off:
            return
        case .deep, .bright:
            shifter?.process(x, n)
        case .robot:
            shifter?.process(x, n)
            for i in 0..<n {
                x[i] = Float(Double(x[i]) * sin(ringPhase))
                ringPhase += ringStep
                if ringPhase >= 2.0 * Double.pi { ringPhase -= 2.0 * Double.pi }
            }
        case .radio:
            for i in 0..<n {
                let band = lowpass.run(highpass.run(Double(x[i])))
                x[i] = Float(tanh(VoiceParams.radioDrive * band) / clipNorm)
            }
        }
    }
}

/// Offline processing of a whole recording and the WAV container a styled note is sent in (as on Android).
enum VoiceFx {
    private static let block = 1024

    /// `pcm` (16-bit mono at `sampleRate`) with `style` applied. Returns a new array; `pcm` is left as it was.
    static func process(_ pcm: [Int16], sampleRate: Int, style: VoiceStyle) -> [Int16] {
        var out = pcm
        if style == .off || out.isEmpty { return out }
        let p = VoiceProcessor(style: style, sampleRate: sampleRate)
        var buf = [Float](repeating: 0, count: block)
        out.withUnsafeMutableBufferPointer { o in
            buf.withUnsafeMutableBufferPointer { b in
                guard let bp = b.baseAddress else { return }
                var i = 0
                while i < o.count {
                    let n = min(block, o.count - i)
                    for k in 0..<n { bp[k] = Float(o[i + k]) / 32768 }
                    p.process(bp, n)
                    for k in 0..<n {
                        // Kotlin: (x * 32767f).roundToInt().coerceIn(-32768, 32767) — roundToInt is floor(x + 0.5).
                        let v = (bp[k] * 32767 + 0.5).rounded(.down)
                        o[i + k] = Int16(max(-32768, min(32767, v)))
                    }
                    i += n
                }
            }
        }
        return out
    }

    /// A 16-bit mono PCM WAV file (RIFF, little-endian) holding `pcm`.
    static func wav(_ pcm: [Int16], sampleRate: Int) -> Data {
        let dataBytes = pcm.count * 2
        var out = Data(capacity: 44 + dataBytes)
        func ascii(_ s: String) { out.append(contentsOf: Array(s.utf8)) }
        func le32(_ v: Int) { var x = UInt32(truncatingIfNeeded: v).littleEndian; withUnsafeBytes(of: &x) { out.append(contentsOf: $0) } }
        func le16(_ v: Int) { var x = UInt16(truncatingIfNeeded: v).littleEndian; withUnsafeBytes(of: &x) { out.append(contentsOf: $0) } }
        ascii("RIFF"); le32(36 + dataBytes); ascii("WAVE")
        ascii("fmt "); le32(16); le16(1); le16(1)
        le32(sampleRate); le32(sampleRate * 2); le16(2); le16(16)
        ascii("data"); le32(dataBytes)
        var bytes = [UInt8](repeating: 0, count: dataBytes)
        for (i, s) in pcm.enumerated() {
            let u = UInt16(bitPattern: s)
            bytes[2 * i] = UInt8(u & 0xFF)
            bytes[2 * i + 1] = UInt8(u >> 8)
        }
        out.append(contentsOf: bytes)
        return out
    }
}
