import SwiftUI

/// The app entry point: one `AppModel` for the whole process, injected as an environment object.
@main
struct HeyApp: App {
    /// Push / VoIP setup at launch (Hey/Calls/PushCenter.swift). Added by the media builder.
    @UIApplicationDelegateAdaptor(HeyAppDelegate.self) private var appDelegate
    @StateObject private var model: AppModel

    init() {
        HeyAppearance.apply()
        // Created here, not lazily, so a call that woke Hey from a VoIP push can connect before any screen exists.
        let m = AppModel()
        _model = StateObject(wrappedValue: m)
        CallCoordinator.shared.attach(m)
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
                .preferredColorScheme(.light)
                .tint(HeyColors.cobalt)
        }
    }
}
