import AVFoundation
import Foundation

/**
 * Records a voice note as raw 16 kHz mono 16-bit PCM kept in memory only (never written to a file), like Android's
 * MaskedRecorder. AVAudioEngine taps the microphone at the hardware rate; an AVAudioConverter resamples and downmixes
 * to 16 kHz mono on the audio thread. `stop()` returns the samples; the caller applies `VoiceFx` and encodes.
 */
final class PcmRecorder: @unchecked Sendable {
    /// Sample rate of every recording (as on Android).
    static let rate = 16_000
    /// 10 minutes.
    static let maxSamples = rate * 600

    enum StartError: LocalizedError {
        case unavailable
        var errorDescription: String? { "Couldn't start the microphone." }
    }

    private let engine = AVAudioEngine()
    private let lock = NSLock()
    private var chunks: [[Int16]] = []
    private var total = 0
    private var lastLevel: Float = 0
    private var reachedCap = false
    private var running = false
    private var startedAt: Date?

    /// Starts recording (the microphone permission must already be granted).
    func start() throws {
        cancel()
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker, .allowBluetooth])
        try session.setActive(true)
        let input = engine.inputNode
        let inFormat = input.outputFormat(forBus: 0)
        guard inFormat.sampleRate > 0, inFormat.channelCount > 0,
              let outFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: Double(Self.rate), channels: 1, interleaved: true),
              let converter = AVAudioConverter(from: inFormat, to: outFormat) else {
            try? session.setActive(false, options: .notifyOthersOnDeactivation)
            throw StartError.unavailable
        }
        converter.downmix = true
        lock.lock()
        chunks = []
        total = 0
        lastLevel = 0
        reachedCap = false
        lock.unlock()
        input.installTap(onBus: 0, bufferSize: 4096, format: inFormat) { [weak self] buffer, _ in
            self?.consume(buffer, converter: converter, outFormat: outFormat)
        }
        engine.prepare()
        do {
            try engine.start()
        } catch {
            input.removeTap(onBus: 0)
            try? session.setActive(false, options: .notifyOthersOnDeactivation)
            throw error
        }
        running = true
        startedAt = Date()
    }

    /// Audio thread: resample this buffer to 16 kHz mono and keep it.
    private func consume(_ buffer: AVAudioPCMBuffer, converter: AVAudioConverter, outFormat: AVAudioFormat) {
        let ratio = outFormat.sampleRate / buffer.format.sampleRate
        let capacity = AVAudioFrameCount(Double(buffer.frameLength) * ratio) + 64
        guard let out = AVAudioPCMBuffer(pcmFormat: outFormat, frameCapacity: capacity) else { return }
        var fed = false
        var error: NSError?
        let status = converter.convert(to: out, error: &error) { _, inputStatus in
            if fed {
                inputStatus.pointee = .noDataNow
                return nil
            }
            fed = true
            inputStatus.pointee = .haveData
            return buffer
        }
        guard status != .error, error == nil, out.frameLength > 0, let channels = out.int16ChannelData else { return }
        let n = Int(out.frameLength)
        let samples = Array(UnsafeBufferPointer(start: channels[0], count: n))
        var sum: Float = 0
        for s in samples {
            let f = Float(s) / 32768
            sum += f * f
        }
        let rms = (sum / Float(n)).squareRoot()
        lock.lock()
        if total + n > Self.maxSamples {
            reachedCap = true
        } else {
            chunks.append(samples)
            total += n
        }
        lastLevel = rms
        lock.unlock()
    }

    /// Seconds since `start()`.
    var elapsed: TimeInterval { startedAt.map { Date().timeIntervalSince($0) } ?? 0 }

    /// The loudness of the last buffer (RMS, 0…1).
    var level: Float { lock.lock(); defer { lock.unlock() }; return lastLevel }

    /// True once the 10-minute cap was reached (nothing more is kept).
    var isFull: Bool { lock.lock(); defer { lock.unlock() }; return reachedCap }

    /// Recording right now.
    var isRecording: Bool { running }

    /// Stops and returns the recording (16-bit mono at `rate`) and its length in ms, or nil if nothing was recorded.
    func stop() -> (pcm: [Int16], durationMs: Int)? {
        guard running else { return nil }
        finish()
        lock.lock()
        var pcm = [Int16]()
        pcm.reserveCapacity(total)
        for c in chunks { pcm.append(contentsOf: c) }
        chunks = []
        total = 0
        lock.unlock()
        if pcm.isEmpty { return nil }
        return (pcm, pcm.count * 1000 / Self.rate)
    }

    /// Stops and throws the recording away.
    func cancel() {
        if running { finish() }
        lock.lock()
        chunks = []
        total = 0
        lock.unlock()
    }

    private func finish() {
        running = false
        startedAt = nil
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }
}

/// Containers for a finished voice note.
enum VoiceNoteEncoder {
    /// The bytes to send and how to label them.
    struct Encoded {
        let data: Data
        let mime: String
        let name: String
    }

    /**
     * Real voice → AAC in an .m4a ("audio/mp4", like Android's MediaRecorder notes). A voice style → 16-bit WAV
     * ("audio/wav", byte-for-byte what Android sends: the processed samples, no codec in between). If the AAC encoder
     * isn't available, WAV is used for the real voice too. Both play on Android, the web and iPhone.
     */
    static func encode(_ pcm: [Int16], sampleRate: Int, style: VoiceStyle) -> Encoded {
        if style == .off, let m4a = aac(pcm, sampleRate: sampleRate) {
            return Encoded(data: m4a, mime: "audio/mp4", name: "voice-note.m4a")
        }
        return Encoded(data: VoiceFx.wav(pcm, sampleRate: sampleRate), mime: "audio/wav", name: "voice-note.wav")
    }

    /// AAC-LC in an MPEG-4 container. The encoder needs a file: it lives in tmp for a moment and is deleted at once.
    static func aac(_ pcm: [Int16], sampleRate: Int) -> Data? {
        guard !pcm.isEmpty else { return nil }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("hey-\(UUID().uuidString).m4a")
        defer { try? FileManager.default.removeItem(at: url) }
        guard writeAAC(pcm, sampleRate: sampleRate, to: url) else { return nil }
        guard let data = try? Data(contentsOf: url), !data.isEmpty else { return nil }
        return data
    }

    /// The AVAudioFile is closed (and the container finalised) when it goes out of scope at the end of this function.
    private static func writeAAC(_ pcm: [Int16], sampleRate: Int, to url: URL) -> Bool {
        let settings: [String: Any] = [
            AVFormatIDKey: Int(kAudioFormatMPEG4AAC),
            AVSampleRateKey: Double(sampleRate),
            AVNumberOfChannelsKey: 1,
            AVEncoderAudioQualityKey: AVAudioQuality.high.rawValue,
        ]
        do {
            let file = try AVAudioFile(forWriting: url, settings: settings, commonFormat: .pcmFormatInt16, interleaved: true)
            guard let buffer = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(pcm.count)),
                  let dst = buffer.int16ChannelData else { return false }
            buffer.frameLength = AVAudioFrameCount(pcm.count)
            pcm.withUnsafeBufferPointer { src in
                if let base = src.baseAddress { dst[0].update(from: base, count: pcm.count) }
            }
            try file.write(from: buffer)
            return true
        } catch {
            return false
        }
    }
}

/// Loudness bars for a voice-note bubble.
enum VoiceWaveform {
    /// `bars` peak-normalised RMS values (0…1) of the audio file at `url`, read in chunks. Nil if it can't be decoded.
    static func bars(url: URL, count bars: Int = 36) -> [Float]? {
        guard let file = try? AVAudioFile(forReading: url) else { return nil }
        let total = file.length
        guard total > 0 else { return nil }
        let format = file.processingFormat
        let chunk: AVAudioFrameCount = 65_536
        guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: chunk) else { return nil }
        var sums = [Double](repeating: 0, count: bars)
        var counts = [Int](repeating: 0, count: bars)
        var position: AVAudioFramePosition = 0
        while position < total {
            do { try file.read(into: buffer, frameCount: chunk) } catch { break }
            let n = Int(buffer.frameLength)
            if n == 0 { break }
            guard let ch = buffer.floatChannelData else { return nil }
            let samples = ch[0]
            for i in 0..<n {
                let bar = min(bars - 1, Int((position + AVAudioFramePosition(i)) * AVAudioFramePosition(bars) / total))
                let v = Double(samples[i])
                sums[bar] += v * v
                counts[bar] += 1
            }
            position += AVAudioFramePosition(n)
        }
        var out = (0..<bars).map { counts[$0] > 0 ? Float((sums[$0] / Double(counts[$0])).squareRoot()) : 0 }
        let peak = out.max() ?? 0
        if peak > 0 { out = out.map { max(0.06, $0 / peak) } } else { out = out.map { _ in 0.06 } }
        return out
    }
}
