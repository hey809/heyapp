import SwiftUI

/// Empty screen: icon, one-line title, one short sentence, at most one action. Centered, calm.
struct EmptyState: View {
    let icon: String
    let title: String
    let message: String
    var actionLabel: String? = nil
    var action: (() -> Void)? = nil

    /// `icon` is an SF Symbol.
    init(icon: String, title: String, message: String, actionLabel: String? = nil, action: (() -> Void)? = nil) {
        self.icon = icon; self.title = title; self.message = message; self.actionLabel = actionLabel; self.action = action
    }

    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: icon)
                .font(.system(size: 26))
                .foregroundColor(HeyColors.slate)
                .frame(width: 64, height: 64)
                .background(Circle().fill(HeyColors.ground))
                .padding(.bottom, 8)
            Text(title)
                .font(HeyFont.body(HeyType.headline, .semibold, relativeTo: .headline))
                .foregroundColor(HeyColors.ink)
                .multilineTextAlignment(.center)
            Text(message)
                .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
                .foregroundColor(HeyColors.slate)
                .multilineTextAlignment(.center)
            if let actionLabel, let action {
                HeyButton(actionLabel, small: true, action: action).padding(.top, 8)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 40)
        .padding(.vertical, 48)
    }
}

/// The toast pill (Ink, white text). Use `.toastHost(model.toast)` rather than placing it by hand.
struct ToastView: View {
    let text: String

    var body: some View {
        Text(text)
            .font(HeyFont.body(14, .medium, relativeTo: .subheadline))
            .foregroundColor(.white)
            .multilineTextAlignment(.center)
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ink))
            .padding(.horizontal, 16)
            .accessibilityAddTraits(.updatesFrequently)
    }
}

extension View {
    /// Shows `text` as a toast above the bottom edge (animated in/out). RootView already hosts `model.toast`.
    func toastHost(_ text: String?, bottomPadding: CGFloat = 90) -> some View {
        overlay(alignment: .bottom) {
            ZStack {
                if let text {
                    ToastView(text: text)
                        .transition(.move(edge: .bottom).combined(with: .opacity))
                        .id(text)
                }
            }
            .padding(.bottom, bottomPadding)
            .animation(HeyMotion.medium, value: text)
            .allowsHitTesting(false)
        }
    }

    /**
     * Confirmation for anything that can't be undone (block, disconnect, leave, delete, sign out, remove device).
     * `confirmLabel` repeats the verb ("Block", "Leave"). `danger` makes it red (destructive role).
     */
    func confirmDialog(isPresented: Binding<Bool>, title: String, message: String, confirmLabel: String,
                       danger: Bool = true, onConfirm: @escaping () -> Void) -> some View {
        alert(title, isPresented: isPresented) {
            Button(confirmLabel, role: danger ? .destructive : nil, action: onConfirm)
            Button("Cancel", role: .cancel) {}
        } message: {
            Text(message)
        }
    }

    /// A bottom sheet with a drag handle (new chat, attachments, message actions). Medium + large detents.
    func heySheet<Content: View>(isPresented: Binding<Bool>, @ViewBuilder content: @escaping () -> Content) -> some View {
        sheet(isPresented: isPresented) {
            VStack(spacing: 0) { content() }
                .frame(maxWidth: .infinity, alignment: .top)
                .padding(.top, 12)
                .padding(.bottom, 12)
                .background(HeyColors.surface)
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
    }

    /// Item-driven `heySheet`.
    func heySheet<Item: Identifiable, Content: View>(item: Binding<Item?>, @ViewBuilder content: @escaping (Item) -> Content) -> some View {
        sheet(item: item) { value in
            VStack(spacing: 0) { content(value) }
                .frame(maxWidth: .infinity, alignment: .top)
                .padding(.top, 12)
                .padding(.bottom, 12)
                .background(HeyColors.surface)
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
    }
}

/// A big round action in a sheet grid (attachments): 56 pt tinted circle + label.
struct SheetAction: View {
    let icon: String
    let label: String
    var tint: Color = HeyColors.cobalt
    let action: () -> Void

    /// `icon` is an SF Symbol.
    init(icon: String, label: String, tint: Color = HeyColors.cobalt, action: @escaping () -> Void) {
        self.icon = icon; self.label = label; self.tint = tint; self.action = action
    }

    var body: some View {
        Button(action: action) {
            VStack(spacing: 8) {
                Image(systemName: icon)
                    .font(.system(size: 24))
                    .foregroundColor(tint)
                    .frame(width: 56, height: 56)
                    .background(Circle().fill(tint.opacity(0.12)))
                Text(label).font(HeyFont.body(13)).foregroundColor(HeyColors.ink).lineLimit(1)
            }
            .padding(.vertical, 10)
            .frame(maxWidth: .infinity)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
    }
}
