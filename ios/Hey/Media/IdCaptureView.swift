import AVFoundation
import PhotosUI
import SwiftUI

// The 6.0 ID check (prod/VERIFY-CONTRACT.md): pick the document type → back camera with a card-shaped frame, taken by
// itself when the card is found, still and sharp (or with the shutter) → front + back where there is one → review →
// POST /api/verify/id → the server's answer. Photos stay in memory until the check is answered and the screen closes.

/// The ID check's state: type, captured sides, the server's answer.
@MainActor
final class IdFlow: ObservableObject {
    enum Side: Equatable { case front, back }

    enum Phase: Equatable {
        case pickType
        case capture(Side)
        case review
        case sending
        /// The server answered (`result`).
        case answer
        /// 7.1: the account has no date of birth yet (409 "Add your date of birth first") → the date-of-birth field.
        case needsDob
        /// 7.3 D: this ID is on another live account that the face, the name and the date of birth all say is the
        /// same person — the confirmation screen for deleting that old account.
        case recover(IdRecover)
        /// 7.3 D: the old account is being deleted and this one verified.
        case recovering
        /// No more tries now (429) / not from this device (403).
        case blocked(String, String?)
        case error(String)
    }

    @Published private(set) var phase: Phase = .pickType
    @Published private(set) var docType: IdDocType = .auto
    @Published private(set) var front: Data?
    @Published private(set) var back: Data?
    @Published private(set) var result: IdResult?
    /// Live guidance under the camera.
    @Published private(set) var hint = "Fit the card inside the frame"
    /// The document's corners as found (0…1, top-left origin), for the outline.
    @Published private(set) var quad: [CGPoint]?
    /// The auto-shutter's conditions hold right now.
    @Published private(set) var steady = false
    @Published private(set) var taking = false

    let detector = CardDetector()
    private var shutter = AutoShutter()
    private var loop: Task<Void, Never>?
    private var armedAt: TimeInterval = 0

    /// Where the card should be, in frame coordinates (3:4 portrait frame, 0…1, top-left origin): 86 % of the width.
    var target: CGRect {
        let h = 0.86 * 0.75 / docType.aspect
        return CGRect(x: 0.07, y: 0.5 - h / 2, width: 0.86, height: h)
    }

    var side: Side? { if case .capture(let s) = phase { return s } else { return nil } }

    func choose(_ type: IdDocType) {
        docType = type
        front = nil
        back = nil
        result = nil
        goCapture(.front)
    }

    func retake() { front = nil; back = nil; result = nil; goCapture(.front) }
    func changeType() { front = nil; back = nil; result = nil; stopWatching(); phase = .pickType }
    func skipBack() { back = nil; stopWatching(); phase = .review }

    private func goCapture(_ side: Side) {
        shutter.reset()
        quad = nil
        steady = false
        detector.region = target // sharpness is measured inside the on-screen frame only
        armedAt = verifyClock() + (side == .back ? 1.6 : 1.0) // time to turn the card / settle before auto capture
        phase = .capture(side)
    }

    /// Watches the detector while a capture phase is up; takes the photo when the auto-shutter says so.
    func startWatching(_ camera: CameraController) {
        loop?.cancel()
        loop = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 120_000_000)
                guard let self else { return }
                guard self.side != nil, !self.taking, camera.state == .running else { continue }
                let reading = self.detector.latest
                let go = self.shutter.feed(reading, target: self.target)
                self.quad = reading?.quad
                self.steady = go
                self.hint = self.shutter.hint
                if go && verifyClock() >= self.armedAt { self.shoot(camera) }
            }
        }
    }

    func stopWatching() {
        loop?.cancel()
        loop = nil
    }

    /// Takes the photo (auto-shutter or the shutter button).
    func shoot(_ camera: CameraController) {
        guard let side, !taking, camera.state == .running else { return }
        taking = true
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        let frame = target // the on-screen frame at the moment of the shot
        camera.camera.capturePhoto { data in
            Task { @MainActor [weak self] in self?.took(data, side: side, frame: frame) }
        }
    }

    /// A photo from the library for the side being captured: uploaded as it is (≤ 2000 px), never cropped.
    func picked(_ data: Data?) {
        guard let side, !taking else { return }
        guard let data, let jpeg = VerifyImages.idJpeg(data) else {
            hint = "Couldn't read that photo. Try another one."
            return
        }
        keep(jpeg, side: side)
    }

    /// The camera's still (auto-shutter and shutter button alike): cropped to the on-screen frame + 6 %.
    private func took(_ data: Data?, side: Side, frame: CGRect) {
        taking = false
        guard let data, let jpeg = VerifyImages.idJpeg(data, cropTo: frame) else {
            hint = "Couldn't take the photo. Try again."
            return
        }
        keep(jpeg, side: side)
    }

    private func keep(_ jpeg: Data, side: Side) {
        UINotificationFeedbackGenerator().notificationOccurred(.success)
        switch side {
        case .front:
            front = jpeg
            if docType.wantsBack { goCapture(.back) } else { stopWatching(); phase = .review }
        case .back:
            back = jpeg
            stopWatching()
            phase = .review
        }
    }

    /// Sends the photos. verified / review / failed / retry all land in `result` (phase `.answer`); 7.3 D's `recover`
    /// goes to the confirmation screen instead and is NOT reported to the caller — nothing has happened yet.
    func send(api: Api, onUnauthorized: @escaping () -> Void) async -> IdResult? {
        guard let front else { phase = .capture(.front); return nil }
        phase = .sending
        do {
            let r = try await api.verifyId(docType: docType, front: front, back: back)
            result = r
            if r.canRecover, let info = r.recover {
                phase = .recover(info)
                UINotificationFeedbackGenerator().notificationOccurred(.warning)
                return nil
            }
            phase = .answer
            UINotificationFeedbackGenerator().notificationOccurred(r.verified || r.inReview ? .success : .error)
            return r
        } catch let e as ApiError {
            if e.isUnauthorized { phase = .review; onUnauthorized() }
            else if e.needsDob { phase = .needsDob }
            else if e.isRateLimited || e.code == 403 { phase = .blocked(e.message, retryWaitText(e.retryAfter)) }
            else { phase = .error(e.message) }
        } catch {
            phase = .error("Something went wrong: \(error.localizedDescription)")
        }
        return nil
    }

    /**
     * 7.3 D: the person typed DELETE and confirmed. Spends the token: the OLD account is deleted completely (chats,
     * messages, groups, connections) and this one is verified. The answer is the normal verified result.
     */
    func recover(api: Api, token: String, onUnauthorized: @escaping () -> Void) async -> IdResult? {
        guard case .recover = phase else { return nil }
        phase = .recovering
        do {
            let r = try await api.verifyRecover(token: token)
            result = r
            phase = .answer
            UINotificationFeedbackGenerator().notificationOccurred(r.verified || r.inReview ? .success : .error)
            return r
        } catch let e as ApiError {
            if e.isUnauthorized { phase = .review; onUnauthorized() }
            else if e.isRateLimited || e.code == 403 { phase = .blocked(e.message, retryWaitText(e.retryAfter)) }
            else { phase = .error(e.message) } // a spent or expired token lands here: "Try again" retakes the check
        } catch {
            phase = .error("Something went wrong: \(error.localizedDescription)")
        }
        return nil
    }

    /// 7.3 D: Cancel on the recovery screen — both accounts are left exactly as they were.
    func cancelRecovery() {
        result = nil
        phase = front != nil ? .review : .pickType
    }

    /// The date of birth was saved after `.needsDob`: back to the photos when there are some, else to the start.
    func dobAdded() {
        guard phase == .needsDob else { return }
        phase = front != nil ? .review : .pickType
    }

    /// Forget the photos (the flow is closing).
    func clear() {
        stopWatching()
        detector.clear()
        front = nil
        back = nil
    }
}

/**
 * The ID check: type picker → capture → review → answer. `onResult` gets every answer from the server (the caller
 * records it; verified / review usually move on). `onLater` shows "Verify later"; nil hides it.
 */
struct IdCheckView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var camera = CameraController(.init(position: .back, frames: true, photo: true, closeUp: true))
    @StateObject private var flow = IdFlow()
    let onResult: (IdResult) -> Void
    let onLater: (() -> Void)?
    @State private var editingName = false
    /// 7.1: the date-of-birth sheet is up.
    @State private var editingDob = false
    /// A date of birth was saved from here (so the question isn't repeated, even against a server that doesn't echo it).
    @State private var dobSaved = false
    @State private var picking = false
    @State private var pick: PhotosPickerItem?
    /// 7.3 D: the word typed on the recovery screen.
    @State private var confirmWord = ""

    init(onResult: @escaping (IdResult) -> Void, onLater: (() -> Void)? = nil) {
        self.onResult = onResult
        self.onLater = onLater
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            switch flow.phase {
            case .pickType:
                // 7.1: accounts without a date of birth are asked for it before the ID check starts
                if !dobSaved && Dob.askBeforeId(me: model.me, status: model.verifyStatus) { dobGate } else { typePicker }
            case .capture(let side): captureView(side)
            case .review: review
            case .sending: sending
            case .answer: answer
            case .needsDob: dobGate
            case .recover(let info): recoverGate(info)
            case .recovering: recovering
            case .blocked(let text, let wait): problem(text, wait, canRetry: false)
            case .error(let text): problem(text, nil, canRetry: true)
            }
            if let onLater, flow.phase != .sending, flow.phase != .recovering, !isRecovering,
               !(flow.result.map { $0.verified || $0.inReview } ?? false) {
                HeyButton("Verify later", variant: .ghostLight, fullWidth: true) {
                    flow.clear()
                    camera.stop()
                    onLater()
                }
            }
        }
        .onAppear { flow.detector.attach(camera.camera) }
        .onDisappear {
            flow.clear()
            camera.stop()
        }
        // Day 4: the app can turn now (D2), but the ID camera's frame, guide and Vision checks are portrait geometry
        .portraitOnly()
        .onChange(of: flow.phase) { p in
            if case .capture = p { camera.start(); flow.startWatching(camera) } else { camera.stop() }
            if p == .needsDob { editingDob = true } // 409 → straight to the date-of-birth field
        }
        .onChange(of: scenePhase) { phase in
            guard flow.side != nil else { return }
            if phase == .active { camera.start(); flow.startWatching(camera) } else { camera.stop(); flow.stopWatching() }
        }
        .photosPicker(isPresented: $picking, selection: $pick, matching: .images)
        .onChange(of: pick) { item in
            guard let item else { return }
            pick = nil
            Task { flow.picked(try? await item.loadTransferable(type: Data.self)) }
        }
        .sheet(isPresented: $editingName) {
            EditNameSheet(nameOnId: flow.result?.nameOnId) { send() }
                .environmentObject(model)
                .presentationDetents([.medium, .large])
        }
        .sheet(isPresented: $editingDob) {
            EditDobSheet(recheck: flow.front != nil) { dobWasSaved() }
                .environmentObject(model)
                .presentationDetents([.large]) // the wheel picker and the Save button don't fit a half sheet on small phones
        }
    }

    /// The date of birth is on the account now: check the photos already taken again, or start the ID check.
    private func dobWasSaved() {
        dobSaved = true
        flow.dobAdded()
        if flow.front != nil { send() }
    }

    private func send() {
        Task {
            if let r = await flow.send(api: model.api, onUnauthorized: { model.sessionEnded() }) { onResult(r) }
        }
    }

    /// 7.3 D: the recovery screen is up — "Verify later" must not sit under a typed DELETE confirmation.
    private var isRecovering: Bool { if case .recover = flow.phase { return true } else { return false } }

    // MARK: identity recovery — same person, new number (7.3 D)

    /**
     * The ID is already on another live account, and the face, the name and the date of birth all agree it is the
     * same person on a new number. Nothing has happened yet: this screen names the masked number and the day that
     * account was created, lists everything that will be deleted, and needs the word DELETE typed out. Cancel leaves
     * both accounts untouched.
     */
    private func recoverGate(_ info: IdRecover) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Image(systemName: "person.crop.circle.badge.exclamationmark")
                    .font(.system(size: 40)).foregroundColor(HeyColors.alert)
                heading("You already have a Hey account",
                        "This ID is on another Hey account, and your face, name and date of birth all match it. "
                        + "You can move to this number, but the old account is deleted, completely.")
                VStack(alignment: .leading, spacing: 8) {
                    recoverRow("Old account", info.maskedPhone)
                    if let at = info.createdAt { recoverRow("Created", HeyTime.longDate(at)) }
                    recoverRow("This phone", model.me?.phone ?? "Not set")
                }
                .padding(14)
                .background(RoundedRectangle(cornerRadius: 14).fill(Color.white.opacity(0.08)))

                Text("Deleted for good, with no way back:")
                    .font(HeyFont.body(15, .semibold)).foregroundColor(.white)
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(Self.deletedByRecovery, id: \.self) { line in
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            Image(systemName: "trash").font(.system(size: 12)).foregroundColor(HeyColors.alert)
                            Text(line).font(HeyFont.body(14)).foregroundColor(HeyColors.onDarkMuted)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }

                Text("Type DELETE to confirm")
                    .font(HeyFont.body(14, .semibold)).foregroundColor(.white).padding(.top, 4)
                TextField("", text: Binding(get: { confirmWord }, set: { confirmWord = String($0.prefix(10)) }),
                          prompt: Text(AccountRecovery.confirmWord).foregroundColor(HeyColors.onDarkMuted))
                    .font(HeyFont.mono(17))
                    .foregroundColor(.white)
                    .textInputAutocapitalization(.characters)
                    .autocorrectionDisabled(true)
                    .padding(.horizontal, 14)
                    .frame(height: 54)
                    .background(RoundedRectangle(cornerRadius: 14).fill(Color.white.opacity(0.08)))
                    .overlay(RoundedRectangle(cornerRadius: 14).stroke(Color.white.opacity(0.3), lineWidth: 1))
                    .accessibilityLabel("Type DELETE to confirm")

                HeyButton("Delete the old account and verify this one", variant: .white, icon: "trash",
                          enabled: AccountRecovery.confirms(confirmWord), fullWidth: true) {
                    recover(token: info.token)
                }
                HeyButton("Cancel", variant: .ghostLight, fullWidth: true) {
                    confirmWord = ""
                    flow.cancelRecovery()
                }
                Text("Cancel leaves both accounts exactly as they are.")
                    .font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted)
            }
        }
    }

    /// What `POST /api/verify/recover` deletes (owner's decision: everything, exactly like `DELETE /api/me`).
    private static let deletedByRecovery = [
        "Every chat and message on the old account, for you and for everyone you talked to",
        "Its groups and communities, and everything you posted in them",
        "Its connections, requests and blocks",
        "Its profile, photo, verification and linked devices",
    ]

    private func recoverRow(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label).font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted).frame(width: 96, alignment: .leading)
            Text(value).font(HeyFont.body(16, .semibold)).foregroundColor(.white)
        }
    }

    private var recovering: some View {
        VStack(spacing: 14) {
            Spacer()
            ProgressView().tint(.white).scaleEffect(1.3)
            Text("Moving your account…").font(HeyFont.body(19, .semibold)).foregroundColor(.white)
            Text("Deleting the old account and verifying this one. Don't close Hey.")
                .font(HeyFont.body(14)).foregroundColor(HeyColors.onDarkMuted).multilineTextAlignment(.center)
            Spacer()
        }
        .frame(maxWidth: .infinity)
    }

    private func recover(token: String) {
        guard AccountRecovery.confirms(confirmWord) else { return }
        confirmWord = ""
        Task {
            if let r = await flow.recover(api: model.api, token: token, onUnauthorized: { model.sessionEnded() }) {
                onResult(r)
            }
        }
    }

    // MARK: date of birth first (7.1)

    private var dobGate: some View {
        VStack(alignment: .leading, spacing: 12) {
            Image(systemName: "calendar").font(.system(size: 40)).foregroundColor(.white)
            heading("Add your date of birth first", "The date of birth on your ID is compared with the one on your profile. Only you can see it.")
            Spacer(minLength: 0)
            HeyButton("Add date of birth", variant: .white, icon: "calendar", fullWidth: true) { editingDob = true }
        }
    }

    // MARK: type

    private var typePicker: some View {
        VStack(alignment: .leading, spacing: 10) {
            heading("Which ID do you have?", "The name on it is compared with your profile name, and its photo with your face check.")
            ScrollView {
                VStack(spacing: 8) {
                    ForEach(IdDocType.allCases) { t in
                        Button { flow.choose(t) } label: {
                            HStack(spacing: 14) {
                                Image(systemName: t.icon).font(.system(size: 20)).foregroundColor(.white).frame(width: 30)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(t.label).font(HeyFont.body(16, .semibold)).foregroundColor(.white)
                                    Text(t.hint).font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted)
                                        .multilineTextAlignment(.leading)
                                }
                                Spacer()
                                Image(systemName: "chevron.forward").font(.system(size: 13, weight: .semibold))
                                    .foregroundColor(HeyColors.onDarkMuted)
                            }
                            .padding(.horizontal, 16)
                            .frame(minHeight: 64)
                            .background(RoundedRectangle(cornerRadius: 14).fill(Color.white.opacity(0.08)))
                        }
                        .buttonStyle(PressFadeStyle())
                    }
                }
            }
            Text("Your full ID number is never stored. The photos are deleted after the check or, if a person needs to look at your ID, kept encrypted for at most 7 days.")
                .font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted)
        }
    }

    // MARK: capture

    private func captureView(_ side: Side) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            heading(side == .front ? "Front of your \(flow.docType == .auto ? "ID" : flow.docType.label)"
                                   : "Now the back",
                    side == .front ? "Lay it flat in good light. It's taken by itself when it's sharp."
                                   : (flow.docType == .aadhaar ? "The back has the secure QR code." : "Turn the card over."))
            GeometryReader { geo in
                let size = geo.size
                let t = flow.target
                let rect = CGRect(x: t.minX * size.width, y: t.minY * size.height, width: t.width * size.width, height: t.height * size.height)
                ZStack {
                    Rectangle().fill(HeyColors.stage)
                    if camera.unavailable {
                        CameraBlockedNote(denied: camera.state == .denied, onDark: true,
                                          message: "The ID check needs the camera. You can also verify later in Settings.")
                    } else {
                        CameraPreview(session: camera.camera.session, gravity: .resizeAspect).accessibilityHidden(true)
                        Path { p in
                            p.addRect(CGRect(origin: .zero, size: size))
                            p.addRoundedRect(in: rect, cornerSize: CGSize(width: 12, height: 12))
                        }
                        .fill(Color.black.opacity(0.5), style: FillStyle(eoFill: true))
                        RoundedRectangle(cornerRadius: 12)
                            .stroke(flow.steady ? HeyColors.ok : Color.white, lineWidth: 3)
                            .frame(width: rect.width, height: rect.height)
                            .position(x: rect.midX, y: rect.midY)
                        if let q = flow.quad, q.count == 4 {
                            Path { p in
                                p.move(to: CGPoint(x: q[0].x * size.width, y: q[0].y * size.height))
                                for c in q.dropFirst() { p.addLine(to: CGPoint(x: c.x * size.width, y: c.y * size.height)) }
                                p.closeSubpath()
                            }
                            .stroke(flow.steady ? HeyColors.ok : HeyColors.blue400, lineWidth: 2)
                        }
                    }
                }
                .allowsHitTesting(false)
            }
            .aspectRatio(3.0 / 4.0, contentMode: .fit)
            .frame(maxWidth: .infinity, maxHeight: 400)
            .clipShape(RoundedRectangle(cornerRadius: 18))
            Text(flow.taking ? "Taking the photo…" : flow.hint)
                .font(HeyFont.body(15, .semibold))
                .foregroundColor(flow.steady ? HeyColors.ok : .white)
                .frame(maxWidth: .infinity)
                .accessibilityAddTraits(.updatesFrequently)
            Button { picking = true } label: {
                Text("Choose from library").font(HeyFont.body(14, .semibold)).foregroundColor(HeyColors.onDarkMuted)
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .disabled(flow.taking)
            HStack {
                Button { flow.changeType() } label: {
                    Text("Change type").font(HeyFont.body(14, .semibold)).foregroundColor(HeyColors.onDarkMuted).frame(minHeight: 44)
                }
                Spacer()
                Button { flow.shoot(camera) } label: {
                    Circle().strokeBorder(Color.white, lineWidth: 4)
                        .background(Circle().fill(Color.white.opacity(flow.taking ? 0.4 : 0.9)).padding(7))
                        .frame(width: 70, height: 70)
                }
                .disabled(flow.taking || camera.state != .running)
                .accessibilityLabel("Take photo")
                Spacer()
                if side == .back {
                    Button { flow.skipBack() } label: {
                        Text("No back side").font(HeyFont.body(14, .semibold)).foregroundColor(HeyColors.onDarkMuted).frame(minHeight: 44)
                    }
                } else {
                    Text("Change type").font(HeyFont.body(14, .semibold)).hidden() // keeps the shutter centred
                }
            }
        }
    }

    // MARK: review / sending

    private var review: some View {
        VStack(alignment: .leading, spacing: 12) {
            heading("Check the photos", "This is what gets sent: the whole card, no glare over the name or photo.")
            HStack(spacing: 10) {
                thumb(flow.front, "Front")
                if flow.back != nil { thumb(flow.back, "Back") }
            }
            Spacer(minLength: 0)
            HeyButton("Send for checking", variant: .white, icon: "checkmark.shield", fullWidth: true, action: send)
            HeyButton("Retake", variant: .ghostLight, icon: "camera", fullWidth: true) { flow.retake() }
        }
    }

    private func thumb(_ data: Data?, _ label: String) -> some View {
        VStack(spacing: 6) {
            if let data, let img = UIImage(data: data) {
                Image(uiImage: img).resizable().scaledToFit()
                    .clipShape(RoundedRectangle(cornerRadius: 10))
                    .accessibilityLabel("\(label) photo")
            }
            Text(label).font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted)
        }
        .frame(maxWidth: .infinity)
    }

    private var sending: some View {
        VStack(spacing: 14) {
            Spacer()
            ProgressView().tint(.white).scaleEffect(1.3)
            Text("Checking your ID…").font(HeyFont.body(19, .semibold)).foregroundColor(.white)
            Text("Reading the document and comparing it with your face check. This can take a few seconds.")
                .font(HeyFont.body(14)).foregroundColor(HeyColors.onDarkMuted).multilineTextAlignment(.center)
            Spacer()
        }
        .frame(maxWidth: .infinity)
    }

    // MARK: answer

    @ViewBuilder private var answer: some View {
        if let r = flow.result, r.verified || r.inReview {
            IdResultView(result: r, onDark: true)
        } else if let r = flow.result {
            let problem = r.problem
            VStack(alignment: .leading, spacing: 14) {
                Image(systemName: problem == .nameMismatch ? "person.crop.circle.badge.questionmark"
                                  : problem == .dobMismatch ? "calendar.badge.exclamationmark" : "exclamationmark.triangle")
                    .font(.system(size: 40)).foregroundColor(HeyColors.alert)
                Text(r.reason ?? (r.status == "retry" ? "Let's try that again" : "We couldn't verify this ID"))
                    .font(HeyFont.display(HeyType.title)).foregroundColor(.white)
                    .fixedSize(horizontal: false, vertical: true)
                switch problem {
                case .nameMismatch:
                    VStack(alignment: .leading, spacing: 6) {
                        nameRow("On your ID", r.nameOnId ?? "Not read")
                        nameRow("Your profile", r.nameMatch?.profileName ?? model.me?.name ?? "Not set")
                    }
                    .padding(14)
                    .background(RoundedRectangle(cornerRadius: 14).fill(Color.white.opacity(0.08)))
                    note("If your profile name is different from your ID, change it to match and we'll check the same photos again.")
                case .dobMismatch:
                    note("If the date of birth on your profile is wrong, correct it and we'll check the same photos again.")
                case .alreadyLinked:
                    note("Each ID can verify one Hey account. Use an ID that isn't linked to another account.")
                case .expired, .other:
                    // Day 4: no portrait found on the card (server PORTRAIT_REASON, a retry that costs no attempt)
                    if let tip = idPortraitHint(r.reason) { note(tip) }
                }
                if let n = model.verifyStatus?.attemptsLeft {
                    Text(n == 1 ? "1 try left today." : "\(n) tries left today.").font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted)
                }
                Spacer(minLength: 0)
                // 7.1: which buttons an answer gets is `IdResult.actions` (pure, HeyTests/CoreTests); the first is the main one
                let actions = r.actions
                ForEach(Array(actions.enumerated()), id: \.offset) { i, a in
                    HeyButton(a.title, variant: i == 0 ? .white : .ghostLight, icon: icon(a), fullWidth: true) { perform(a) }
                }
            }
        }
    }

    private func icon(_ action: IdResult.Action) -> String? {
        switch action {
        case .editDob: return "calendar"
        case .editName: return "pencil"
        case .retake: return "camera"
        case .differentId: return nil
        }
    }

    private func perform(_ action: IdResult.Action) {
        switch action {
        case .editDob: editingDob = true
        case .editName: editingName = true
        case .retake: flow.retake()
        case .differentId: flow.changeType()
        }
    }

    private func note(_ text: String) -> some View {
        Text(text).font(HeyFont.body(14)).foregroundColor(HeyColors.onDarkMuted).fixedSize(horizontal: false, vertical: true)
    }

    private func nameRow(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label).font(HeyFont.body(13)).foregroundColor(HeyColors.onDarkMuted).frame(width: 96, alignment: .leading)
            Text(value).font(HeyFont.body(16, .semibold)).foregroundColor(.white)
        }
    }

    private func problem(_ text: String, _ sub: String?, canRetry: Bool) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Image(systemName: "exclamationmark.circle").font(.system(size: 40)).foregroundColor(HeyColors.alert)
            Text(text).font(HeyFont.display(HeyType.title)).foregroundColor(.white).fixedSize(horizontal: false, vertical: true)
            if let sub { Text(sub).font(HeyFont.body(14)).foregroundColor(HeyColors.onDarkMuted) }
            Spacer(minLength: 0)
            if canRetry {
                if flow.front != nil { HeyButton("Try again", variant: .white, icon: "arrow.clockwise", fullWidth: true, action: send) }
                HeyButton("Retake", variant: .ghostLight, icon: "camera", fullWidth: true) { flow.retake() }
            }
        }
    }

    private func heading(_ title: String, _ text: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(HeyFont.display(HeyType.title)).foregroundColor(.white).accessibilityAddTraits(.isHeader)
            Text(text).font(HeyFont.body(14)).foregroundColor(HeyColors.onDarkMuted).fixedSize(horizontal: false, vertical: true)
        }
    }

    typealias Side = IdFlow.Side
}

/// The ID check's good answers: Verified (name on the ID) / Under review.
struct IdResultView: View {
    let result: IdResult
    var onDark: Bool = true

    init(result: IdResult, onDark: Bool = true) {
        self.result = result
        self.onDark = onDark
    }

    private var fg: Color { onDark ? .white : HeyColors.ink }
    private var muted: Color { onDark ? HeyColors.onDarkMuted : HeyColors.slate }

    var body: some View {
        VStack(spacing: 14) {
            Image(systemName: result.verified ? "checkmark.seal.fill" : "hourglass")
                .font(.system(size: 64))
                .foregroundColor(result.verified ? (onDark ? HeyColors.ok : HeyColors.success) : HeyColors.brassBright)
                .padding(.top, 12)
            Text(result.verified ? "Verified" : "Under review")
                .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle)).foregroundColor(fg)
            if result.verified {
                if let name = result.nameOnId {
                    Text(name).font(HeyFont.body(19, .semibold)).foregroundColor(fg)
                }
                Text([IdDocType.label(for: result.docType), result.country].compactMap { $0 }.joined(separator: " · "))
                    .font(HeyFont.body(14)).foregroundColor(muted)
                Text("Your profile now shows the verified badge. The ID photos were deleted.")
                    .font(HeyFont.body(15)).foregroundColor(muted)
            } else {
                Text(result.reason ?? "A person will check your ID, usually within a day. You can use Hey meanwhile; the verified badge appears once it's approved.")
                    .font(HeyFont.body(15)).foregroundColor(muted)
                Text("Your ID photos are kept encrypted for at most 7 days for this, then deleted.")
                    .font(HeyFont.body(13)).foregroundColor(muted)
            }
        }
        .multilineTextAlignment(.center)
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity)
        .accessibilityElement(children: .combine)
    }
}

/// "Edit name" after "Name doesn't match your profile": saves the profile name, then checks the same photos again.
struct EditNameSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    let nameOnId: String?
    let onSaved: () -> Void
    @State private var name = ""
    @State private var busy = false
    @State private var error: String?

    init(nameOnId: String?, onSaved: @escaping () -> Void) {
        self.nameOnId = nameOnId
        self.onSaved = onSaved
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            SheetHeading("Your name").padding(.horizontal, -HeySpace.gutter)
            Text("Use your name as it is written on your ID. Everyone on Hey sees this name.")
                .font(HeyFont.body(14)).foregroundColor(HeyColors.slate).fixedSize(horizontal: false, vertical: true)
            HeyTextField(label: "Full name", text: Binding(get: { name }, set: { name = String($0.prefix(80)); error = nil }),
                         contentType: .name, capitalization: .words, isError: error != nil, onSubmit: save)
            if let id = nameOnId, !id.isEmpty, id != name {
                Button { name = id } label: {
                    Text("Use “\(id)”").font(HeyFont.body(15, .semibold)).foregroundColor(HeyColors.cobalt).frame(minHeight: 44)
                }
            }
            FieldError(text: error)
            Spacer(minLength: 0)
            HeyButton("Save and check again", enabled: !name.trimmingCharacters(in: .whitespaces).isEmpty,
                      fullWidth: true, loading: busy, action: save)
        }
        .padding(HeySpace.gutter)
        .background(HeyColors.surface.ignoresSafeArea())
        .onAppear { if name.isEmpty { name = model.me?.name ?? "" } }
        .interactiveDismissDisabled(busy)
    }

    private func save() {
        guard !busy else { return }
        busy = true
        Task {
            do {
                try await model.updateName(name)
                busy = false
                dismiss()
                onSaved()
            } catch let e as ApiError where e.isUnauthorized {
                busy = false
                dismiss()
                model.sessionEnded()
            } catch {
                busy = false
                self.error = (error as? ApiError)?.message ?? "Couldn't save the name. Try again."
            }
        }
    }
}

/// 7.1 the date of birth, from the ID check: before it starts (accounts without one, or the server's 409 "Add your
/// date of birth first") and "Edit date of birth" after "Date of birth doesn't match your profile". `recheck`: there
/// are photos that get checked again once it is saved.
struct EditDobSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    let recheck: Bool
    let onSaved: () -> Void
    @State private var dob: Date?
    @State private var seeded = false
    @State private var busy = false
    @State private var error: String?

    init(recheck: Bool, onSaved: @escaping () -> Void) {
        self.recheck = recheck
        self.onSaved = onSaved
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            SheetHeading("Your date of birth").padding(.horizontal, -HeySpace.gutter)
            Text("Use the date of birth printed on your ID. Only you can see it.")
                .font(HeyFont.body(14)).foregroundColor(HeyColors.slate).fixedSize(horizontal: false, vertical: true)
            DobField(date: Binding(get: { dob }, set: { dob = $0; error = nil }))
            FieldError(text: error)
            Spacer(minLength: 0)
            HeyButton(recheck ? "Save and check again" : "Save", enabled: Dob.isValid(dob),
                      fullWidth: true, loading: busy, action: save)
        }
        .padding(HeySpace.gutter)
        .background(HeyColors.surface.ignoresSafeArea())
        .onAppear {
            guard !seeded else { return }
            seeded = true
            dob = Dob.parse(model.me?.dob)
        }
        .interactiveDismissDisabled(busy)
    }

    private func save() {
        guard !busy, let dob else { return }
        busy = true
        Task {
            do {
                try await model.updateDob(dob)
                busy = false
                dismiss()
                onSaved()
            } catch let e as ApiError where e.isUnauthorized {
                busy = false
                dismiss()
                model.sessionEnded()
            } catch {
                busy = false
                self.error = (error as? ApiError)?.message ?? "Couldn't save the date of birth. Try again."
            }
        }
    }
}
