import SwiftUI
import PhotosUI

// MARK: - the shared LinkedIn-style layout

/// What the profile header shows.
struct ProfileFacts {
    var id: String
    var name: String
    var hasPhoto: Bool
    var verified: Bool
    var username: String?
    var headline: String
    var title: String
    var company: String
    var location: String
    var website: String
    var online: Bool = false
}

/// What a tap on the profile photo does (a wrapper, so the shell's trailing closures can't bind to it).
struct AvatarTap {
    let run: () -> Void
}

/**
 * Ink band (120 pt) under the status bar with back + ⋮, a 96 pt avatar overlapping its edge, the name in Display with
 * the identity seal, @username, headline, "Title at Company · Location", website; then `actions` and `sections`.
 */
struct ProfileShell<MenuContent: View, Actions: View, Sections: View>: View {
    @EnvironmentObject var model: AppModel
    let facts: ProfileFacts
    var avatarBadge: Bool = false
    var avatarTap: AvatarTap? = nil
    @ViewBuilder let menu: () -> MenuContent
    @ViewBuilder let actions: () -> Actions
    @ViewBuilder let sections: () -> Sections

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                ZStack(alignment: .top) {
                    HeyColors.ink.frame(height: 120)
                    HStack(spacing: 0) {
                        IconBtn("chevron.backward", label: "Back", tint: .white) { model.back() }
                        Spacer()
                        Menu { menu() } label: { BarMenuLabel() }
                            .accessibilityLabel("More options")
                    }
                    .padding(.horizontal, 4)
                    .frame(height: HeySpace.barHeight)
                }
                avatar
                    .padding(.leading, HeySpace.gutter)
                    .padding(.top, -48)
                header
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.top, 10)
                actions()
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.top, 16)
                    .padding(.bottom, 8)
                sections()
            }
            .padding(.bottom, 40)
            .background(HeyColors.surface)
        }
        .background(
            VStack(spacing: 0) {
                HeyColors.ink.frame(height: 320)
                HeyColors.surface
            }
            .ignoresSafeArea()
        )
        .refreshable { model.refreshAll() }
    }

    private var avatar: some View {
        Button { avatarTap?.run() } label: {
            AvatarImage(id: facts.id, name: facts.name, hasPhoto: facts.hasPhoto, size: HeySpace.profileAvatar,
                        online: facts.online)
                .padding(4)
                .background(Circle().fill(Color.white))
                .overlay(alignment: .bottomTrailing) {
                    if avatarBadge {
                        Image(systemName: "camera.fill")
                            .font(.system(size: 12))
                            .foregroundColor(.white)
                            .frame(width: 30, height: 30)
                            .background(Circle().fill(HeyColors.ink))
                            .overlay(Circle().stroke(Color.white, lineWidth: 2))
                    }
                }
        }
        .buttonStyle(PressFadeStyle())
        .disabled(avatarTap == nil)
        .accessibilityLabel(avatarBadge ? "Change profile photo" : facts.name)
    }

    private var header: some View {
        let role: String = {
            if !facts.title.isEmpty && !facts.company.isEmpty { return "\(facts.title) at \(facts.company)" }
            return facts.title.isEmpty ? facts.company : facts.title
        }()
        let roleLine = [role, facts.location].filter { !$0.isEmpty }.joined(separator: " · ")
        return VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Text(facts.name.isEmpty ? "Hey user" : facts.name)
                    .font(HeyFont.display(HeyType.hero, relativeTo: .title))
                    .tracking(-0.3)
                    .foregroundColor(HeyColors.ink)
                    .accessibilityAddTraits(.isHeader)
                if facts.verified { SealBadge(size: 20, accessibilityText: "Verified: face and ID checked") }
            }
            if let u = facts.username, !u.isEmpty {
                Text("@\(u)").font(HeyFont.mono(13)).foregroundColor(HeyColors.slate)
            }
            if !facts.headline.isEmpty {
                Text(facts.headline).font(HeyFont.body(HeyType.body)).foregroundColor(HeyColors.ink)
            }
            if !roleLine.isEmpty {
                Text(roleLine).font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
            }
            if !facts.website.isEmpty, let url = URL(string: facts.website.hasPrefix("http") ? facts.website : "https://\(facts.website)") {
                Link(destination: url) {
                    Text(facts.website.replacingOccurrences(of: "https://", with: "").replacingOccurrences(of: "http://", with: ""))
                        .font(HeyFont.body(HeyType.secondary, .medium))
                        .foregroundColor(HeyColors.cobalt)
                        .lineLimit(1)
                        .frame(minHeight: HeySpace.touch, alignment: .leading)
                }
                .accessibilityHint("Opens the website")
            }
        }
    }
}

/// A plain section block: header + content.
struct ProfileSection<Content: View>: View {
    let title: String
    @ViewBuilder let content: () -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            SectionHeader(title)
            content()
        }
    }
}

/// A round outlined icon button next to the main action (voice / video call, share).
struct CircleOutlineButton: View {
    let icon: String
    let label: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: icon)
                .font(.system(size: 18))
                .foregroundColor(HeyColors.ink)
                .frame(width: 50, height: 50)
                .overlay(Circle().stroke(HeyColors.lineStrong, lineWidth: 1))
                .contentShape(Circle())
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel(label)
    }
}

// MARK: - someone's profile

/// Someone's profile: relation-driven actions, About, Experience, Connection (pair alias), line, permissions, mute,
/// report, block, disconnect.
struct ProfileView: View {
    @EnvironmentObject var model: AppModel
    let userId: String
    @State private var confirm: ConfirmSpec? = nil
    @State private var report: ReportTarget? = nil

    var body: some View {
        let p = model.profiles[userId]
        let contact = model.contact(userId)
        if p == nil && contact == nil {
            VStack(spacing: 0) {
                ScreenTopBar("Profile", onBack: { model.back() })
                LoadingState()
            }
            .background(HeyColors.surface)
        } else {
            profile(p, contact)
        }
    }

    private func profile(_ p: Profile?, _ contact: Contact?) -> some View {
        let name = p?.name ?? contact?.name ?? ""
        let first = firstName(name)
        let relation = p?.relation ?? "connected"
        let connected = relation == "connected"
        let muted = model.mutedChats.contains(userId)
        let online = connected && model.isOnline(userId, fallback: p?.online ?? contact?.online ?? false)
        let facts = ProfileFacts(id: userId, name: name, hasPhoto: p?.hasAvatar ?? contact?.hasAvatar ?? false,
                                 verified: p?.verified ?? contact?.verified ?? false,
                                 username: p?.username ?? contact?.username,
                                 headline: p?.headline ?? contact?.headline ?? "",
                                 title: p?.title ?? contact?.title ?? "", company: p?.company ?? contact?.company ?? "",
                                 location: p?.location ?? "", website: p?.website ?? "", online: online)
        return ProfileShell(facts: facts) {
            if connected {
                Button { model.open(.permissions(userId: userId)) } label: { Label("Permissions", systemImage: "slider.horizontal.3") }
                Button { model.toggleMute(userId) } label: { Label(muted ? "Unmute" : "Mute", systemImage: muted ? "bell" : "bell.slash") }
                Button { model.open(.line(userId: userId)) } label: { Label("Line & security code", systemImage: "lock.shield") }
            }
            Button { report = ReportTarget(userId: userId, name: name, ref: nil, selected: nil) } label: {
                Label("Report…", systemImage: "exclamationmark.bubble")
            }
            if relation == "blocked" {
                Button { model.unblock(userId, name: name) } label: { Label("Unblock", systemImage: "hand.raised.slash") }
            } else {
                Button(role: .destructive) { confirmBlock(name) } label: { Label("Block", systemImage: "hand.raised") }
            }
            if connected {
                Button(role: .destructive) { confirmDisconnect(name) } label: { Label("Disconnect", systemImage: "person.badge.minus") }
            }
        } actions: {
            actionRow(p, relation: relation, name: name)
        } sections: {
            if let bio = p?.bio, !bio.isEmpty {
                ProfileSection(title: "About") {
                    Text(bio).font(HeyFont.body(15)).foregroundColor(HeyColors.ink)
                        .padding(.horizontal, HeySpace.gutter)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if !facts.title.isEmpty || !facts.company.isEmpty {
                ProfileSection(title: "Experience") { ExperienceRow(title: facts.title, company: facts.company) }
            }
            if connected, !model.isSelf(userId) {
                connection(p, contact, first: first, online: online)
            }
            HeyDivider().padding(.top, 16)
            if connected {
                SettingsRow(icon: "lock.shield", title: "Line & security code",
                            subtitle: model.lineVerified(userId) ? "Sealed on this phone" : "Compare codes to seal it") {
                    model.open(.line(userId: userId))
                }
                SettingsRow(icon: "slider.horizontal.3", title: "Permissions", subtitle: "What \(first) can send you") {
                    model.open(.permissions(userId: userId))
                }
                SettingsRow(icon: muted ? "bell" : "bell.slash", title: muted ? "Unmute" : "Mute") { model.toggleMute(userId) }
            }
            SettingsRow(icon: "exclamationmark.bubble", title: "Report \(first)") {
                report = ReportTarget(userId: userId, name: name, ref: nil, selected: nil)
            }
            if relation != "blocked" {
                SettingsRow(icon: "hand.raised", title: "Block \(first)", danger: true) { confirmBlock(name) }
            }
            if connected {
                SettingsRow(icon: "person.badge.minus", title: "Disconnect", danger: true) { confirmDisconnect(name) }
            }
        }
        .confirmAlert($confirm)
        .heySheet(item: $report) { t in ReportSheet(target: t).environmentObject(model) }
    }

    @ViewBuilder private func actionRow(_ p: Profile?, relation: String, name: String) -> some View {
        let theirs = model.contact(userId)?.theirs ?? Policy()
        HStack(spacing: 8) {
            switch relation {
            case "connected":
                HeyButton("Message", icon: "bubble.left.fill", fullWidth: true) { model.open(.chat(userId: userId)) }
                if theirs.allowVoiceCalls {
                    CircleOutlineButton(icon: "phone", label: "Voice call") { model.startCall(userId, video: false) }
                }
                if theirs.allowVideoCalls {
                    CircleOutlineButton(icon: "video", label: "Video call") { model.startCall(userId, video: true) }
                }
            case "outgoing":
                HeyButton("Request sent", variant: .outline, fullWidth: true) {
                    guard let rid = p?.requestId else { return }
                    confirm = ConfirmSpec(title: "Withdraw request?", message: "\(firstName(name)) won't see your request any more.",
                                          confirmLabel: "Withdraw") { model.cancelRequest(requestId: rid, name: name) }
                }
            case "incoming":
                HeyButton("Accept", fullWidth: true) { if let rid = p?.requestId { model.accept(requestId: rid, name: name) } }
                HeyButton("Decline", variant: .outline, fullWidth: true) { if let rid = p?.requestId { model.decline(requestId: rid) } }
            case "blocked":
                HeyButton("Unblock", variant: .outline, fullWidth: true) { model.unblock(userId, name: name) }
            default:
                HeyButton("Connect", icon: "person.badge.plus", fullWidth: true) {
                    if let p { model.connect(p.asPerson) }
                }
            }
        }
    }

    private func connection(_ p: Profile?, _ contact: Contact?, first: String, online: Bool) -> some View {
        let alias = model.pairAlias(userId)
        let sealed = model.lineVerified(userId)
        let since = p?.connectedAt ?? contact?.connectedAt
        return ProfileSection(title: "Connection") {
            VStack(alignment: .leading, spacing: 10) {
                Button { model.open(.line(userId: userId)) } label: {
                    HStack(spacing: 10) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Pair alias").font(HeyFont.body(HeyType.caption)).foregroundColor(HeyColors.slate)
                            Text(alias ?? "PAIR-····-····-····-····").font(HeyFont.mono(15)).foregroundColor(HeyColors.ink)
                                .lineLimit(1).minimumScaleFactor(0.8)
                            Text(sealed ? "Sealed on this phone" : "Not verified yet")
                                .font(HeyFont.body(HeyType.caption, .medium))
                                .foregroundColor(sealed ? HeyColors.brass : HeyColors.slate)
                        }
                        Spacer(minLength: 0)
                        if sealed { SealBadge(size: 22, accessibilityText: "Line sealed") }
                    }
                    .padding(12)
                    .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground))
                }
                .buttonStyle(PressFadeStyle())
                .accessibilityHint("Opens the line page")
                if let since {
                    Text("Connected since \(HeyTime.longDate(since))").font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                }
                // Wave 3 (CI walk-30): a lone lower-case "offline" under "Connected since …" looked unfinished.
                Text(sentenceCase(online ? "online" : HeyTime.lastSeenText(contact?.lastSeen)))
                    .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                if contact?.theirs.requireFace == true {
                    Label("\(first) asks for a face check each time you open the chat", systemImage: "faceid")
                        .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                }
            }
            .padding(.horizontal, HeySpace.gutter)
        }
    }

    private func confirmBlock(_ name: String) {
        confirm = ConfirmSpec(title: "Block \(firstName(name))?",
                              message: "They can't message, call or find you, and the pair alias is deleted. You can unblock later in Settings.",
                              confirmLabel: "Block") { model.block(userId, name: name) }
    }

    private func confirmDisconnect(_ name: String) {
        confirm = ConfirmSpec(title: "Disconnect from \(firstName(name))?",
                              message: "Neither of you can message or call the other, and the pair alias is deleted. Reconnecting needs a new request.",
                              confirmLabel: "Disconnect") { model.removeContact(userId) }
    }
}

/// "Title" over "Company" with a briefcase.
struct ExperienceRow: View {
    let title: String
    let company: String

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            Image(systemName: "briefcase")
                .font(.system(size: 18))
                .foregroundColor(HeyColors.slate)
                .frame(width: 44, height: 44)
                .background(RoundedRectangle(cornerRadius: 10).fill(HeyColors.ground))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title.isEmpty ? company : title).font(HeyFont.body(HeyType.body, .semibold)).foregroundColor(HeyColors.ink)
                if !title.isEmpty && !company.isEmpty {
                    Text(company).font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, HeySpace.gutter)
        .accessibilityElement(children: .combine)
    }
}

// MARK: - permissions

/// What I allow them (switches) and what they allow me (read-only).
struct PermissionsView: View {
    @EnvironmentObject var model: AppModel
    let userId: String

    var body: some View {
        let name = model.contact(userId)?.name ?? model.profiles[userId]?.name ?? "This person"
        let first = firstName(name)
        VStack(spacing: 0) {
            ScreenTopBar("Permissions", subtitle: name, onBack: { model.back() })
            if let perms = model.permissions[userId] {
                ScrollView {
                    VStack(spacing: 0) {
                        SectionHeader("\(first) can send you")
                        toggle("bubble.left", "Messages", nil, perms.mine.allowMessages) { PolicyPatch(allowMessages: $0) }
                        toggle("photo", "Photos", "Including view-once photos", perms.mine.allowImages) { PolicyPatch(allowImages: $0) }
                        toggle("doc", "Files", nil, perms.mine.allowFiles) { PolicyPatch(allowFiles: $0) }
                        toggle("mic", "Voice notes", nil, perms.mine.allowAudio) { PolicyPatch(allowAudio: $0) }
                        toggle("video", "Videos", nil, perms.mine.allowVideo) { PolicyPatch(allowVideo: $0) }
                        SectionHeader("\(first) can call you")
                        toggle("phone", "Voice calls", nil, perms.mine.allowVoiceCalls) { PolicyPatch(allowVoiceCalls: $0) }
                        toggle("video", "Video calls", nil, perms.mine.allowVideoCalls) { PolicyPatch(allowVideoCalls: $0) }
                        SectionHeader("Extra security")
                        toggle("faceid", "Face check every time", "\(first) must pass a face check before opening your chat",
                               perms.mine.requireFace) { PolicyPatch(requireFace: $0) }
                        SectionHeader("What \(first) allows you")
                        allowed("Messages", perms.theirs.allowMessages)
                        allowed("Photos", perms.theirs.allowImages)
                        allowed("Files", perms.theirs.allowFiles)
                        allowed("Voice notes", perms.theirs.allowAudio)
                        allowed("Videos", perms.theirs.allowVideo)
                        allowed("Voice calls", perms.theirs.allowVoiceCalls)
                        allowed("Video calls", perms.theirs.allowVideoCalls)
                        allowed("Face check before you open their chat", perms.theirs.requireFace, on: "Required", off: "Not required")
                    }
                    .padding(.bottom, 32)
                }
            } else {
                LoadingState()
            }
        }
        .background(HeyColors.surface)
    }

    private func toggle(_ icon: String, _ title: String, _ subtitle: String?, _ value: Bool, _ patch: @escaping (Bool) -> PolicyPatch) -> some View {
        SwitchRow(icon: icon, title: title, subtitle: subtitle,
                  isOn: Binding(get: { value }, set: { model.setPermission(userId, patch($0)) }))
    }

    private func allowed(_ label: String, _ on: Bool, on onLabel: String = "Allowed", off offLabel: String = "Not allowed") -> some View {
        HStack(spacing: 12) {
            Image(systemName: on ? "checkmark.circle.fill" : "xmark.circle")
                .foregroundColor(on ? HeyColors.success : HeyColors.slateLight)
                .accessibilityHidden(true) // "Allowed" / "Not allowed" says it in words
            Text(label).font(HeyFont.body(15)).foregroundColor(on ? HeyColors.ink : HeyColors.slate)
            Spacer(minLength: 8)
            Text(on ? onLabel : offLabel).font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
        }
        .padding(.horizontal, HeySpace.gutter)
        .frame(minHeight: 44)
        .accessibilityElement(children: .combine)
    }
}

// MARK: - my profile

/// My profile: same layout, Edit profile, change photo (PhotosPicker), contact info, invite code, verification.
struct MeView: View {
    @EnvironmentObject var model: AppModel
    @State private var photoItem: PhotosPickerItem? = nil
    @State private var showPicker = false
    @State private var photoSheet = false
    @State private var confirm: ConfirmSpec? = nil

    var body: some View {
        if let me = model.me {
            let facts = ProfileFacts(id: me.id, name: me.name, hasPhoto: me.hasAvatar, verified: me.verified, username: me.username,
                                     headline: me.headline, title: me.title, company: me.company, location: me.location,
                                     website: me.website)
            ProfileShell(facts: facts, avatarBadge: true, avatarTap: AvatarTap { photoTapped(me) }) {
                Button { model.open(.editProfile) } label: { Label("Edit profile", systemImage: "pencil") }
                Button { photoTapped(me) } label: { Label("Change photo", systemImage: "camera") }
                Button { model.open(.myCode) } label: { Label("Invite code & QR", systemImage: "qrcode") }
                Button { model.open(.settings) } label: { Label("Settings", systemImage: "gearshape") }
            } actions: {
                HStack(spacing: 8) {
                    HeyButton("Edit profile", variant: .outline, icon: "pencil", fullWidth: true) { model.open(.editProfile) }
                    CircleOutlineButton(icon: "qrcode", label: "Invite code & QR") { model.open(.myCode) }
                }
            } sections: {
                ProfileSection(title: "About") {
                    if me.bio.isEmpty {
                        SettingsRow(icon: "plus", title: "Add a short bio") { model.open(.editProfile) }
                    } else {
                        Text(me.bio).font(HeyFont.body(15)).foregroundColor(HeyColors.ink)
                            .padding(.horizontal, HeySpace.gutter)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if !me.title.isEmpty || !me.company.isEmpty {
                    ProfileSection(title: "Experience") { ExperienceRow(title: me.title, company: me.company) }
                }
                ProfileSection(title: "Contact info") {
                    SettingsRow(icon: "phone", title: displayPhone(me.phone, dialCodes: model.countries.map(\.dialCode)),
                                subtitle: "Only your connections can call you", action: nil)
                    SettingsRow(icon: "qrcode", title: "Invite code & QR") { model.open(.myCode) }
                }
                ProfileSection(title: "Verification") {
                    statusRow("faceid", "Face check", me.faceVerified)
                    statusRow("person.text.rectangle", "ID check", me.idVerified)
                    SettingsRow(icon: "checkmark.seal", title: "Verification settings",
                                subtitle: "Do or redo the checks, see what is stored") { model.open(.verification) }
                }
            }
            .photosPicker(isPresented: $showPicker, selection: $photoItem, matching: .images)
            // The country list (for the phone number's spacing) is fetched once per run; after a restart it may not be.
            .onAppear { model.loadCountriesAndGeo() }
            .onChange(of: photoItem) { item in
                guard let item else { return }
                photoItem = nil
                Task {
                    if let data = try? await item.loadTransferable(type: Data.self) { model.setAvatar(imageData: data) }
                    else { model.showToast("Couldn't read that photo") }
                }
            }
            .heySheet(isPresented: $photoSheet) {
                VStack(spacing: 0) {
                    SheetHeading("Profile photo")
                    SettingsRow(icon: "photo", title: "Choose a new photo") {
                        photoSheet = false
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { showPicker = true }
                    }
                    SettingsRow(icon: "trash", title: "Remove photo", danger: true) {
                        photoSheet = false
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                            confirm = ConfirmSpec(title: "Remove photo?", message: "People will see your initials instead.",
                                                  confirmLabel: "Remove") { model.removeAvatar() }
                        }
                    }
                    Spacer(minLength: 0)
                }
            }
            .confirmAlert($confirm)
        } else {
            VStack(spacing: 0) {
                ScreenTopBar("My profile", onBack: { model.back() })
                LoadingState()
            }
            .background(HeyColors.surface)
        }
    }

    private func photoTapped(_ me: Me) {
        if me.hasAvatar { photoSheet = true } else { showPicker = true }
    }

    private func statusRow(_ icon: String, _ title: String, _ done: Bool, extra: String? = nil) -> some View {
        SettingsRow(icon: icon, title: title, subtitle: ([done ? "Verified" : "Not done"] + (extra.map { [$0] } ?? [])).joined(separator: " · "),
                    action: nil) {
            if done { SealBadge(size: 18) }
        }
    }
}

/**
 * Wave 3 (CI walk-36: "+919000000002"): my number with its country code set apart — "+91 90000 00002". The code is
 * the longest of the country list's dial codes (1–3 digits) that starts the number; ITU country codes never start
 * one another, so at most one fits. An Indian 10-digit number is grouped 5 + 5 as on the code step; any other number
 * keeps its digits together after the code. No list yet, no match, or not "+digits": shown as it is.
 */
func displayPhone(_ phone: String, dialCodes: [String]) -> String {
    guard phone.hasPrefix("+") else { return phone }
    let digits = String(phone.dropFirst())
    guard !digits.isEmpty, digits.allSatisfy({ $0.isASCII && $0.isNumber }) else { return phone }
    let codes = Set(dialCodes.map { String($0.filter { $0.isASCII && $0.isNumber }) }.filter { (1...3).contains($0.count) })
    guard let code = (1...3).reversed().map({ String(digits.prefix($0)) }).first(where: { codes.contains($0) && $0.count < digits.count })
    else { return phone }
    let rest = digits.dropFirst(code.count)
    if code == "91" && rest.count == 10 { return "+91 \(rest.prefix(5)) \(rest.dropFirst(5))" }
    return "+\(code) \(rest)"
}

// MARK: - edit profile

/// A label over a field on Ground (edit forms).
struct LabeledField: View {
    let label: String
    @Binding var text: String
    var placeholder: String = ""
    var multiline: Bool = false
    var capitalization: TextInputAutocapitalization = .sentences
    var keyboard: UIKeyboardType = .default
    var limit: Int = 100

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            // Night 2: VoiceOver named the field by its placeholder ("e.g. Founder, building Hey") and read the label
            // above it as separate text; the field now carries the label.
            Text(label).font(HeyFont.body(14)).foregroundColor(HeyColors.slate)
                .accessibilityHidden(true)
            GroundField(placeholder: placeholder.isEmpty ? label : placeholder, text: $text, multiline: multiline,
                        capitalization: capitalization, keyboard: keyboard, limit: limit, accessibilityName: label)
        }
    }
}

/// Name, @username (checked as you type), date of birth (7.1), headline, work, location, website, bio. Save in the top bar.
struct EditProfileView: View {
    @EnvironmentObject var model: AppModel
    @State private var name = ""
    @State private var username = ""
    @State private var headline = ""
    @State private var bio = ""
    @State private var company = ""
    @State private var title = ""
    @State private var location = ""
    @State private var website = ""
    @State private var dob: Date?
    @State private var loaded = false
    @State private var check: (available: Bool, reason: String?)? = nil
    @State private var saving = false

    private var unchangedUsername: Bool { username == (model.me?.username ?? "") }
    private var usernameOK: Bool { unchangedUsername || (username.count >= 3 && check?.available == true) }
    private var changed: Bool {
        guard let me = model.me else { return false }
        return name != me.name || username != (me.username ?? "") || headline != me.headline || bio != me.bio
            || company != me.company || title != me.title || location != me.location || website != me.website
            || dobPatch != nil
    }
    /// The date of birth to send: only when it isn't the one the account has.
    private var dobPatch: String? { Dob.patchValue(current: model.me?.dob, picked: dob) }
    private var dobOK: Bool { dob == nil || Dob.isValid(dob) }
    private var dobNote: String {
        guard model.me?.hasDob == true else { return "Must match your ID" }
        return model.me?.idVerified == true
            ? "Must match your ID. Changing it removes your verified badge until you verify your ID again."
            : "Must match your ID. If you change it, your ID has to be verified again."
    }
    private var canSave: Bool { !saving && changed && !name.trimmingCharacters(in: .whitespaces).isEmpty && usernameOK && dobOK }

    var body: some View {
        VStack(spacing: 0) {
            ScreenTopBar("Edit profile", onBack: { model.back() }) {
                Button(action: save) {
                    Text(saving ? "Saving…" : "Save")
                        .font(HeyFont.body(HeyType.body, .semibold))
                        .foregroundColor(canSave ? .white : HeyColors.onDarkMuted)
                        .padding(.horizontal, 12)
                        .frame(minHeight: HeySpace.touch)
                }
                .disabled(!canSave)
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    LabeledField(label: "Name", text: $name, capitalization: .words, limit: 80)
                    VStack(alignment: .leading, spacing: 6) {
                        // Night 2: filtered like the sign-up step (and Android's edit screen), and 32 like the server —
                        // the limit was 30, which cut a 31–32 character username short the moment the screen opened.
                        LabeledField(label: "Username", text: Binding(get: { username }, set: { username = cleanUsername($0) }),
                                     placeholder: "username", capitalization: .never, keyboard: .asciiCapable, limit: 32)
                        usernameHint
                    }
                    LabeledField(label: "Headline", text: $headline, placeholder: "e.g. Founder, building Hey", limit: 120)
                    DobField(date: $dob, hint: dobNote)
                    SectionHeader("Work").padding(.horizontal, -HeySpace.gutter)
                    LabeledField(label: "Title", text: $title, capitalization: .words)
                    LabeledField(label: "Company", text: $company, capitalization: .words)
                    LabeledField(label: "Location", text: $location, placeholder: "City, country", capitalization: .words)
                    LabeledField(label: "Website", text: $website, placeholder: "example.com", capitalization: .never,
                                 keyboard: .URL, limit: 200)
                    SectionHeader("About").padding(.horizontal, -HeySpace.gutter)
                    LabeledField(label: "Bio", text: $bio, placeholder: "A few lines about you and your work", multiline: true, limit: 1000)
                }
                .padding(.horizontal, HeySpace.gutter)
                .padding(.vertical, 16)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .background(HeyColors.surface)
        .onAppear(perform: fill)
        .task(id: username) {
            check = nil
            let u = username.trimmingCharacters(in: .whitespaces)
            guard !unchangedUsername, u.count >= 3 else { return }
            try? await Task.sleep(nanoseconds: 400_000_000)
            if Task.isCancelled { return }
            let r = await model.checkUsername(u)
            if !Task.isCancelled && u == username.trimmingCharacters(in: .whitespaces) { check = r }
        }
        .onChange(of: model.toast) { t in if saving && t != nil && t != "Profile saved" { saving = false } }
    }

    @ViewBuilder private var usernameHint: some View {
        let hint: (String, Color) = {
            if unchangedUsername { return ("This is your username", HeyColors.slate) }
            if username.count < 3 { return ("At least 3 letters, numbers, dots or underscores", HeyColors.slate) }
            guard let c = check else { return ("Checking…", HeyColors.slate) }
            return c.available ? ("@\(username) is available", HeyColors.success) : (c.reason ?? "Not available", HeyColors.danger)
        }()
        Text(hint.0).font(HeyFont.body(12)).foregroundColor(hint.1)
            .accessibilityAddTraits(.updatesFrequently)
    }

    private func fill() {
        guard !loaded, let me = model.me else { return }
        loaded = true
        name = me.name; username = me.username ?? ""; headline = me.headline; bio = me.bio
        company = me.company; title = me.title; location = me.location; website = me.website
        dob = Dob.parse(me.dob)
    }

    private func save() {
        guard canSave else { return }
        saving = true
        let t = { (s: String) in s.trimmingCharacters(in: .whitespacesAndNewlines) }
        let patch = MePatch(name: t(name), username: unchangedUsername ? nil : t(username), headline: t(headline), bio: t(bio),
                            company: t(company), title: t(title), location: t(location), website: t(website), dob: dobPatch)
        model.saveProfile(patch) {
            saving = false
            model.back()
        }
    }
}
