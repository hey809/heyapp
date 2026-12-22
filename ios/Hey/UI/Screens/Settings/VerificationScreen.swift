import SwiftUI

// MARK: - verification (6.0)

/**
 * Settings → Verification: the server's status for the face check and the ID check (`GET /api/verify/status`), a way
 * to do or redo each, and in plain words what is stored. The badge comes only from these server checks.
 */
struct VerificationSettingsView: View {
    @EnvironmentObject var model: AppModel
    @State private var flow: VerifyFlowKind? = nil

    var body: some View {
        let st = model.verifyStatus
        let me = model.me
        VStack(spacing: 0) {
            ScreenTopBar("Verification", onBack: { model.back() })
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    HStack(spacing: 12) {
                        if me?.verified == true { SealBadge(size: 28) } else {
                            Image(systemName: "checkmark.seal").font(.system(size: 26)).foregroundColor(HeyColors.slateLight)
                        }
                        VStack(alignment: .leading, spacing: 2) {
                            Text(me?.verified == true ? "Your profile is verified" : "Not verified yet")
                                .font(HeyFont.body(HeyType.headline, .semibold)).foregroundColor(HeyColors.ink)
                            Text("Verification is optional. It adds the verified badge so people know it's really you.")
                                .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(HeySpace.gutter)

                    SectionHeader("Face check")
                    SettingsRow(icon: "faceid", title: faceTitle(st, me), subtitle: faceSubtitle(st, me), action: nil) {
                        if me?.faceVerified == true { SealBadge(size: 18) }
                    }
                    HeyButton(me?.faceVerified == true ? "Redo the face check" : (st?.face == "failed" ? "Try the face check again" : "Do the face check"),
                              variant: me?.faceVerified == true ? .outline : .primary, small: true, icon: "faceid",
                              enabled: canTry(st)) { flow = .face }
                        .padding(.horizontal, HeySpace.gutter)
                        .padding(.bottom, 8)

                    SectionHeader("ID check")
                    SettingsRow(icon: "person.text.rectangle", title: idTitle(st, me), subtitle: idSubtitle(st, me), action: nil) {
                        if me?.idVerified == true { SealBadge(size: 18) }
                    }
                    if me?.idVerified != true && st?.idInReview != true {
                        HeyButton(st?.id == "failed" ? "Try the ID check again" : "Verify your ID", small: true,
                                  icon: "person.text.rectangle", enabled: me?.faceVerified == true && canTry(st)) { flow = .id }
                            .padding(.horizontal, HeySpace.gutter)
                            .padding(.bottom, 4)
                        if me?.faceVerified != true {
                            Text("Do the face check first. The ID's photo is compared with it.")
                                .font(HeyFont.body(HeyType.caption)).foregroundColor(HeyColors.slate)
                                .padding(.horizontal, HeySpace.gutter)
                        }
                    }
                    if let n = st?.attemptsLeft {
                        Text(n == 0 ? "No tries left today. Try again tomorrow." : (n == 1 ? "1 try left today." : "\(n) tries left today."))
                            .font(HeyFont.body(HeyType.caption)).foregroundColor(HeyColors.slate)
                            .padding(.horizontal, HeySpace.gutter)
                            .padding(.top, 8)
                    }

                    SectionHeader("What is stored")
                    ForEach(VerifyCopy.stored.indices, id: \.self) { i in
                        let item = VerifyCopy.stored[i]
                        VStack(alignment: .leading, spacing: 3) {
                            Text(item.0).font(HeyFont.body(15, .semibold)).foregroundColor(HeyColors.ink)
                            Text(item.1).font(HeyFont.body(14)).foregroundColor(HeyColors.slate)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(.horizontal, HeySpace.gutter)
                        .padding(.vertical, 8)
                        .accessibilityElement(children: .combine)
                    }
                    if let u = st?.updatedAt, let d = HeyTime.parse(u) {
                        Text("Last change \(HeyTime.longDate(d))")
                            .font(HeyFont.body(HeyType.caption)).foregroundColor(HeyColors.slateLight)
                            .padding(HeySpace.gutter)
                    }
                }
                .padding(.bottom, 40)
            }
            .refreshable { await reload() }
        }
        .background(HeyColors.surface)
        .onAppear { model.refreshVerifyStatus() }
        .fullScreenCover(item: $flow) { kind in
            VerifyFlowSheet(kind: kind) {
                flow = nil
                Task { await reload() }
            }
            .environmentObject(model)
        }
    }

    private func reload() async {
        model.refreshVerifyStatus()
        try? await model.reloadMe()
    }

    private func canTry(_ st: VerifyStatus?) -> Bool { (st?.attemptsLeft ?? 1) > 0 }

    private func faceTitle(_ st: VerifyStatus?, _ me: Me?) -> String {
        if me?.faceVerified == true || st?.facePassed == true { return "Passed" }
        if st?.face == "failed" { return "Didn't pass" }
        return "Not done"
    }

    private func faceSubtitle(_ st: VerifyStatus?, _ me: Me?) -> String {
        if me?.faceVerified == true || st?.facePassed == true { return "An encrypted face template is kept to re-check you" }
        return "A live check with the front camera"
    }

    private func idTitle(_ st: VerifyStatus?, _ me: Me?) -> String {
        if me?.idVerified == true || st?.idVerified == true {
            return st?.nameOnId.map { "Verified · \($0)" } ?? "Verified"
        }
        switch st?.id {
        case "review": return "Under review"
        case "failed": return "Didn't pass"
        default: return "Not done"
        }
    }

    private func idSubtitle(_ st: VerifyStatus?, _ me: Me?) -> String {
        if let t = IdDocType.label(for: st?.docType), st?.id != "none" { return t }
        if st?.idInReview == true { return "A person is checking it, usually within a day" }
        return "Aadhaar, passport, national ID card or driving licence"
    }
}

/// Which check Settings opened.
enum VerifyFlowKind: String, Identifiable {
    case face, id
    var id: String { rawValue }
}

/// Full-screen face or ID check from Settings, with Close / Done.
struct VerifyFlowSheet: View {
    @EnvironmentObject var model: AppModel
    let kind: VerifyFlowKind
    let onClose: () -> Void
    @State private var answered = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                IconBtn("xmark", label: "Close", tint: .white, action: onClose)
                Text(kind == .face ? "Face check" : "ID check").font(HeyFont.body(17, .semibold)).foregroundColor(.white)
                Spacer()
                if answered {
                    Button("Done", action: onClose).font(HeyFont.body(16, .semibold)).foregroundColor(.white).frame(minHeight: 44)
                }
            }
            .padding(.horizontal, 4)
            .padding(.trailing, 12)
            .frame(height: HeySpace.barHeight)
            Group {
                switch kind {
                case .face:
                    FaceCheckView(mode: .enroll, onDark: true, consented: model.verifyStatus?.consented ?? false,
                                  onPassed: onClose)
                case .id:
                    IdCheckView(onResult: { r in
                        model.idChecked(r)
                        answered = r.verified || r.inReview
                    })
                }
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 16)
        }
        .background(HeyColors.ink.ignoresSafeArea())
        .toastHost(model.toast)
        // Day 4: the face and ID cameras only work upright (portrait frames and guides): hold portrait while open.
        .portraitOnly()
    }
}
