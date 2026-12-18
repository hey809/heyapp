import AVFoundation
import SwiftUI

/// One voice note plays at a time, app-wide.
@MainActor
final class VoicePlayback: ObservableObject {
    static let shared = VoicePlayback()

    /// The note playing or paused (`MediaItem.key`), or nil.
    @Published private(set) var current: String?
    @Published private(set) var playing = false
    /// 0…1 of the current note.
    @Published private(set) var progress: Double = 0
    private var player: AVAudioPlayer?
    private var ticker: Task<Void, Never>?

    /// Plays (or resumes) the file at `url` for note `key`. Throws when the format can't be decoded on iPhone.
    func toggle(key: String, url: URL) throws {
        if current == key, let p = player {
            if p.isPlaying { pause() } else { resume() }
            return
        }
        stop()
        let p = try AVAudioPlayer(contentsOf: url)
        if !CallCoordinator.shared.inCall {
            try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio, options: [])
            try? AVAudioSession.sharedInstance().setActive(true)
        }
        guard p.prepareToPlay(), p.play() else { throw ApiError("This voice note can't be played on iPhone.") }
        player = p
        current = key
        playing = true
        progress = 0
        startTicker()
    }

    private func pause() {
        player?.pause()
        playing = false
    }

    private func resume() {
        if player?.play() == true { playing = true; startTicker() }
    }

    /// Stops whatever plays.
    func stop() {
        ticker?.cancel()
        ticker = nil
        player?.stop()
        player = nil
        current = nil
        playing = false
        progress = 0
        if !CallCoordinator.shared.inCall {
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
    }

    /// Jumps to `fraction` of the current note.
    func seek(_ fraction: Double) {
        guard let p = player else { return }
        p.currentTime = max(0, min(1, fraction)) * p.duration
        progress = fraction
    }

    private func startTicker() {
        ticker?.cancel()
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 50_000_000)
                guard let self, let p = self.player else { return }
                if p.duration > 0 { self.progress = p.currentTime / p.duration }
                if !p.isPlaying {
                    if self.playing { self.stop() } // reached the end
                    return
                }
            }
        }
    }
}

/// Waveforms by attachment id (decoding a note once per run is enough).
@MainActor
private enum WaveformCache {
    static var bars: [String: [Float]] = [:]
}

/**
 * A voice note in a chat bubble: play / pause, waveform with progress (tap or drag to seek), duration, and the
 * voice style it was recorded with ("Deep" + mask icon) from the sealed message (5.1 §2).
 *
 * Web notes recorded as WebM/Opus can't be decoded by iOS (AVFoundation has no WebM demuxer, and no vetted Swift
 * package decodes WebM/Opus): the bubble says so instead of failing silently.
 */
struct VoiceNoteBubble: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject private var playback = VoicePlayback.shared
    let item: MediaItem

    @State private var url: URL?
    @State private var bars: [Float]?
    @State private var loading = false
    @State private var problem: String?

    init(message: Message) {
        item = .direct(message)
    }

    init(message: GroupMessage) {
        item = .group(message)
    }

    private var plain: Plain? { model.openedOf(item)?.plain }
    private var isCurrent: Bool { playback.current == item.key }
    private var fg: Color { model.isMine(item) ? .white : HeyColors.ink }
    private var dim: Color { model.isMine(item) ? HeyColors.onDarkMuted : HeyColors.slate }
    private var style: VoiceStyle? { plain?.voice.flatMap { VoiceStyle(rawValue: $0) }.flatMap { $0 == .off ? nil : $0 } }

    private var webOnly: Bool {
        let mime = (plain?.mime ?? "").lowercased()
        let name = (plain?.name ?? "").lowercased()
        return mime.hasPrefix("audio/webm") || name.hasSuffix(".webm")
    }

    var body: some View {
        if item.deleted || item.attachmentId == nil {
            Text("Voice note no longer available").font(HeyFont.body(14)).foregroundColor(dim)
        } else if webOnly {
            HStack(spacing: 10) {
                Image(systemName: "waveform.slash").foregroundColor(dim)
                Text("Voice note recorded on the web — open it on the web or Android.")
                    .font(HeyFont.body(14))
                    .foregroundColor(fg)
            }
            .frame(maxWidth: 260, alignment: .leading)
        } else {
            player
        }
    }

    private var player: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 10) {
                Button(action: toggle) {
                    Group {
                        if loading { ProgressView().tint(fg) } else {
                            Image(systemName: isCurrent && playback.playing ? "pause.fill" : "play.fill")
                                .font(.system(size: 17))
                        }
                    }
                    .foregroundColor(model.isMine(item) ? HeyColors.ink : .white)
                    .frame(width: 40, height: 40)
                    .background(Circle().fill(model.isMine(item) ? Color.white : HeyColors.ink))
                }
                .buttonStyle(PressFadeStyle())
                .frame(width: 44, height: 44)
                .accessibilityLabel(isCurrent && playback.playing ? "Pause voice note" : "Play voice note")

                WaveformView(bars: bars ?? Self.placeholder(item.key), progress: isCurrent ? playback.progress : 0,
                             played: model.isMine(item) ? .white : HeyColors.cobalt,
                             rest: model.isMine(item) ? Color.white.opacity(0.35) : HeyColors.lineStrong) { f in
                    if isCurrent { playback.seek(f) }
                }
                .frame(width: 150, height: 30)
            }
            HStack(spacing: 6) {
                Text(HeyTime.durationText(ms: item.durationMs > 0 ? item.durationMs : Int(plain?.durationMs ?? 0)))
                    .font(HeyFont.body(12))
                    .foregroundColor(dim)
                if let style {
                    Image(systemName: "theatermasks").font(.system(size: 11)).foregroundColor(dim)
                    Text(style.label).font(HeyFont.body(12, .medium)).foregroundColor(dim)
                        .accessibilityLabel("Voice changed: \(style.label)")
                }
            }
            .padding(.leading, 54)
            if let problem {
                Text(problem).font(HeyFont.body(12)).foregroundColor(model.isMine(item) ? HeyColors.alert : HeyColors.danger)
            }
        }
    }

    private func toggle() {
        problem = nil
        if let url {
            play(url)
            return
        }
        loading = true
        Task {
            defer { loading = false }
            do {
                let u = try await model.download(item)
                url = u
                play(u)
                let key = item.key
                if let cached = WaveformCache.bars[key] { bars = cached } else {
                    let b = await Task.detached(priority: .utility) { VoiceWaveform.bars(url: u) }.value
                    if let b { WaveformCache.bars[key] = b; bars = b }
                }
            } catch {
                problem = (error as? ApiError)?.message ?? "Couldn't load this voice note."
            }
        }
    }

    private func play(_ u: URL) {
        do {
            try playback.toggle(key: item.key, url: u)
        } catch {
            problem = "This voice note's format can't be played on iPhone."
        }
    }

    /// A stable pseudo-waveform until the real one is decoded.
    private static func placeholder(_ key: String) -> [Float] {
        var h: UInt64 = 1469598103934665603
        for b in key.utf8 { h = (h ^ UInt64(b)) &* 1099511628211 }
        return (0..<36).map { i in
            h = h &* 6364136223846793005 &+ 1442695040888963407
            return 0.25 + Float((h >> 33) % 1000) / 1000 * 0.6 * (i % 7 == 0 ? 0.5 : 1)
        }
    }
}

/// Waveform bars with progress; tap or drag reports the position (0…1).
struct WaveformView: View {
    let bars: [Float]
    let progress: Double
    let played: Color
    let rest: Color
    let onSeek: (Double) -> Void

    var body: some View {
        GeometryReader { geo in
            let n = max(1, bars.count)
            let w = geo.size.width / CGFloat(n)
            HStack(spacing: 0) {
                ForEach(0..<n, id: \.self) { i in
                    Capsule()
                        .fill(Double(i) / Double(n) < progress ? played : rest)
                        .frame(width: max(1.5, w * 0.55), height: max(3, CGFloat(bars[i]) * geo.size.height))
                        .frame(width: w, height: geo.size.height)
                }
            }
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0).onEnded { v in
                onSeek(Double(max(0, min(1, v.location.x / max(1, geo.size.width)))))
            })
        }
        .accessibilityHidden(true)
    }
}
