import SwiftUI

/// Button styles (DESIGN.md: PRIMARY is Ink).
enum HeyButtonVariant {
    /// Ink fill, white text.
    case primary
    /// White fill, Ink text, strong outline.
    case outline
    /// No fill, Cobalt text.
    case ghost
    /// White fill, red text (destructive, after a confirm).
    case danger
    /// White fill, Ink text (on Ink surfaces).
    case white
    /// No fill, white text, faint outline (on Ink surfaces).
    case ghostLight
}

/// The one button: 50 pt (36 pt small), rounded 14 (10), says exactly what happens ("Send request", "Accept").
struct HeyButton: View {
    let label: String
    var variant: HeyButtonVariant = .primary
    var small: Bool = false
    var icon: String? = nil
    var enabled: Bool = true
    var fullWidth: Bool = false
    var loading: Bool = false
    /// Night 3: a haptic played on tap (nil = none). Use `.success`/`.tap` on the key action of a screen only.
    var haptic: HapticKind? = nil
    let action: () -> Void

    /// A button labelled `label` (SF Symbol `icon` optional). `loading` shows a spinner instead of the icon (and the
    /// button ignores taps while it spins, so a slow request can't be sent twice).
    init(_ label: String, variant: HeyButtonVariant = .primary, small: Bool = false, icon: String? = nil,
         enabled: Bool = true, fullWidth: Bool = false, loading: Bool = false, haptic: HapticKind? = nil,
         action: @escaping () -> Void) {
        self.label = label; self.variant = variant; self.small = small; self.icon = icon
        self.enabled = enabled; self.fullWidth = fullWidth; self.loading = loading; self.haptic = haptic; self.action = action
    }

    private var colors: (bg: Color, fg: Color, outline: Color) {
        switch variant {
        case .primary: return (HeyColors.ink, .white, HeyColors.ink)
        // 8.1: the outline is `control` (3.34:1), not `lineStrong` (1.52:1) — a white button on a white screen whose
        // edge you cannot see does not read as a button (WCAG 1.4.11).
        case .outline: return (.white, HeyColors.ink, HeyColors.control)
        case .ghost: return (.clear, HeyColors.cobalt, .clear)
        case .danger: return (.white, HeyColors.danger, HeyColors.line)
        case .white: return (.white, HeyColors.ink, .white)
        case .ghostLight: return (.clear, .white, Color.white.opacity(0.3))
        }
    }

    var body: some View {
        let c = colors
        let radius: CGFloat = small ? HeyRadius.sm : HeyRadius.lg
        Button(action: {
            guard !loading else { return }
            if let haptic { Haptics.play(haptic) }
            action()
        }) {
            HStack(spacing: 8) {
                if loading {
                    ProgressView().tint(c.fg)
                } else if let icon {
                    Image(systemName: icon).font(.system(size: 16, weight: .semibold))
                }
                Text(label)
                    // Dynamic Type: a fixed height with lineLimit(1) clipped long labels ("Agree and continue",
                    // "Use a different ID") at the larger accessibility sizes. The button now grows instead.
                    .font(HeyFont.body(small ? 14 : 16, .semibold, relativeTo: .headline))
                    .lineLimit(2)
                    .minimumScaleFactor(0.85)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .foregroundColor(c.fg)
            .padding(.horizontal, small ? 14 : 20)
            .padding(.vertical, small ? 6 : 8)
            .frame(minHeight: small ? 36 : 50)
            .frame(maxWidth: fullWidth ? .infinity : nil)
            .background(RoundedRectangle(cornerRadius: radius).fill(c.bg))
            .overlay(RoundedRectangle(cornerRadius: radius).stroke(c.outline, lineWidth: 1))
            // Night 2 (accessibility I5): a small button keeps its 36 pt look — it sits in list rows beside the
            // name — but its touch target is 44 pt, the transparent band above and below included.
            .frame(minHeight: small ? HeySpace.touch : 50)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
        .disabled(!enabled)
        .opacity(enabled ? 1 : 0.45)
        // Night 3: VoiceOver hears that the button is busy — the spinner replaces the icon, the LABEL STAYS (the rule
        // on both apps: people see what is working, and the CI walk still finds the button by its words).
        .accessibilityValue(loading ? "Busy" : "")
    }
}

/// Pressed = slightly faded and (night 3) pressed in by 3 % — instant feedback, < 150 ms. Under Reduce Motion only the
/// fade is kept. `scale: false` for things that must not move (a control inside a row that highlights itself).
struct PressFadeStyle: ButtonStyle {
    var scale: Bool = true

    init(scale: Bool = true) { self.scale = scale }

    func makeBody(configuration: Configuration) -> some View {
        PressFadeBody(label: configuration.label, pressed: configuration.isPressed, scale: scale)
    }
}

private struct PressFadeBody<Label: View>: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let label: Label
    let pressed: Bool
    let scale: Bool

    var body: some View {
        label
            .opacity(pressed ? 0.7 : 1)
            .scaleEffect(pressed && scale && !reduceMotion ? 0.97 : 1)
            .animation(HeyMotion.small, value: pressed)
    }
}

/**
 * Night 3: the press state of a full-width ROW built as a `Button` (choice rows, add rows, links in settings): the row's
 * background turns `HeyColors.pressed` while the finger is down, as in every iOS list, instead of the text fading.
 */
struct RowPressStyle: ButtonStyle {
    init() {}

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .background(configuration.isPressed ? HeyColors.pressed : Color.clear)
            .animation(configuration.isPressed ? nil : HeyMotion.small, value: configuration.isPressed)
    }
}

/// A round icon button with an accessibility label. At least 44 × 44 pt.
struct IconBtn: View {
    let systemName: String
    let label: String
    var tint: Color = HeyColors.slate
    var size: CGFloat = HeySpace.touch
    var background: Color = .clear
    /// Night 3: a Cobalt count on the icon's corner (0 = none) — e.g. requests on a bar button.
    var badge: Int = 0
    let action: () -> Void

    /// `systemName` is an SF Symbol; `label` is read by VoiceOver.
    init(_ systemName: String, label: String, tint: Color = HeyColors.slate, size: CGFloat = HeySpace.touch,
         background: Color = .clear, badge: Int = 0, action: @escaping () -> Void) {
        self.systemName = systemName; self.label = label; self.tint = tint
        self.size = max(size, HeySpace.touch); self.background = background; self.badge = badge; self.action = action
    }

    var body: some View {
        Button(action: action) {
            Image(systemName: systemName)
                .font(.system(size: 20, weight: .regular))
                .foregroundColor(tint)
                .frame(width: size, height: size)
                .background(Circle().fill(background))
                .overlay(alignment: .topTrailing) {
                    if badge > 0 { UnreadBadge(count: badge).accessibilityHidden(true).offset(x: -2, y: 4) }
                }
                .contentShape(Circle())
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel(label)
        .accessibilityValue(badge > 0 ? "\(badge) new" : "")
    }
}

/// Rounded search field (46 pt) on Ground. Placeholder says what can be searched.
struct SearchField: View {
    @Binding var text: String
    let placeholder: String
    var autoFocus: Bool = false
    var onSubmit: (() -> Void)? = nil
    @FocusState private var focused: Bool

    /// A search field bound to `text`.
    init(text: Binding<String>, placeholder: String, autoFocus: Bool = false, onSubmit: (() -> Void)? = nil) {
        _text = text
        self.placeholder = placeholder
        self.autoFocus = autoFocus
        self.onSubmit = onSubmit
    }

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "magnifyingglass").foregroundColor(HeyColors.slate).font(.system(size: 17))
            // 8.1: `slate`, not `slateLight` — the prompt sits on Ground, where slateLight is 4.32:1 (under AA).
            TextField("", text: $text, prompt: Text(placeholder).foregroundColor(HeyColors.slate))
                .font(HeyFont.body(HeyType.body))
                .foregroundColor(HeyColors.ink)
                .focused($focused)
                .submitLabel(.search)
                .autocorrectionDisabled()
                .textInputAutocapitalization(.never)
                .onSubmit { onSubmit?() }
                .accessibilityLabel(placeholder)
            if !text.isEmpty {
                IconBtn("xmark.circle.fill", label: "Clear search", tint: HeyColors.slateLight, size: 40) { text = "" }
            }
        }
        .padding(.leading, 14)
        .padding(.trailing, 4)
        .padding(.vertical, 4)
        .frame(minHeight: 46) // grows with Dynamic Type instead of clipping the text
        .background(Capsule().fill(HeyColors.ground))
        // Pass 2 (parity with Android): an Ink outline while focused — the Ground pill looked the same either way.
        .overlay(Capsule().stroke(focused ? HeyColors.ink : Color.clear, lineWidth: 1.5).allowsHitTesting(false))
        .heyAnimation(HeyMotion.small, value: focused)
        .onAppear { if autoFocus { DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { focused = true } } }
    }
}

/// Floating action button: 56 pt Ink rounded square, bottom-right, one per tab.
struct Fab: View {
    let systemName: String
    let label: String
    let action: () -> Void

    /// A FAB with an SF Symbol and a VoiceOver label.
    init(_ systemName: String, label: String, action: @escaping () -> Void) {
        self.systemName = systemName; self.label = label; self.action = action
    }

    var body: some View {
        Button(action: action) {
            Image(systemName: systemName)
                .font(.system(size: 22, weight: .medium))
                .foregroundColor(.white)
                .frame(width: 56, height: 56)
                .background(RoundedRectangle(cornerRadius: HeyRadius.xl, style: .continuous).fill(HeyColors.ink))
                .heyShadow(.raised)
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel(label)
        .padding(HeySpace.lg)
    }
}

/// Small rounded label (rarely used).
struct Chip: View {
    let label: String
    var bg: Color = HeyColors.ground
    var fg: Color = HeyColors.slate

    var body: some View {
        Text(label)
            .font(HeyFont.body(12, .semibold, relativeTo: .caption))
            .foregroundColor(fg)
            .lineLimit(1)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(RoundedRectangle(cornerRadius: HeyRadius.xs).fill(bg))
    }
}

/// The software keyboard (night 2: onboarding and profile screens).
enum Keyboard {
    /// Puts the keyboard away, whichever field has it (the fields keep their own private focus).
    @MainActor static func dismiss() {
        #if canImport(ObjectiveC)
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        #endif
    }
}

extension View {
    /// Calls `action(true)` as the keyboard starts to appear and `action(false)` as it starts to go.
    func onKeyboardChange(_ action: @escaping (Bool) -> Void) -> some View {
        onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)) { _ in action(true) }
            .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) { _ in action(false) }
    }
}
