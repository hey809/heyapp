import AVFoundation
import SwiftUI

/// The view-once card's content (seal + texts); "Open photo" pushes the `.viewOnce` route. The chat draws the frame
/// (Ink mine / white theirs / DangerBg once the photo was destroyed while open, 7.3 B) and the time.
struct ViewOnceBubble: View {
    @EnvironmentObject private var model: AppModel
    let message: Message

    init(message: Message) { self.message = message }

    private var mine: Bool { model.isMine(.direct(message)) }
    /// 7.3 B: destroyed while open — a camera was pointed at it, or a screenshot was taken.
    private var camera: Bool { message.viewOnceDestroyed }
    private var canOpen: Bool { !mine && !camera && !message.opened && !message.deleted && message.attachmentId != nil }

    private var title: String {
        if mine {
            guard camera else { return "Photo · view once" }
            switch message.viewOnceFlag {
            case .screenshot: return "Screenshot taken"
            case .unchecked: return "Opened unchecked"
            default: return "Camera detected"
            }
        }
        if camera { return "Photo destroyed" }
        return message.opened ? "Photo · opened" : "Photo · view once"
    }

    private var sub: String {
        if mine {
            guard camera else { return message.opened ? "Opened" : "Not opened yet" }
            switch message.viewOnceFlag {
            case .screenshot: return "A screenshot was taken while this photo was open. It was destroyed."
            case .unchecked: return "Their camera was off, so nothing could check the room. Opened once anyway."
            default: return "A camera was pointed at this photo while it was open. It was destroyed."
            }
        }
        if message.viewOnceFlag == .unchecked { return "Opened without the room check. The sender was told." }
        if camera { return "The photo was destroyed while it was open. The sender was told." }
        return message.opened ? "View-once photos can't be opened again" : "Your camera checks the light, your face and the room before it opens."
    }

    var body: some View {
        HStack(spacing: 12) {
            SealMark(text: "1×", size: 44, dim: camera || message.opened, onDark: mine && !camera)
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(HeyFont.body(15, .semibold))
                    .foregroundColor(camera ? HeyColors.danger : (mine ? .white : (message.opened ? HeyColors.slate : HeyColors.ink)))
                Text(sub)
                    .font(HeyFont.body(13))
                    .foregroundColor(mine && !camera ? HeyColors.onDarkMuted : HeyColors.slate)
                    .fixedSize(horizontal: false, vertical: true)
                if canOpen {
                    Text("Open photo").font(HeyFont.body(HeyType.secondary, .semibold)).foregroundColor(HeyColors.cobalt).padding(.top, 4)
                }
            }
            Spacer(minLength: 0)
        }
        .frame(width: 248)
        .contentShape(Rectangle())
        .onTapGesture {
            if canOpen { model.open(.viewOnce(messageId: message.id, userId: message.senderId)) }
        }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(canOpen ? .isButton : [])
        .accessibilityHint(canOpen ? "Opens the photo once. It is gone when you close it." : "")
    }
}

/**
 * Route `.viewOnce(messageId:userId:)` — 7.3 A, the strict viewer, the same rules as Android's:
 * - Room check (Settings, on by default): the photo is drawn ONLY while every check `ViewOnceGuard` can run has
 *   passed a frame — enough light, your face ≥ 80 % in view, and no other camera pointed at the screen. The checks
 *   run on the live frames at 10 a second, cheapest first, with one frame in flight (`RoomCheck`).
 * - Any failure destroys the photo, marks the message opened and LEAVES AT ONCE: no waiting for the network, which
 *   is told afterwards, from the background. Light and face need 2 consecutive bad frames; a camera closes on the
 *   first one.
 * - A camera costs the viewer nothing (owner's decision): destroyed, the sender told, nothing else.
 * - 8.1: **no timer.** The photo stays until the viewer closes it, a check fails or a screenshot is taken — "view
 *   once", not "view for ten seconds". It is marked opened when this screen closes, once it was seen.
 * - Hidden while Hey is in the background or the screen is recorded / mirrored.
 * - iPhone extra: a screenshot (iOS can't block them) destroys the photo and, since 7.3, tells the sender too
 *   (`flag: screenshot`).
 * - Name, last 4 digits and time stamped across the photo, so a leak can be traced.
 * The photo is fetched once and decrypted in memory only (`viewOncePhoto`), and `photo` is the only copy.
 */
struct ViewOnceScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.scenePhase) private var scenePhase
    let messageId: Int
    let userId: String

    @StateObject private var camera = CameraController(.init(position: .front, frames: true))
    @StateObject private var room = RoomCheck()
    @State private var message: Message?
    @State private var loaded = false
    @State private var photo: UIImage?
    @State private var gone: String?
    @State private var seen = false
    @State private var destroyed = false
    @State private var captured = UIScreen.main.isCaptured
    @State private var stamp = ""
    /// 7.3 A: nil until the phone-detection model has been asked for (never blocks the main thread).
    @State private var detectorReady: Bool?
    /// 7.3 A: the camera permission is off and the person accepted the one remaining door — the sender was told.
    @State private var openedUnchecked = false

    init(messageId: Int, userId: String) {
        self.messageId = messageId
        self.userId = userId
    }

    private var away: Bool { scenePhase != .active }
    private var cameraOn: Bool { !camera.unavailable }

    /// The camera has reached a state the gate can be decided from.
    private var cameraSettled: Bool { camera.state == .running || camera.state == .denied || camera.state == .failed }

    /**
     * 7.3 A — may this photo be opened on this phone at all? nil while the camera is starting or the model is
     * loading. `ViewOnceAccess.gate` is pure and tested; there is no setting and no "open it anyway" that can
     * reach past it.
     */
    private var gate: ViewOnceGate? {
        guard let detectorReady, cameraSettled else { return nil }
        return ViewOnceAccess.gate(cameraDenied: camera.state == .denied,
                                   cameraBroken: camera.state == .failed,
                                   detectorReady: detectorReady)
    }

    /// 7.3 A: a frame has passed every check — only then is the photo ever drawn. The one exception is the
    /// camera-denied door, which the person opened knowingly and the sender was told about.
    private var checkPassed: Bool {
        if openedUnchecked { return true }
        return gate == .checked && camera.state == .running && room.frames > 0
    }
    private var available: Bool {
        guard let m = message else { return !loaded }
        return !m.opened && m.attachmentId != nil && gone == nil && !destroyed
    }
    /// 7.3 A: `room.failure` is in here as well, so the photo stops being drawn in the very same update that
    /// publishes the failure — not one update later, when `checkFailed` has run.
    private var clear: Bool { available && checkPassed && room.failure == nil && !away && !captured && photo != nil }

    var body: some View {
        VStack(spacing: 0) {
            if !available {
                unavailableView
            } else if let gate, !gate.opens {
                // 7.3 A: no camera rule, no photo. Said BEFORE anything is fetched, and the message is left
                // unopened so it can still be opened on a phone that can check.
                refusedView(gate)
            } else {
                header
                stage
                roomPanel
                Text(footnote)
                    .font(HeyFont.body(12))
                    .foregroundColor(HeyColors.onDarkMuted)
                    .multilineTextAlignment(.center)
                    .padding(.top, 10)
                    .padding(.horizontal, 16)
            }
        }
        .padding(.bottom, 10)
        .background(HeyColors.navy950.ignoresSafeArea())
        .onAppear(perform: appear)
        .onDisappear(perform: disappear)
        .onChange(of: scenePhase) { phase in
            if phase == .active { if cameraOn && available { camera.start() } } else { camera.stop() }
        }
        // The gate is only decidable once the camera has settled and the model has been asked for; the photo is
        // fetched then, and never before. `task(id:)` also covers a gate that is already decided on first draw.
        .task(id: gate) { if gate == .checked { loadPhoto() } }
        .onChange(of: camera.state) { s in if s == .denied || s == .failed { room.reset() } }
        // 7.3 A: a check failed — destroy the photo and leave, in this same update.
        .onChange(of: room.failure) { f in if let f { checkFailed(f) } }
        .onReceive(NotificationCenter.default.publisher(for: UIScreen.capturedDidChangeNotification)) { _ in
            captured = UIScreen.main.isCaptured
        }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.userDidTakeScreenshotNotification)) { _ in
            screenshotTaken()
        }
        .task(id: clear) {
            // 8.1 (owner's decision): there is no countdown any more. It said "view once", took the photo away after
            // ten seconds, and the two do not mean the same thing — a long message in a photo, a document, a face
            // someone wanted a moment with, all vanished mid-look, and the only way to see the rest was the thing the
            // screen exists to prevent. The photo now stays until the viewer closes it, the room check fails, or a
            // screenshot is taken; `seen` still decides whether it is marked opened when the screen goes.
            if clear && !seen {
                seen = true
                // 8.1: written to this phone's own record the moment the photo is first shown, not when the screen
                // closes — if Hey is killed while the photo is open, it must still count as opened on the next launch.
                // The server is told on close as before (`disappear`); this is the local record only, so nothing is
                // cleared from under the photo that is on screen now.
                model.keyStore.markViewOnceOpened(messageId)
            }
        }
    }

    // MARK: parts

    private var header: some View {
        HStack(spacing: 6) {
            IconBtn("xmark", label: "Close photo", tint: .white) { model.back() }
            VStack(alignment: .leading, spacing: 1) {
                Text("Photo from \(model.contact(userId)?.first ?? "your contact")")
                    .font(HeyFont.display(18, relativeTo: .headline))
                    .foregroundColor(.white)
                Text("View once · gone when you close it")
                    .font(HeyFont.body(12))
                    .foregroundColor(HeyColors.onDarkMuted)
            }
            Spacer()
            // 8.1: the countdown and its bar are gone with the timer. What is left is the one thing the viewer needs
            // to know while looking: whether the photo is on screen or has been paused by the room check.
            if !clear {
                Text("Paused")
                    .font(HeyFont.mono(13))
                    .foregroundColor(.white)
                    .accessibilityLabel("Paused")
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
    }

    private var stage: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 20).fill(HeyColors.stage)
            if clear, let photo {
                ZStack {
                    Image(uiImage: photo).resizable().scaledToFit()
                    Watermark(text: stamp)
                }
                .clipShape(RoundedRectangle(cornerRadius: 10))
                .padding(14)
                .accessibilityLabel("View-once photo")
            } else {
                hiddenNotice.padding(26)
            }
        }
        .padding(.horizontal, 12)
        .frame(maxHeight: .infinity)
    }

    private var hiddenNotice: some View {
        VStack(spacing: 10) {
            Image(systemName: checkPassed ? "exclamationmark.triangle" : "camera")
                .font(.system(size: 30))
                .foregroundColor(HeyColors.alert)
                .frame(width: 78, height: 78)
                .background(Circle().fill(HeyColors.alert.opacity(0.12)))
            Text(hiddenTitle)
                .font(HeyFont.display(24, relativeTo: .title))
                .foregroundColor(.white)
            Text(hiddenText)
                .font(HeyFont.body(15))
                .foregroundColor(Color(hex: 0xD2DBF2))
                .multilineTextAlignment(.center)
            if gate == .uncheckedCameraDenied && !openedUnchecked {
                // 7.3 A: the one door left — and the sender is told when it is used.
                HeyButton("Allow camera in Settings", variant: .white, fullWidth: true) { model.openAppSettings() }
                HeyButton("Open without the room check", variant: .ghostLight, fullWidth: true, action: openUnchecked)
                Text("The sender will be told it was opened without the room check.")
                    .font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted).multilineTextAlignment(.center)
            } else if checkPassed {
                // 8.1: there is no timer to pause any more — nothing is being used up while it is hidden.
                Text("The photo comes back as soon as the check passes again.")
                    .font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted).multilineTextAlignment(.center)
            }
        }
        .frame(maxWidth: 360)
    }

    private var hiddenTitle: String {
        if let gate, gate == .uncheckedCameraDenied, !openedUnchecked { return gate.title }
        if !checkPassed { return gate == nil ? "Checking the room…" : "Checking the room…" }
        if photo == nil && !away && !captured { return "Opening…" }
        return "Photo hidden"
    }

    private var hiddenText: String {
        if let gate, gate == .uncheckedCameraDenied, !openedUnchecked { return gate.message }
        if !checkPassed {
            return gate == nil
                ? "Starting the camera and the on-device check…"
                : "Checking the light, your face, and that no other camera is pointed at your screen."
        }
        if away { return "The photo hides while Hey is in the background." }
        if captured { return "The photo hides while the screen is recorded or mirrored." }
        if photo == nil { return "Getting the photo from the server…" }
        return "The photo is hidden."
    }

    /**
     * 7.3 A — this phone cannot run the camera rule, so the photo is NOT shown and NOT marked opened: it stays
     * where it is, openable on a phone that can check. Said before anything is fetched.
     */
    private func refusedView(_ gate: ViewOnceGate) -> some View {
        VStack(spacing: 14) {
            Spacer()
            Image(systemName: "eye.trianglebadge.exclamationmark")
                .font(.system(size: 40))
                .foregroundColor(HeyColors.alert)
                .frame(width: 86, height: 86)
                .background(Circle().fill(HeyColors.alert.opacity(0.12)))
            Text(gate.title)
                .font(HeyFont.display(HeyType.title, relativeTo: .title))
                .foregroundColor(.white)
                .multilineTextAlignment(.center)
            Text(gate.message)
                .font(HeyFont.body(15))
                .foregroundColor(Color(hex: 0xD2DBF2))
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            Text("Still unopened. The sender has not been told anything.")
                .font(HeyFont.body(13))
                .foregroundColor(HeyColors.onDarkMuted)
                .multilineTextAlignment(.center)
            Spacer()
            HeyButton("Back to chat", variant: .white, fullWidth: true) { model.back() }
        }
        .frame(maxWidth: 420)
        .padding(.horizontal, 28)
        .frame(maxWidth: .infinity)
    }

    private var roomPanel: some View {
        HStack(alignment: .top, spacing: 12) {
            ZStack {
                RoundedRectangle(cornerRadius: 14).fill(HeyColors.stage)
                if cameraOn && (camera.state == .running || camera.state == .starting) {
                    CameraPreview(session: camera.camera.session).clipShape(RoundedRectangle(cornerRadius: 14))
                } else {
                    VStack(spacing: 4) {
                        Image(systemName: "camera").foregroundColor(Color(hex: 0x8D9CC2))
                        Text("Camera off").font(HeyFont.body(11)).foregroundColor(Color(hex: 0x8D9CC2))
                    }
                }
            }
            .frame(width: 96, height: 124)
            .overlay(RoundedRectangle(cornerRadius: 14).stroke(clear ? HeyColors.ok : HeyColors.alert, lineWidth: 2))
            .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("Room check").font(HeyFont.display(16, relativeTo: .headline)).foregroundColor(.white)
                    Spacer()
                    let color = clear ? HeyColors.ok : HeyColors.alert
                    HStack(spacing: 6) {
                        Circle().fill(color).frame(width: 7, height: 7)
                        Text(clear ? "Clear" : "Hidden").font(HeyFont.body(12, .semibold)).foregroundColor(color)
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(Capsule().fill(color.opacity(0.14)))
                }
                // 7.3 A: the three checks, in the order they run.
                CheckLine(text: lightLine, ok: checking && room.frames > 0)
                CheckLine(text: faceLine, ok: checking && room.frames > 0)
                CheckLine(text: cameraLine, ok: checking && room.frames > 0)
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 18).fill(HeyColors.navy700))
        .padding(.horizontal, 12)
        .padding(.top, 12)
    }

    /// Every rule is running on the live frames (the camera-denied door runs none of them).
    private var checking: Bool { gate == .checked && camera.state == .running }

    private var lightLine: String {
        guard checking else { return "Light is not being checked" }
        return room.frames == 0 ? "Checking the light…" : "Enough light"
    }

    private var faceLine: String {
        guard checking else { return "Your face is not being checked" }
        return room.frames == 0 ? "Looking for your face…" : "Your face is in view"
    }

    private var cameraLine: String {
        guard checking else { return "Other cameras are not being checked" }
        return "No other camera pointed at the screen"
    }

    private var footnote: String {
        if openedUnchecked {
            return "Opened without the room check, and the sender was told. View-once photos are never saved on this phone."
        }
        guard checking else { return "View-once photos are never saved on this phone." }
        return "Checked \(room.frames) frames · the photo closes at once if the light drops, your face leaves, or a camera appears"
    }

    private var unavailableView: some View {
        VStack(spacing: 12) {
            Spacer()
            Image(systemName: "checkmark.shield").font(.system(size: 40)).foregroundColor(HeyColors.onDarkMuted)
            Text("This photo is no longer available")
                .font(HeyFont.display(22, relativeTo: .title))
                .foregroundColor(.white)
                .multilineTextAlignment(.center)
            Text(gone ?? "View-once photos can only be opened once.")
                .font(HeyFont.body(15))
                .foregroundColor(HeyColors.onDarkMuted)
                .multilineTextAlignment(.center)
            HeyButton("Back to chat", variant: .white, fullWidth: true) { model.back() }
            Spacer()
        }
        .padding(32)
    }

    // MARK: behaviour

    private func appear() {
        // Keep the message as it was when the screen opened (marking it opened clears its photo id).
        if !loaded {
            message = model.message(userId, messageId)
            loaded = true
            stamp = Self.stampText(model.me)
        }
        guard available else { return }
        room.attach(camera.camera)
        camera.start()
        // Load the phone-detection model off the main thread. Until the answer is in, nothing is fetched and
        // nothing is drawn — the gate is nil and the screen says it is checking.
        if detectorReady == nil {
            PhoneDetector.prepare { ready in detectorReady = ready }
        }
    }

    /// Fetches and decrypts the photo — only ever called once the gate allows this phone to show it.
    private func loadPhoto(then done: (() -> Void)? = nil) {
        guard photo == nil, available, let m = message else { return }
        Task {
            do {
                photo = try await model.viewOncePhoto(m)
                done?()
            } catch {
                gone = (error as? ApiError)?.message ?? "This photo couldn't be loaded."
            }
        }
    }

    /**
     * 7.3 A — the camera permission is off, so no rule can run, and the person chose to open the photo anyway. This
     * is the only door left, and it costs: the SENDER is told the photo was opened without the room check. The flag
     * goes out only once the photo really arrived, so a failed download never accuses anyone.
     */
    private func openUnchecked() {
        guard gate == .uncheckedCameraDenied, !openedUnchecked else { return }
        openedUnchecked = true
        loadPhoto { model.cameraDetected(userId: userId, messageId: messageId, reason: .unchecked) }
    }

    private func disappear() {
        camera.stop()
        photo = nil
        if seen && !destroyed { model.markOpened(userId: userId, messageId: messageId) }
    }

    /**
     * 7.3 A — a check failed: the photo is destroyed, the message is marked opened and the viewer is left AT ONCE.
     * In this order, and with nothing awaited: `photo = nil` frees the only decrypted copy before anything else can
     * run, `model.back()` is the next statement, and the server is told from the background (`markOpened` /
     * `cameraDetected` both update this phone first and fire their request off in a detached task).
     *
     * The owner's decision: a camera detection costs the viewer nothing — the photo is destroyed, the sender is told,
     * and that is all. Nothing is written to the viewer's account.
     */
    private func checkFailed(_ failure: ViewOnceFailure) {
        guard !destroyed, available else { return }
        destroyed = true
        photo = nil
        camera.stop()
        UINotificationFeedbackGenerator().notificationOccurred(.warning)
        // `flag` (tested) decides whether the sender hears about it: a camera does, a dark room / a hidden face /
        // the check itself breaking do not — the photo is simply gone.
        if let reason = failure.flag {
            model.cameraDetected(userId: userId, messageId: messageId, reason: reason)
        } else {
            model.markOpened(userId: userId, messageId: messageId)
        }
        model.back() // gone before any request has a chance to answer
        model.showToast(failure.message)
    }

    /// A screenshot (iOS can't block them): destroy it here, and since 7.3 the sender is told that too.
    private func screenshotTaken() {
        guard !destroyed, available, photo != nil else { return }
        destroyed = true
        photo = nil
        camera.stop()
        model.cameraDetected(userId: userId, messageId: messageId, reason: .screenshot)
        model.back()
        model.showToast("Screenshot taken. The photo was destroyed and the sender was told.")
    }

    private static func stampText(_ me: Me?) -> String {
        let f = DateFormatter()
        f.dateFormat = "d/M HH:mm"
        let digits = me?.phone.filter(\.isNumber) ?? ""
        let num = digits.count >= 4 ? " · ••••\(digits.suffix(4))" : ""
        return "\(me?.name.isEmpty == false ? me!.name : "You")\(num) · \(f.string(from: Date()))"
    }
}

/**
 * 7.3 A — the room check, on the camera's frame queue: the three rules of `ViewOnceGuard` over the live frames, at
 * `ViewOnceLimits.analysisFps` (10 a second) with **one frame in flight** (anything that arrives while a frame is
 * being checked is dropped, on top of AVFoundation's own `alwaysDiscardsLateVideoFrames`).
 *
 * Per frame, cheapest first:
 *  - the mean luma straight off the pixel buffer (`FrameLuma.mean`, a few microseconds) — **the model is not run at
 *    all** when the frame is too dark: the viewer bails out before inference;
 *  - otherwise one forward pass of the existing detector, whose answer gives BOTH the face box (the ≥ 80 % visible
 *    rule) and the phone score — one model, one pass.
 *
 * `failure` is published on the main queue the instant a rule closes the viewer; the viewer watches it and is gone in
 * that same update. Nothing here awaits anything — no network, no model load, no actor hop.
 */
final class RoomCheck: ObservableObject, @unchecked Sendable {
    /// Frames that passed every check that could run.
    @Published private(set) var frames = 0
    /// A rule closed the viewer; set once and never cleared (except by `reset`).
    @Published private(set) var failure: ViewOnceFailure?

    private let lock = NSLock()
    private var watch = ViewOnceWatch()
    private var inFlight = false
    private var closed = false
    private var lastRun = Date.distantPast

    func attach(_ camera: CameraSession) {
        camera.onFrame = { [weak self] pb in self?.analyse(pb) }
    }

    /// Starts the run of frames again (the camera was denied / stopped): nothing is held against the next one.
    func reset() {
        lock.lock()
        watch = ViewOnceWatch()
        closed = false
        lastRun = .distantPast
        lock.unlock()
        DispatchQueue.main.async { [weak self] in
            self?.frames = 0
            self?.failure = nil
        }
    }

    private func analyse(_ pb: CVPixelBuffer) {
        // One frame in flight, at most `analysisFps` a second, and nothing at all once a rule has closed the viewer.
        lock.lock()
        let now = Date()
        guard !closed, !inFlight, now.timeIntervalSince(lastRun) >= ViewOnceLimits.analysisInterval else {
            lock.unlock()
            return
        }
        inFlight = true
        lastRun = now
        lock.unlock()
        defer { lock.lock(); inFlight = false; lock.unlock() }

        // 1. darkness: read the pixel buffer, never a model.
        guard let luma = FrameLuma.mean(pb) else { return } // an unreadable frame decides nothing
        var detection: ViewOnceFrame.Detection?
        if !ViewOnceLimits.isTooDark(meanLuma: luma) {
            // 2 + 3: ONE Vision pass over this frame gives the face box (VNDetectFaceRectanglesRequest) and the
            // phone score (the Core ML model). Never reached on a dark frame.
            guard let detector = PhoneDetector.shared else {
                // The viewer only opened because the model had loaded, so this means it went away under memory
                // pressure: the camera rule can no longer run, so the photo closes. Nobody is accused.
                return lost()
            }
            if let r = detector.detect(pb) { detection = .init(faceBox: r.faceBox, cameraSeen: r.phoneSeen) }
        }
        finish(luma: luma, detection: detection)
    }

    /// The room check itself stopped working: close the viewer at once.
    private func lost() {
        lock.lock()
        let verdict = watch.detectorLost()
        closed = true
        lock.unlock()
        publish(verdict)
    }

    private func finish(luma: Double, detection: ViewOnceFrame.Detection?) {
        lock.lock()
        let verdict = watch.frame(ViewOnceFrame(meanLuma: luma, detection: detection))
        let passed = watch.passedFrames
        if verdict != nil { closed = true }
        lock.unlock()
        if let verdict {
            publish(verdict)
            return
        }
        DispatchQueue.main.async { [weak self] in self?.frames = passed }
    }

    /// Hands a failure to the viewer on the main queue — the only thing that ever sets `failure`.
    private func publish(_ verdict: ViewOnceFailure) {
        DispatchQueue.main.async { [weak self] in
            guard let self, self.failure == nil else { return }
            self.failure = verdict
        }
    }
}

/// Name + number stamped diagonally across the photo.
private struct Watermark: View {
    let text: String

    var body: some View {
        GeometryReader { geo in
            VStack(spacing: 28) {
                ForEach(0..<16, id: \.self) { _ in
                    Text(text)
                        .font(HeyFont.mono(11))
                        .foregroundColor(Color(hex: 0x0B1F4B, alpha: 0.18))
                        .lineLimit(1)
                        .fixedSize()
                }
            }
            .frame(width: 900, height: 900)
            .rotationEffect(.degrees(-24))
            .position(x: geo.size.width / 2, y: geo.size.height / 2)
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
        .clipped()
    }
}

private struct CheckLine: View {
    let text: String
    let ok: Bool

    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: ok ? "checkmark" : "xmark")
                .font(.system(size: 12, weight: .bold))
                .foregroundColor(ok ? HeyColors.ok : HeyColors.alert)
                .accessibilityLabel(ok ? "Passed" : "Failed")
            Text(text).font(HeyFont.body(13)).foregroundColor(Color(hex: 0xD2DBF2))
        }
    }
}
