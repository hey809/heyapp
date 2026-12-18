import SwiftUI
import UIKit

// Small pieces shared by the screens (UI builder). Everything here builds on the core Kit (Hey/UI/Kit) and adds only
// what several screens need: haptics, one confirm alert driven by a value, radio rows, pills, a field on Ground, the
// group avatar (rounded square), the tabs' ⋮ menu.

// MARK: - haptics

/// Haptic feedback (light taps; never on every keystroke).
enum Haptics {
    /// A message went out / a quick action ran.
    static func tap() { UIImpactFeedbackGenerator(style: .light).impactOccurred() }
    /// A long-press opened actions.
    static func press() { UIImpactFeedbackGenerator(style: .medium).impactOccurred() }
    /// Something worked (sealed, saved).
    static func success() { UINotificationFeedbackGenerator().notificationOccurred(.success) }
    /// Something was refused (wrong PIN).
    static func error() { UINotificationFeedbackGenerator().notificationOccurred(.error) }
}

// MARK: - confirm (one alert, driven by a value)

/// A confirmation for something that can't be undone (DESIGN.md rule 3). Show with `.confirmAlert($spec)`.
struct ConfirmSpec {
    let title: String
    let message: String
    /// Repeats the verb ("Block", "Leave").
    let confirmLabel: String
    var danger: Bool = true
    let action: () -> Void
}

extension View {
    /// Presents `spec` as an alert (Cancel + the confirm button) while it is non-nil.
    func confirmAlert(_ spec: Binding<ConfirmSpec?>) -> some View {
        alert(spec.wrappedValue?.title ?? "",
              isPresented: Binding(get: { spec.wrappedValue != nil }, set: { if !$0 { spec.wrappedValue = nil } }),
              presenting: spec.wrappedValue) { s in
            Button(s.confirmLabel, role: s.danger ? .destructive : nil) { s.action() }
            Button("Cancel", role: .cancel) {}
        } message: { s in
            Text(s.message)
        }
    }
}

// MARK: - rows and pills

/// "All" / "Unread" filter: 32 pt pill, Ground when idle, Ink with white text when selected.
struct FilterPill: View {
    let label: String
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(label)
                .font(HeyFont.body(HeyType.secondary, .medium, relativeTo: .subheadline))
                .foregroundColor(selected ? .white : HeyColors.ink)
                .lineLimit(1)
                .padding(.horizontal, 14)
                .frame(minHeight: 32)
                .background(Capsule().fill(selected ? HeyColors.ink : HeyColors.ground))
                .contentShape(Capsule())
        }
        .buttonStyle(PressFadeStyle())
        .frame(minHeight: HeySpace.touch)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }
}

/// One choice of several (a radio row aligned with settings rows): circle / filled check on the left.
struct ChoiceRow: View {
    let label: String
    var detail: String? = nil
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 20) {
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 22))
                    .foregroundColor(selected ? HeyColors.cobalt : HeyColors.lineStrong)
                    .frame(width: 24)
                VStack(alignment: .leading, spacing: 2) {
                    Text(label).font(HeyFont.body(HeyType.body)).foregroundColor(HeyColors.ink)
                    if let detail {
                        Text(detail).font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline)).foregroundColor(HeyColors.slate)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, 8)
            .frame(minHeight: 56)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }
}

/// The headline at the top of a sheet.
struct SheetHeading: View {
    let text: String
    init(_ text: String) { self.text = text }

    var body: some View {
        Text(text)
            .font(HeyFont.body(HeyType.headline, .semibold, relativeTo: .headline))
            .foregroundColor(HeyColors.ink)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, HeySpace.gutter)
            .padding(.top, 8)
            .padding(.bottom, 8)
            .accessibilityAddTraits(.isHeader)
    }
}

/// One short line under a decision that has a consequence (DESIGN.md rule 2).
struct SheetNote: View {
    let text: String
    var color: Color = HeyColors.slate
    init(_ text: String, color: Color = HeyColors.slate) { self.text = text; self.color = color }

    var body: some View {
        Text(text)
            .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
            .foregroundColor(color)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, 6)
    }
}

/// A centred system pill on the wallpaper ("Aarav turned on disappearing messages · 24 hours").
struct NoticePill: View {
    let text: String
    var icon: String? = "timer"
    var color: Color = HeyColors.slate
    var background: Color = HeyColors.surface.opacity(0.9)

    var body: some View {
        HStack(spacing: 6) {
            if let icon { Image(systemName: icon).font(.system(size: 11)).foregroundColor(color) }
            Text(text)
                .font(HeyFont.body(HeyType.caption, .medium, relativeTo: .caption))
                .foregroundColor(color)
                .multilineTextAlignment(.center)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .background(RoundedRectangle(cornerRadius: 10).fill(background))
        .frame(maxWidth: 320)
        .frame(maxWidth: .infinity)
        .padding(.vertical, 6)
        .accessibilityElement(children: .combine)
    }
}

/// "Today" / "Yesterday" / "3 Nov" between messages.
struct DayPill: View {
    let text: String

    var body: some View {
        Text(text)
            .font(HeyFont.body(HeyType.caption, relativeTo: .caption))
            .foregroundColor(HeyColors.slate)
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.surface.opacity(0.85)))
            .frame(maxWidth: .infinity)
            .padding(.vertical, 10)
            .accessibilityAddTraits(.isHeader)
    }
}

/// The composer's lock line (PROTOCOL §6): small lock + who can read what you send.
struct LockLine: View {
    let text: String
    var icon: String = "lock.fill"

    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: icon).font(.system(size: 10)).foregroundColor(HeyColors.slate)
            Text(text)
                .font(HeyFont.body(HeyType.caption, relativeTo: .caption))
                .foregroundColor(HeyColors.slate)
                .lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20)
        .padding(.top, 8)
        .accessibilityElement(children: .combine)
    }
}

/// In place of the composer when nothing can be sent ("You and Aarav are no longer connected.").
struct InlineNotice: View {
    let text: String
    var icon: String? = nil

    var body: some View {
        HStack(spacing: 8) {
            if let icon { Image(systemName: icon).font(.system(size: 13)).foregroundColor(HeyColors.slateLight) }
            Text(text)
                .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
                .foregroundColor(HeyColors.slate)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 24)
        .padding(.vertical, 16)
        .background(HeyColors.surface)
        .accessibilityElement(children: .combine)
    }
}

/// Round 24 pt selection check: Cobalt with a tick when selected, an outline otherwise.
struct SelectCheck: View {
    let selected: Bool

    var body: some View {
        ZStack {
            if selected {
                Circle().fill(HeyColors.cobalt)
                Image(systemName: "checkmark").font(.system(size: 12, weight: .bold)).foregroundColor(.white)
            } else {
                Circle().stroke(HeyColors.lineStrong, lineWidth: 1.5)
            }
        }
        .frame(width: 24, height: 24)
        .accessibilityLabel(selected ? "Selected" : "Not selected")
    }
}

/// A rounded text field on Ground (same family as SearchField and the composer).
struct GroundField: View {
    let placeholder: String
    @Binding var text: String
    var multiline: Bool = false
    var mono: Bool = false
    var capitalization: TextInputAutocapitalization = .sentences
    var keyboard: UIKeyboardType = .default
    var limit: Int = 1000

    var body: some View {
        Group {
            if multiline {
                TextField("", text: $text, prompt: Text(placeholder).foregroundColor(HeyColors.slateLight), axis: .vertical)
                    .lineLimit(1...6)
            } else {
                TextField("", text: $text, prompt: Text(placeholder).foregroundColor(HeyColors.slateLight))
            }
        }
        .font(mono ? HeyFont.mono(16) : HeyFont.body(HeyType.body))
        .foregroundColor(HeyColors.ink)
        .textInputAutocapitalization(capitalization)
        .autocorrectionDisabled(mono || keyboard != .default)
        .keyboardType(keyboard)
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
        .frame(minHeight: 52)
        .background(RoundedRectangle(cornerRadius: 14).fill(HeyColors.ground))
        .accessibilityLabel(placeholder)
        .onChange(of: text) { v in if v.count > limit { text = String(v.prefix(limit)) } }
    }
}

/// Quiet full-height "Loading…".
struct LoadingState: View {
    var text: String = "Loading…"

    var body: some View {
        VStack(spacing: 12) {
            ProgressView().tint(HeyColors.slate)
            Text(text).font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// The name line at the top of a sheet about one thing (a chat, a person, a group).
struct SheetTitleRow<Leading: View>: View {
    let title: String
    let leading: Leading

    init(_ title: String, @ViewBuilder leading: () -> Leading) {
        self.title = title
        self.leading = leading()
    }

    var body: some View {
        HStack(spacing: 12) {
            leading
            Text(title)
                .font(HeyFont.body(HeyType.headline, .semibold, relativeTo: .headline))
                .foregroundColor(HeyColors.ink)
                .lineLimit(1)
            Spacer(minLength: 0)
        }
        .padding(.horizontal, HeySpace.gutter)
        .padding(.top, 8)
        .padding(.bottom, 8)
    }
}

/// A slim Cobalt "add" row (Add group, Add members).
struct AddRow: View {
    let label: String
    var icon: String = "plus"
    var leadingInset: CGFloat = HeySpace.gutter
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 14) {
                Image(systemName: icon)
                    .font(.system(size: 18, weight: .medium))
                    .foregroundColor(HeyColors.cobalt)
                    .frame(width: HeySpace.listAvatar, height: 40)
                Text(label)
                    .font(HeyFont.body(15, .medium))
                    .foregroundColor(HeyColors.cobalt)
                Spacer(minLength: 0)
            }
            .padding(.leading, leadingInset)
            .padding(.trailing, HeySpace.gutter)
            .frame(minHeight: 56)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
    }
}

/// A white icon used as the label of a `Menu` in an Ink top bar (44 pt).
struct BarMenuLabel: View {
    var systemName: String = "ellipsis"

    var body: some View {
        Image(systemName: systemName)
            .font(.system(size: 20, weight: .regular))
            .foregroundColor(.white)
            .frame(width: HeySpace.touch, height: HeySpace.touch)
            .contentShape(Rectangle())
    }
}

/// The ⋮ of every tab: My profile, Invite code & QR, Linked devices, Settings.
struct TabMenu: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        Menu {
            Button { model.open(.me) } label: { Label("My profile", systemImage: "person.crop.circle") }
            Button { model.open(.myCode) } label: { Label("Invite code & QR", systemImage: "qrcode") }
            Button { model.open(.linkedDevices) } label: { Label("Linked devices", systemImage: "laptopcomputer.and.iphone") }
            Button { model.open(.settings) } label: { Label("Settings", systemImage: "gearshape") }
        } label: {
            BarMenuLabel()
        }
        .accessibilityLabel("More options")
    }
}

// MARK: - group avatar

/// A group's photo, or its initials on a rounded square (groups are squares, people are circles).
struct GroupAvatarView: View {
    @EnvironmentObject var model: AppModel
    let id: String
    let name: String
    let hasPhoto: Bool
    var community: Bool = false
    var size: CGFloat = HeySpace.listAvatar
    @State private var image: UIImage? = nil

    init(group: HeyGroup, size: CGFloat = HeySpace.listAvatar) {
        id = group.id; name = group.name; hasPhoto = group.hasAvatar; community = group.isCommunity; self.size = size
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
        ZStack {
            if let image {
                Image(uiImage: image).resizable().scaledToFill()
            } else {
                shape.fill(community ? HeyColors.cobaltSoft : toneFor(id))
                Text(initialsOf(name))
                    .font(HeyFont.body(size * 0.36, .semibold))
                    .foregroundColor(community ? HeyColors.cobaltDeep : HeyColors.inkSoft)
            }
        }
        .frame(width: size, height: size)
        .clipShape(shape)
        .accessibilityElement()
        .accessibilityLabel(name)
        .task(id: "\(id)|\(hasPhoto)|\(model.avatarVersion)") {
            guard hasPhoto else { image = nil; return }
            image = await model.groupAvatar(groupId: id)
        }
    }
}

// MARK: - text helpers

/// "1 member" / "5 members".
func membersText(_ n: Int) -> String { n == 1 ? "1 member" : "\(n) members" }

/// "1 person" / "3 people".
func peopleText(_ n: Int) -> String { n == 1 ? "1 person" : "\(n) people" }

/// What a voice style does, for pickers.
func voiceDetail(_ s: VoiceStyle) -> String {
    switch s {
    case .off: return "Your real voice"
    case .deep: return "Lower pitch"
    case .bright: return "Higher pitch"
    case .robot: return "Metallic, flattened"
    case .radio: return "Like a walkie-talkie"
    }
}

/// "Deep" for "deep"; a style this version doesn't know keeps its own name.
func voiceLabel(_ id: String) -> String {
    if let s = VoiceStyle(rawValue: id), s != .off { return s.label }
    return id.prefix(1).uppercased() + id.dropFirst()
}

/// The version shown in Settings ▸ About ("5.1 (10)").
var appVersionText: String {
    let info = Bundle.main.infoDictionary
    let v = info?["CFBundleShortVersionString"] as? String ?? "5.1"
    let b = info?["CFBundleVersion"] as? String ?? ""
    return b.isEmpty ? v : "\(v) (\(b))"
}

/// The full-screen notice for a suspended account (server: 403 "This account has been suspended.", socket close
/// 4403, or `{"type":"suspended"}`). Shown by the core over everything; "OK" calls `onDone` (the core signs out).
struct SuspendedNotice: View {
    var text: String = "This account has been suspended."
    let onDone: () -> Void

    var body: some View {
        VStack(spacing: 16) {
            Spacer()
            Image(systemName: "nosign").font(.system(size: 40)).foregroundColor(HeyColors.alert)
            Text(text)
                .font(HeyFont.body(HeyType.headline, .semibold, relativeTo: .headline))
                .foregroundColor(.white)
                .multilineTextAlignment(.center)
                .accessibilityAddTraits(.isHeader)
            Spacer()
            HeyButton("OK", variant: .white, fullWidth: true, action: onDone)
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(HeyColors.ink.ignoresSafeArea())
    }
}

/// A settings row that opens one of the server's public pages in Safari. Nothing is shown without a server address.
struct LegalLinkRow: View {
    let icon: String
    let title: String
    let page: Legal.Page
    let server: String

    var body: some View {
        if let url = Legal.url(page, server: server) {
            Link(destination: url) {
                HStack(spacing: 20) {
                    Image(systemName: icon).font(.system(size: 19)).foregroundColor(HeyColors.slate).frame(width: 24)
                    Text(title).font(HeyFont.body(HeyType.body)).foregroundColor(HeyColors.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 8)
                    Image(systemName: "arrow.up.right").font(.system(size: 13)).foregroundColor(HeyColors.slateLight)
                        .accessibilityHidden(true)
                }
                .padding(.horizontal, HeySpace.gutter)
                .frame(minHeight: 56)
                .contentShape(Rectangle())
            }
            .accessibilityHint("Opens in Safari")
        }
    }
}

/**
 * 8.0 A — "☐ I agree to the Terms and Privacy Policy": the real checkbox both stores ask for, replacing 7.3's
 * passive line. It is never pre-ticked and the Continue button beside it stays disabled until it is
 * (`TermsConsent.blocksContinue`); the tick is forgotten on sign-out.
 *
 * The box alone toggles — tapping the two words opens the pages instead, so reading the Terms can never be mistaken
 * for agreeing to them. For VoiceOver the whole line is ONE control: the label is the sentence, the state is the
 * selected trait, the default action ticks, and the two pages are named actions.
 */
struct TermsCheckbox: View {
    /// The Hey server the pages are served from.
    let server: String
    /// The box is ticked.
    let accepted: Bool
    /// Ticks / unticks.
    let onToggle: () -> Void
    @Environment(\.openURL) private var openURL

    private var sentence: String { "I agree to the \(Legal.Page.terms.title) and \(Legal.Page.privacy.title)" }

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Button(action: onToggle) {
                Image(systemName: accepted ? "checkmark.square.fill" : "square")
                    .font(.system(size: 22, weight: accepted ? .semibold : .regular))
                    .foregroundColor(accepted ? HeyColors.cobalt : HeyColors.lineStrong)
                    .frame(width: HeySpace.touch, height: HeySpace.touch)
                    .contentShape(Rectangle())
            }
            .buttonStyle(PressFadeStyle())
            .accessibilityHidden(true)
            words
                .frame(maxWidth: .infinity, alignment: .leading)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityHidden(true)
        }
        .padding(.leading, -10) // the box's 44 pt target overhangs the gutter; the words stay on it
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(sentence)
        .accessibilityValue(accepted ? "Ticked" : "Not ticked")
        .accessibilityAddTraits(accepted ? [.isButton, .isSelected] : .isButton)
        .accessibilityHint("Required before you can continue")
        .accessibilityAction(.default, onToggle)
        .accessibilityAction(named: Text("Read the \(Legal.Page.terms.title)")) { open(.terms) }
        .accessibilityAction(named: Text("Read the \(Legal.Page.privacy.title)")) { open(.privacy) }
    }

    /// The sentence with both page names as links; plain words when there is no server address yet.
    @ViewBuilder private var words: some View {
        if let terms = Legal.url(.terms, server: server), let privacy = Legal.url(.privacy, server: server),
           let md = try? AttributedString(
               markdown: "I agree to the [\(Legal.Page.terms.title)](\(terms.absoluteString)) and [\(Legal.Page.privacy.title)](\(privacy.absoluteString))") {
            Text(md)
                .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
                .foregroundColor(HeyColors.ink)
                .tint(HeyColors.cobalt)
        } else {
            Text(sentence)
                .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
                .foregroundColor(HeyColors.ink)
        }
    }

    private func open(_ page: Legal.Page) {
        if let u = Legal.url(page, server: server) { openURL(u) }
    }
}
