import SwiftUI
import UIKit

// MARK: - the line page (PROTOCOL §6)

/// The sealed line with one person: pair alias in full, verify QR + "Scan their code", both people's devices with
/// fingerprints, sealed since, and the raw record the server holds for the last message.
struct LineView: View {
    @EnvironmentObject var model: AppModel
    let userId: String
    @State private var confirm: ConfirmSpec? = nil

    var body: some View {
        let first = model.contact(userId)?.first ?? model.profiles[userId]?.first ?? "them"
        let alias = model.pairAlias(userId)
        let line = model.lines[userId]
        let sealed = model.lineVerified(userId)
        let theirDevices = model.lineDevices[userId]
        let myDevices = model.me.flatMap { model.lineDevices[$0.id] }
        VStack(spacing: 0) {
            ScreenTopBar("Line with \(first)", onBack: { model.back() })
            ScrollView {
                VStack(spacing: 0) {
                    VStack(spacing: 8) {
                        if sealed { SealBadge(size: 36, accessibilityText: "Line sealed") }
                        Text(alias ?? "PAIR-····-····-····-····")
                            .font(HeyFont.mono(22, relativeTo: .title3))
                            .foregroundColor(HeyColors.ink)
                            .multilineTextAlignment(.center)
                            .lineLimit(2)
                            .minimumScaleFactor(0.7)
                            .textSelection(.enabled)
                            .accessibilityLabel(alias.map { "Pair alias \($0)" } ?? "Pair alias not known yet")
                        Text(status(alias: alias, theirDevices: theirDevices, line: line, sealed: sealed, first: first))
                            .font(HeyFont.body(HeyType.secondary, .medium))
                            .foregroundColor(sealed ? HeyColors.brass : HeyColors.slate)
                            .multilineTextAlignment(.center)
                        // Night 3: the one sentence that says why anyone would compare a string of letters.
                        Text("Both phones work out this pair alias on their own. If it's the same on \(first)'s phone, no one is in between you.")
                            .heyFont(.footnote)
                            .foregroundColor(HeyColors.slate)
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                        if model.lineHeld(userId) {
                            heldCard(first: first)
                        } else if model.lineReissued(userId) {
                            NoticePill(text: "\(first)'s line was re-issued. Verify again.", icon: "arrow.triangle.2.circlepath",
                                       color: HeyColors.danger, background: HeyColors.dangerBg)
                        }
                    }
                    .padding(.horizontal, 24)
                    .padding(.top, 24)
                    VStack(spacing: 12) {
                        if let qr = model.myVerifyQr() {
                            QRCodeImage(text: qr)
                                .frame(width: 200, height: 200)
                                .padding(14)
                                .background(RoundedRectangle(cornerRadius: 18).fill(Color.white))
                                .overlay(RoundedRectangle(cornerRadius: 18).stroke(HeyColors.line, lineWidth: 1))
                        } else {
                            ProgressView().frame(width: 228, height: 228)
                        }
                        Text(sealed ? "Sealed. Scan again any time \(first) gets a new phone."
                                    : "When you're together: \(first) scans this code, then you scan theirs. That seals the line.")
                            .font(HeyFont.body(13))
                            .foregroundColor(HeyColors.slate)
                            .multilineTextAlignment(.center)
                        HeyButton("Scan their code", icon: "qrcode.viewfinder") {
                            model.open(.scan(mode: .verify, target: userId))
                        }
                    }
                    .padding(.horizontal, 24)
                    .padding(.vertical, 20)
                    SectionHeader("\(first)'s devices")
                    deviceList(theirDevices, empty: theirDevices == nil ? "Loading…" : "No devices on the new Hey yet")
                    SectionHeader("Your devices")
                    deviceList(myDevices, empty: myDevices == nil ? "Loading…" : "No devices yet")
                    SectionHeader("What the server holds for this line")
                    Text("Who sent the last message, when and how big. Not what it says.")
                        .heyFont(.footnote)
                        .foregroundColor(HeyColors.slate)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, HeySpace.gutter)
                        .padding(.bottom, HeySpace.sm)
                    Text(model.lastServerView(userId) ?? "No messages yet.")
                        .font(HeyFont.mono(12, relativeTo: .caption))
                        .foregroundColor(HeyColors.ink)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                        .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground))
                        .padding(.horizontal, HeySpace.gutter)
                }
                .padding(.bottom, 32)
            }
            .refreshable { model.loadLine(userId, fresh: true) }
        }
        .background(HeyColors.surface)
        .confirmAlert($confirm)
    }

    /**
     * Night 3 (SEC4, S4): a line verified in person came back with a new key, so Hey holds every message to it. Same
     * words as the chat's banner: compare the code (the safe way: scan below) or accept the new key after a confirm.
     */
    private func heldCard(first: String) -> some View {
        VStack(alignment: .leading, spacing: HeySpace.sm) {
            HStack(alignment: .top, spacing: HeySpace.sm) {
                Image(systemName: "exclamationmark.shield.fill").font(.system(size: 16)).foregroundColor(HeyColors.warn)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Key changed, on hold")
                        .heyFont(.footnote)
                        .foregroundColor(HeyColors.warn)
                        .accessibilityAddTraits(.isHeader)
                    Text("\(first)'s security key changed since you verified it. Hey sends \(first) nothing until you compare codes again (scan below) or accept the new key.")
                        .heyFont(.caption)
                        .foregroundColor(HeyColors.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            HeyButton("Accept new key", small: true) {
                confirm = ConfirmSpec(title: "Accept \(first)'s new key?",
                                      message: "Do this if you know \(first) changed phones or reinstalled Hey. Your messages are then sealed to the new key; the line is no longer verified until you compare codes again.",
                                      confirmLabel: "Accept new key") { model.acceptNewKey(userId) }
            }
        }
        .padding(HeySpace.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: HeyRadius.md, style: .continuous).fill(HeyColors.warnBg))
    }

    private func status(alias: String?, theirDevices: [DeviceKeys]?, line: KeyStore.Line?, sealed: Bool, first: String) -> String {
        if alias == nil && theirDevices?.isEmpty == true { return "\(first) hasn't opened the new Hey yet" }
        if alias == nil { return "Getting \(first)'s keys…" }
        if model.lineHeld(userId) { return "On hold: the key changed" }
        if sealed {
            let ms = line?.verifiedAt ?? 0
            return ms > 0 ? "Sealed since \(HeyTime.longDate(Date(timeIntervalSince1970: Double(ms) / 1000)))" : "Sealed on this phone"
        }
        return "Not verified yet"
    }

    @ViewBuilder private func deviceList(_ devices: [DeviceKeys]?, empty: String) -> some View {
        if let devices, !devices.isEmpty {
            ForEach(devices.sorted { ($0.kind == "phone" ? 0 : 1) < ($1.kind == "phone" ? 0 : 1) }) { d in
                let phone = d.kind == "phone"
                ListRow {
                    Image(systemName: phone ? "iphone" : "laptopcomputer")
                        .font(.system(size: 20))
                        .foregroundColor(HeyColors.slate)
                        .frame(width: HeySpace.listAvatar, height: HeySpace.listAvatar)
                        .background(Circle().fill(HeyColors.ground))
                } content: {
                    RowTitle(phone ? "Phone" : "Browser")
                    Text(HeyCrypto.fingerprintShort(d.signPk))
                        .font(HeyFont.mono(HeyType.caption, relativeTo: .caption))
                        .foregroundColor(HeyColors.slate)
                        .lineLimit(1)
                        .accessibilityLabel("Fingerprint \(HeyCrypto.fingerprintShort(d.signPk))")
                }
            }
        } else {
            Text(empty)
                .font(HeyFont.body(HeyType.secondary))
                .foregroundColor(HeyColors.slate)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, HeySpace.gutter)
                .padding(.vertical, 8)
        }
    }
}

// MARK: - invite code & QR

/// My invite code: QR (with my key: a scan seals the line), the code, share, scan, new code, pause; enter someone's code.
struct MyCodeView: View {
    @EnvironmentObject var model: AppModel
    @State private var confirm: ConfirmSpec? = nil
    @State private var typed = ""

    var body: some View {
        let alias = model.alias
        VStack(spacing: 0) {
            ScreenTopBar("Invite code & QR", onBack: { model.back() })
            ScrollView {
                VStack(spacing: 0) {
                    if let me = model.me {
                        HStack(spacing: 12) {
                            AvatarImage(id: me.id, name: me.name, hasPhoto: me.hasAvatar, size: 56)
                            VStack(alignment: .leading, spacing: 2) {
                                RowTitle(me.name.isEmpty ? "You" : me.name, verified: me.verified)
                                if let u = me.username { RowSubtitle("@\(u)") }
                            }
                            Spacer(minLength: 0)
                        }
                        .padding(.horizontal, HeySpace.gutter)
                        .padding(.top, 20)
                    }
                    codeCard(alias)
                    if let a = alias {
                        HStack(spacing: 0) {
                            ShareLink(item: shareText(a.alias)) {
                                VStack(spacing: 8) {
                                    Image(systemName: "square.and.arrow.up")
                                        .font(.system(size: 22))
                                        .foregroundColor(HeyColors.cobalt)
                                        .frame(width: 56, height: 56)
                                        .background(Circle().fill(HeyColors.cobalt.opacity(0.12)))
                                    Text("Share").font(HeyFont.body(13)).foregroundColor(HeyColors.ink)
                                }
                                .padding(.vertical, 10)
                                .frame(maxWidth: .infinity)
                            }
                            SheetAction(icon: "doc.on.doc", label: "Copy") {
                                SecureClipboard.copy(a.alias) // night 5 (N5-B6-4): this phone only, gone after 5 minutes
                                Haptics.tap()
                                model.showToast("Code copied")
                            }
                            SheetAction(icon: "qrcode.viewfinder", label: "Scan") { model.open(.scan(mode: .alias, target: nil)) }
                            SheetAction(icon: "arrow.triangle.2.circlepath", label: "New code") {
                                confirm = ConfirmSpec(title: "Get a new code?",
                                                      message: "Your current code and QR stop working right away. Your connections aren't affected.",
                                                      confirmLabel: "New code") { model.rotateAlias() }
                            }
                        }
                        .padding(.horizontal, HeySpace.gutter)
                        SwitchRow(icon: "power", title: "Code is active",
                                  subtitle: a.enabled ? "Turn off to stop new requests through this code" : "Paused: nobody can use this code until you turn it back on",
                                  isOn: Binding(get: { a.enabled }, set: { model.setAliasEnabled($0) }))
                    }
                    SectionHeader("Have someone's code?")
                    HStack(spacing: 8) {
                        GroundField(placeholder: "HEY-XXXX-XXXX-XXXX", text: $typed, mono: true, capitalization: .characters,
                                    keyboard: .asciiCapable, limit: 64)
                        HeyButton("Send", enabled: typed.trimmingCharacters(in: .whitespaces).count >= 8) {
                            model.joinWithAlias(typed.trimmingCharacters(in: .whitespacesAndNewlines)) { typed = "" }
                        }
                    }
                    .padding(.horizontal, HeySpace.gutter)
                }
                .padding(.bottom, 32)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .background(HeyColors.surface)
        .confirmAlert($confirm)
    }

    private func codeCard(_ alias: Alias?) -> some View {
        VStack(spacing: 12) {
            ZStack {
                if let a = alias {
                    QRCodeImage(text: model.myInviteQr(alias: a.alias))
                        .opacity(a.enabled ? 1 : 0.15)
                    if !a.enabled {
                        Text("Paused")
                            .font(HeyFont.body(HeyType.secondary, .semibold))
                            .foregroundColor(.white)
                            .padding(.horizontal, 14)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(HeyColors.ink))
                    }
                } else {
                    ProgressView()
                }
            }
            .frame(width: 220, height: 220)
            .padding(14)
            .background(RoundedRectangle(cornerRadius: 18).fill(Color.white))
            .overlay(RoundedRectangle(cornerRadius: 18).stroke(HeyColors.line, lineWidth: 1))
            Text(alias?.alias ?? "…")
                .font(HeyFont.mono(20, relativeTo: .title3))
                .foregroundColor(HeyColors.ink)
                .textSelection(.enabled)
                .accessibilityLabel(alias.map { "Your code \($0.alias)" } ?? "Loading your code")
            Text("People scan this with Hey to send you a request. Scanned in person, it also seals your line with them.")
                .heyFont(.footnote)
                .foregroundColor(HeyColors.slate)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 32)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 20)
    }

    private func shareText(_ code: String) -> String {
        "Connect with me on Hey. My invite code is \(code) (or scan my QR in the app).\nServer: \(model.serverAddress)"
    }
}

// MARK: - scanner

/// A QR scanner for one purpose: someone's invite (→ request), a web device (→ confirm, link), someone's verify code
/// (→ seal the line). The camera view is the media builder's `QRScannerView`.
struct ScanView: View {
    @EnvironmentObject var model: AppModel
    let mode: ScanMode
    let target: String?
    @State private var handled = false
    @State private var hint: String? = nil
    @State private var pendingLink: String? = nil
    @State private var typing = false

    private var title: String {
        switch mode {
        case .link: return "Link a device"
        case .verify: return "Scan their code"
        case .alias: return "Scan a QR code"
        }
    }

    private var instruction: String {
        switch mode {
        case .link: return "Point at the QR code on Hey for web"
        case .verify: return "Point at the code on their line page"
        case .alias: return "Point at someone's Hey QR code"
        }
    }

    var body: some View {
        ZStack {
            QRScannerView { code in found(code) }
                .ignoresSafeArea()
            VStack(spacing: 0) {
                HStack(spacing: 0) {
                    IconBtn("chevron.backward", label: "Back", tint: .white) { model.back() }
                    Text(title)
                        .font(HeyFont.body(19, .semibold, relativeTo: .headline))
                        .foregroundColor(.white)
                        .accessibilityAddTraits(.isHeader)
                    Spacer()
                }
                .padding(.horizontal, 4)
                .frame(height: HeySpace.barHeight)
                .background(Color.black.opacity(0.35).ignoresSafeArea(edges: .top))
                Spacer()
                VStack(spacing: 12) {
                    Text(hint ?? (handled ? "Code found…" : instruction))
                        .font(HeyFont.body(15, .medium))
                        .foregroundColor(hint == nil ? .white : HeyColors.alert)
                        .multilineTextAlignment(.center)
                        .accessibilityAddTraits(.updatesFrequently)
                    if mode == .alias {
                        HeyButton("Type a code", variant: .ghostLight, icon: "keyboard") { typing = true }
                    }
                }
                .padding(20)
                .frame(maxWidth: .infinity)
                .background(Color.black.opacity(0.45).ignoresSafeArea(edges: .bottom))
            }
        }
        .background(HeyColors.stage.ignoresSafeArea())
        .confirmAlert(Binding(
            get: {
                pendingLink.map { code in
                    ConfirmSpec(title: "Link this device?",
                                message: "It will be able to read and send your messages from now on. You can remove it in Linked devices.",
                                confirmLabel: "Link", danger: false) {
                        model.approveLink(code: code)
                        model.back()
                    }
                }
            },
            set: { if $0 == nil { pendingLink = nil; handled = false } }
        ))
        .heySheet(isPresented: $typing) { InviteCodeEntry().environmentObject(model) }
    }

    private func found(_ raw: String) {
        guard !handled else { return }
        let code = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let ok: Bool
        switch mode {
        case .link: ok = code.hasPrefix("hey://link/")
        case .verify: ok = code.hasPrefix("hey://verify/")
        case .alias: ok = code.hasPrefix("hey://invite/") || code.uppercased().hasPrefix("HEY-")
        }
        guard ok else {
            hint = mode == .link ? "That isn't a Hey link code." : (mode == .verify ? "That isn't a Hey verify code." : "That isn't a Hey invite code.")
            return
        }
        handled = true
        hint = nil
        Haptics.success()
        switch mode {
        case .link:
            pendingLink = code
        case .verify:
            // Security N2-H3: read by this phone's camera off the other person's screen — the one proof that may seal
            // a line. (`found` is reached only from QRScannerView; typed codes go through InviteCodeEntry.)
            if let target { model.verifyScanned(userId: target, text: code, proof: .scannedInPerson) }
            model.back()
        case .alias:
            // Read by this phone's camera, with the other person present: their key may seal the line (§1.3).
            model.joinWithAlias(code, proof: .scannedInPerson)
            model.back()
        }
    }
}
