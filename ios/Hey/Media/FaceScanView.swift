import AVFoundation
import SwiftUI
import Vision

/**
 * The on-device presence scan, like Android's FaceScan: the front camera in a circle, the ring fills while Apple's
 * Vision face detector sees a face (3.2 s in all), then `onDone`. Nothing is stored or uploaded, and it proves only
 * that *a* face was there. 6.0: used only by the per-chat face gate when this account has no verified face yet;
 * verification itself is `FaceCheckView` (server checks).
 */
struct FaceScanPanel: View {
    @EnvironmentObject private var model: AppModel
    @StateObject private var camera = CameraController(.init(position: .front, frames: true))
    @StateObject private var watcher = FaceWatcher()
    @Environment(\.scenePhase) private var scenePhase
    var onDark: Bool = false
    let onDone: () -> Void

    @State private var progress: Double = 0

    init(onDark: Bool = false, onDone: @escaping () -> Void) {
        self.onDark = onDark
        self.onDone = onDone
    }
    @State private var faceNow = false
    @State private var done = false

    private static let steps = ["Look straight at the camera", "Hold still…", "Turn your head slightly", "Checking…"]
    private var fg: Color { onDark ? .white : HeyColors.ink }
    private var muted: Color { onDark ? HeyColors.onDarkMuted : HeyColors.slate }

    var body: some View {
        VStack(spacing: 18) {
            ZStack {
                Circle().fill(onDark ? HeyColors.navy700 : HeyColors.ground).frame(width: 220, height: 220)
                if camera.state == .running || camera.state == .starting {
                    CameraPreview(session: camera.camera.session)
                        .frame(width: 220, height: 220)
                        .clipShape(Circle())
                        .accessibilityHidden(true)
                } else {
                    Image(systemName: "faceid").font(.system(size: 72, weight: .light)).foregroundColor(muted)
                }
                Circle().stroke(onDark ? Color.white.opacity(0.18) : HeyColors.lineStrong, lineWidth: 5).frame(width: 236, height: 236)
                Circle()
                    .trim(from: 0, to: done ? 1 : progress)
                    .stroke(done ? HeyColors.ok : HeyColors.blue400, style: StrokeStyle(lineWidth: 5, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                    .frame(width: 236, height: 236)
                if done {
                    Image(systemName: "checkmark")
                        .font(.system(size: 22, weight: .bold))
                        .foregroundColor(.white)
                        .frame(width: 44, height: 44)
                        .background(Circle().fill(HeyColors.success))
                        .offset(y: 118)
                        .accessibilityLabel("Face verified")
                }
            }
            .frame(width: 250, height: 250)

            Group {
                if done {
                    Text("Face verified").foregroundColor(onDark ? HeyColors.ok : HeyColors.success)
                } else if camera.unavailable {
                    CameraBlockedNote(denied: camera.state == .denied, onDark: onDark,
                                      message: "The face check needs the front camera. Nothing is recorded or uploaded.")
                } else if camera.state != .running {
                    Text("Starting the camera…").foregroundColor(fg)
                } else {
                    VStack(spacing: 4) {
                        Text(faceNow ? Self.steps[min(Self.steps.count - 1, Int(progress * Double(Self.steps.count)))] : "Bring your face into the circle")
                            .foregroundColor(fg)
                        Text("\(Int(progress * 100))%").font(HeyFont.mono(13)).foregroundColor(muted)
                    }
                }
            }
            .font(HeyFont.body(17, .semibold))
            .multilineTextAlignment(.center)
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.updatesFrequently)
        }
        .frame(maxWidth: .infinity)
        .onAppear {
            watcher.attach(camera.camera)
            camera.start()
        }
        .onDisappear { camera.stop() }
        .onChange(of: scenePhase) { phase in
            if phase == .active { if !done && camera.state == .idle { camera.start() } } else { camera.stop() }
        }
        .task(id: camera.state) {
            guard camera.state == .running else { return }
            while !Task.isCancelled && !done {
                try? await Task.sleep(nanoseconds: 50_000_000)
                let seen = Date().timeIntervalSince(watcher.lastFaceAt) < 0.9
                faceNow = seen
                if seen { progress = min(1, progress + 50.0 / 3200.0) }
                if progress >= 1 {
                    done = true
                    UINotificationFeedbackGenerator().notificationOccurred(.success)
                    camera.stop()
                    try? await Task.sleep(nanoseconds: 900_000_000)
                    onDone()
                }
            }
        }
    }
}

/// Runs Vision face detection on camera frames (about 6 a second) and remembers when a face was last seen.
final class FaceWatcher: ObservableObject, @unchecked Sendable {
    private let lock = NSLock()
    private var _lastFaceAt = Date.distantPast
    private var lastRun = Date.distantPast

    /// When a face was last in the frame.
    var lastFaceAt: Date { lock.lock(); defer { lock.unlock() }; return _lastFaceAt }

    func attach(_ camera: CameraSession) {
        camera.onFrame = { [weak self] pb in self?.analyse(pb) }
    }

    private func analyse(_ pb: CVPixelBuffer) {
        let now = Date()
        guard now.timeIntervalSince(lastRun) >= 0.16 else { return }
        lastRun = now
        let request = VNDetectFaceRectanglesRequest()
        // Frames are already upright (portrait connection).
        let handler = VNImageRequestHandler(cvPixelBuffer: pb, orientation: .up, options: [:])
        do {
            try handler.perform([request])
        } catch {
            return
        }
        // A real face, reasonably big in the frame (not a face far away in the background).
        let found = (request.results ?? []).contains { $0.confidence >= 0.6 && $0.boundingBox.width >= 0.18 }
        if found {
            lock.lock()
            _lastFaceAt = Date()
            lock.unlock()
        }
    }
}

/// The face gate screen (someone asked for a face check before each chat with them): scan, then the chat opens.
struct FaceGateScreen: View {
    @EnvironmentObject private var model: AppModel
    let userId: String

    init(userId: String) { self.userId = userId }

    var body: some View {
        VStack(spacing: 0) {
            ScreenTopBar("Face check", onBack: { model.back() })
            ScrollView {
                VStack(spacing: 14) {
                    Text("Show your face to chat")
                        .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                        .foregroundColor(HeyColors.ink)
                        .multilineTextAlignment(.center)
                    Text("\(model.contact(userId)?.first ?? "This person") asks for a face check each time this chat is opened.")
                        .font(HeyFont.body(15))
                        .foregroundColor(HeyColors.slate)
                        .multilineTextAlignment(.center)
                        .padding(.bottom, 16)
                    if model.me?.faceVerified == true {
                        // 6.0: compared on the server with this account's encrypted face template (POST /api/verify/face/check).
                        FaceCheckView(mode: .check, onDark: false) { model.faceGatePassed(userId: userId) }
                            .frame(minHeight: 560)
                        Text("A few photos go to your Hey server for the comparison and are deleted right after.")
                            .font(HeyFont.body(13))
                            .foregroundColor(HeyColors.slate)
                            .multilineTextAlignment(.center)
                            .padding(.top, 16)
                    } else {
                        FaceScanPanel { model.faceGatePassed(userId: userId) }
                        Text("The scan runs on this phone. Nothing is recorded or uploaded. Verify your face in Settings → Verification for a stronger check.")
                            .font(HeyFont.body(13))
                            .foregroundColor(HeyColors.slate)
                            .multilineTextAlignment(.center)
                            .padding(.top, 16)
                    }
                }
                .padding(24)
            }
        }
        .background(HeyColors.surface.ignoresSafeArea())
    }
}
