import SwiftUI

/**
 * Root: onboarding → set PIN → the tabs; the lock screen above everything when locked; a privacy cover in the app
 * switcher and while the screen is recorded (iOS has no FLAG_SECURE: screenshots can't be blocked, the snapshot and
 * recordings can be covered). scenePhase drives AppModel.onForeground / onBackground (lock timing, live connection).
 */
struct RootView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.scenePhase) private var scenePhase
    @State private var captured = UIScreen.main.isCaptured
    /// Night 2 (N2-H2): an opened `hey://invite/…` waiting for "Send request" — never sent without it.
    @State private var pendingInvite: (text: String, alias: String)?
    /// 8.1: PushCenter says the notification explanation is due (`.heyPushPrimerDue`).
    @State private var primerDue = false
    /// Night 2: a `hey://` link that arrived while Hey was locked, acted on once it is unlocked.
    @State private var linkWhileLocked: URL?

    /// Night 2: the privacy cover is due (the app switcher, a recording / mirroring of the chats).
    private var coverMessage: String?? {
        if scenePhase != .active { return .some(nil) }
        if captured && model.blockScreenshots && model.stage == .app && !model.locked {
            return .some("Hey is hidden while the screen is recorded or mirrored.")
        }
        return nil
    }

    /// Night 2: the lock screen and the privacy cover, shown in `ShieldWindow` above every sheet and alert.
    private var shield: some View {
        ZStack {
            if model.locked { LockView() }
            if let message = coverMessage { PrivacyCover(message: message) }
        }
        .environmentObject(model)
        .preferredColorScheme(.light)
        .tint(HeyColors.cobalt)
    }

    /// 8.1: the explanation waits behind anything more important — the lock, the PIN setup, the updated Terms.
    private var primerShowable: Bool {
        primerDue && model.stage == .app && !model.needsPinSetup && !model.locked && !model.termsOutdated
    }

    var body: some View {
        ZStack {
            content
                // Day 4 (D2/D4): the PIN screens, sign-up and verification only work upright.
                .portraitOnly(when: model.locked || model.needsPinSetup || model.stage != .app)
            if model.stage == .app && !model.needsPinSetup {
                CallOverlay().zIndex(5) // nothing when idle; full-screen call or the minimised pill
            }
            // 8.0 A: the Terms changed since this account accepted them — one screen, the same checkbox, before
            // anything else. Above the call overlay (a call can still be ended from the system call screen) and
            // below the lock screen, which must always come first.
            if model.termsOutdated && model.stage == .app && !model.needsPinSetup {
                TermsUpdatedView().transition(.opacity).zIndex(8)
            }
            if model.suspended {
                SuspendedNotice { model.suspended = false }.transition(.opacity).zIndex(15)
            }
            // Night 2: the lock screen itself is in ShieldWindow (above sheets and alerts, which used to cover it).
            // This opaque layer stays under it, so nothing of the app shows in the first frame before that window exists.
            if model.locked {
                PrivacyCover(message: nil).zIndex(10)
            }
            if let message = coverMessage {
                PrivacyCover(message: message).zIndex(20)
            }
        }
        .background(ShieldWindow(shown: model.locked || coverMessage != nil,
                                  takesKeyboard: model.locked || (coverMessage ?? nil) != nil, shield: shield))
        .animation(HeyMotion.small, value: model.locked)
        .onChange(of: model.locked) { locked in
            // Night 2: a link that came in while locked is acted on only now, after the PIN / Face ID.
            if !locked, let url = linkWhileLocked { linkWhileLocked = nil; handle(url) }
        }
        .onAppear { model.onForeground() }
        .onChange(of: scenePhase) { phase in
            switch phase {
            case .active: model.onForeground()
            case .background: model.onBackground()
            default: break
            }
            // Night 2: read receipts only while Hey is really on screen. After onForeground, which may lock first.
            model.setSceneActive(phase == .active)
        }
        .onReceive(NotificationCenter.default.publisher(for: UIScreen.capturedDidChangeNotification)) { _ in
            captured = UIScreen.main.isCaptured
        }
        .onOpenURL(perform: handle)
        // 8.1: notifications are explained before iOS asks (PushPrimer, AppTypes.swift). A swipe-down is neither
        // answer: nothing is recorded and it is offered again on a later launch.
        .onReceive(NotificationCenter.default.publisher(for: .heyPushPrimerDue)) { _ in primerDue = true }
        .sheet(isPresented: Binding(get: { primerShowable }, set: { if !$0 { primerDue = false } })) {
            ScrollView {
                NotificationPrimer(
                    onAllow: {
                        primerDue = false
                        NotificationCenter.default.post(name: .heyPushPrimerAllow, object: nil)
                    },
                    onLater: {
                        primerDue = false
                        NotificationCenter.default.post(name: .heyPushPrimerLater, object: nil)
                    })
                .padding(.top, 20)
            }
            .background(HeyColors.surface)
            .presentationDetents([.medium, .large])
            .presentationDragIndicator(.visible)
        }
        .confirmDialog(isPresented: Binding(get: { pendingInvite != nil && !model.locked }, set: { if !$0 { pendingInvite = nil } }),
                       title: "Send a connection request?",
                       message: "This link asks Hey to send a connection request to the person whose code is \(pendingInvite?.alias ?? ""). Hey can't show their name until the request is sent, and if they have already asked to connect with you, this accepts. Only continue if you know who sent you this link.",
                       confirmLabel: "Send request", danger: false) {
            if let invite = pendingInvite { model.joinWithAlias(invite.text, proof: .openedLink) }
            pendingInvite = nil
        }
    }

    @ViewBuilder private var content: some View {
        if model.stage != .app {
            OnboardingView()
        } else if model.needsPinSetup {
            SetPinView()
        } else {
            MainView()
        }
    }

    /// `hey://invite/…` → asks, then sends a connection request; `hey://verify/<id>/<pk>` → compares the key (never
    /// seals: N2-H3); `hey://link/…` → nothing (N2-H2, `DeepLink`).
    private func handle(_ url: URL) {
        guard model.stage == .app, !model.needsPinSetup else { return }
        // Night 2 bug fix: links were acted on behind the lock screen — `hey://link/…` put "Link this device?" (an
        // alert, so ABOVE the lock screen) in front of whoever held the phone, and one tap linked their browser to the
        // account; invites were sent and lines sealed without the PIN. Held until Hey is unlocked.
        if model.locked { linkWhileLocked = url; return }
        let text = url.absoluteString
        switch DeepLink.action(for: text) {
        case .invite(let alias): pendingInvite = (text, alias)
        case .verify(let userId): model.verifyScanned(userId: userId, text: text, proof: .openedLink)
        case .ignored: break
        }
    }
}

/// Ink cover with the logo: the app-switcher snapshot and screen recordings show this instead of chats.
struct PrivacyCover: View {
    let message: String?

    var body: some View {
        ZStack {
            HeyColors.ink.ignoresSafeArea()
            VStack(spacing: 16) {
                HeyLogo(size: 64, light: true)
                if let message {
                    Text(message)
                        .font(HeyFont.body(15))
                        .foregroundColor(HeyColors.onDarkMuted)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 40)
                }
            }
        }
        .accessibilityElement()
        .accessibilityLabel(message ?? "Hey")
    }
}

/// The signed-in app: four tabs on an Ink tab bar, pushed screens over them, toasts and SOS banners on top.
struct MainView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        NavigationStack(path: $model.path) {
            TabView(selection: $model.tab) {
                ChatsTab()
                    .tabItem { Label("Chats", systemImage: "bubble.left.and.bubble.right") }
                    .tag(AppTab.chats)
                    .badge(model.unreadTotal)
                GroupsTab()
                    .tabItem { Label("Groups", systemImage: "person.3") }
                    .tag(AppTab.groups)
                    .badge(model.groupUnreadTotal)
                PeopleTab()
                    .tabItem { Label("People", systemImage: "person.crop.circle.badge.plus") }
                    .tag(AppTab.people)
                    .badge(model.requests.incoming.count)
                CallsTab()
                    .tabItem { Label("Calls", systemImage: "phone") }
                    .tag(AppTab.calls)
                    .badge(model.missedCalls)
            }
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: Route.self) { route in
                RouteView(route: route)
                    .toolbar(.hidden, for: .navigationBar)
            }
        }
        .toastHost(model.toast)
        .overlay(alignment: .top) { SosBanners() }
    }
}

/// "Your emergency wipe runs in 23 h — I'm here" (blocking until answered) and "Your emergency wipe ran on …".
struct SosBanners: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(spacing: HeySpace.sm) {
            if let warning = model.sosWarning {
                banner(text: warningText(warning.wipeAt), button: "I'm here", danger: true) { model.sosCheckin() }
                    .transition(HeyMotion.transition(.move(edge: .top).combined(with: .opacity), reduceMotion: reduceMotion))
            }
            if let ran = model.sosNotice {
                banner(text: model.sosNoticeText(ran), button: "OK", danger: false) { model.dismissSosNotice() }
                    .transition(HeyMotion.transition(.move(edge: .top).combined(with: .opacity), reduceMotion: reduceMotion))
            }
        }
        .padding(.horizontal, HeySpace.md)
        .padding(.top, 72)
        // Night 3: the banners slide in under the bar (a fade under Reduce Motion) instead of popping in.
        .animation(HeyMotion.respecting(HeyMotion.medium, reduceMotion: reduceMotion), value: model.sosWarning != nil)
        .animation(HeyMotion.respecting(HeyMotion.medium, reduceMotion: reduceMotion), value: model.sosNotice != nil)
    }

    private func warningText(_ at: Date?) -> String {
        guard let at else { return "Your emergency wipe runs soon." }
        let hours = max(0, Int(at.timeIntervalSinceNow / 3600))
        return hours >= 1 ? "Your emergency wipe runs in \(hours) h." : "Your emergency wipe runs in less than an hour."
    }

    private func banner(text: String, button: String, danger: Bool, action: @escaping () -> Void) -> some View {
        HStack(spacing: HeySpace.md) {
            Image(systemName: danger ? "exclamationmark.triangle.fill" : "info.circle.fill")
                .foregroundColor(danger ? HeyColors.danger : HeyColors.cobalt)
                .accessibilityHidden(true)
            Text(text).font(HeyFont.body(14, .medium, relativeTo: .subheadline)).foregroundColor(HeyColors.ink)
                .fixedSize(horizontal: false, vertical: true) // night 3: wraps at large text instead of truncating
                .frame(maxWidth: .infinity, alignment: .leading)
            HeyButton(button, variant: danger ? .primary : .outline, small: true,
                      haptic: danger ? .success : nil, action: action)
        }
        .padding(HeySpace.md)
        .background(RoundedRectangle(cornerRadius: HeyRadius.lg, style: .continuous).fill(danger ? HeyColors.dangerBg : HeyColors.surface))
        .heyShadow(.floating)
        .accessibilityElement(children: .contain)
    }
}
