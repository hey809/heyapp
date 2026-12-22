import SwiftUI
import UIKit

/**
 * Day 4: which ways Hey may turn. project.yml lets the app turn to landscape (left and right, never upside down) and
 * iOS applies the person's Portrait Orientation Lock itself. A screen that only works upright holds the app in
 * portrait while it is shown: the camera screens (their frames, guides and Vision checks are portrait geometry,
 * `CameraSession` fixes the video to `.portrait`), the PIN keypad (about 420 pt tall, a landscape iPhone has ~330)
 * and the sign-up steps. Add `.portraitOnly()` (or `.portraitOnly(when:)`) to such a screen.
 *
 * It takes effect through `HeyAppDelegate.application(_:supportedInterfaceOrientationsFor:)` (below), which iOS
 * asks instead of reading Info.plist once the delegate answers it.
 */
@MainActor
enum OrientationLock {
    /// The screens holding portrait right now (one token per shown view).
    private static var holds: Set<UUID> = []

    /// What Hey allows now: portrait only while a screen holds it, otherwise portrait and both landscapes (never
    /// upside down on iPhone).
    static var mask: UIInterfaceOrientationMask { holds.isEmpty ? .allButUpsideDown : .portrait }

    /// `token` holds (true) or releases (false) portrait.
    static func set(_ token: UUID, portrait: Bool) {
        let before = holds.isEmpty
        if portrait { holds.insert(token) } else { holds.remove(token) }
        if before != holds.isEmpty { apply() }
    }

    /// Tells iOS the allowed orientations changed, and turns the screen upright now when portrait is held.
    private static func apply() {
        let held = !holds.isEmpty
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
            for window in scene.windows { window.rootViewController?.setNeedsUpdateOfSupportedInterfaceOrientations() }
            if held && scene.interfaceOrientation != .portrait {
                scene.requestGeometryUpdate(.iOS(interfaceOrientations: .portrait)) { _ in }
            }
        }
    }
}

extension HeyAppDelegate {
    /// Day 4: iOS asks this before every rotation (it overrides UISupportedInterfaceOrientations in Info.plist).
    func application(_ application: UIApplication, supportedInterfaceOrientationsFor window: UIWindow?) -> UIInterfaceOrientationMask {
        OrientationLock.mask
    }
}

/// Day 4: holds the app in portrait while the view is on screen and `on` is true.
private struct PortraitOnly: ViewModifier {
    let on: Bool
    @State private var token = UUID()

    func body(content: Content) -> some View {
        content
            .onAppear { OrientationLock.set(token, portrait: on) }
            .onChange(of: on) { OrientationLock.set(token, portrait: $0) }
            .onDisappear { OrientationLock.set(token, portrait: false) }
    }
}

extension View {
    /// Day 4: this screen only works upright (camera frames, the PIN keypad): Hey stays in portrait while it is shown.
    func portraitOnly(when on: Bool = true) -> some View { modifier(PortraitOnly(on: on)) }
}
