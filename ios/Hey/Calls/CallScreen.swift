import AVFoundation
import SwiftUI
import WebRTC

/**
 * The one view to mount for calls (the core puts it over MainView / RootView): nothing when there's no call, the
 * full-screen call while one rings or runs, or a small pill at the top when minimised (tap to return).
 */
struct CallOverlay: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject private var calls = CallCoordinator.shared

    init() {}

    var body: some View {
        ZStack(alignment: .top) {
            if calls.call != nil {
                if calls.minimized {
                    CallPill()
                        .padding(.top, 4)
                        .transition(.move(edge: .top).combined(with: .opacity))
                } else {
                    CallScreen()
                        .transition(.move(edge: .bottom))
                }
            }
        }
        .animation(HeyMotion.medium, value: calls.minimized)
        .animation(HeyMotion.medium, value: calls.call?.id)
    }
}

/// The full-screen call: ringing (accept / decline), or the live call with video and controls.
struct CallScreen: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject private var calls = CallCoordinator.shared

    init() {}

    var body: some View {
        ZStack {
            HeyColors.stage.ignoresSafeArea()
            if let c = calls.call {
                if calls.micDenied {
                    MicDeniedView(call: c)
                } else if let e = calls.engine {
                    LiveCallView(call: c, engine: e)
                } else {
                    RingingView(call: c)
                }
            }
        }
        .statusBarHidden(false)
    }
}

// MARK: - pieces

/// "1:05" / "1:02:05" since `start`.
private func callClock(since start: Date?, now: Date) -> String {
    let s = max(0, Int(now.timeIntervalSince(start ?? now)))
    return s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, (s / 60) % 60, s % 60) : String(format: "%d:%02d", s / 60, s % 60)
}

/**
 * Night 3 (IU4): name, then the state of the call in a pill that says what is going on — a spinner while it connects
 * or reconnects, a ticking timer (fixed-width digits, so the line doesn't jitter) once connected.
 */
private struct CallIdentity: View {
    @EnvironmentObject private var model: AppModel
    let call: Call
    let status: String
    var busy = false
    var note: String? = nil

    var body: some View {
        VStack(spacing: 12) {
            AvatarImage(id: call.otherId, name: CallCoordinator.shared.displayName(call),
                        hasPhoto: call.person?.hasAvatar ?? model.contact(call.otherId)?.hasAvatar ?? false,
                        size: 120)
                .accessibilityHidden(true)
            Text(CallCoordinator.shared.displayName(call))
                .font(HeyFont.display(30, relativeTo: .title))
                .foregroundColor(.white)
                .multilineTextAlignment(.center)
                .lineLimit(2)
                .minimumScaleFactor(0.7)
            HStack(spacing: 8) {
                if busy { ProgressView().tint(HeyColors.onDarkMuted).controlSize(.small) }
                Text(status)
                    .font(HeyFont.body(17, .medium))
                    .monospacedDigit()
                    .foregroundColor(HeyColors.onDarkMuted)
            }
            .padding(.horizontal, 14)
            .frame(minHeight: 34)
            .background(Capsule().fill(Color.white.opacity(0.08)))
            .accessibilityAddTraits(.updatesFrequently)
            if let note {
                Text(note)
                    .font(HeyFont.body(15))
                    .foregroundColor(HeyColors.onDarkMuted)
                    .multilineTextAlignment(.center)
            }
        }
        .padding(.horizontal, 24)
        .accessibilityElement(children: .combine)
    }
}

/// Night 3 (pass 2): "Encrypted call", not "End-to-end encrypted" — call media is encrypted in transit (WebRTC DTLS-SRTP)
/// but not bound to Hey identity keys (docs/trust/CLAIMS-CHECK.md §6), so it must not claim what messages can.
private struct EncryptedLine: View {
    var body: some View {
        HStack(spacing: 5) {
            Image(systemName: "lock.fill").font(.system(size: 11))
            Text("Encrypted call").font(HeyFont.body(13))
        }
        .foregroundColor(HeyColors.onDarkMuted)
        .accessibilityElement(children: .combine)
    }
}

/**
 * A round call control with its word underneath. Night 3 (IU4): 64 pt (was 60), the word at 13 pt medium in white
 * (was 11 pt muted — hard to read on the dark stage), and a toggle says "On"/"Off" to VoiceOver as well as by its
 * white fill.
 */
private struct RoundControl: View {
    let icon: String
    let label: String
    var on = false
    var toggle = false
    var danger = false
    var size: CGFloat = 64
    var fill: Color? = nil
    /// VoiceOver label when it should say more than the word ("End call" under "End").
    var spoken: String? = nil
    let action: () -> Void

    var body: some View {
        Button {
            Haptics.tap()
            action()
        } label: {
            VStack(spacing: 8) {
                Image(systemName: icon)
                    .font(.system(size: size * 0.36, weight: .medium))
                    .foregroundColor(danger || fill != nil ? .white : (on ? HeyColors.ink : .white))
                    .frame(width: size, height: size)
                    .background(Circle().fill(fill ?? (danger ? HeyColors.danger : (on ? Color.white : Color.white.opacity(0.16)))))
                Text(label)
                    .font(HeyFont.body(13, .medium))
                    .foregroundColor(.white)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
            }
            .frame(minWidth: size + 8)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken ?? label)
        .accessibilityValue(toggle ? (on ? "On" : "Off") : "")
        .accessibilityAddTraits(.isButton)
    }
}

/// Why the call is missing your sound or picture, with the way to fix it (night 3, IU4).
private struct PermissionCard: View {
    @EnvironmentObject private var model: AppModel
    let icon: String
    let text: String
    var actionLabel: String? = nil

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: icon)
                .font(.system(size: 17, weight: .medium))
                .foregroundColor(.white)
                .frame(width: 24)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 8) {
                Text(text)
                    .font(HeyFont.body(15))
                    .foregroundColor(.white)
                    .fixedSize(horizontal: false, vertical: true)
                if let actionLabel {
                    Button(actionLabel) { model.openAppSettings() }
                        .font(HeyFont.body(15, .semibold))
                        .foregroundColor(HeyColors.stage)
                        .padding(.horizontal, 14)
                        .frame(minHeight: HeySpace.touch)
                        .background(Capsule().fill(Color.white))
                        .buttonStyle(PressFadeStyle())
                }
            }
            Spacer(minLength: 0)
        }
        .padding(14)
        .background(RoundedRectangle(cornerRadius: HeyRadius.lg, style: .continuous).fill(Color.white.opacity(0.12)))
        .padding(.horizontal, HeySpace.gutter)
        .accessibilityElement(children: .contain)
    }
}

/**
 * Night 3 (IU4, pass 3): the microphone isn't allowed, so no media runs. Says so in words, with the only two ways
 * out: Open Settings (which ends the call first — iOS restarts Hey after a permission change, so it can't go on) and
 * End. The coordinator ends it by itself after `micGiveUpSeconds` if neither is chosen.
 */
private struct MicDeniedView: View {
    @ObservedObject private var calls = CallCoordinator.shared
    let call: Call

    var body: some View {
        let first = firstName(calls.displayName(call))
        VStack(spacing: 0) {
            EncryptedLine().padding(.top, 16)
            Spacer()
            CallIdentity(call: call, status: "Microphone is off",
                         note: "Microphone is off. \(first) can't hear you.")
            Spacer()
            VStack(spacing: HeySpace.md) {
                Text("Allow the microphone for Hey in Settings. Opening Settings ends this call, so call \(first) again when you're back.")
                    .font(HeyFont.body(15))
                    .foregroundColor(.white)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                HeyButton("Open Settings", variant: .white, icon: "mic.fill", fullWidth: true) {
                    calls.openMicrophoneSettings()
                }
                .accessibilityHint("Ends the call and opens Settings")
            }
            .padding(.horizontal, HeySpace.xl)
            .padding(.bottom, HeySpace.xl)
            RoundControl(icon: "phone.down.fill", label: "End", danger: true, size: 72, spoken: "End call") { calls.hangUp() }
                .padding(.bottom, 28)
        }
    }
}

/// Incoming (accept / decline) or an outgoing call before media is set up.
private struct RingingView: View {
    @ObservedObject private var calls = CallCoordinator.shared
    let call: Call

    var body: some View {
        VStack {
            EncryptedLine().padding(.top, 16)
            Spacer()
            CallIdentity(call: call,
                         status: call.incoming ? (call.isVideo ? "Incoming video call" : "Incoming voice call") : "Calling…",
                         busy: !call.incoming,
                         note: call.incoming && micUndetermined
                            ? "If you answer, Hey will ask for your microphone so \(firstName(calls.displayName(call))) can hear you. Nothing is recorded."
                            : nil)
            Spacer()
            HStack(spacing: 72) {
                RoundControl(icon: "phone.down.fill", label: call.incoming ? "Decline" : "End", danger: true, size: 72,
                             spoken: call.incoming ? "Decline call" : "End call") {
                    calls.hangUp()
                }
                if call.incoming {
                    RoundControl(icon: call.isVideo ? "video.fill" : "phone.fill", label: "Accept", size: 72, fill: HeyColors.online,
                                 spoken: "Accept call") {
                        calls.accept()
                    }
                }
            }
            .padding(.bottom, 48)
        }
    }

    private var micUndetermined: Bool { AVAudioSession.sharedInstance().recordPermission == .undetermined }
}

/// The running call.
private struct LiveCallView: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject private var calls = CallCoordinator.shared
    let call: Call
    @ObservedObject var engine: CallEngine
    @State private var maskInfo = false

    private var showRemoteVideo: Bool { call.isVideo && engine.remoteVideo != nil && engine.remoteVideoLive }
    private var first: String { firstName(calls.displayName(call)) }

    var body: some View {
        ZStack {
            if showRemoteVideo {
                RTCVideoView(track: engine.remoteVideo, fill: true).ignoresSafeArea()
                    .accessibilityLabel("\(CallCoordinator.shared.displayName(call))'s video")
            }
            VStack(spacing: 0) {
                topBar
                // Ticks once a second: the timer, and the permission state (the system prompt can be answered at any time).
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    VStack(spacing: 12) {
                        if !showRemoteVideo {
                            Spacer()
                            CallIdentity(call: call, status: status(at: ctx.date), busy: busy, note: note)
                        }
                        Spacer()
                        notices
                    }
                }
                controls
            }
            if call.isVideo, engine.localVideo != nil, !engine.cameraOff {
                // Front camera: mirrored preview (natural selfie), unmirrored sent video (WebRTC sends raw frames).
                // Back camera: not mirrored in preview or sent video.
                LocalPreview(track: engine.localVideo, mirror: engine.frontCamera) { engine.switchCamera() }
            }
        }
        .sheet(isPresented: $maskInfo) { VoiceMaskInfo() }
    }

    private var topBar: some View {
        HStack(spacing: 4) {
            IconBtn("chevron.down", label: "Minimise call", tint: .white) { calls.minimized = true }
            if showRemoteVideo {
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    VStack(alignment: .leading, spacing: 1) {
                        Text(CallCoordinator.shared.displayName(call)).font(HeyFont.body(17, .semibold)).foregroundColor(.white)
                        Text(status(at: ctx.date)).font(HeyFont.body(13)).monospacedDigit().foregroundColor(.white.opacity(0.85))
                    }
                    .accessibilityElement(children: .combine)
                }
                .shadow(color: .black.opacity(0.4), radius: 4)
            }
            Spacer()
            EncryptedLine()
            IconBtn("theatermasks", label: "Voice mask", tint: .white) { maskInfo = true }
        }
        .padding(.horizontal, 4)
        .frame(height: HeySpace.barHeight)
        .background(showRemoteVideo ? LinearGradient(colors: [.black.opacity(0.45), .clear], startPoint: .top, endPoint: .bottom) : nil)
    }

    /// Muted, missing permissions: said in words above the controls, not only by a button's fill.
    @ViewBuilder private var notices: some View {
        VStack(spacing: 8) {
            if call.isVideo && cameraBlocked {
                PermissionCard(icon: "video.slash.fill",
                               text: "\(first) can't see you. Video calls need the camera: allow it in Settings › Hey, then turn the camera on.",
                               actionLabel: "Open Settings")
            } else if micStatus == .undetermined && engine.phase == .preparing {
                PermissionCard(icon: "mic.fill",
                               text: "Hey needs your microphone so \(first) can hear you. Nothing is recorded.")
            }
            if engine.muted {
                HStack(spacing: 6) {
                    Image(systemName: "mic.slash.fill").font(.system(size: 13))
                    Text("You're muted. \(first) can't hear you.").font(HeyFont.body(14, .medium))
                }
                .foregroundColor(HeyColors.stage)
                .padding(.horizontal, 14)
                .frame(minHeight: 34)
                .background(Capsule().fill(Color.white))
                .accessibilityElement(children: .combine)
            }
        }
        .padding(.bottom, 8)
    }

    private var micStatus: AVAudioSession.RecordPermission { AVAudioSession.sharedInstance().recordPermission }

    private var cameraBlocked: Bool {
        let s = AVCaptureDevice.authorizationStatus(for: .video)
        return s == .denied || s == .restricted
    }

    /// Four (video) or two (voice) controls, spread evenly so they fit a 320 pt screen; End on its own row below.
    private var controls: some View {
        VStack(spacing: 20) {
            HStack(spacing: 0) {
                control(RoundControl(icon: engine.muted ? "mic.slash.fill" : "mic.fill", label: engine.muted ? "Unmute" : "Mute",
                                     on: engine.muted, toggle: true) { calls.toggleMute() })
                control(RoundControl(icon: engine.speaker ? "speaker.wave.3.fill" : "speaker.wave.2.fill", label: "Speaker",
                                     on: engine.speaker, toggle: true) { engine.toggleSpeaker() })
                if call.isVideo {
                    control(RoundControl(icon: engine.cameraOff ? "video.slash.fill" : "video.fill",
                                         label: engine.cameraOff ? "Camera on" : "Camera off", on: engine.cameraOff) {
                        if engine.cameraOff && cameraBlocked { model.openAppSettings() } else { engine.toggleCamera() }
                    })
                    control(RoundControl(icon: "arrow.triangle.2.circlepath.camera", label: "Flip") { engine.switchCamera() }
                        .disabled(engine.cameraOff)
                        .opacity(engine.cameraOff ? 0.4 : 1))
                }
            }
            .padding(.horizontal, 12)
            RoundControl(icon: "phone.down.fill", label: "End", danger: true, size: 72, spoken: "End call") { calls.hangUp() }
        }
        .padding(.bottom, 28)
        .padding(.top, 16)
        .frame(maxWidth: .infinity)
        .background(showRemoteVideo ? LinearGradient(colors: [.clear, .black.opacity(0.5)], startPoint: .top, endPoint: .bottom) : nil)
    }

    private func control<V: View>(_ v: V) -> some View { v.frame(maxWidth: .infinity) }

    private var busy: Bool {
        switch engine.phase {
        case .connected, .ended: return false
        default: return true
        }
    }

    /// Under the status: the other side's camera on a video call.
    private var note: String? {
        if call.isVideo && engine.phase == .connected && !engine.remoteVideoLive { return "\(first)'s camera is off" }
        if engine.phase == .reconnecting { return "The connection dropped. Trying to get it back…" }
        return nil
    }

    private func status(at now: Date) -> String {
        switch engine.phase {
        case .connected: return callClock(since: engine.connectedAt, now: now)
        case .reconnecting: return "Reconnecting…"
        case .waiting: return call.status == "ringing" ? "Ringing…" : "Connecting…"
        case .ended: return "Call ended"
        default: return call.incoming ? "Connecting…" : "Calling…"
        }
    }
}

/// My camera, small and draggable; it snaps to the nearest corner. Double tap flips the camera.
private struct LocalPreview: View {
    let track: RTCVideoTrack?
    let mirror: Bool
    let flip: () -> Void
    @State private var corner = 1 // 0 top-left, 1 top-right, 2 bottom-left, 3 bottom-right
    @State private var drag: CGSize = .zero

    var body: some View {
        GeometryReader { geo in
            let w: CGFloat = 104, h: CGFloat = 150
            let inset: CGFloat = 16
            let xs = [inset + w / 2, geo.size.width - inset - w / 2]
            let ys = [HeySpace.barHeight + inset + h / 2, geo.size.height - 230 - h / 2]
            let base = CGPoint(x: xs[corner % 2], y: ys[corner / 2])
            RTCVideoView(track: track, fill: true, mirror: mirror)
                .frame(width: w, height: h)
                .clipShape(RoundedRectangle(cornerRadius: 14))
                .overlay(RoundedRectangle(cornerRadius: 14).stroke(Color.white.opacity(0.35), lineWidth: 1))
                .shadow(color: .black.opacity(0.35), radius: 8, y: 3)
                .position(x: base.x + drag.width, y: base.y + drag.height)
                .gesture(
                    DragGesture()
                        .onChanged { drag = $0.translation }
                        .onEnded { v in
                            let p = CGPoint(x: base.x + v.predictedEndTranslation.width, y: base.y + v.predictedEndTranslation.height)
                            let col = p.x < geo.size.width / 2 ? 0 : 1
                            let row = p.y < geo.size.height / 2 ? 0 : 1
                            withAnimation(HeyMotion.medium) {
                                corner = row * 2 + col
                                drag = .zero
                            }
                        }
                )
                .onTapGesture(count: 2, perform: flip)
                .accessibilityLabel("Your camera")
                .accessibilityHint("Double tap to switch camera")
        }
    }
}

/// The minimised call: a green bar at the top (like iOS's green phone bar); tap to return to the call.
/// True PiP (AVPictureInPictureController with AVSampleBufferDisplayLayer fed from WebRTC) requires the
/// com.apple.developer.avfoundation.multitasking-camera-access entitlement and careful buffer bridging;
/// noted as future work. The call audio already continues in the background via the audio session.
private struct CallPill: View {
    @ObservedObject private var calls = CallCoordinator.shared

    var body: some View {
        if let c = calls.call {
            HStack(spacing: 10) {
                Image(systemName: c.isVideo ? "video.fill" : "phone.fill").font(.system(size: 13))
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    Text(text(c, ctx.date)).font(HeyFont.body(14, .semibold)).monospacedDigit().lineLimit(1)
                }
                Text("Tap to return").font(HeyFont.body(12)).foregroundColor(.white.opacity(0.8))
                Spacer(minLength: 0)
                Button { calls.hangUp() } label: {
                    Image(systemName: "phone.down.fill")
                        .font(.system(size: 12))
                        .frame(width: 30, height: 30)
                        .background(Circle().fill(HeyColors.danger))
                }
                .accessibilityLabel("End call")
            }
            .foregroundColor(.white)
            .padding(.horizontal, 14)
            .frame(maxWidth: .infinity)
            .frame(height: 44)
            .background(HeyColors.success)
            .shadow(color: .black.opacity(0.25), radius: 8, y: 3)
            .contentShape(Rectangle())
            .onTapGesture { calls.minimized = false }
            .accessibilityElement(children: .contain)
            .accessibilityLabel("Call with \(calls.displayName(c)). Tap to return.")
        }
    }

    private func text(_ c: Call, _ now: Date) -> String {
        let name = firstName(calls.displayName(c))
        if let e = calls.engine, e.phase == .connected, let at = e.connectedAt {
            return "\(name) · \(callClock(since: at, now: now))"
        }
        if let e = calls.engine, e.phase == .reconnecting { return "\(name) · Reconnecting…" }
        if calls.micDenied { return "\(name) · Microphone is off" }
        return "\(name) · \(c.incoming && calls.engine == nil ? "Ringing" : "Connecting…")"
    }
}

/// The voice mask on calls, said honestly (5.1 §2): this WebRTC build has no capture post-processing hook on iPhone.
private struct VoiceMaskInfo: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Image(systemName: "theatermasks").foregroundColor(HeyColors.cobalt)
                Text("Voice mask").font(HeyFont.body(17, .semibold)).foregroundColor(HeyColors.ink)
            }
            Text("On iPhone, calls carry your real voice. The voice mask (\(model.voiceStyle == .off ? "off" : model.voiceStyle.label)) changes your voice notes, recorded and processed on this phone before they're encrypted.")
                .font(HeyFont.body(15))
                .foregroundColor(HeyColors.slate)
            Text("Hey for Android and the web can mask the voice on calls too.")
                .font(HeyFont.body(13))
                .foregroundColor(HeyColors.slate)
            HeyButton("OK", fullWidth: true) { dismiss() }
        }
        .padding(24)
        .presentationDetents([.height(300)])
    }
}

/// A WebRTC video track in SwiftUI (Metal renderer).
struct RTCVideoView: UIViewRepresentable {
    let track: RTCVideoTrack?
    var fill = true
    var mirror = false

    final class Coordinator {
        var track: RTCVideoTrack?
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> RTCMTLVideoView {
        let v = RTCMTLVideoView(frame: .zero)
        v.videoContentMode = fill ? .scaleAspectFill : .scaleAspectFit
        v.clipsToBounds = true
        v.backgroundColor = .black
        return v
    }

    func updateUIView(_ v: RTCMTLVideoView, context: Context) {
        v.transform = mirror ? CGAffineTransform(scaleX: -1, y: 1) : .identity
        if context.coordinator.track !== track {
            context.coordinator.track?.remove(v)
            if let track { track.add(v) }
            context.coordinator.track = track
        }
    }

    static func dismantleUIView(_ v: RTCMTLVideoView, coordinator: Coordinator) {
        coordinator.track?.remove(v)
        coordinator.track = nil
    }
}
