import SwiftUI

// MARK: - settings

/**
 * Settings: me, then Account · Privacy & security · Notifications · Chats · Devices · Help & legal · About, then the two
 * things that end the session (Sign out, Delete account) on their own at the bottom.
 *
 * Night 3 (IU5): the everyday switches (private account, read receipts, hiding Hey in recordings, who notifications
 * name) are switches right here instead of two screens down; every row that opens a screen has a chevron and a
 * one-line subtitle saying what is behind it; sections follow the order people look for things. Row titles are kept
 * (the CI walk opens them by name).
 */
struct SettingsView: View {
    @EnvironmentObject var model: AppModel
    @State private var confirm: ConfirmSpec? = nil
    @State private var editingServer = false
    @State private var newServer = ""
    @State private var about = false
    @State private var deleting = false
    @State private var maskSheet = false
    @State private var encryption = false
    /// Night 3 (mirrors Android): "Search settings" filters the rows by their words and section.
    @State private var query = ""

    var body: some View {
        let me = model.me
        VStack(spacing: 0) {
            ScreenTopBar("Settings", onBack: { model.back() })
            SearchField(text: $query, placeholder: "Search settings")
                .padding(.horizontal, HeySpace.gutter)
                .padding(.vertical, HeySpace.sm)
                .onChange(of: query) { v in if v.count > 40 { query = String(v.prefix(40)) } }
            ScrollView {
                VStack(spacing: 0) {
                    let f = SettingsFilter(query)
                    if let me, !f.active {
                        let sub = me.username.map { "@\($0)" } ?? (me.headline.isEmpty ? "View and edit your profile" : me.headline)
                        ListRow {
                            AvatarImage(id: me.id, name: me.name, hasPhoto: me.hasAvatar, size: 56)
                        } content: {
                            RowTitle(me.name.isEmpty ? "You" : me.name, verified: me.verified)
                            RowSubtitle(sub)
                        } trailing: {
                            Image(systemName: "chevron.forward").font(.system(size: 13, weight: .semibold)).foregroundColor(HeyColors.slateLight)
                                .accessibilityHidden(true)
                        }
                        .onTap { model.open(.me) }
                        .accessibilityHint("Opens your profile")
                    }

                    // Day 4: the owner asked for "My connections" as its own option (like WhatsApp); first in Account.
                    let account = ["verification face id seal verified check", "invite code qr share request",
                                   "my connections contacts people friends list everyone connected"]
                    if f.any("Account", account) { SectionHeader("Account") }
                    if f.matches("Account", account[2]) {
                        SettingsRow(icon: "person.2", title: "My connections", subtitle: "Everyone you're connected with", chevron: true) {
                            model.open(.connections)
                        }
                    }
                    if f.matches("Account", account[0]) {
                        SettingsRow(icon: "checkmark.seal", title: "Verification", subtitle: verificationSummary, chevron: true) {
                            model.open(.verification)
                        }
                    }
                    if f.matches("Account", account[1]) {
                        SettingsRow(icon: "qrcode", title: "Invite code & QR", subtitle: "How people send you a request", chevron: true) {
                            model.open(.myCode)
                        }
                    }

                    let privacy = ["app lock pin face id touch id passcode timeout",
                                   "private account hide search discoverable",
                                   "read receipts seen blue ticks",
                                   "hide screen recordings screenshots mirroring block",
                                   "privacy encryption photo last seen online about emergency wipe sos flip blocked people unblock"]
                    if f.any("Privacy & security", privacy) { SectionHeader("Privacy & security") }
                    if f.matches("Privacy & security", privacy[0]) {
                        SettingsRow(icon: "lock", title: "App lock", subtitle: lockSummary, chevron: true) { model.open(.lockSettings) }
                    }
                    if f.matches("Privacy & security", privacy[1]) {
                        SwitchRow(icon: "eye.slash", title: "Private account", subtitle: "Hide me from People search",
                                  isOn: Binding(get: { !(me?.discoverable ?? true) }, set: { model.setDiscoverable(!$0) }))
                    }
                    if f.matches("Privacy & security", privacy[2]) {
                        SwitchRow(icon: "checkmark.circle", title: "Read receipts", subtitle: "Let people see when you've read their messages",
                                  isOn: Binding(get: { me?.readReceipts ?? true }, set: { model.setReadReceipts($0) }))
                    }
                    if f.matches("Privacy & security", privacy[3]) {
                        SwitchRow(icon: "rectangle.dashed.badge.record", title: "Hide in screen recordings",
                                  subtitle: "Hey goes blank while the screen is recorded or mirrored",
                                  isOn: Binding(get: { model.blockScreenshots }, set: { model.setBlockScreenshots($0) }))
                    }
                    if f.matches("Privacy & security", privacy[4]) {
                        SettingsRow(icon: "lock.shield", title: "Privacy & encryption",
                                    subtitle: "Who sees your photo and last seen, emergency wipe, blocked people", chevron: true) {
                            model.open(.privacy)
                        }
                    }

                    let notifications = ["show who it's from sender preview notification alerts pop-up"]
                    if f.any("Notifications", notifications) {
                        SectionHeader("Notifications")
                        SwitchRow(icon: "bell.badge", title: "Show who it's from",
                                  subtitle: "Notifications name the sender, never what they wrote. Off: just \u{201C}New message\u{201D}.",
                                  isOn: Binding(get: { model.notifyMode == .sender },
                                                set: { model.chooseNotifyMode($0 ? .sender : .hidden) }))
                    }

                    let chats = ["scheduled messages later send queue", "voice mask notes calls disguise"]
                    if f.any("Chats", chats) { SectionHeader("Chats") }
                    if f.matches("Chats", chats[0]) {
                        SettingsRow(icon: "clock", title: "Scheduled messages", subtitle: "Messages waiting to be sent", chevron: true) {
                            model.open(.scheduled)
                        }
                    }
                    if f.matches("Chats", chats[1]) {
                        SettingsRow(icon: "theatermasks", title: "Voice mask", subtitle: model.voiceStyle.label, chevron: true) { maskSheet = true }
                    }

                    let devices = ["linked devices browser web computer laptop", "server address connection \(model.serverAddress)"]
                    if f.any("Devices", devices) { SectionHeader("Devices") }
                    if f.matches("Devices", devices[0]) {
                        SettingsRow(icon: "laptopcomputer.and.iphone", title: "Linked devices", subtitle: devicesSummary, chevron: true) {
                            model.open(.linkedDevices)
                        }
                    }
                    if f.matches("Devices", devices[1]) {
                        SettingsRow(icon: "server.rack", title: model.serverAddress,
                                    subtitle: model.isLive ? "Your Hey server · connected" : "Your Hey server · not connected, retrying…",
                                    chevron: true,
                                    action: { newServer = model.serverAddress; editingServer = true }) {
                            // 8.1: `control`, not `lineStrong` — the "not connected" dot was 1.52:1, i.e. not there.
                            // The subtitle says it in words too, so the dot is never the only signal.
                            Circle().fill(model.isLive ? HeyColors.online : HeyColors.control).frame(width: 8, height: 8)
                                .accessibilityHidden(true)
                        }
                        .accessibilityHint("Change the server address")
                    }

                    let help = ["support help contact", "privacy policy legal", "terms legal conditions",
                                "how hey protects your messages encryption security"]
                    if f.any("Help & legal", help) { SectionHeader("Help & legal") }
                    // 8.0: the pages the store listing links to, one tap from Settings — not two sheets deep.
                    if f.matches("Help & legal", help[0]) {
                        LegalLinkRow(icon: "questionmark.circle", title: "Support", page: .support, server: model.serverAddress)
                    }
                    if f.matches("Help & legal", help[1]) {
                        LegalLinkRow(icon: "hand.raised", title: "Privacy policy", page: .privacy, server: model.serverAddress)
                    }
                    if f.matches("Help & legal", help[2]) {
                        LegalLinkRow(icon: "doc.text", title: "Terms", page: .terms, server: model.serverAddress)
                    }
                    if f.matches("Help & legal", help[3]) {
                        SettingsRow(icon: "lock.doc", title: "How Hey protects your messages",
                                    subtitle: "What is encrypted and what the server sees", chevron: true) {
                            encryption = true
                        }
                    }

                    let aboutWords = ["about hey version"]
                    if f.any("About", aboutWords) {
                        SectionHeader("About")
                        SettingsRow(icon: "info.circle", title: "About Hey", subtitle: "Version \(appVersionText)", chevron: true) { about = true }
                    }

                    // The two ways out, apart from everything else and never next to a switch.
                    let leaving = ["sign out log out logout", "delete account erase remove close"]
                    if f.any("", leaving) { HeyDivider().padding(.top, HeySpace.xl) }
                    if f.matches("", leaving[0]) {
                        SettingsRow(icon: "rectangle.portrait.and.arrow.right", title: "Sign out", danger: true) {
                            confirm = ConfirmSpec(title: "Sign out?",
                                                  message: "You'll need a code sent to your phone to sign back in on this device.",
                                                  confirmLabel: "Sign out") {
                                                      Task { await model.unregisterPush(); model.signOut() }
                                                  }
                        }
                    }
                    if f.matches("", leaving[1]) {
                        SettingsRow(icon: "person.crop.circle.badge.xmark", title: "Delete account",
                                    subtitle: "Removes your profile, connections and messages for good", danger: true) { deleting = true }
                    }
                    if f.active && !f.any("Account", account) && !f.any("Privacy & security", privacy)
                        && !f.any("Notifications", notifications) && !f.any("Chats", chats) && !f.any("Devices", devices)
                        && !f.any("Help & legal", help) && !f.any("About", aboutWords) && !f.any("", leaving) {
                        EmptyState(icon: "magnifyingglass", title: "No settings found",
                                   message: "Try another word, like lock, blocked or notifications.")
                    }
                    if !f.active {
                        Text("Hey \(appVersionText)")
                            .heyFont(.caption)
                            .foregroundColor(HeyColors.slate)
                            .padding(.top, 20)
                    }
                }
                .padding(.bottom, 40)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .background(HeyColors.surface)
        .onAppear { if model.devices.isEmpty { model.refreshDevices() } }
        .confirmAlert($confirm)
        // Night 3 (SEC4/SEC2, High): changing where every message goes is a PIN-guarded action, like Delete and Wipe —
        // a borrowed, unlocked phone could otherwise be pointed at someone else's server in two taps.
        .sheet(isPresented: $editingServer) {
            ServerAddressSheet(initial: newServer)
                .environmentObject(model)
                .presentationDetents([.large])
                .presentationDragIndicator(.visible)
        }
        .heySheet(isPresented: $about) { AboutSheet().environmentObject(model) }
        .heySheet(isPresented: $maskSheet) { VoiceMaskSheet().environmentObject(model) }
        .sheet(isPresented: $encryption) {
            EncryptionInfoSheet().presentationDetents([.large]).presentationDragIndicator(.visible)
        }
        .sheet(isPresented: $deleting) {
            DeleteAccountSheet()
                .environmentObject(model)
                .presentationDetents([.large])
                .presentationDragIndicator(.visible)
        }
    }

    private var verificationSummary: String {
        guard let me = model.me else { return "Face and ID check" }
        if me.faceVerified && me.idVerified { return "Face and ID verified" }
        if model.verifyStatus?.idInReview == true { return "ID under review" }
        if me.faceVerified { return "Face verified · ID not yet" }
        return "Not verified · optional"
    }

    private var lockSummary: String {
        let s = model.appLock.lockAfterSeconds
        let after = lockOptions.first { $0.0 == s }?.1 ?? "After \(s / 60) minutes"
        return model.appLock.biometrics && AppLock.biometricsAvailable ? "\(after) · \(AppLock.biometryName)" : after
    }

    /// "This phone only" / "This phone and 1 browser".
    private var devicesSummary: String {
        let browsers = model.devices.filter { $0.kind != "phone" }.count
        if browsers == 0 { return "This phone only · link Hey for web" }
        return "This phone and \(browsers) \(browsers == 1 ? "browser" : "browsers")"
    }
}

/// Settings ▸ Server: the new address and the app PIN; `model.changeServer` only after the PIN checks out.
private struct ServerAddressSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let initial: String
    @State private var address = ""
    @State private var pin = ""
    @State private var error: String? = nil
    @State private var cooling = false

    private var ready: Bool {
        !address.trimmingCharacters(in: .whitespaces).isEmpty && pin.count >= 4 && !cooling
            && address.trimmingCharacters(in: .whitespacesAndNewlines) != model.serverAddress
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    SheetHeading("Server address").padding(.horizontal, -HeySpace.gutter)
                    IconBtn("xmark", label: "Close", tint: HeyColors.slate) { dismiss() }
                }
                Text("Every message goes through this server. Only change it to the address your Hey server shows; your session stays.")
                    .heyFont(.subheadline).foregroundColor(HeyColors.slate)
                    .fixedSize(horizontal: false, vertical: true)
                GroundField(placeholder: "https://hey.example.com", text: $address, capitalization: .never, keyboard: .URL, limit: 200)
                SecureField("", text: $pin, prompt: Text("App lock PIN").foregroundColor(HeyColors.slateLight))
                    .keyboardType(.numberPad)
                    .textContentType(.oneTimeCode)
                    .font(HeyFont.mono(16))
                    .padding(.horizontal, 16)
                    .frame(minHeight: 52)
                    .background(RoundedRectangle(cornerRadius: HeyRadius.lg).fill(HeyColors.ground))
                    .accessibilityLabel("App lock PIN")
                    .onChange(of: pin) { v in
                        let digits = String(v.filter(\.isNumber).prefix(6))
                        if digits != v { pin = digits }
                    }
                FieldError(text: error)
                HeyButton("Change server", enabled: ready, fullWidth: true, action: save)
                    .padding(.top, 4)
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, 16)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(HeyColors.surface)
        .onAppear {
            if address.isEmpty { address = initial }
            _ = coolDown(wrong: false)
        }
    }

    private func save() {
        guard ready else { return }
        if coolDown(wrong: false) { return }
        guard model.appLock.checkPin(pin) else {
            if coolDown(wrong: true) { return }
            Haptics.error()
            error = "That isn't your PIN."
            pin = ""
            return
        }
        model.changeServer(address)
        dismiss()
    }

    /// The stored PIN cool-down (as Delete account): nothing is checked while it runs, and the line counts down.
    private func coolDown(wrong: Bool) -> Bool {
        guard model.appLock.cooldownRemaining() > 0 else { return false }
        if wrong { Haptics.error() }
        pin = ""
        guard !cooling else { return true }
        cooling = true
        let m = model
        Task { @MainActor in
            await PinCooldown.run({ m.appLock.cooldownRemaining() }) { error = PinCooldown.message($0, wrong: wrong) }
            cooling = false
            error = nil
        }
        return true
    }
}

/// Settings search: every word typed must appear in the row's words or its section's title (as on Android).
struct SettingsFilter {
    let terms: [String]

    init(_ query: String) {
        terms = query.lowercased().split(whereSeparator: { $0 == " " || $0 == "\n" }).map(String.init).filter { !$0.isEmpty }
    }

    var active: Bool { !terms.isEmpty }

    func matches(_ section: String, _ words: String) -> Bool {
        guard active else { return true }
        let hay = "\(section) \(words)".lowercased()
        return terms.allSatisfy { hay.contains($0) }
    }

    func any(_ section: String, _ rows: [String]) -> Bool { rows.contains { matches(section, $0) } }
}

/// App lock timing choices: seconds → label.
let lockOptions: [(Int, String)] = [(0, "Immediately"), (60, "After 1 minute"), (300, "After 5 minutes"), (1800, "After 30 minutes")]

// MARK: - about

/// Version, legal links (from the server), how the encryption works.
struct AboutSheet: View {
    @EnvironmentObject var model: AppModel
    @State private var encryption = false

    var body: some View {
        ScrollView {
            VStack(spacing: 0) {
                HeyLogo(size: 56).padding(.top, 8)
                Text("Hey \(appVersionText)").font(HeyFont.body(HeyType.headline, .semibold)).foregroundColor(HeyColors.ink).padding(.top, 10)
                Text("End-to-end encrypted messaging").font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                    .padding(.bottom, 12)
                LegalLinkRow(icon: "hand.raised", title: "Privacy policy", page: .privacy, server: model.serverAddress)
                LegalLinkRow(icon: "doc.text", title: "Terms", page: .terms, server: model.serverAddress)
                LegalLinkRow(icon: "questionmark.circle", title: "Support", page: .support, server: model.serverAddress)
                SettingsRow(icon: "lock.shield", title: "How Hey protects your messages", chevron: true) { encryption = true }
                SettingsRow(icon: "doc.plaintext", title: "Protocol", subtitle: "PROTOCOL.md, in the Hey server folder", action: nil)
            }
        }
        .sheet(isPresented: $encryption) {
            EncryptionInfoSheet().presentationDetents([.large]).presentationDragIndicator(.visible)
        }
    }

}

/// Plain sentences: what is encrypted, what the server keeps, sealed lines, no backups, limits (PROTOCOL §6).
struct EncryptionInfoSheet: View {
    private let blocks: [(String, String)] = [
        ("Encrypted on this phone", "Messages, photos, videos, files and voice notes are locked on your phone before they leave it. Only the phones and linked browsers of the people in the chat can open them."),
        ("What the server keeps", "Who sent something to whom, when, how big it is and which device sent it. Profiles stay visible so people can find you. The server can't read what you send."),
        ("Sealed lines", "Every chat has a pair alias that both phones work out on their own. Compare codes in person and the line is sealed. A seal is kept on this phone only."),
        ("If a line is re-issued", "When someone reinstalls Hey or changes phones, their key changes. You'll see that their line was re-issued, and the seal comes off until you compare codes again."),
        ("No backups", "Your keys never leave this phone. If you delete Hey or lose the phone, old messages can't be opened again."),
        ("Limits", "Each message uses a fresh key, and the keys that receive messages change every week. Someone who stole this phone's current keys could open up to the last two weeks of messages sent to it."),
        ("Location lock and links", "A chat locked to a place is hidden on this phone elsewhere; the place never leaves the phone. Links are checked on this phone; only “Reveal real destination” asks your own server."),
        ("The details", "The full method is written down in PROTOCOL.md, in the Hey server folder."),
    ]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                SheetHeading("How Hey protects your messages")
                ForEach(blocks.indices, id: \.self) { i in
                    let b = blocks[i]
                    SectionHeader(b.0)
                    Text(b.1)
                        .font(HeyFont.body(15))
                        .foregroundColor(HeyColors.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, HeySpace.gutter)
                }
            }
            .padding(.top, 16)
            .padding(.bottom, 32)
        }
        .background(HeyColors.surface)
    }
}

// MARK: - delete account (App Store 5.1.1(v))

/// What is deleted, type DELETE + the app PIN, then `model.deleteAccount()`.
struct DeleteAccountSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    @State private var word = ""
    @State private var pin = ""
    @State private var error: String? = nil
    @State private var busy = false
    @State private var cooling = false

    private var ready: Bool { word.trimmingCharacters(in: .whitespaces) == "DELETE" && pin.count >= 4 && !busy && !cooling }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    SheetHeading("Delete account").padding(.horizontal, -HeySpace.gutter)
                    IconBtn("xmark", label: "Close", tint: HeyColors.slate) { dismiss() }
                }
                Text("This can't be undone.").font(HeyFont.body(HeyType.body, .semibold)).foregroundColor(HeyColors.danger)
                bullet("Your profile, username, invite code and connections")
                bullet("Your messages and files on the server, and your group memberships")
                bullet("Every linked device is signed out")
                bullet("Hey's keys and chats on this phone")
                Text("People you messaged keep what is already on their phones.")
                    .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                    .fixedSize(horizontal: false, vertical: true)
                GroundField(placeholder: "Type DELETE", text: $word, mono: true, capitalization: .characters,
                            keyboard: .asciiCapable, limit: 10)
                    .padding(.top, 8)
                SecureField("", text: $pin, prompt: Text("App lock PIN").foregroundColor(HeyColors.slateLight))
                    .keyboardType(.numberPad)
                    .textContentType(.oneTimeCode)
                    .font(HeyFont.mono(16))
                    .padding(.horizontal, 16)
                    .frame(minHeight: 52)
                    .background(RoundedRectangle(cornerRadius: 14).fill(HeyColors.ground))
                    .accessibilityLabel("App lock PIN")
                    .onChange(of: pin) { v in
                        let digits = String(v.filter(\.isNumber).prefix(6))
                        if digits != v { pin = digits }
                    }
                FieldError(text: error)
                HeyButton(busy ? "Deleting…" : "Delete account", variant: .danger, enabled: ready, fullWidth: true, action: delete)
                    .padding(.top, 4)
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, 16)
        }
        // The PIN's number pad has no return key: dragging the sheet's content puts it away.
        .scrollDismissesKeyboard(.interactively)
        .background(HeyColors.surface)
        .interactiveDismissDisabled(busy)
        .onAppear { _ = coolDown(wrong: false) }
    }

    private func bullet(_ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text("•").foregroundColor(HeyColors.danger)
            Text(text).font(HeyFont.body(15)).foregroundColor(HeyColors.ink).fixedSize(horizontal: false, vertical: true)
        }
    }

    private func delete() {
        guard ready else { return }
        if coolDown(wrong: false) { return }
        guard model.appLock.checkPin(pin) else {
            if coolDown(wrong: true) { return }
            Haptics.error()
            error = "That isn't your PIN."
            pin = ""
            return
        }
        busy = true
        error = nil
        Task {
            do {
                try await model.deleteAccount()
                // signed out: the whole app returns to sign-in, this sheet goes with it
            } catch let e as ApiError {
                busy = false
                error = e.message
            } catch {
                busy = false
                self.error = "Couldn't delete the account. Try again."
            }
        }
    }

    /// Night 2: during the stored PIN cool-down (`AppLock.cooldownRemaining`) nothing is checked — `checkPin` refuses
    /// without looking, which used to read as "That isn't your PIN". The button waits and the line says how long.
    /// Pass 3: counts down while it lasts (it can be minutes or an hour now), and is picked up when the screen opens.
    private func coolDown(wrong: Bool) -> Bool {
        guard model.appLock.cooldownRemaining() > 0 else { return false }
        if wrong { Haptics.error() }
        pin = ""
        guard !cooling else { return true }
        cooling = true
        let m = model
        Task { @MainActor in
            await PinCooldown.run({ m.appLock.cooldownRemaining() }) { error = PinCooldown.message($0, wrong: wrong) }
            cooling = false
            error = nil
        }
        return true
    }
}

// MARK: - privacy & encryption

/// Private account, read receipts, notification previews, voice mask, emergency wipe, flip to hide, recordings,
/// room check, scheduled messages, blocked people, how the encryption works.
struct PrivacyView: View {
    @EnvironmentObject var model: AppModel
    @State private var notifySheet = false
    @State private var maskSheet = false
    @State private var encryption = false

    var body: some View {
        let me = model.me
        VStack(spacing: 0) {
            ScreenTopBar("Privacy & encryption", onBack: { model.back() })
            ScrollView {
                VStack(spacing: 0) {
                    SectionHeader("Who sees you")
                    SwitchRow(icon: "eye.slash", title: "Private account", subtitle: "Hide me from People search",
                              isOn: Binding(get: { !(me?.discoverable ?? true) }, set: { model.setDiscoverable(!$0) }))
                    SwitchRow(icon: "checkmark.circle", title: "Read receipts", subtitle: "Let people see when you've read their messages",
                              isOn: Binding(get: { me?.readReceipts ?? true }, set: { model.setReadReceipts($0) }))
                    VisibilityPicker(icon: "person.crop.circle", title: "Profile photo to",
                                     value: me?.profilePhotoVisibility ?? "everyone") { model.setVisibility(.profilePhoto, $0) }
                    VisibilityPicker(icon: "clock", title: "Last seen & online to",
                                     value: me?.lastSeenVisibility ?? "everyone") { model.setVisibility(.lastSeen, $0) }
                    VisibilityPicker(icon: "text.alignleft", title: "About to",
                                     value: me?.aboutVisibility ?? "everyone") { model.setVisibility(.about, $0) }
                    SettingsRow(icon: "hand.raised", title: "Blocked people",
                                subtitle: model.blocked.isEmpty ? "Nobody" : peopleText(model.blocked.count), chevron: true) {
                        model.open(.blocked)
                    }
                    SectionHeader("Notifications and calls")
                    SettingsRow(icon: "bell.badge", title: "Notification previews",
                                subtitle: model.notifyMode == .sender ? "Sender only" : "Hidden", chevron: true) { notifySheet = true }
                    SettingsRow(icon: "theatermasks", title: "Voice mask", subtitle: model.voiceStyle.label, chevron: true) { maskSheet = true }
                    SectionHeader("If your phone is taken")
                    SettingsRow(icon: "trash.slash", title: "Emergency wipe", subtitle: sosSummary, chevron: true) { model.open(.sos) }
                    SettingsRow(icon: "iphone.and.arrow.forward", title: "Flip to hide",
                                subtitle: model.flipEnabled ? "On · \(model.decoyURL ?? "just lock")" : "Off", chevron: true) { model.open(.flipHide) }
                    SwitchRow(icon: "rectangle.dashed.badge.record", title: "Hide in screen recordings",
                              subtitle: "Hey goes blank while the screen is recorded or mirrored",
                              isOn: Binding(get: { model.blockScreenshots }, set: { model.setBlockScreenshots($0) }))
                    // 7.3 A: there is no switch here any more. The room check protects the person who SENT the
                    // photo, so the person looking at it cannot turn it off; this row only explains it.
                    SettingsRow(icon: "camera.metering.center.weighted", title: "Room check for view-once",
                                subtitle: "Always on: good light, your face in view, no other camera on the screen",
                                action: nil)
                    SectionHeader("Encryption")
                    SettingsRow(icon: "lock.shield", title: "How Hey protects your messages",
                                subtitle: "What is encrypted and what the server sees", chevron: true) { encryption = true }
                }
                .padding(.bottom, 40)
            }
        }
        .background(HeyColors.surface)
        .onAppear {
            model.refreshBlocked()
            model.refreshSos()
        }
        .heySheet(isPresented: $notifySheet) { NotifyModeSheet().environmentObject(model) }
        .heySheet(isPresented: $maskSheet) { VoiceMaskSheet().environmentObject(model) }
        .sheet(isPresented: $encryption) {
            EncryptionInfoSheet().presentationDetents([.large]).presentationDragIndicator(.visible)
        }
    }

    private var sosSummary: String {
        guard let sos = model.sos else { return "Delete your chats everywhere if you stop using Hey" }
        if sos.afterSeconds <= 0 { return "Off" }
        return "On · after \(sosLabel(sos.afterSeconds)) without sending a message"
    }
}

/// "3 days" for 259 200.
func sosLabel(_ seconds: Int) -> String {
    sosOptions.first { $0.seconds == seconds }?.label ?? "\(seconds / 86_400) days"
}

// MARK: - emergency wipe (5.1 §5)

/// Period picker (confirm the consequence before turning it on), I'm here, what a wipe deletes, wipe now.
struct SosView: View {
    @EnvironmentObject var model: AppModel
    @State private var confirm: ConfirmSpec? = nil
    @State private var wipeNow = false

    var body: some View {
        VStack(spacing: 0) {
            ScreenTopBar("Emergency wipe", onBack: { model.back() })
            if let sos = model.sos {
                content(sos)
            } else {
                LoadingState(text: "Checking with your Hey server…")
            }
        }
        .background(HeyColors.surface)
        .confirmAlert($confirm)
        .sheet(isPresented: $wipeNow) {
            WipeNowSheet().environmentObject(model).presentationDetents([.medium, .large]).presentationDragIndicator(.visible)
        }
    }

    private func content(_ sos: Sos) -> some View {
        let on = sos.afterSeconds > 0
        return ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: 8) {
                    Text(on ? "On · after \(sosLabel(sos.afterSeconds)) without sending a message" : "Off")
                        .font(HeyFont.body(HeyType.body, .semibold))
                        .foregroundColor(on ? HeyColors.danger : HeyColors.ink)
                    if on {
                        if let at = sos.wipeAt {
                            Text("Next wipe: \(HeyTime.longDate(at)), \(HeyTime.scheduleLabel(at))")
                                .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                        }
                        HeyButton("I'm here", variant: .outline, small: true) { model.sosCheckin() }
                            .accessibilityHint("Resets the clock without sending a message")
                    }
                }
                .padding(.horizontal, HeySpace.gutter)
                .padding(.top, 16)
                SectionHeader("Wipe after")
                ForEach(sosOptions.map { $0.seconds }, id: \.self) { secs in
                    ChoiceRow(label: secs == 0 ? "Off" : "\(sosLabel(secs)) without sending a message", selected: sos.afterSeconds == secs) {
                        guard secs != sos.afterSeconds else { return }
                        if secs == 0 {
                            model.setSosPeriod(seconds: 0)
                        } else {
                            confirm = ConfirmSpec(title: "Turn on emergency wipe?",
                                                  message: "If you don't send a message for \(sosLabel(secs)), Hey deletes your chats everywhere and signs you out. It can't be undone. You'll get a warning a day before.",
                                                  confirmLabel: "Turn on") { model.setSosPeriod(seconds: secs) }
                        }
                    }
                }
                SectionHeader("What a wipe deletes")
                Text("Every one-to-one message you sent or received, every group message you sent, their photos, files and voice notes, your scheduled messages and pins: on the server, on this phone and in your linked browsers. Your account, profile and connections stay.")
                    .font(HeyFont.body(HeyType.secondary))
                    .foregroundColor(HeyColors.slate)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, HeySpace.gutter)
                HeyDivider().padding(.top, 20)
                SettingsRow(icon: "trash", title: "Wipe everything now", subtitle: "Asks for WIPE and your PIN", danger: true) { wipeNow = true }
            }
            .padding(.bottom, 40)
        }
        .refreshable { model.refreshSos() }
    }
}

/// "Wipe everything now": type WIPE and the app PIN.
private struct WipeNowSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    @State private var word = ""
    @State private var pin = ""
    @State private var error: String? = nil
    @State private var cooling = false

    var body: some View {
        let ready = word.trimmingCharacters(in: .whitespaces) == "WIPE" && pin.count >= 4 && !cooling
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                SheetHeading("Wipe everything now?").padding(.horizontal, -HeySpace.gutter)
                Text("Your chats are deleted everywhere and every device is signed out. This can't be undone.")
                    .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                    .fixedSize(horizontal: false, vertical: true)
                GroundField(placeholder: "Type WIPE", text: $word, mono: true, capitalization: .characters, keyboard: .asciiCapable, limit: 8)
                SecureField("", text: $pin, prompt: Text("App lock PIN").foregroundColor(HeyColors.slateLight))
                    .keyboardType(.numberPad)
                    .font(HeyFont.mono(16))
                    .padding(.horizontal, 16)
                    .frame(minHeight: 52)
                    .background(RoundedRectangle(cornerRadius: 14).fill(HeyColors.ground))
                    .accessibilityLabel("App lock PIN")
                    .onChange(of: pin) { v in
                        let digits = String(v.filter(\.isNumber).prefix(6))
                        if digits != v { pin = digits }
                    }
                FieldError(text: error)
                HeyButton("Wipe everything", variant: .danger, enabled: ready, fullWidth: true) {
                    if coolDown(wrong: false) { return }
                    if model.sosWipeNow(pin: pin) { dismiss() } else if !coolDown(wrong: true) {
                        Haptics.error()
                        error = "That isn't your PIN."
                        pin = ""
                    }
                }
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, 16)
        }
        .scrollDismissesKeyboard(.interactively)
        .onAppear { _ = coolDown(wrong: false) }
    }

    /// Night 2: during the stored PIN cool-down (`AppLock.cooldownRemaining`) nothing is checked — `checkPin` refuses
    /// without looking, which used to read as "That isn't your PIN". The button waits and the line says how long.
    /// Pass 3: counts down while it lasts (it can be minutes or an hour now), and is picked up when the screen opens.
    private func coolDown(wrong: Bool) -> Bool {
        guard model.appLock.cooldownRemaining() > 0 else { return false }
        if wrong { Haptics.error() }
        pin = ""
        guard !cooling else { return true }
        cooling = true
        let m = model
        Task { @MainActor in
            await PinCooldown.run({ m.appLock.cooldownRemaining() }) { error = PinCooldown.message($0, wrong: wrong) }
            cooling = false
            error = nil
        }
        return true
    }
}

// MARK: - flip to hide (5.1 §6)

/// Face down → lock Hey and open the decoy site. iPhone can't open another app, so the decoy is a website.
struct FlipHideView: View {
    @EnvironmentObject var model: AppModel
    @State private var site = ""

    private let presets = ["https://www.google.com", "https://news.ycombinator.com", "https://en.wikipedia.org"]

    /// Day 4: how flip to hide works, in full (no em dashes: the owner wants none in the app).
    static let howItWorks = "How it works: while Hey is open on your screen, put the phone face down (on a table, for "
        + "example) and leave it there for half a second. Hey locks straight away and, if you picked one below, opens "
        + "your decoy site. It works with the rotation lock on or off. It doesn't hide Hey during a call, so you "
        + "can lay the phone down on speaker. It doesn't work while Hey is closed or in the "
        + "background, because iPhone only lets an app read its motion sensor while the app is open."

    var body: some View {
        let available = model.flipAvailable
        VStack(spacing: 0) {
            ScreenTopBar("Flip to hide", onBack: { model.back() })
            ScrollView {
                VStack(spacing: 0) {
                    SwitchRow(icon: "iphone.and.arrow.forward", title: "Flip to hide",
                              subtitle: available ? "Turn the phone face down to lock Hey and open your decoy site" : "This phone has no motion sensor",
                              isOn: Binding(get: { model.flipEnabled && available }, set: { on in
                                  model.setFlipHide(on)
                                  // Day 4: say how to try it, right where it was turned on.
                                  if on { model.showToast("Flip to hide is on. Put the phone face down to try it.") }
                              }),
                              enabled: available)
                    // Day 4 (the owner: "the flip to hide option is not working"): what it does and when, step by step.
                    SheetNote(FlipHideView.howItWorks)
                    SheetNote("Coming back to Hey needs your PIN. /hide in any chat does the same.")
                    SectionHeader("Decoy site")
                    ChoiceRow(label: "Just lock", detail: "Don't open anything", selected: model.decoyURL == nil) { model.setDecoy(url: nil) }
                    ForEach(presets, id: \.self) { p in
                        ChoiceRow(label: p.replacingOccurrences(of: "https://", with: ""), selected: model.decoyURL == p) { model.setDecoy(url: p) }
                    }
                    if let d = model.decoyURL, !presets.contains(d) {
                        ChoiceRow(label: d, selected: true) {}
                    }
                    HStack(spacing: 8) {
                        GroundField(placeholder: "Another site, https://…", text: $site, capitalization: .never, keyboard: .URL, limit: 200)
                        HeyButton("Use", enabled: !site.trimmingCharacters(in: .whitespaces).isEmpty) {
                            var s = site.trimmingCharacters(in: .whitespacesAndNewlines)
                            if !s.lowercased().hasPrefix("http") { s = "https://" + s }
                            model.setDecoy(url: s)
                            site = ""
                            model.showToast("Decoy site saved")
                        }
                    }
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.top, 8)
                }
                .padding(.bottom, 40)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .background(HeyColors.surface)
    }
}

// MARK: - scheduled messages (5.1 §7)

/// My pending messages in every chat: send now, open the chat, cancel.
struct ScheduledView: View {
    @EnvironmentObject var model: AppModel
    @State private var actionsFor: ScheduledItem? = nil
    @State private var confirm: ConfirmSpec? = nil

    var body: some View {
        VStack(spacing: 0) {
            ScreenTopBar("Scheduled messages", onBack: { model.back() })
            if !model.scheduledLoaded && model.scheduledItems.isEmpty {
                LoadingState()
            } else if model.scheduledItems.isEmpty {
                ScrollView {
                    EmptyState(icon: "clock", title: "Nothing scheduled",
                               message: "Touch and hold send in a chat, or type /schedule, to send a message later.")
                }
                .refreshable { model.refreshScheduled() }
            } else {
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(model.scheduledItems) { s in
                            ListRow {
                                Image(systemName: s.ref.isGroup ? "person.3" : "clock")
                                    .font(.system(size: 18))
                                    .foregroundColor(HeyColors.slate)
                                    .frame(width: HeySpace.listAvatar, height: HeySpace.listAvatar)
                                    .background(Circle().fill(HeyColors.ground))
                                    .accessibilityHidden(true)
                            } content: {
                                RowTitle(s.chatName)
                                RowSubtitle(s.preview)
                            } trailing: {
                                Text(HeyTime.scheduleLabel(s.deliverAt)).font(HeyFont.body(HeyType.caption)).foregroundColor(HeyColors.slate)
                            }
                            .onTap { actionsFor = s }
                            .overlay(alignment: .bottom) { InsetDivider() }
                        }
                    }
                }
                .refreshable { model.refreshScheduled() }
            }
        }
        .background(HeyColors.surface)
        .confirmAlert($confirm)
        .confirmationDialog(actionsFor.map { "\($0.chatName) · \(HeyTime.scheduleLabel($0.deliverAt))" } ?? "",
                            isPresented: Binding(get: { actionsFor != nil }, set: { if !$0 { actionsFor = nil } }),
                            titleVisibility: .visible, presenting: actionsFor) { s in
            Button("Send now") { model.sendScheduledNow(s.ref, messageId: s.id) }
            Button("Open chat") {
                if let gid = s.ref.groupId { model.open(.groupChat(groupId: gid)) }
                else if let uid = s.ref.userId { model.open(.chat(userId: uid)) }
            }
            Button("Cancel message", role: .destructive) {
                // let the action sheet go before the alert comes up
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                    confirm = ConfirmSpec(title: "Cancel this message?", message: "It won't be sent and is deleted from the server.",
                                          confirmLabel: "Cancel message") { model.cancelScheduled(s.ref, messageId: s.id) }
                }
            }
            Button("Close", role: .cancel) {}
        }
    }
}

// MARK: - blocked people

/// People I blocked, with Unblock.
struct BlockedView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            ScreenTopBar("Blocked people", onBack: { model.back() })
            ScrollView {
                if model.blocked.isEmpty {
                    EmptyState(icon: "hand.raised", title: "Nobody is blocked", message: "People you block can't message, call or find you.")
                } else {
                    LazyVStack(spacing: 0) {
                        ForEach(model.blocked) { p in
                            ListRow {
                                AvatarImage(id: p.id, name: p.name, hasPhoto: p.hasAvatar, size: HeySpace.listAvatar)
                            } content: {
                                RowTitle(p.name, verified: p.verified)
                                if !p.roleLine.isEmpty { RowSubtitle(p.roleLine) }
                            } trailing: {
                                HeyButton("Unblock", variant: .outline, small: true) { model.unblock(p.id, name: p.name) }
                            }
                        }
                    }
                }
            }
            .refreshable { model.refreshBlocked() }
        }
        .background(HeyColors.surface)
    }
}

// MARK: - linked devices (§4.2)

/// Link a browser by scanning its QR, my devices with fingerprints and state, confirm after a reinstall, sign out.
struct LinkedDevicesView: View {
    @EnvironmentObject var model: AppModel
    @State private var confirm: ConfirmSpec? = nil
    /// Night 3 (SEC4/SEC2, High): the browser being confirmed — its QR must be read by this phone's camera.
    @State private var scanning: Device? = nil

    var body: some View {
        let devices = model.devices.sorted { ($0.kind == "phone" ? 0 : 1) < ($1.kind == "phone" ? 0 : 1) }
        VStack(spacing: 0) {
            ScreenTopBar("Linked devices", onBack: { model.back() })
            List {
                VStack(spacing: 12) {
                    Image(systemName: "laptopcomputer.and.iphone").font(.system(size: 34)).foregroundColor(HeyColors.slate)
                        .accessibilityHidden(true)
                    Text("Use Hey in a browser: open Hey for web and scan its QR code.")
                        .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate).multilineTextAlignment(.center)
                    HeyButton("Link a device", icon: "qrcode.viewfinder") { model.open(.scan(mode: .link, target: nil)) }
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 20)
                .listRowSeparator(.hidden)
                SectionHeader("Signed in")
                    .listRowInsets(EdgeInsets())
                    .listRowSeparator(.hidden)
                ForEach(devices) { d in
                    deviceRow(d)
                        .listRowInsets(EdgeInsets())
                        .listRowSeparator(.hidden)
                        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                            if !d.current {
                                Button(role: .destructive) { confirmRemove(d) } label: { Label("Sign out", systemImage: "rectangle.portrait.and.arrow.right") }
                            }
                        }
                }
                if devices.allSatisfy({ $0.kind == "phone" }) {
                    Text("No browsers are linked.")
                        .font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
                        .listRowSeparator(.hidden)
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .refreshable { model.refreshDevices() }
        }
        .background(HeyColors.surface)
        .confirmAlert($confirm)
        .fullScreenCover(item: $scanning) { d in
            DeviceConfirmScanner(device: d).environmentObject(model)
        }
    }

    private func needsConfirming(_ d: Device) -> Bool { !d.current && d.kind != "phone" && !d.active && d.signPk != nil }

    private func deviceRow(_ d: Device) -> some View {
        let phone = d.kind == "phone"
        let state: String = {
            if d.current || phone { return "This phone" }
            if d.active { return "Active" }
            if needsConfirming(d) { return "Needs confirming" }
            return "Can't read messages"
        }()
        let seen = (!phone && d.lastSeen != nil) ? " · seen \(HeyTime.shortTime(d.lastSeen))" : ""
        let fp = model.fingerprintShort(d.signPk) ?? d.fingerprint
        return ListRow {
            Image(systemName: phone ? "iphone" : "laptopcomputer")
                .font(.system(size: 20))
                .foregroundColor(HeyColors.slate)
                .frame(width: HeySpace.listAvatar, height: HeySpace.listAvatar)
                .background(Circle().fill(HeyColors.ground))
        } content: {
            RowTitle(d.name)
            RowSubtitle(state + seen, color: needsConfirming(d) ? HeyColors.warn : HeyColors.slate)
            if let fp {
                Text(fp).font(HeyFont.mono(HeyType.caption, relativeTo: .caption)).foregroundColor(HeyColors.slate).lineLimit(1)
                    .accessibilityLabel("Fingerprint \(fp)")
            }
        } trailing: {
            if needsConfirming(d) {
                // Night 3 (SEC4/SEC2, High): one tap used to certify whatever key the server listed for this row. Confirm
                // now opens the camera: only the QR on that browser's own screen can confirm it.
                HeyButton("Confirm", small: true, icon: "qrcode.viewfinder") { scanning = d }
                    .accessibilityHint("Scan the QR code shown in that browser")
            }
        }
        .onLongPress { if !d.current { Haptics.press(); confirmRemove(d) } }
    }

    private func confirmRemove(_ d: Device) {
        confirm = ConfirmSpec(title: "Sign out \(d.name)?", message: "It's signed out right away. You can link it again by scanning its QR code.",
                              confirmLabel: "Sign out") { model.revokeDevice(d) }
    }
}

/**
 * Night 3 (SEC4/SEC2, High): confirming a browser after this phone's keys changed. The code is read by THIS phone's
 * camera off the browser's screen and handed to `model.confirmDeviceScanned`, which checks that the key in the code is
 * the key the server listed for `device` before certifying it. There is no typed or pasted path on purpose.
 */
private struct DeviceConfirmScanner: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let device: Device
    @State private var handled = false
    @State private var hint: String? = nil

    var body: some View {
        ZStack {
            QRScannerView { code in found(code) }
                .ignoresSafeArea()
            VStack(spacing: 0) {
                HStack(spacing: 0) {
                    IconBtn("xmark", label: "Cancel", tint: .white) { dismiss() }
                    Text("Confirm \(device.name)")
                        .heyFont(.screenTitle)
                        .foregroundColor(.white)
                        .lineLimit(1)
                        .accessibilityAddTraits(.isHeader)
                    Spacer()
                }
                .padding(.horizontal, 4)
                .frame(minHeight: HeySpace.barHeight)
                .background(Color.black.opacity(0.35).ignoresSafeArea(edges: .top))
                Spacer()
                Text(hint ?? (handled ? "Code found…" : "On \(device.name), open Hey for web and point the camera at the QR code it shows."))
                    .heyFont(.callout)
                    .foregroundColor(hint == nil ? .white : HeyColors.alert)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.updatesFrequently)
                    .padding(HeySpace.lg)
                    .frame(maxWidth: .infinity)
                    .background(Color.black.opacity(0.45).ignoresSafeArea(edges: .bottom))
            }
        }
        .background(HeyColors.stage.ignoresSafeArea())
    }

    private func found(_ raw: String) {
        guard !handled else { return }
        let code = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard code.hasPrefix("hey://link/") else { hint = "That isn't a Hey for web code."; return }
        handled = true
        hint = nil
        model.confirmDeviceScanned(device, code: code)
        dismiss()
    }
}

// MARK: - app lock

/// Face ID, lock timing, change PIN.
struct LockSettingsView: View {
    @EnvironmentObject var model: AppModel
    @State private var changing = false

    var body: some View {
        VStack(spacing: 0) {
            ScreenTopBar("App lock", onBack: { model.back() })
            ScrollView {
                VStack(spacing: 0) {
                    // Wave 3 (CI walk-38/39): greyed out with no reason given when the phone has none set up.
                    SwitchRow(icon: "faceid", title: AppLock.biometryName,
                              subtitle: AppLock.biometricsAvailable ? "Unlock Hey without the PIN"
                                                                    : "Not set up on this iPhone. Turn it on in the Settings app.",
                              isOn: Binding(get: { model.appLock.biometrics }, set: { model.setBiometricsEnabled($0) }),
                              enabled: AppLock.biometricsAvailable)
                    SectionHeader("Lock Hey")
                    ForEach(lockOptions.indices, id: \.self) { i in
                        let o = lockOptions[i]
                        ChoiceRow(label: o.1, selected: model.appLock.lockAfterSeconds == o.0) { model.setLockAfter(seconds: o.0) }
                    }
                    HeyDivider().padding(.top, 16)
                    SettingsRow(icon: "key", title: "Change PIN", subtitle: "Asks for your current PIN first", chevron: true) { changing = true }
                }
                .padding(.bottom, 40)
            }
        }
        .background(HeyColors.surface)
        .fullScreenCover(isPresented: $changing) { ChangePinView().environmentObject(model) }
    }
}

/// Current PIN → new PIN → again.
private struct ChangePinView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    @State private var step = 0
    @State private var pin = ""
    @State private var first = ""
    @State private var error: String? = nil
    @State private var cooling = false

    var body: some View {
        PinShell(
            title: step == 0 ? "Enter your PIN" : (step == 1 ? "Choose a new PIN" : "Enter it again"),
            subtitle: step == 1 ? "4 to 6 digits." : nil,
            pin: pin,
            error: error,
            onDigit: { d in if !cooling && pin.count < (step == 2 ? first.count : 6) { pin.append(d); error = nil } },
            onDelete: { if !pin.isEmpty { pin.removeLast() } },
            primary: step == 2 ? "Save PIN" : "Continue",
            primaryEnabled: (step == 2 ? pin.count == first.count : pin.count >= 4) && !cooling,
            onPrimary: next,
            onBiometric: nil,
            // Night 3 (IU2): a way back to step 1 from the confirm step, without losing the screen.
            footer: step == 2 ? "Choose a different PIN" : nil,
            onFooter: step == 2 ? { pin = ""; first = ""; error = nil; step = 1 } : nil,
            // Night 3 (IU2): the confirm step shows as many dots as the PIN being confirmed; keys rest during a wait.
            dotCount: step == 2 ? first.count : 6,
            keysEnabled: !cooling
        )
        .overlay(alignment: .topLeading) {
            IconBtn("xmark", label: "Cancel", tint: .white) { dismiss() }.padding(8)
        }
        // Pass 3: a cool-down already running shows as soon as the screen opens, not after Continue.
        .onAppear { _ = coolDown(wrong: false) }
    }

    private func next() {
        switch step {
        case 0:
            if coolDown(wrong: false) { return }
            if model.appLock.checkPin(pin) { step = 1; pin = "" }
            else if !coolDown(wrong: true) { Haptics.error(); error = "Wrong PIN."; pin = "" }
        case 1:
            first = pin; pin = ""; step = 2
        default:
            if pin == first {
                model.changePin(pin)
                Haptics.success()
                dismiss()
            } else {
                // Night 3 (IU2): a slip on the second entry no longer throws the new PIN away — ask for it again.
                Haptics.error()
                error = "That doesn't match. Enter the new PIN again."
                pin = ""
            }
        }
    }

    /// Night 2: during the stored PIN cool-down (`AppLock.cooldownRemaining`) nothing is checked — `checkPin` refuses
    /// without looking, which used to read as "That isn't your PIN". The button waits and the line says how long.
    /// Pass 3: counts down while it lasts (it can be minutes or an hour now), and is picked up when the screen opens.
    private func coolDown(wrong: Bool) -> Bool {
        guard model.appLock.cooldownRemaining() > 0 else { return false }
        if wrong { Haptics.error() }
        pin = ""
        guard !cooling else { return true }
        cooling = true
        let m = model
        Task { @MainActor in
            await PinCooldown.run({ m.appLock.cooldownRemaining() }) { error = PinCooldown.message($0, wrong: wrong) }
            cooling = false
            error = nil
        }
        return true
    }
}

// MARK: - 6.1 visibility

/// Which visibility field to change.
enum VisibilityField { case profilePhoto, lastSeen, about }

/// The three visibility levels.
private let visibilityOptions: [(value: String, label: String)] = [
    ("everyone", "Everyone"),
    ("connections", "My connections"),
    ("nobody", "Nobody"),
]

/// A settings row that shows a Picker for "Everyone / My connections / Nobody".
struct VisibilityPicker: View {
    let icon: String
    let title: String
    let value: String
    let onChange: (String) -> Void

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: icon).font(.system(size: 19)).foregroundColor(HeyColors.slate).frame(width: 24)
                .accessibilityHidden(true)
            Text(title).font(HeyFont.body(HeyType.body)).foregroundColor(HeyColors.ink)
            Spacer(minLength: 8)
            Menu {
                ForEach(visibilityOptions, id: \.value) { option in
                    Button {
                        if option.value != value { onChange(option.value) }
                    } label: {
                        HStack {
                            Text(option.label)
                            if option.value == value { Image(systemName: "checkmark") }
                        }
                    }
                }
            } label: {
                HStack(spacing: 4) {
                    Text(visibilityOptions.first { $0.value == value }?.label ?? value)
                        .font(HeyFont.body(HeyType.secondary))
                        .foregroundColor(HeyColors.cobalt)
                    Image(systemName: "chevron.up.chevron.down")
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundColor(HeyColors.cobalt)
                        .accessibilityHidden(true)
                }
            }
        }
        .padding(.horizontal, HeySpace.gutter)
        .frame(minHeight: 56)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}
