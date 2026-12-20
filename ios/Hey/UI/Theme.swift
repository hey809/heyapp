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
    /// Bricolage Grotesque Bold.
    static func display(_ size: CGFloat, relativeTo style: Font.TextStyle = .title) -> Font {
        .custom("BricolageGrotesque-Bold", size: size, relativeTo: style)
    }

    /// Figtree (bold maps to SemiBold: the heaviest cut bundled).
    static func body(_ size: CGFloat, _ weight: HeyWeight = .regular, relativeTo style: Font.TextStyle = .body) -> Font {
        let name: String
        switch weight {
        case .regular: name = "Figtree-Regular"
        case .medium: name = "Figtree-Medium"
        case .semibold, .bold: name = "Figtree-SemiBold"
        }
        return .custom(name, size: size, relativeTo: style)
    }

    /// JetBrains Mono Medium.
    static func mono(_ size: CGFloat, relativeTo style: Font.TextStyle = .body) -> Font {
        .custom("JetBrainsMono-Medium", size: size, relativeTo: style)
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
}

/// Spacing / size tokens (4 pt grid). iOS touch targets: 44 pt minimum (Android uses 48 dp).
enum HeySpace {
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

/// Motion (DESIGN.md "Motion"): water, not bounce.
enum HeyMotion {
    /// cubic-bezier(0.22, 1, 0.36, 1), 160 ms — small state changes.
    static let small = Animation.timingCurve(0.22, 1, 0.36, 1, duration: 0.16)
    /// 280 ms — tab / list switches, drawers.
    static let medium = Animation.timingCurve(0.22, 1, 0.36, 1, duration: 0.28)
    /// 420 ms — full-screen pushes.
    static let large = Animation.timingCurve(0.22, 1, 0.36, 1, duration: 0.42)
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
