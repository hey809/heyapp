import SwiftUI
import UIKit // UIAccessibility (Announce)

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
                .accessibilityHidden(true) // decoration: the title says it
            Text(title)
                .font(HeyFont.body(HeyType.headline, .semibold, relativeTo: .headline))
                .foregroundColor(HeyColors.ink)
                .multilineTextAlignment(.center)
                .accessibilityAddTraits(.isHeader)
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

/**
 * 8.1 — saying a change of state out loud to VoiceOver.
 *
 * Hey tells people things by changing the screen: a toast appears ("Couldn't send that"), the composer's line turns
 * into "Sending photo…", a face-check step moves on. `.accessibilityAddTraits(.updatesFrequently)` marks an element as
 * changing often; it does **not** read the change out. Until 8.1 nothing in the app was ever announced, so a blind user
 * heard no error at all — and every error arrives as a toast.
 *
 * Every toast is announced by `toastHost` below, so nothing that shows one has to remember to. Other changes call
 * `Announce.say` or `.announcing(_:)` themselves (ChatView: "Sending photo"; the face check: each step and its result).
 */
@MainActor
enum Announce {
    private static var last: (text: String, at: Date)?

    /// Reads `text` out to VoiceOver. A no-op when no assistive technology is running. The same text twice within a
    /// second is said once: two toast hosts can be on screen together (a full-screen sheet over the tabs, the updated
    /// Terms over the app) and both see the same toast. Announcements do not queue — one posted while another is read
    /// is dropped — so keep them to real changes of state, never one per keystroke or per camera frame.
    static func say(_ text: String) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        let now = Date()
        if let last, last.text == t, now.timeIntervalSince(last.at) < 1 { return }
        last = (t, now)
        UIAccessibility.post(notification: .announcement, argument: t)
    }
}

extension View {
    /// Announces `text` each time it changes to a new non-nil value (a message the screen shows and then removes).
    func announcing(_ text: String?) -> some View {
        onChange(of: text) { value in
            // onChange's action is not main-actor isolated in the iOS 16 SDK; Announce is, so hop to it.
            if let value { Task { @MainActor in Announce.say(value) } }
        }
    }

    /// Shows `text` as a toast above the bottom edge (animated in/out), and says it to VoiceOver (8.1). RootView
    /// already hosts `model.toast`.
    func toastHost(_ text: String?, bottomPadding: CGFloat = 90) -> some View {
        announcing(text).overlay(alignment: .bottom) {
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
                    .accessibilityHidden(true)
                Text(label).font(HeyFont.body(13)).foregroundColor(HeyColors.ink).lineLimit(2)
                    .multilineTextAlignment(.center)
                    .minimumScaleFactor(0.85)
            }
            .padding(.vertical, 10)
            .frame(maxWidth: .infinity)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
    }
}
