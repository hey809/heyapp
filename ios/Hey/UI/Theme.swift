import SwiftUI
import UIKit

/*
 * Hey design tokens — the same values as Android's ui/theme/Theme.kt (see hey-app3/DESIGN.md).
 * Ink (near-black navy) carries text, primary buttons, my bubbles and every top bar / the tab bar.
 * Cobalt is the only interactive accent. Brass is reserved for the seal. Nothing else is brass.
 */

extension Color {
    /// A colour from 0xRRGGBB (sRGB) with optional alpha.
    init(hex: UInt32, alpha: Double = 1) {
        self.init(.sRGB,
                  red: Double((hex >> 16) & 0xFF) / 255,
                  green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255,
                  opacity: alpha)
    }
}

extension UIColor {
    /// A UIKit colour from 0xRRGGBB.
    convenience init(hex: UInt32, alpha: CGFloat = 1) {
        self.init(red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
    }
}

/**
 * Colour tokens (DESIGN.md "Tokens").
 *
 * **One appearance, on purpose.** Every value here is a fixed light-mode colour and `HeyApp` pins the whole app with
 * `.preferredColorScheme(.light)`. A real dark theme needs each token to resolve per trait collection — colour sets in
 * `Assets.xcassets`, or `UIColor(dynamicProvider:)` — and then every `.white` literal and every place `ink` is used as
 * a *text* colour rather than a surface has to be re-checked. Half of that is worse than none: in dark mode a system
 * `List`, `DatePicker` wheel or menu turns dark while these surfaces stay white, and near-black text on it disappears.
 * So dark mode is a post-launch job, not a token swap. Until it is done, nothing here may be left to the system.
 *
 * Contrast: the pairs actually used were measured (see INTERFACES.md "8.1 iOS UI audit"). Text pairs are ≥ 4.5:1 and
 * control strokes ≥ 3:1; `control` and `dangerBg` exist because the earlier values were not.
 */
enum HeyColors {
    // core palette
    static let ink = Color(hex: 0x111A2E)
    static let inkSoft = Color(hex: 0x22304D)
    /// Secondary text (6.0:1 on white).
    static let slate = Color(hex: 0x5A6478)
    /// Timestamps, placeholders, small chevrons. 8.0: was 0x8A93A6, which is only 2.85:1 on white — below WCAG AA
    /// for text (4.5:1) and below 3:1 for an interface element, and chat-list timestamps are real content. This is
    /// 4.75:1 on white and still clearly lighter than `slate` (5.95:1), so the hierarchy is kept.
    static let slateLight = Color(hex: 0x6B7385)
    /// Search fields, sheets' inner blocks.
    static let ground = Color(hex: 0xF3F4F7)
    /// Chat background behind bubbles.
    static let wallpaper = Color(hex: 0xECEEF2)
    /// Screens, lists, received bubbles.
    static let surface = Color.white
    static let pressed = Color(hex: 0xF0F2F6)
    /// The only interactive accent.
    static let cobalt = Color(hex: 0x2350D8)
    static let cobaltDeep = Color(hex: 0x1B3FAE)
    static let cobaltSoft = Color(hex: 0xE9EEFC)
    /// The seal only.
    static let brass = Color(hex: 0xA47A2A)
    /// Brass on dark surfaces.
    static let brassBright = Color(hex: 0xD9B66C)
    static let brassSoft = Color(hex: 0xF7EFDD)

    // supporting
    static let navy950 = Color(hex: 0x0A1120)
    static let navy700 = Color(hex: 0x2E3D5C)
    static let blue400 = Color(hex: 0x7C9BF0)
    static let blue100 = Color(hex: 0xDCE4FB)
    /// Dividers.
    static let line = Color(hex: 0xE6E8EE)
    static let lineStrong = Color(hex: 0xCDD2DC)
    /// 8.1: the stroke of a control whose STATE or boundary is only visible through it — an unticked checkbox, an
    /// unselected radio, the edge of a text field. `lineStrong` is 1.52:1 on white, far under WCAG 1.4.11's 3:1 for
    /// non-text parts of a control, so an unticked Terms box was nearly invisible. This is 3.34:1 on white and
    /// 3.04:1 on Ground, and still clearly lighter than `slate` (5.95:1). Dividers and decoration keep `lineStrong`.
    static let control = Color(hex: 0x848D9E)
    static let success = Color(hex: 0x177A55)
    static let successBg = Color(hex: 0xE2F3EB)
    static let warn = Color(hex: 0x8A5A00)
    static let warnBg = Color(hex: 0xFFF2D9)
    /// Destructive text.
    /// 8.1 (ACCESSIBILITY.md A7): was 0xC23B30. 0xB5362C is the value Android uses: 5.95:1 on white, 5.16:1 on
    /// `dangerBg`, and it lifts the red view-once pill the audit measured at 3.96:1. Keep the two apps equal.
    static let danger = Color(hex: 0xB5362C)
    /// 8.1: was 0xFBE7E5, on which `danger` text is 4.46:1 — just under WCAG AA. This is 4.60:1 and looks the same.
    static let dangerBg = Color(hex: 0xFCEBEA)
    /// The online dot only.
    static let online = Color(hex: 0x1E9E62)
    /// Secondary text and unselected items on Ink.
    static let onDarkMuted = Color(hex: 0xB7C0D4)
    /// Errors on Ink.
    static let alert = Color(hex: 0xFF8F85)
    static let ok = Color(hex: 0x5CD6A0)
    /// Call / view-once stages.
    static let stage = Color(hex: 0x060B16)

    /// UIKit versions for appearance proxies.
    enum UI {
        static let ink = UIColor(hex: 0x111A2E)
        static let onDarkMuted = UIColor(hex: 0xB7C0D4)
        static let cobalt = UIColor(hex: 0x2350D8)
        static let blue400 = UIColor(hex: 0x7C9BF0)
    }
}

/// Font weights available in the bundled fonts.
enum HeyWeight {
    case regular, medium, semibold, bold
}

/**
 * Type (DESIGN.md): Display (Bricolage Grotesque Bold) ONLY for tab titles, the profile name and onboarding headlines;
 * Figtree for everything else; JetBrains Mono only for codes (invite code, pair alias, OTP). Fonts scale with Dynamic
 * Type relative to the matching text style.
 */
enum HeyFont {
    /// Bricolage Grotesque Bold. Night 3: with no `relativeTo`, it scales like the system style of the same size.
    static func display(_ size: CGFloat, relativeTo style: Font.TextStyle? = nil) -> Font {
        .custom("BricolageGrotesque-Bold", size: size, relativeTo: style ?? textStyle(for: size, display: true))
    }

    /// Figtree (bold maps to SemiBold: the heaviest cut bundled).
    ///
    /// Night 3: without `relativeTo`, the font scales with the Dynamic Type style whose default size matches (12 pt →
    /// `.caption`, 14 → `.subheadline`, 16 → `.body`…). Before, every call without it scaled as `.body`, so a 12 pt
    /// caption grew on the body curve and captions and body text drifted apart at the larger sizes. At the default
    /// text size nothing changes: `relativeTo` only decides how the size grows.
    static func body(_ size: CGFloat, _ weight: HeyWeight = .regular, relativeTo style: Font.TextStyle? = nil) -> Font {
        return .custom(figtreeName(weight), size: size, relativeTo: style ?? textStyle(for: size))
    }

    /// JetBrains Mono Medium.
    static func mono(_ size: CGFloat, relativeTo style: Font.TextStyle? = nil) -> Font {
        .custom("JetBrainsMono-Medium", size: size, relativeTo: style ?? textStyle(for: size))
    }

    /// The bundled Figtree cut for a weight.
    static func figtreeName(_ weight: HeyWeight) -> String {
        switch weight {
        case .regular: return "Figtree-Regular"
        case .medium: return "Figtree-Medium"
        case .semibold, .bold: return "Figtree-SemiBold"
        }
    }

    /// The Dynamic Type style whose default (Large) size is nearest to `size` — what a custom size should scale with.
    /// iOS defaults: caption2 11 · caption 12 · footnote 13 · subheadline 15 · callout 16 · body 17 · title3 20 ·
    /// title2 22 · title 28 · largeTitle 34. Hey's sizes sit about 1 pt under the system's, so 14 → subheadline and
    /// 16 → body (Hey's body size).
    static func textStyle(for size: CGFloat, display: Bool = false) -> Font.TextStyle {
        switch size {
        case ..<11.5: return .caption2
        case ..<12.5: return .caption
        case ..<13.5: return .footnote
        case ..<14.5: return .subheadline
        case ..<15.5: return .callout
        case ..<18.5: return display ? .title3 : .body
        case ..<21: return .title3
        case ..<25: return display ? .title : .title2
        case ..<31: return .title
        default: return .largeTitle
        }
    }

    /// Night 3: a role from the type scale (`HeyTextStyle`) — prefer this to a raw size in new code.
    static func style(_ role: HeyTextStyle) -> Font {
        role.isDisplay ? display(role.size, relativeTo: role.textStyle)
            : (role.isMono ? mono(role.size, relativeTo: role.textStyle) : body(role.size, role.weight, relativeTo: role.textStyle))
    }

    /// UIKit Figtree for appearance proxies (tab bar labels).
    static func uiBody(_ size: CGFloat, _ weight: HeyWeight = .regular) -> UIFont {
        let name = weight == .regular ? "Figtree-Regular" : (weight == .medium ? "Figtree-Medium" : "Figtree-SemiBold")
        return UIFont(name: name, size: size) ?? .systemFont(ofSize: size)
    }
}

/// Type scale (pt). Title 22 (Display, tab titles) · Hero 26 (Display) · Headline 17 semibold · Body 16 · Secondary 14 · Caption 12.
enum HeyType {
    static let title: CGFloat = 22
    static let hero: CGFloat = 26
    static let headline: CGFloat = 17
    static let body: CGFloat = 16
    static let secondary: CGFloat = 14
    static let caption: CGFloat = 12
    /// Night 3.
    static let callout: CGFloat = 15
    static let footnote: CGFloat = 13
    static let caption2: CGFloat = 11
}

/**
 * Night 3 — the type scale as roles. Each role is a size, a weight and the Dynamic Type style it grows with, so the
 * whole app scales together up to the accessibility sizes. Display (Bricolage) is only for `hero` / `title`.
 *
 *     Text("No chats yet").heyFont(.headline)        // or .font(HeyFont.style(.headline))
 *
 * | role         | pt | weight   | grows like  | use                                              |
 * |--------------|----|----------|-------------|--------------------------------------------------|
 * | hero         | 26 | Display  | .title      | onboarding headlines, profile name               |
 * | title        | 22 | Display  | .title2     | tab titles                                       |
 * | screenTitle  | 19 | semibold | .headline   | pushed-screen bar titles                         |
 * | headline     | 17 | semibold | .headline   | sheet / empty-state titles, section leads        |
 * | bodyStrong   | 16 | semibold | .body       | row titles, buttons                              |
 * | body         | 16 | regular  | .body       | body text, settings row titles, fields           |
 * | callout      | 15 | medium   | .callout    | inline actions (Add members), banners            |
 * | subheadline  | 14 | regular  | .subheadline| row subtitles, explanations, toasts              |
 * | footnote     | 13 | semibold | .footnote   | section headers, sheet-grid labels               |
 * | caption      | 12 | regular  | .caption    | timestamps, lock line, notices                   |
 * | caption2     | 11 | semibold | .caption2   | badges, tab labels                               |
 * | code         | 16 | mono     | .body       | invite codes, aliases, OTP                       |
 */
enum HeyTextStyle: CaseIterable {
    case hero, title, screenTitle, headline, bodyStrong, body, callout, subheadline, footnote, caption, caption2, code

    var size: CGFloat {
        switch self {
        case .hero: return HeyType.hero
        case .title: return HeyType.title
        case .screenTitle: return 19
        case .headline: return HeyType.headline
        case .bodyStrong, .body, .code: return HeyType.body
        case .callout: return HeyType.callout
        case .subheadline: return HeyType.secondary
        case .footnote: return HeyType.footnote
        case .caption: return HeyType.caption
        case .caption2: return HeyType.caption2
        }
    }

    var weight: HeyWeight {
        switch self {
        case .screenTitle, .headline, .bodyStrong, .footnote, .caption2: return .semibold
        case .callout: return .medium
        default: return .regular
        }
    }

    var textStyle: Font.TextStyle {
        switch self {
        case .hero: return .title
        case .title: return .title2
        case .screenTitle, .headline: return .headline
        case .bodyStrong, .body, .code: return .body
        case .callout: return .callout
        case .subheadline: return .subheadline
        case .footnote: return .footnote
        case .caption: return .caption
        case .caption2: return .caption2
        }
    }

    var isDisplay: Bool { self == .hero || self == .title }
    var isMono: Bool { self == .code }
}

extension View {
    /// Night 3: sets the font to a role of the type scale (`HeyTextStyle`).
    func heyFont(_ role: HeyTextStyle) -> some View { font(HeyFont.style(role)) }
}

/// Spacing / size tokens (4 pt grid). iOS touch targets: 44 pt minimum (Android uses 48 dp).
///
/// Night 3: the steps of the grid are named — `xxs` 2 · `xs` 4 · `sm` 8 · `md` 12 · `lg` 16 · `xl` 24 · `xxl` 32 ·
/// `xxxl` 48. Use them for padding and stack spacing; `gutter` (16) stays the screen edge.
enum HeySpace {
    static let xxs: CGFloat = 2
    static let xs: CGFloat = 4
    static let sm: CGFloat = 8
    static let md: CGFloat = 12
    static let lg: CGFloat = 16
    static let xl: CGFloat = 24
    static let xxl: CGFloat = 32
    static let xxxl: CGFloat = 48
    static let gutter: CGFloat = 16
    static let rowHeight: CGFloat = 72
    static let listAvatar: CGFloat = 50
    static let barAvatar: CGFloat = 38
    static let profileAvatar: CGFloat = 96
    static let touch: CGFloat = 44
    static let icon: CGFloat = 22
    /// Top bars are 64 pt tall under the status bar.
    static let barHeight: CGFloat = 64
    /// Room under the last list row for the FAB / tab bar.
    static let listBottomPadding: CGFloat = 96
}

/// Corner radii (night 3: named; the values are the ones the app already used).
enum HeyRadius {
    /// Chips, tiny tags.
    static let xs: CGFloat = 6
    /// Small buttons, notice pills, bubbles' tails.
    static let sm: CGFloat = 10
    /// Toasts, day pills, banners' inner blocks.
    static let md: CGFloat = 12
    /// Buttons, fields, cards, banners.
    static let lg: CGFloat = 14
    /// The FAB, large cards.
    static let xl: CGFloat = 18
    /// Sheets' top corners, hero cards.
    static let xxl: CGFloat = 24
}

/**
 * Elevation (night 3). Only things that float over content cast a shadow; rows and cards on a white screen use a
 * 1 pt `line` border instead. Black at low opacity reads as a shadow on every token and adds no hue.
 */
enum HeyShadow {
    /// A card lifted off Ground (rarely needed).
    case card
    /// The FAB, a floating button.
    case raised
    /// Toasts, banners, popovers — the highest layer below sheets.
    case floating

    var opacity: Double { switch self { case .card: return 0.06; case .raised: return 0.18; case .floating: return 0.12 } }
    var radius: CGFloat { switch self { case .card: return 4; case .raised: return 8; case .floating: return 10 } }
    var y: CGFloat { switch self { case .card: return 1; case .raised: return 3; case .floating: return 4 } }
}

extension View {
    /// Night 3: one of the three elevations.
    func heyShadow(_ level: HeyShadow) -> some View {
        shadow(color: Color.black.opacity(level.opacity), radius: level.radius, x: 0, y: level.y)
    }
}

/// Motion (DESIGN.md "Motion"): water, not bounce.
///
/// Night 3: Reduce Motion. Anything that MOVES (slides, scales, shimmer) must check it — use `.heyAnimation(_:value:)`
/// in views, `HeyMotion.animate` outside them, and `HeyMotion.transition(_:)` for insert/remove. With Reduce Motion on,
/// movement becomes a short cross-fade; nothing is removed outright, because a change with no transition at all is
/// harder to notice.
enum HeyMotion {
    /// cubic-bezier(0.22, 1, 0.36, 1), 160 ms — small state changes.
    static let small = Animation.timingCurve(0.22, 1, 0.36, 1, duration: 0.16)
    /// 280 ms — tab / list switches, drawers.
    static let medium = Animation.timingCurve(0.22, 1, 0.36, 1, duration: 0.28)
    /// 420 ms — full-screen pushes.
    static let large = Animation.timingCurve(0.22, 1, 0.36, 1, duration: 0.42)
    /// Night 3: the cross-fade that replaces movement under Reduce Motion.
    static let reduced = Animation.easeInOut(duration: 0.15)

    /// Reduce Motion is on (UIKit's flag; views should prefer `@Environment(\.accessibilityReduceMotion)`).
    @MainActor static var reduceMotion: Bool { UIAccessibility.isReduceMotionEnabled }

    /// `animation`, or the short cross-fade when Reduce Motion is on.
    static func respecting(_ animation: Animation, reduceMotion: Bool) -> Animation { reduceMotion ? reduced : animation }

    /// `withAnimation` that respects Reduce Motion — for actions (taps, model changes) outside a view's body.
    @MainActor static func animate<R>(_ animation: Animation = HeyMotion.medium, _ body: () throws -> R) rethrows -> R {
        try withAnimation(respecting(animation, reduceMotion: reduceMotion), body)
    }

    /// `transition`, or a plain fade when Reduce Motion is on.
    static func transition(_ transition: AnyTransition, reduceMotion: Bool) -> AnyTransition {
        reduceMotion ? .opacity : transition
    }
}

/// Night 3: `.animation(_:value:)` that becomes a short cross-fade under Reduce Motion.
private struct HeyAnimationModifier<V: Equatable>: ViewModifier {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let animation: Animation
    let value: V

    func body(content: Content) -> some View {
        content.animation(HeyMotion.respecting(animation, reduceMotion: reduceMotion), value: value)
    }
}

extension View {
    /// Animates changes of `value` with `animation` — or a 150 ms cross-fade when Reduce Motion is on.
    func heyAnimation<V: Equatable>(_ animation: Animation = HeyMotion.medium, value: V) -> some View {
        modifier(HeyAnimationModifier(animation: animation, value: value))
    }
}

/// Global UIKit appearance: Ink tab bar with white selected item, OnDarkMuted unselected, Cobalt badges (DESIGN.md 4.3).
enum HeyAppearance {
    /// Call once at launch (HeyApp.init).
    static func apply() {
        let tab = UITabBarAppearance()
        tab.configureWithOpaqueBackground()
        tab.backgroundColor = HeyColors.UI.ink
        tab.shadowColor = .clear
        for layout in [tab.stackedLayoutAppearance, tab.inlineLayoutAppearance, tab.compactInlineLayoutAppearance] {
            layout.normal.iconColor = HeyColors.UI.onDarkMuted
            layout.normal.titleTextAttributes = [.foregroundColor: HeyColors.UI.onDarkMuted, .font: HeyFont.uiBody(11, .medium)]
            layout.selected.iconColor = .white
            layout.selected.titleTextAttributes = [.foregroundColor: UIColor.white, .font: HeyFont.uiBody(11, .semibold)]
            layout.normal.badgeBackgroundColor = HeyColors.UI.cobalt
            layout.selected.badgeBackgroundColor = HeyColors.UI.cobalt
            // Night 3: the badge count in the app's own type (it was the system font, the one thing in the bar that
            // wasn't Figtree).
            let badgeText: [NSAttributedString.Key: Any] = [.foregroundColor: UIColor.white, .font: HeyFont.uiBody(12, .semibold)]
            layout.normal.badgeTextAttributes = badgeText
            layout.selected.badgeTextAttributes = badgeText
        }
        UITabBar.appearance().standardAppearance = tab
        UITabBar.appearance().scrollEdgeAppearance = tab
        UITabBar.appearance().tintColor = .white
        UITabBar.appearance().unselectedItemTintColor = HeyColors.UI.onDarkMuted

        // Screens draw their own Ink top bars (Kit/TopBars.swift); the system bar stays hidden but matches if shown.
        let nav = UINavigationBarAppearance()
        nav.configureWithOpaqueBackground()
        nav.backgroundColor = HeyColors.UI.ink
        nav.shadowColor = .clear
        nav.titleTextAttributes = [.foregroundColor: UIColor.white, .font: HeyFont.uiBody(17, .semibold)]
        UINavigationBar.appearance().standardAppearance = nav
        UINavigationBar.appearance().scrollEdgeAppearance = nav
        UINavigationBar.appearance().compactAppearance = nav
        UINavigationBar.appearance().tintColor = .white

        UISwitch.appearance().onTintColor = HeyColors.UI.cobalt
    }
}

extension View {
    /// Paints the status-bar area Ink (the status bar text is light app-wide) — for screens with a white top.
    func inkStatusBar() -> some View {
        overlay(alignment: .top) {
            // Wave 3 (CI walk-04/06/07: the clock and signal were white on white): the colour must ignore the safe
            // area INSIDE the zero-height frame. The other way round — `.frame(height: 0).ignoresSafeArea()` — the
            // frame stays 0 pt tall and nothing is painted.
            HeyColors.ink.ignoresSafeArea(edges: .top).frame(height: 0)
        }
    }
}
