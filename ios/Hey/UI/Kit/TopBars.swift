import SwiftUI

/*
 * Every top bar is Ink (under the status bar too) with white title and icons, 64 pt and taller when the text size
 * asks for it, no divider (DESIGN.md).
 * Icons placed in `actions` must be white or `HeyColors.onDarkMuted`; badges stay Cobalt. Screens using these bars
 * hide the system navigation bar (`.toolbar(.hidden, for: .navigationBar)`) and get light status-bar content.
 * The animated CipherField strip behind the bars is not part of the core (see INTERFACES.md "Known gaps").
 */

/// The top bar of a TAB (Chats, Groups, People, Calls): big white Display title on the left, up to 3 icon actions right.
struct TabTopBar<Actions: View>: View {
    let title: String
    let actions: Actions

    /// A tab bar titled `title` with trailing `actions` (use `IconBtn(…, tint: .white)`).
    init(_ title: String, @ViewBuilder actions: () -> Actions) {
        self.title = title
        self.actions = actions()
    }

    var body: some View {
        HStack(spacing: 0) {
            Text(title)
                .font(HeyFont.display(HeyType.title))
                .tracking(-0.2)
                .foregroundColor(.white)
                .lineLimit(1)
                // Dynamic Type: the title scales with the text size, so a fixed 64 pt bar cut the top and bottom off
                // it at the accessibility sizes. The bar now grows, and the title shrinks a little before it does.
                .minimumScaleFactor(0.7)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 8)
            HStack(spacing: 0) { actions }
        }
        .padding(.leading, HeySpace.gutter)
        .padding(.trailing, 4)
        .frame(minHeight: HeySpace.barHeight)
        .frame(maxWidth: .infinity)
        .background(HeyColors.ink.ignoresSafeArea(edges: .top))
    }
}

extension TabTopBar where Actions == EmptyView {
    /// A tab bar without actions.
    init(_ title: String) { self.init(title) { EmptyView() } }
}

/// The top bar of a pushed SCREEN: back, title (+ optional subtitle), actions on the right.
struct ScreenTopBar<Actions: View>: View {
    let title: String
    var subtitle: String?
    let onBack: () -> Void
    let actions: Actions

    /// A screen bar; `onBack` usually `model.back()`.
    init(_ title: String, subtitle: String? = nil, onBack: @escaping () -> Void, @ViewBuilder actions: () -> Actions) {
        self.title = title
        self.subtitle = subtitle
        self.onBack = onBack
        self.actions = actions()
    }

    var body: some View {
        HStack(spacing: 0) {
            IconBtn("chevron.backward", label: "Back", tint: .white, action: onBack)
            VStack(alignment: .leading, spacing: 1) {
                Text(title)
                    .font(HeyFont.body(19, .semibold, relativeTo: .headline))
                    .foregroundColor(.white)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7) // see TabTopBar: the title must not be clipped at accessibility sizes
                    .accessibilityAddTraits(.isHeader)
                if let subtitle {
                    Text(subtitle)
                        .font(HeyFont.body(HeyType.caption, relativeTo: .caption))
                        .foregroundColor(HeyColors.onDarkMuted)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                }
            }
            .padding(.leading, 4)
            .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: 0) { actions }
        }
        .padding(.horizontal, 4)
        .frame(minHeight: HeySpace.barHeight)
        .frame(maxWidth: .infinity)
        .background(HeyColors.ink.ignoresSafeArea(edges: .top))
    }
}

extension ScreenTopBar where Actions == EmptyView {
    /// A screen bar without actions.
    init(_ title: String, subtitle: String? = nil, onBack: @escaping () -> Void) {
        self.init(title, subtitle: subtitle, onBack: onBack) { EmptyView() }
    }
}
