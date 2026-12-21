import AVFoundation
import SwiftUI

/// The recording state behind `VoiceRecorderBar`.
@MainActor
final class VoiceRecorderModel: ObservableObject {
    enum Phase: Equatable { case idle, recording, processing, failed(String) }

    @Published private(set) var phase: Phase = .idle
    @Published private(set) var elapsed: TimeInterval = 0
    @Published private(set) var levels: [Float] = []
    @Published private(set) var full = false
    let recorder = PcmRecorder()
    private var ticker: Task<Void, Never>?
    private var interruption: NSObjectProtocol?

    /// Asks for the microphone, then records.
    func start(model: AppModel) async {
        guard phase == .idle else { return }
        if CallCoordinator.shared.inCall {
            phase = .failed("You can't record a voice note during a call.")
            return
        }
        guard await model.microphoneAllowed() else {
            phase = .failed("Allow the microphone in Settings to record voice notes.")
            return
        }
        do {
            try recorder.start()
        } catch {
            phase = .failed("Couldn't start the microphone.")
            return
        }
        phase = .recording
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        interruption = NotificationCenter.default.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.phase == .recording else { return }
                self.recorder.cancel()
                self.phase = .failed("Recording stopped by another sound or call.")
            }
        }
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 100_000_000)
                guard let self, self.phase == .recording else { return }
                self.elapsed = self.recorder.elapsed
                var l = self.levels
                l.append(min(1, self.recorder.level * 6))
                if l.count > 48 { l.removeFirst(l.count - 48) }
                self.levels = l
                if self.recorder.isFull { self.full = true }
            }
        }
    }

    /// Stops, applies the voice style (off the main thread), encodes and sends. False when it was too short.
    func finish(model: AppModel, chat: ChatRef, style: VoiceStyle) async -> Bool {
        guard phase == .recording else { return false }
        cleanup()
        guard let rec = recorder.stop(), rec.durationMs >= 700 else {
            phase = .idle
            model.showToast("Hold on a little longer to record a voice note.")
            return false
        }
        phase = .processing
        let rate = PcmRecorder.rate
        let encoded = await Task.detached(priority: .userInitiated) { () -> VoiceNoteEncoder.Encoded in
            // 5.1 §2: the style is applied BEFORE encryption; the original samples never leave this function.
            let processed = VoiceFx.process(rec.pcm, sampleRate: rate, style: style)
            return VoiceNoteEncoder.encode(processed, sampleRate: rate, style: style)
        }.value
        model.sendVoiceNote(encoded.data, mime: encoded.mime, name: encoded.name, durationMs: rec.durationMs, style: style, to: chat)
        phase = .idle
        return true
    }

    /// Throws the recording away.
    func cancel() {
        cleanup()
        recorder.cancel()
        phase = .idle
    }

    private func cleanup() {
        ticker?.cancel()
        ticker = nil
        if let i = interruption { NotificationCenter.default.removeObserver(i) }
        interruption = nil
    }

    deinit {
        recorder.cancel() // the ticker holds `self` weakly and stops by itself
    }
}

/**
 * The composer while a voice note is recorded: starts recording when it appears, shows time and level, lets the person
 * pick a voice style for this note (default from Settings → Privacy → Voice mask), then Send or Delete. `onClose` is
 * called when the bar should go away (sent, deleted or failed).
 */
struct VoiceRecorderBar: View {
    @EnvironmentObject private var model: AppModel
    @StateObject private var rec = VoiceRecorderModel()
    let chat: ChatRef
    var onClose: (() -> Void)? = nil
    @State private var style: VoiceStyle?

    init(chat: ChatRef, onClose: (() -> Void)? = nil) {
        self.chat = chat
        self.onClose = onClose
    }

    private var current: VoiceStyle { style ?? model.voiceStyle }

    var body: some View {
        HStack(spacing: 10) {
            IconBtn("trash", label: "Delete recording", tint: HeyColors.danger) {
                rec.cancel()
                onClose?()
            }
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                    // Night 3: the dot and the time are one VoiceOver stop ("Recording, 0:12") instead of a silent dot.
                    HStack(spacing: 8) {
                        Circle().fill(HeyColors.danger).frame(width: 8, height: 8)
                            .opacity(rec.phase == .recording ? 1 : 0.3)
                        Text(timeText)
                            .font(HeyFont.mono(14))
                            .foregroundColor(HeyColors.ink)
                    }
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(rec.phase == .recording ? "Recording, \(timeText)" : timeText)
                    if rec.full { Text("10 min limit").font(HeyFont.body(12)).foregroundColor(HeyColors.slate) }
                    Spacer(minLength: 0)
                    styleMenu
                }
                LevelBars(levels: rec.levels)
                    .frame(height: 22)
            }
            Button(action: send) {
                Group {
                    if rec.phase == .processing {
                        ProgressView().tint(.white)
                    } else {
                        Image(systemName: "arrow.up").font(.system(size: 18, weight: .semibold))
                    }
                }
                .foregroundColor(.white)
                // Night 3: 48 pt, the size of the mic it replaces — the thumb finds Send where the mic was.
                .frame(width: 48, height: 48)
                .background(Circle().fill(HeyColors.ink))
            }
            .buttonStyle(PressFadeStyle())
            .disabled(rec.phase != .recording)
            .accessibilityLabel("Send voice note")
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
        .background(HeyColors.surface)
        .task { await rec.start(model: model) }
        .onChange(of: rec.phase) { phase in
            if case .failed(let why) = phase {
                model.showToast(why)
                onClose?()
            }
        }
        .onDisappear { if rec.phase == .recording { rec.cancel() } }
    }

    private var timeText: String {
        let s = Int(rec.elapsed)
        return String(format: "%d:%02d", s / 60, s % 60)
    }

    private var styleMenu: some View {
        Menu {
            ForEach(VoiceStyle.allCases) { s in
                Button {
                    style = s
                } label: {
                    if s == current { Label("\(s.label) — \(s.detail)", systemImage: "checkmark") } else { Text("\(s.label) — \(s.detail)") }
                }
            }
        } label: {
            HStack(spacing: 4) {
                Image(systemName: current == .off ? "waveform" : "theatermasks")
                Text(current == .off ? "Real voice" : current.label)
            }
            .font(HeyFont.body(12, .semibold))
            .foregroundColor(current == .off ? HeyColors.slate : HeyColors.cobalt)
            .padding(.horizontal, 8)
            .frame(height: 26)
            .background(Capsule().fill(current == .off ? HeyColors.ground : HeyColors.cobaltSoft))
            // Night 3: the pill stays 26 pt and takes 26 pt in the bar; its touch area is 44 pt.
            .frame(minHeight: HeySpace.touch)
            .contentShape(Rectangle())
            .padding(.vertical, -9)
        }
        .accessibilityLabel("Voice style: \(current.label)")
    }

    private func send() {
        let s = current
        Task {
            if await rec.finish(model: model, chat: chat, style: s) { onClose?() } else if rec.phase == .idle { onClose?() }
        }
    }
}

/// Live input level, newest on the right.
struct LevelBars: View {
    let levels: [Float]

    var body: some View {
        GeometryReader { geo in
            let count = 48
            let w = geo.size.width / CGFloat(count)
            HStack(alignment: .center, spacing: 0) {
                ForEach(0..<count, id: \.self) { i in
                    let idx = levels.count - count + i
                    let v = idx >= 0 ? CGFloat(levels[idx]) : 0
                    Capsule()
                        .fill(HeyColors.cobalt.opacity(idx >= 0 ? 0.9 : 0.15))
                        .frame(width: max(1.5, w * 0.55), height: max(2, v * geo.size.height))
                        .frame(width: w, height: geo.size.height)
                }
            }
        }
        .accessibilityHidden(true)
    }
}
