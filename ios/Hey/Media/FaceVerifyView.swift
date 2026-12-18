import AVFoundation
import SwiftUI

// The 6.0 face check (prod/VERIFY-CONTRACT.md): consent → the server's live challenge with the front camera → upload
// → the server's answer. Used by the onboarding face step, Settings → Verification and the per-chat face gate (mode
// `.check`: compared with the stored template, nothing new is enrolled).

// MARK: - words shared with Settings

enum VerifyCopy {
    /// The consent sheet's points (what is collected, what happens to it).
    static let consentPoints: [(icon: String, title: String, text: String)] = [
        ("camera", "What we collect",
         "A few short photos of your face from the front camera while you follow the prompts, and later photos of your ID."),
        ("trash", "Photos are deleted after the check",
         "Your Hey server checks them right away and then deletes them. If an ID needs a person to look at it, it is kept encrypted for at most 7 days."),
        ("lock.shield", "An encrypted face template is kept",
         "A set of numbers describing your face — not a photo — is stored encrypted, so Hey can re-check it's you later (for example on a new phone)."),
        ("person.crop.circle.badge.xmark", "Deleted with your account",
         "The template, the name on your ID and the result are deleted when you delete your account. Hey never stores your ID number."),
    ]

    /// Settings → Verification: what is stored.
    static let stored: [(String, String)] = [
        ("Kept", "Your face template (numbers, encrypted), the name and type of ID that was read, its country and expiry, the results and when they happened."),
        ("Not kept", "Your face photos and ID photos — they're deleted right after the check. Your ID number, Aadhaar number and full date of birth are never stored."),
        ("Under review", "If a person has to look at your ID, the photos are kept encrypted for at most 7 days, then deleted automatically."),
        ("Deleting", "Everything here is deleted when you delete your account (Settings → Delete account)."),
        ("Who sees it", "Other people only see the verified badge — never your photos, template or ID details."),
    ]
}

/// "Try again in about 3 hours" for a 429's Retry-After.
func retryWaitText(_ seconds: TimeInterval?) -> String? {
    guard let s = seconds, s > 0 else { return nil }
    if s < 90 { return "You can try again in a minute." }
    if s < 3600 { return "You can try again in about \(Int((s / 60).rounded())) minutes." }
    let h = Int((s / 3600).rounded())
    return h <= 1 ? "You can try again in about an hour." : "You can try again in about \(h) hours."
}

// MARK: - consent

/// Biometric consent before the first upload: what's collected and what happens to it. "I agree" / "Not now".
struct VerifyConsentSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    let onAgreed: () -> Void
    @State private var busy = false
    @State private var error: String?

    init(onAgreed: @escaping () -> Void) { self.onAgreed = onAgreed }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    Text("Before your face check")
                        .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                        .foregroundColor(HeyColors.ink)
                        .accessibilityAddTraits(.isHeader)
                    Text("Verification is optional. It gives your profile the verified badge, so people know it's really you.")
                        .font(HeyFont.body(15))
                        .foregroundColor(HeyColors.slate)
                        .fixedSize(horizontal: false, vertical: true)
                    ForEach(VerifyCopy.consentPoints.indices, id: \.self) { i in
                        let p = VerifyCopy.consentPoints[i]
                        HStack(alignment: .top, spacing: 14) {
                            Image(systemName: p.icon)
                                .font(.system(size: 18))
                                .foregroundColor(HeyColors.cobalt)
                                .frame(width: 28)
                            VStack(alignment: .leading, spacing: 4) {
                                Text(p.title).font(HeyFont.body(16, .semibold)).foregroundColor(HeyColors.ink)
                                Text(p.text).font(HeyFont.body(14)).foregroundColor(HeyColors.slate)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .accessibilityElement(children: .combine)
                    }
                    Text("The checks run on your Hey server with its own software — no other company receives your photos.")
                        .font(HeyFont.body(13))
                        .foregroundColor(HeyColors.slate)
                        .fixedSize(horizontal: false, vertical: true)
                    FieldError(text: error)
                }
                .padding(24)
            }
            VStack(spacing: 10) {
                HeyButton(busy ? "Saving…" : "I agree", enabled: !busy, fullWidth: true, action: agree)
                HeyButton("Not now", variant: .ghost, enabled: !busy, fullWidth: true) { dismiss() }
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 16)
        }
        .background(HeyColors.surface.ignoresSafeArea())
        .interactiveDismissDisabled(busy)
    }

    private func agree() {
        busy = true
        error = nil
        Task {
            do {
                try await model.api.verifyConsent()
                model.refreshVerifyStatus()
                busy = false
                dismiss()
                onAgreed()
            } catch let e as ApiError where e.isUnauthorized {
                busy = false
                dismiss()
                model.sessionEnded()
            } catch {
                busy = false
                self.error = (error as? ApiError)?.message ?? "Couldn't save that. Try again."
            }
        }
    }
}

// MARK: - the challenge

/// Runs one face check: POST face/start → each challenge step on camera → POST face (or face/check).
@MainActor
final class FaceFlow: ObservableObject {
    enum Mode { case enroll, check }

    enum Phase: Equatable {
        /// Waiting for Start.
        case ready
        /// Asking the server for a session.
        case starting
        /// Recording challenge `n` (index into `challenges`).
        case step(Int)
        case sending
        /// enroll: passed; check: the face matched.
        case passed
        /// The server asks for another try (its reason).
        case retry(String)
        /// The server said no (its reason).
        case failed(String)
        /// No more tries now (429), or not allowed from this device (403): no Try again.
        case blocked(String, String?)
        /// Couldn't reach the server etc.
        case error(String)
        /// The server has no consent on record (403 "Agree to the face and ID check first."): ask again.
        case needsConsent
    }

    @Published private(set) var phase: Phase = .ready
    @Published private(set) var challenges: [String] = []
    /// What to fix right now: the SERVER's hint during the check ("Turn a little more"), the on-device one before it.
    @Published private(set) var hint: String? = "Starting the camera…"
    /// 0…1 through the current step — set only from the server's `progress`.
    @Published private(set) var stepProgress: Double = 0
    /// The guided challenge is live (pose frames are going to the server).
    @Published private(set) var recording = false

    let mode: Mode
    let analyzer = FaceAnalyzer()
    private var task: Task<Void, Never>?
    private var monitorTask: Task<Void, Never>?

    init(mode: Mode) { self.mode = mode }

    private struct StepTimeout: Error {}

    var busy: Bool {
        switch phase {
        case .starting, .step, .sending: return true
        default: return false
        }
    }

    /// Keeps `hint` current from the camera (call once the camera runs).
    func monitor() {
        monitorTask?.cancel()
        monitorTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                if !self.busy { // during the check the server's hint is shown instead
                    let h = faceHint(self.analyzer.latest)
                    if h != self.hint { self.hint = h }
                }
                try? await Task.sleep(nanoseconds: 150_000_000)
            }
        }
    }

    /// Starts (or restarts) the check.
    func start(api: Api, onUnauthorized: @escaping () -> Void) {
        task?.cancel()
        task = Task { [weak self] in await self?.run(api: api, onUnauthorized: onUnauthorized) }
    }

    /// Stops whatever runs and forgets every frame (screen closed, app in the background).
    func cancel() {
        task?.cancel()
        task = nil
        monitorTask?.cancel()
        monitorTask = nil
        analyzer.clear()
        if busy { phase = .ready }
        recording = false
    }

    /// Seconds one step may take before the whole check restarts (contract 6.0.1).
    private static let stepTimeout: TimeInterval = 30
    /// Pause between pose frames: with the round trip that gives ~3–4 a second, one in flight.
    private static let poseGap: TimeInterval = 0.27

    /**
     * 6.0.1 guided challenge. Nothing here moves on by itself: a small frame goes to `/api/verify/face/pose`, the
     * server says whether it satisfies the step (`ok` → the full-size twin of that frame is kept), how far the step
     * is (`progress`, the only source of the bar), what to tell the person (`hint`), and when it moved to the next
     * step (`next`) or finished (`done`). 409 → resync to the server's step. A step that takes over 30 s → "Let's try
     * that again" (Try again starts a new session). Then the kept frames go to `/face` (or `/face/check`).
     */
    private func run(api: Api, onUnauthorized: @escaping () -> Void) async {
        phase = .starting
        stepProgress = 0
        do {
            let session = try await api.faceStart()
            let steps = session.challenges.isEmpty ? ["front", "turn_left", "turn_right", "nod"] : session.challenges
            challenges = steps
            let perStep = max(1, min(4, 16 / max(1, steps.count)))
            var kept: [[Data]] = Array(repeating: [], count: steps.count)
            var i = 0
            var stepStart = verifyClock()
            var lastSent = 0.0
            analyzer.setHints(false)
            recording = true
            hint = nil
            phase = .step(0)
            poses: while true {
                if verifyClock() - stepStart > Self.stepTimeout { throw StepTimeout() }
                let wait = Self.poseGap - (verifyClock() - lastSent)
                if wait > 0 { try await Task.sleep(nanoseconds: UInt64(wait * 1_000_000_000)) }
                try Task.checkCancellation()
                guard let grab = await analyzer.grab() else {
                    try Task.checkCancellation()
                    hint = "Starting the camera…"
                    continue
                }
                lastSent = verifyClock()
                let step = steps[i]
                let r: PoseOut
                do {
                    r = try await api.facePose(sessionId: session.sessionId, step: step, frame: grab.small)
                } catch let e as ApiError where e.code == 409 {
                    // the server is on another step: follow it
                    if let n = e.next, let j = steps.firstIndex(of: n), j != i {
                        i = j; stepStart = verifyClock(); stepProgress = 0; phase = .step(i)
                        continue
                    }
                    throw StepTimeout() // out of step and no way to resync: start over
                }
                hint = r.hint
                if r.ok {
                    // keep the first and the newest accepted frames (a nod's "down" and "back up" both stay)
                    if kept[i].count >= perStep { kept[i].remove(at: min(1, kept[i].count - 1)) }
                    kept[i].append(grab.full)
                }
                if let p = r.progress { stepProgress = min(1, max(0, p)) }
                if r.done { stepProgress = 1; notify(nil); break poses }
                if let n = r.next, n != step {
                    notify(nil) // step complete
                    guard let j = steps.firstIndex(of: n) else { break poses }
                    i = j; stepStart = verifyClock(); stepProgress = 0; hint = nil; phase = .step(i)
                }
            }
            recording = false
            analyzer.clear()
            var frames: [FaceFrame] = []
            for (j, list) in kept.enumerated() { for d in list { frames.append(FaceFrame(step: steps[j], jpeg: d)) } }
            frames = Array(frames.prefix(16))
            phase = .sending
            switch mode {
            case .enroll:
                let r = try await api.faceVerify(sessionId: session.sessionId, frames: frames)
                if r.passed { phase = .passed; notify(.success) }
                else if r.canRetry { phase = .retry(r.reason ?? "Let's try that again"); notify(.warning) }
                else { phase = .failed(r.reason ?? "The face check didn't pass"); notify(.error) }
            case .check:
                let r = try await api.faceCheck(sessionId: session.sessionId, frames: frames)
                if r.match { phase = .passed; notify(.success) }
                else { phase = .retry(r.reason ?? "That didn't match the face on this account"); notify(.error) }
            }
        } catch is CancellationError {
            analyzer.clear()
        } catch is StepTimeout {
            analyzer.clear()
            phase = .retry("Let's try that again")
            notify(.warning)
        } catch let e as ApiError {
            analyzer.clear()
            if e.isUnauthorized { phase = .ready; onUnauthorized() }
            else if e.code == 403 && e.message.localizedCaseInsensitiveContains("agree") { phase = .needsConsent }
            else if e.isRateLimited || e.code == 403 { phase = .blocked(e.message, retryWaitText(e.retryAfter)) }
            else { phase = .error(e.message) }
        } catch {
            analyzer.clear()
            phase = .error("Something went wrong: \(error.localizedDescription)")
        }
        recording = false
    }

    private func notify(_ kind: UINotificationFeedbackGenerator.FeedbackType?) {
        if let kind { UINotificationFeedbackGenerator().notificationOccurred(kind) }
        else { UIImpactFeedbackGenerator(style: .light).impactOccurred() }
    }
}

/**
 * The face check screen part: camera picture with the oval, the prompt for each server step, and the answer.
 * `onPassed` runs after the person taps Continue (enroll) or right after a match (check). `onLater` shows
 * "Verify later" (the step is optional); nil hides it.
 */
struct FaceCheckView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var camera = CameraController(.init(position: .front, frames: true))
    @StateObject private var flow: FaceFlow
    let onDark: Bool
    let onPassed: () -> Void
    let onLater: (() -> Void)?
    @State private var consent = false
    @State private var consented: Bool

    init(mode: FaceFlow.Mode, onDark: Bool = true, consented: Bool = false, onPassed: @escaping () -> Void, onLater: (() -> Void)? = nil) {
        _flow = StateObject(wrappedValue: FaceFlow(mode: mode))
        _consented = State(initialValue: consented || mode == .check)
        self.onDark = onDark
        self.onPassed = onPassed
        self.onLater = onLater
    }

    private var fg: Color { onDark ? .white : HeyColors.ink }
    private var muted: Color { onDark ? HeyColors.onDarkMuted : HeyColors.slate }

    var body: some View {
        VStack(spacing: 16) {
            cameraBox
            stepChips
            message
            Spacer(minLength: 0)
            buttons
        }
        .onAppear {
            flow.analyzer.attach(camera.camera)
            if model.verifyStatus?.consented == true { consented = true }
            if consented { startCamera() } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { consent = true } // consent first
            }
        }
        .onDisappear {
            flow.cancel()
            camera.stop()
        }
        .onChange(of: scenePhase) { phase in
            if phase == .active {
                if consented && camera.state == .idle && flow.phase != .passed { startCamera() }
            } else {
                flow.cancel()
                camera.stop()
            }
        }
        .onChange(of: camera.state) { s in if s == .running { flow.monitor() } }
        .onChange(of: model.verifyStatus?.consented) { agreed in
            // the status arrived after the sheet went up: they agreed before (an earlier start)
            if agreed == true && !consented { consented = true; consent = false; startCamera() }
        }
        .onChange(of: flow.phase) { p in
            if p == .needsConsent { consented = false; consent = true }
            switch p {
            case .sending, .passed, .failed, .blocked: camera.stop() // nothing more to see; the camera goes off
            default: break
            }
            if p == .passed && flow.mode == .check {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { onPassed() }
            }
        }
        .sheet(isPresented: $consent) {
            VerifyConsentSheet {
                consented = true
                startCamera()
            }
            .environmentObject(model)
        }
    }

    private func startCamera() {
        if camera.state != .running && camera.state != .starting { camera.start() }
    }

    private func begin() {
        guard consented else { consent = true; return }
        startCamera()
        flow.start(api: model.api) { model.sessionEnded() }
    }

    // MARK: pieces

    private var ovalColor: Color {
        if flow.phase == .passed { return HeyColors.ok }
        if flow.recording { return HeyColors.blue400 }
        return flow.hint == nil ? HeyColors.ok : Color.white.opacity(0.85)
    }

    private var cameraBox: some View {
        GeometryReader { geo in
            let w = geo.size.width
            let h = geo.size.height
            let oval = CGRect(x: w * 0.18, y: h * 0.45 - w * 0.64 * 1.32 / 2, width: w * 0.64, height: w * 0.64 * 1.32)
            ZStack {
                Rectangle().fill(HeyColors.navy950)
                if camera.unavailable {
                    CameraBlockedNote(denied: camera.state == .denied, onDark: true,
                                      message: "The face check needs the front camera. You can also verify later in Settings.")
                } else if consented && flow.phase != .passed {
                    CameraPreview(session: camera.camera.session, gravity: .resizeAspect)
                        .accessibilityHidden(true)
                } else {
                    Image(systemName: flow.phase == .passed ? "checkmark.seal.fill" : "faceid")
                        .font(.system(size: 76, weight: .light))
                        .foregroundColor(flow.phase == .passed ? HeyColors.ok : HeyColors.onDarkMuted)
                }
                if !camera.unavailable {
                    Path { p in
                        p.addRect(CGRect(origin: .zero, size: geo.size))
                        p.addEllipse(in: oval)
                    }
                    .fill(Color.black.opacity(0.5), style: FillStyle(eoFill: true))
                    .allowsHitTesting(false)
                    Ellipse()
                        .stroke(ovalColor, lineWidth: 4)
                        .frame(width: oval.width, height: oval.height)
                        .position(x: oval.midX, y: oval.midY)
                    if flow.recording {
                        Ellipse()
                            .trim(from: 0, to: flow.stepProgress)
                            .stroke(HeyColors.ok, style: StrokeStyle(lineWidth: 6, lineCap: .round))
                            .rotationEffect(.degrees(-90))
                            .frame(width: oval.width + 14, height: oval.height + 14)
                            .position(x: oval.midX, y: oval.midY)
                    }
                }
            }
        }
        .aspectRatio(3.0 / 4.0, contentMode: .fit)
        .frame(maxHeight: 420)
        .clipShape(RoundedRectangle(cornerRadius: 22))
        .frame(maxWidth: .infinity)
    }

    @ViewBuilder private var stepChips: some View {
        if !flow.challenges.isEmpty {
            HStack(spacing: 8) {
                ForEach(flow.challenges.indices, id: \.self) { i in
                    let state = chipState(i)
                    Image(systemName: state == 2 ? "checkmark" : faceStepIcon(flow.challenges[i]))
                        .font(.system(size: 13, weight: .bold))
                        .foregroundColor(state == 1 ? (onDark ? HeyColors.ink : .white) : (state == 2 ? .white : muted))
                        .frame(width: 34, height: 34)
                        .background(Circle().fill(state == 1 ? (onDark ? Color.white : HeyColors.ink)
                                                  : (state == 2 ? HeyColors.success : (onDark ? Color.white.opacity(0.12) : HeyColors.ground))))
                        .accessibilityLabel("\(faceStepPrompt(flow.challenges[i])), \(state == 2 ? "done" : (state == 1 ? "now" : "next"))")
                }
            }
        }
    }

    /// 0 next, 1 now, 2 done.
    private func chipState(_ i: Int) -> Int {
        switch flow.phase {
        case .step(let n): return i < n ? 2 : (i == n ? 1 : 0)
        case .sending, .passed: return 2
        default: return 0
        }
    }

    @ViewBuilder private var message: some View {
        VStack(spacing: 6) {
            switch flow.phase {
            case .ready:
                title(consented ? "Ready when you are" : "Face check")
                sub("You'll follow \(flow.challenges.isEmpty ? "a few" : "\(flow.challenges.count)") short prompts. Good light, no hat or sunglasses.")
                if let h = flow.hint, consented, camera.state == .running, h != "Starting the camera…" { sub(h, warn: true) }
            case .starting:
                title("Getting ready…")
            case .step(let i):
                title(faceStepPrompt(flow.challenges[i]))
                if let h = flow.hint { sub(h, warn: true) }
                sub("Step \(i + 1) of \(flow.challenges.count)")
            case .sending:
                HStack(spacing: 10) {
                    ProgressView().tint(fg)
                    title("Checking…")
                }
                sub("Your Hey server is checking the photos. They're deleted right after.")
            case .passed:
                title(flow.mode == .check ? "It's you" : "Face verified", color: onDark ? HeyColors.ok : HeyColors.success)
                if flow.mode == .enroll { sub("Your photos were deleted. An encrypted face template is kept to re-check you later.") }
            case .retry(let reason):
                title(reason, color: onDark ? HeyColors.alert : HeyColors.danger)
                sub(attemptsText ?? "Let's try again.")
            case .failed(let reason):
                title(reason, color: onDark ? HeyColors.alert : HeyColors.danger)
                sub(attemptsText ?? "You can try again, or verify later in Settings.")
            case .blocked(let text, let wait):
                title(text, color: onDark ? HeyColors.alert : HeyColors.danger)
                if let wait { sub(wait) }
            case .error(let text):
                title(text, color: onDark ? HeyColors.alert : HeyColors.danger)
            case .needsConsent:
                title("Agree to the face check first")
                sub("Hey needs your OK before any photo is sent.")
            }
        }
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.updatesFrequently)
    }

    private var attemptsText: String? {
        guard let n = model.verifyStatus?.attemptsLeft else { return nil }
        return n == 1 ? "1 try left today." : "\(n) tries left today."
    }

    private func title(_ text: String, color: Color? = nil) -> some View {
        Text(text).font(HeyFont.body(19, .semibold)).foregroundColor(color ?? fg)
    }

    private func sub(_ text: String, warn: Bool = false) -> some View {
        Text(text).font(HeyFont.body(14)).foregroundColor(warn ? HeyColors.brassBright : muted)
            .fixedSize(horizontal: false, vertical: true)
    }

    @ViewBuilder private var buttons: some View {
        VStack(spacing: 10) {
            switch flow.phase {
            case .ready:
                HeyButton("Start", variant: onDark ? .white : .primary, enabled: !camera.unavailable || !consented,
                          fullWidth: true, action: begin)
            case .retry, .failed, .error, .needsConsent:
                HeyButton("Try again", variant: onDark ? .white : .primary, icon: "arrow.clockwise", fullWidth: true, action: begin)
            case .passed:
                if flow.mode == .enroll {
                    HeyButton("Continue", variant: onDark ? .white : .primary, fullWidth: true, action: onPassed)
                }
            default:
                EmptyView()
            }
            if let onLater, flow.phase != .passed {
                HeyButton("Verify later", variant: onDark ? .ghostLight : .ghost, enabled: flow.phase != .sending, fullWidth: true) {
                    flow.cancel()
                    onLater()
                }
            }
        }
    }
}
