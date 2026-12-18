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
                if let e = calls.engine {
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

private struct CallIdentity: View {
    @EnvironmentObject private var model: AppModel
    let call: Call
    let status: String
    var big = true

    var body: some View {
        VStack(spacing: 10) {
            AvatarImage(id: call.otherId, name: CallCoordinator.shared.displayName(call),
                        hasPhoto: call.person?.hasAvatar ?? model.contact(call.otherId)?.hasAvatar ?? false,
                        size: big ? 112 : 64)
            Text(CallCoordinator.shared.displayName(call))
                .font(HeyFont.display(big ? 28 : 20, relativeTo: .title))
                .foregroundColor(.white)
                .multilineTextAlignment(.center)
            Text(status)
                .font(HeyFont.body(15))
                .foregroundColor(HeyColors.onDarkMuted)
                .accessibilityAddTraits(.updatesFrequently)
        }
        .accessibilityElement(children: .combine)
    }
}

private struct EncryptedLine: View {
    var body: some View {
        HStack(spacing: 5) {
            Image(systemName: "lock.fill").font(.system(size: 10))
            Text("End-to-end encrypted").font(HeyFont.body(12))
        }
        .foregroundColor(HeyColors.onDarkMuted)
    }
}

private struct RoundControl: View {
    let icon: String
    let label: String
    var on = false
    var danger = false
    var size: CGFloat = 60
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(spacing: 6) {
                Image(systemName: icon)
                    .font(.system(size: size * 0.38, weight: .medium))
                    .foregroundColor(danger ? .white : (on ? HeyColors.ink : .white))
                    .frame(width: size, height: size)
                    .background(Circle().fill(danger ? HeyColors.danger : (on ? Color.white : Color.white.opacity(0.16))))
                Text(label).font(HeyFont.body(11)).foregroundColor(HeyColors.onDarkMuted).lineLimit(1)
            }
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel(label)
        .accessibilityAddTraits(on ? .isSelected : [])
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
            CallIdentity(call: call, status: call.incoming
                         ? (call.isVideo ? "Incoming video call" : "Incoming voice call")
                         : "Calling…")
            Spacer()
            HStack(spacing: 72) {
                RoundControl(icon: "phone.down.fill", label: call.incoming ? "Decline" : "End", danger: true, size: 70) { calls.hangUp() }
                if call.incoming {
                    Button { calls.accept() } label: {
                        VStack(spacing: 6) {
                            Image(systemName: call.isVideo ? "video.fill" : "phone.fill")
                                .font(.system(size: 26))
                                .foregroundColor(.white)
                                .frame(width: 70, height: 70)
                                .background(Circle().fill(HeyColors.online))
                            Text("Accept").font(HeyFont.body(11)).foregroundColor(HeyColors.onDarkMuted)
                        }
                    }
                    .buttonStyle(PressFadeStyle())
                    .accessibilityLabel("Accept call")
                }
            }
            .padding(.bottom, 48)
        }
    }
}

/// The running call.
private struct LiveCallView: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject private var calls = CallCoordinator.shared
    let call: Call
    @ObservedObject var engine: CallEngine
    @State private var maskInfo = false

    private var showRemoteVideo: Bool { call.isVideo && engine.remoteVideo != nil && engine.remoteVideoLive }

    var body: some View {
        ZStack {
            if showRemoteVideo {
                RTCVideoView(track: engine.remoteVideo, fill: true).ignoresSafeArea()
                    .accessibilityLabel("\(CallCoordinator.shared.displayName(call))'s video")
            }
            VStack(spacing: 0) {
                topBar
                Spacer()
                if !showRemoteVideo {
                    TimelineView(.periodic(from: .now, by: 1)) { ctx in
                        CallIdentity(call: call, status: status(at: ctx.date))
                    }
                    Spacer()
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
                        Text(status(at: ctx.date)).font(HeyFont.body(12)).foregroundColor(HeyColors.onDarkMuted)
                    }
                }
                .shadow(color: .black.opacity(0.4), radius: 4)
            }
            Spacer()
            EncryptedLine().padding(.trailing, 12)
        }
        .padding(.horizontal, 4)
        .frame(height: HeySpace.barHeight)
        .background(showRemoteVideo ? LinearGradient(colors: [.black.opacity(0.45), .clear], startPoint: .top, endPoint: .bottom) : nil)
    }

    private var controls: some View {
        VStack(spacing: 18) {
            HStack(spacing: 18) {
                RoundControl(icon: engine.muted ? "mic.slash.fill" : "mic.fill", label: engine.muted ? "Unmute" : "Mute", on: engine.muted) {
                    calls.toggleMute()
                }
                RoundControl(icon: "speaker.wave.2.fill", label: "Speaker", on: engine.speaker) { engine.toggleSpeaker() }
                if call.isVideo {
                    RoundControl(icon: engine.cameraOff ? "video.slash.fill" : "video.fill", label: engine.cameraOff ? "Camera on" : "Camera off",
                                 on: engine.cameraOff) { engine.toggleCamera() }
                    RoundControl(icon: "arrow.triangle.2.circlepath.camera", label: "Flip") { engine.switchCamera() }
                }
                RoundControl(icon: "theatermasks", label: "Voice") { maskInfo = true }
            }
            RoundControl(icon: "phone.down.fill", label: "End", danger: true, size: 70) { calls.hangUp() }
        }
        .padding(.bottom, 32)
        .padding(.top, 16)
        .frame(maxWidth: .infinity)
        .background(showRemoteVideo ? LinearGradient(colors: [.clear, .black.opacity(0.5)], startPoint: .top, endPoint: .bottom) : nil)
    }

    private func status(at now: Date) -> String {
        switch engine.phase {
        case .connected:
            let s = Int(now.timeIntervalSince(engine.connectedAt ?? now))
            return s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, (s / 60) % 60, s % 60) : String(format: "%d:%02d", s / 60, s % 60)
        case .reconnecting: return "Reconnecting…"
        case .waiting: return call.status == "ringing" ? "Ringing…" : "Connecting…"
        case .ended: return "Call ended"
        default: return "Connecting…"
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
                    Text(text(c, ctx.date)).font(HeyFont.body(14, .semibold)).lineLimit(1)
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
            let s = Int(now.timeIntervalSince(at))
            return "\(name) · \(s / 60):\(String(format: "%02d", s % 60))"
        }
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
