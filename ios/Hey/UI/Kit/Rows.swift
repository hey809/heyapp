import SwiftUI

/**
 * The one list row for chats, people, members, calls, devices: 72 pt min height, 16 pt gutters, a leading 50 pt avatar,
 * title + subtitle, optional trailing column (time, badge, one small button). Long-press = context actions (DESIGN.md
 * rule 5) — never put destructive buttons directly in a row. SwiftUI's `.contextMenu` on the row also works.
 *
 *     ListRow { AvatarImage(…) } content: { RowTitle(…); RowSubtitle(…) } trailing: { UnreadBadge(count: n) }
 *         .onTap { model.open(.chat(userId: id)) }
 *         .onLongPress { showActions = true }
 */
struct ListRow<Leading: View, Content: View, Trailing: View>: View {
    var selected: Bool = false
    private var tap: (() -> Void)?
    private var longPress: (() -> Void)?
    /// Night 3: the finger is down on the row (after a short delay, so a scroll doesn't flash every row it starts on).
    @State private var highlighted = false
    @State private var pressing = false
    @Environment(\.dynamicTypeSize) private var typeSize
    let leading: Leading
    let content: Content
    let trailing: Trailing

    /// `content` is usually `RowTitle` + `RowSubtitle`.
    init(selected: Bool = false, @ViewBuilder leading: () -> Leading, @ViewBuilder content: () -> Content,
         @ViewBuilder trailing: () -> Trailing) {
        self.selected = selected
        self.leading = leading()
        self.content = content()
        self.trailing = trailing()
    }

    /// The row's tap action.
    func onTap(_ action: @escaping () -> Void) -> ListRow {
        var copy = self
        copy.tap = action
        return copy
    }

    /// The row's long-press (context actions).
    func onLongPress(_ action: @escaping () -> Void) -> ListRow {
        var copy = self
        copy.longPress = action
        return copy
    }

    var body: some View {
        // Night 2: a long-press is out of reach for VoiceOver, so a row's context actions (the chat list's pin / mute
        // / mark read sheet, a member's actions…) are also offered as a named accessibility action.
        if let longPress {
            row.accessibilityAction(named: "More actions") { longPress() }
        } else {
            row
        }
    }

    private var row: some View {
        layout
        .padding(.horizontal, HeySpace.gutter)
        .padding(.vertical, 10)
        .frame(minHeight: HeySpace.rowHeight)
        .background(rowBackground)
        .contentShape(Rectangle())
        .onTapGesture { tap?() }
        // Night 3: the same long-press as before, now also reporting the press so the row can highlight
        // (`HeyColors.pressed`) like a native list row. A row with no tap and no long-press never highlights.
        .onLongPressGesture(minimumDuration: 0.45, perform: { longPress?() }, onPressingChanged: { down in
            guard tap != nil || longPress != nil else { return }
            pressing = down
            if down {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.06) { if pressing { highlighted = true } }
            } else {
                highlighted = false
            }
        })
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(tap != nil ? .isButton : [])
    }

    /// Night 3: at the accessibility text sizes the trailing column (time, badge, a small button) moves UNDER the
    /// text — side by side, a 40 pt timestamp left the name a few letters wide.
    @ViewBuilder private var layout: some View {
        if typeSize.isAccessibilitySize {
            HStack(alignment: .top, spacing: 14) {
                leading
                VStack(alignment: .leading, spacing: HeySpace.xs) {
                    VStack(alignment: .leading, spacing: 2) { content }
                    HStack(spacing: HeySpace.sm) { trailing }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        } else {
            HStack(spacing: 14) {
                leading
                VStack(alignment: .leading, spacing: 2) { content }
                    .frame(maxWidth: .infinity, alignment: .leading)
                VStack(alignment: .trailing, spacing: 6) { trailing }
            }
        }
    }

    private var rowBackground: Color {
        if highlighted { return HeyColors.pressed }
        return selected ? HeyColors.cobaltSoft : Color.clear
    }
}

extension ListRow where Trailing == EmptyView {
    /// A row without a trailing column.
    init(selected: Bool = false, @ViewBuilder leading: () -> Leading, @ViewBuilder content: () -> Content) {
        self.init(selected: selected, leading: leading, content: content) { EmptyView() }
    }
}

/// Title text for a `ListRow`: 16 pt semibold, one line, with the seal if `verified`.
struct RowTitle: View {
    let text: String
    var verified: Bool = false
    var color: Color = HeyColors.ink
    /// What the seal means in THIS list, for VoiceOver. In the chat list it means the line is sealed (codes compared
    /// on this phone), everywhere else that the person is verified — the same mark, two different claims, and saying
    /// "Verified" for a sealed line told a VoiceOver user something the screen was not saying.
    var sealText: String = "Verified"
    @Environment(\.dynamicTypeSize) private var typeSize

    /// A row title.
    init(_ text: String, verified: Bool = false, color: Color = HeyColors.ink, sealText: String = "Verified") {
        self.text = text; self.verified = verified; self.color = color; self.sealText = sealText
    }

    var body: some View {
        HStack(spacing: 5) {
            // Night 3: two lines at the accessibility sizes, where one line left a name as "Mee…".
            Text(text).font(HeyFont.body(HeyType.body, .semibold)).foregroundColor(color)
                .lineLimit(typeSize.isAccessibilitySize ? 2 : 1)
            if verified { SealBadge(size: 15, accessibilityText: sealText) }
        }
    }
}

/// Subtitle text for a `ListRow`: 14 pt Slate, one line.
struct RowSubtitle: View {
    let text: String
    var color: Color = HeyColors.slate
    var weight: HeyWeight = .regular
    @Environment(\.dynamicTypeSize) private var typeSize

    /// A row subtitle ("typing…" passes `color: HeyColors.cobalt`).
    init(_ text: String, color: Color = HeyColors.slate, weight: HeyWeight = .regular) {
        self.text = text; self.color = color; self.weight = weight
    }

    var body: some View {
        Text(text).font(HeyFont.body(HeyType.secondary, weight, relativeTo: .subheadline)).foregroundColor(color)
            .lineLimit(typeSize.isAccessibilitySize ? 3 : 1)
    }
}

/// Small round unread counter (Cobalt). Nothing for 0.
struct UnreadBadge: View {
    let count: Int
    /// Night 3: a muted chat's count is Slate, not Cobalt — it's there, but it isn't asking for attention.
    var muted: Bool = false

    init(count: Int, muted: Bool = false) { self.count = count; self.muted = muted }

    var body: some View {
        if count > 0 {
            Text(count > 99 ? "99+" : "\(count)")
                .font(HeyFont.body(11, .semibold, relativeTo: .caption2))
                .monospacedDigit()
                .foregroundColor(.white)
                .padding(.horizontal, 6)
                .frame(minWidth: 20, minHeight: 20)
                .background(Capsule().fill(muted ? HeyColors.slate : HeyColors.cobalt))
                .accessibilityLabel("\(count) unread")
        }
    }
}

/// Section header inside a list or settings page: 13 pt semibold Cobalt, sentence case.
struct SectionHeader: View {
    let text: String

    /// A header.
    init(_ text: String) { self.text = text }

    var body: some View {
        Text(text)
            .font(HeyFont.body(13, .semibold, relativeTo: .footnote))
            .foregroundColor(HeyColors.cobalt)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, HeySpace.gutter)
            .padding(.top, 20)
            .padding(.bottom, 6)
            .accessibilityAddTraits(.isHeader)
    }
}

/// A settings row: 22 pt icon, title, optional subtitle (≤ 2 lines), optional trailing. `danger` = red.
struct SettingsRow<Trailing: View>: View {
    let icon: String?
    let title: String
    var subtitle: String?
    var danger: Bool = false
    /// Night 3: a trailing chevron — set it on rows that OPEN another screen (not on rows that act or toggle), so
    /// people can tell "goes somewhere" from "does something" before they tap.
    var chevron: Bool = false
    let action: (() -> Void)?
    let trailing: Trailing
    @State private var pressing = false

    /// A settings row; `icon` is an SF Symbol.
    init(icon: String?, title: String, subtitle: String? = nil, danger: Bool = false, chevron: Bool = false,
         action: (() -> Void)?, @ViewBuilder trailing: () -> Trailing) {
        self.icon = icon; self.title = title; self.subtitle = subtitle; self.danger = danger; self.chevron = chevron
        self.action = action; self.trailing = trailing()
    }

    var body: some View {
        HStack(spacing: 20) {
            if let icon {
                Image(systemName: icon)
                    .font(.system(size: 19))
                    .foregroundColor(danger ? HeyColors.danger : HeyColors.slate)
                    .frame(width: 24)
                    // Decoration: the row is one combined element, and the symbol's name ("bell.slash", "eraser")
                    // was read before every title.
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(HeyFont.body(HeyType.body)).foregroundColor(danger ? HeyColors.danger : HeyColors.ink)
                if let subtitle {
                    Text(subtitle).font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline)).foregroundColor(HeyColors.slate)
                        .lineLimit(4) // pass 3: 2 lines cut the explanation off at the larger text sizes
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            trailing
            if chevron {
                Image(systemName: "chevron.forward")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(HeyColors.slateLight)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, HeySpace.gutter)
        .padding(.vertical, 10)
        .frame(minHeight: subtitle == nil ? 56 : 68)
        // Night 3: press state (the row greys while the finger is down), as ListRow.
        .background(pressing && action != nil ? HeyColors.pressed : Color.clear)
        .contentShape(Rectangle())
        .onTapGesture { action?() }
        .onLongPressGesture(minimumDuration: 10, perform: {}, onPressingChanged: { down in
            guard action != nil else { return }
            pressing = down
        })
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(action != nil ? .isButton : [])
    }
}

extension SettingsRow where Trailing == EmptyView {
    /// A settings row without a trailing view.
    init(icon: String?, title: String, subtitle: String? = nil, danger: Bool = false, chevron: Bool = false,
         action: (() -> Void)?) {
        self.init(icon: icon, title: title, subtitle: subtitle, danger: danger, chevron: chevron, action: action) { EmptyView() }
    }
}

/// A settings row with a switch on the right. The whole row toggles.
struct SwitchRow: View {
    let icon: String?
    let title: String
    var subtitle: String?
    @Binding var isOn: Bool
    var enabled: Bool = true

    /// A switch row bound to `isOn`.
    init(icon: String?, title: String, subtitle: String? = nil, isOn: Binding<Bool>, enabled: Bool = true) {
        self.icon = icon; self.title = title; self.subtitle = subtitle; _isOn = isOn; self.enabled = enabled
    }

    var body: some View {
        let binding = $isOn
        // Pass 2 (parity with Android): a tick as the switch flips.
        let tap: (() -> Void)? = enabled ? { Haptics.toggle(); binding.wrappedValue.toggle() } : nil
        SettingsRow(icon: icon, title: title, subtitle: subtitle, action: tap) {
            Toggle("", isOn: $isOn)
                .labelsHidden()
                .tint(HeyColors.cobalt)
                .disabled(!enabled)
                .accessibilityHidden(true) // the row below speaks for it
        }
        .opacity(enabled ? 1 : 0.5)
        /*
         * 8.1: `SettingsRow` combines its children, which swallowed the `Toggle` — VoiceOver read "Hide in screen
         * recordings, button" and never said whether it was ON. Every privacy switch in the app is one of these, so
         * a blind user could not tell what was protecting them. The row is re-declared here as one control that
         * carries its state: label (with the explanation under it, which was also being dropped), value, and a
         * double-tap that flips it. `.accessibilityRepresentation { Toggle }` would be the tidier way to say this,
         * but the harness stubs do not have it, so this is the version that can be checked tonight.
         */
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(subtitle.map { "\(title). \($0)" } ?? title)
        .accessibilityValue(isOn ? "On" : "Off")
        .accessibilityAddTraits(isOn ? [.isButton, .isSelected] : .isButton)
        .accessibilityHint(enabled ? "Double tap to turn \(isOn ? "off" : "on")" : "Not available")
        .accessibilityAction(.default) { if enabled { Haptics.toggle(); binding.wrappedValue.toggle() } }
    }
}

/// 1 pt divider in `HeyColors.line`.
struct HeyDivider: View {
    var body: some View { Rectangle().fill(HeyColors.line).frame(height: 1) }
}

/// Divider inset to line up with text after a leading avatar/icon (80 pt by default).
struct InsetDivider: View {
    var leading: CGFloat = 80
    var body: some View { HeyDivider().padding(.leading, leading) }
}
