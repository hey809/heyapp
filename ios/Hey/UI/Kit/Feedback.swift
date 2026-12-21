import SwiftUI
import UIKit // UIAccessibility (Announce)

/**
 * The one state screen: empty, error, or "nothing here for this filter". Icon, one-line title, one or two short
 * sentences, at most one main action (and, night 3, an optional quiet second one). Centred, calm.
 *
 * Night 3: the icon sits in a Cobalt-soft disc (it was grey on grey and read as "disabled"); `tone: .error` uses the
 * danger pair for failures; the text keeps its full length at every text size (it was allowed to truncate).
 * `ErrorState` and `LoadingState` are the other two states; use all three instead of one-off layouts.
 */
struct EmptyState: View {
    /// Night 3: what the state is about — sets the icon colours only.
    enum Tone { case neutral, error }

    let icon: String
    let title: String
    let message: String
    var actionLabel: String? = nil
    var action: (() -> Void)? = nil
    var secondaryLabel: String? = nil
    var secondaryAction: (() -> Void)? = nil
    var tone: Tone = .neutral

    /// `icon` is an SF Symbol. `secondaryLabel`/`secondaryAction` add a quiet (ghost) second action under the first.
    init(icon: String, title: String, message: String, actionLabel: String? = nil, action: (() -> Void)? = nil,
         secondaryLabel: String? = nil, secondaryAction: (() -> Void)? = nil, tone: Tone = .neutral) {
        self.icon = icon; self.title = title; self.message = message; self.actionLabel = actionLabel; self.action = action
        self.secondaryLabel = secondaryLabel; self.secondaryAction = secondaryAction; self.tone = tone
    }

    var body: some View {
        VStack(spacing: HeySpace.sm) {
            Image(systemName: icon)
                .font(.system(size: 28, weight: .regular))
                .foregroundColor(tone == .error ? HeyColors.danger : HeyColors.cobalt)
                .frame(width: 72, height: 72)
                .background(Circle().fill(tone == .error ? HeyColors.dangerBg : HeyColors.cobaltSoft))
                .padding(.bottom, HeySpace.sm)
                .accessibilityHidden(true) // decoration: the title says it
            Text(title)
                .heyFont(.headline)
                .foregroundColor(HeyColors.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(message)
                .heyFont(.subheadline)
                .foregroundColor(HeyColors.slate)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: 300)
            if let actionLabel, let action {
                HeyButton(actionLabel, small: true, action: action).padding(.top, HeySpace.md)
            }
            if let secondaryLabel, let secondaryAction {
                HeyButton(secondaryLabel, variant: .ghost, small: true, action: secondaryAction)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, HeySpace.xxl)
        .padding(.vertical, HeySpace.xxxl)
    }
}

/**
 * Night 3: something failed to load. Friendly by default ("Couldn't load this" / "Check your connection and try
 * again." / "Try again"); pass your own words when you know what failed. Plays no haptic — the user didn't act.
 *
 *     if let error = loadError { ErrorState(message: error) { reload() } }
 */
struct ErrorState: View {
    var icon: String = "wifi.exclamationmark"
    var title: String = "Couldn't load this"
    var message: String = "Check your connection and try again."
    var retryLabel: String = "Try again"
    let retry: (() -> Void)?

    init(icon: String = "wifi.exclamationmark", title: String = "Couldn't load this",
         message: String = "Check your connection and try again.", retryLabel: String = "Try again",
         retry: (() -> Void)? = nil) {
        self.icon = icon; self.title = title; self.message = message; self.retryLabel = retryLabel; self.retry = retry
    }

    var body: some View {
        EmptyState(icon: icon, title: title, message: message, actionLabel: retry == nil ? nil : retryLabel,
                   action: retry.map { r in { Haptics.tap(); r() } }, tone: .error)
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
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, HeySpace.lg)
            .padding(.vertical, HeySpace.md)
            .frame(maxWidth: 480) // night 3 pass 2: same cap as Android
            .background(RoundedRectangle(cornerRadius: HeyRadius.md, style: .continuous).fill(HeyColors.ink))
            // Night 3: a toast floats over white lists and over Ink; the shadow separates it from an Ink bar or bubble.
            .heyShadow(.floating)
            .padding(.horizontal, HeySpace.lg)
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
            ToastLayer(text: text, bottomPadding: bottomPadding)
        }
    }

    /**
     * Confirmation for anything that can't be undone (block, disconnect, leave, delete, sign out, remove device).
     * `confirmLabel` repeats the verb ("Block", "Leave"). `danger` makes it red (destructive role).
     */
    func confirmDialog(isPresented: Binding<Bool>, title: String, message: String, confirmLabel: String,
                       danger: Bool = true, onConfirm: @escaping () -> Void) -> some View {
        // Pass 2 (parity with Android's ConfirmDialog): the haptic comes with the CONFIRM tap — heavier when it is
        // destructive. Cancel is silent.
        alert(title, isPresented: isPresented) {
            Button(confirmLabel, role: danger ? .destructive : nil) {
                Haptics.play(danger ? .longPress : .confirm)
                onConfirm()
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text(message)
        }
    }

    /// A bottom sheet with a drag handle (new chat, attachments, message actions). Medium + large detents.
    /// Pass 2: `title` puts the one sheet heading (`SheetHeading`, a VoiceOver header) at the top — as Android's HeySheet.
    func heySheet<Content: View>(isPresented: Binding<Bool>, title: String? = nil,
                                 @ViewBuilder content: @escaping () -> Content) -> some View {
        sheet(isPresented: isPresented) {
            VStack(spacing: 0) {
                if let title { SheetHeading(title) }
                content()
            }
                .frame(maxWidth: .infinity, alignment: .top)
                .padding(.top, 12)
                .padding(.bottom, 12)
                .background(HeyColors.surface)
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
    }

    /// Item-driven `heySheet`.
    func heySheet<Item: Identifiable, Content: View>(item: Binding<Item?>, title: String? = nil,
                                                     @ViewBuilder content: @escaping (Item) -> Content) -> some View {
        sheet(item: item) { value in
            VStack(spacing: 0) {
                if let title { SheetHeading(title) }
                content(value)
            }
                .frame(maxWidth: .infinity, alignment: .top)
                .padding(.top, 12)
                .padding(.bottom, 12)
                .background(HeyColors.surface)
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
    }
}

/// The toast's slot: rises in and fades out (only fades under Reduce Motion — night 3).
private struct ToastLayer: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let text: String?
    let bottomPadding: CGFloat

    var body: some View {
        ZStack {
            if let text {
                ToastView(text: text)
                    // Pass 2 (parity with Android): rises in, fades out — leaving, it doesn't slide over the content.
                    .transition(HeyMotion.transition(
                        .asymmetric(insertion: .move(edge: .bottom).combined(with: .opacity), removal: .opacity),
                        reduceMotion: reduceMotion))
                    .id(text)
            }
        }
        .padding(.bottom, bottomPadding)
        .animation(HeyMotion.respecting(HeyMotion.medium, reduceMotion: reduceMotion), value: text)
        .allowsHitTesting(false)
    }
}

// MARK: - skeleton loading (night 3)

/**
 * Night 3: placeholders in the shape of what is loading, instead of a lone spinner — the screen keeps its layout,
 * nothing jumps when the content arrives, and it feels faster. Blocks are `HeyColors.ground`; they breathe gently
 * (opacity) unless Reduce Motion is on. VoiceOver hears one "Loading" element, never the blocks.
 *
 *     if model.loaded { list } else { SkeletonList() }            // chats / people / calls
 *     SkeletonList(rows: 4, avatar: .square)                      // groups
 *     SomeCard().heySkeleton(!loaded)                             // any view: redacted + breathing
 */
struct SkeletonBlock: View {
    var width: CGFloat? = nil
    var height: CGFloat = 12
    var radius: CGFloat = 6

    init(width: CGFloat? = nil, height: CGFloat = 12, radius: CGFloat = 6) {
        self.width = width; self.height = height; self.radius = radius
    }

    var body: some View {
        RoundedRectangle(cornerRadius: radius, style: .continuous)
            .fill(HeyColors.ground)
            .frame(width: width, height: height)
            .frame(maxWidth: width == nil ? .infinity : nil, alignment: .leading)
    }
}

/// The avatar shape of a skeleton row: people are circles, groups rounded squares, settings rows small icons.
enum SkeletonAvatar { case circle, square, icon, none }

/// One placeholder `ListRow`: avatar, a title bar and a subtitle bar, 72 pt like the real row.
struct SkeletonRow: View {
    var avatar: SkeletonAvatar = .circle
    /// 0…1, varies the bar widths so a list of them doesn't look like a barcode.
    var seed: Int = 0

    init(avatar: SkeletonAvatar = .circle, seed: Int = 0) { self.avatar = avatar; self.seed = seed }

    var body: some View {
        let widths: [CGFloat] = [0.55, 0.4, 0.62, 0.48, 0.35, 0.58]
        let w = widths[abs(seed) % widths.count]
        HStack(spacing: 14) {
            switch avatar {
            case .circle: Circle().fill(HeyColors.ground).frame(width: HeySpace.listAvatar, height: HeySpace.listAvatar)
            case .square:
                RoundedRectangle(cornerRadius: HeySpace.listAvatar * 0.28, style: .continuous).fill(HeyColors.ground)
                    .frame(width: HeySpace.listAvatar, height: HeySpace.listAvatar)
            case .icon: RoundedRectangle(cornerRadius: 6).fill(HeyColors.ground).frame(width: 24, height: 24)
            case .none: EmptyView()
            }
            GeometryReader { g in
                VStack(alignment: .leading, spacing: 10) {
                    SkeletonBlock(width: g.size.width * w, height: 13)
                    SkeletonBlock(width: g.size.width * min(0.9, w + 0.3), height: 11)
                }
                .frame(maxHeight: .infinity, alignment: .center)
            }
            .frame(height: 40)
        }
        .padding(.horizontal, HeySpace.gutter)
        .frame(minHeight: avatar == .icon ? 56 : HeySpace.rowHeight)
    }
}

/// A screenful of `SkeletonRow`s, breathing; one "Loading" element for VoiceOver.
struct SkeletonList: View {
    var rows: Int = 6
    var avatar: SkeletonAvatar = .circle
    var label: String = "Loading"

    init(rows: Int = 6, avatar: SkeletonAvatar = .circle, label: String = "Loading") {
        self.rows = rows; self.avatar = avatar; self.label = label
    }

    var body: some View {
        VStack(spacing: 0) {
            ForEach(0..<rows, id: \.self) { i in SkeletonRow(avatar: avatar, seed: i) }
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .modifier(Breathing(active: true))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(label)
        .accessibilityAddTraits(.updatesFrequently)
    }
}

/// The skeleton's gentle opacity pulse (1 ↔ 0.55, 0.9 s). Off under Reduce Motion.
private struct Breathing: ViewModifier {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let active: Bool
    @State private var dim = false

    func body(content: Content) -> some View {
        content
            .opacity(active && dim && !reduceMotion ? 0.55 : 1)
            // Scoped to `dim`, so the endless pulse never catches a layout change of the content (withAnimation
            // in onAppear would also animate the rows' first layout, forever).
            .animation(reduceMotion ? nil : Animation.easeInOut(duration: 0.9).repeatForever(autoreverses: true), value: dim)
            .onAppear { if active && !reduceMotion { dim = true } }
    }
}

extension View {
    /// Night 3: while `active`, shows this view as a placeholder (SwiftUI's redaction: text and images become blocks)
    /// that breathes, hides it from VoiceOver behind one "Loading" element, and ignores taps.
    @ViewBuilder func heySkeleton(_ active: Bool, label: String = "Loading") -> some View {
        if active {
            self.redacted(reason: .placeholder)
                .modifier(Breathing(active: true))
                .allowsHitTesting(false)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(label)
        } else {
            self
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
                Text(label).font(HeyFont.body(13, relativeTo: .footnote)).foregroundColor(HeyColors.ink).lineLimit(2)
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
