import SwiftUI
import UIKit

/**
 * Night 2 bug fix: the lock screen and the privacy cover in a window of their own, above everything Hey presents.
 *
 * They used to be layers of RootView's ZStack. Every sheet, alert and full-screen cover SwiftUI presents (attachments,
 * message actions, the photo viewer, "Link this device?"…) is a modal view controller ABOVE that ZStack, so:
 * - leaving Hey with one open and coming back after the lock time showed the sheet over "Enter your PIN" — usable
 *   without the PIN (the same after flip-to-hide / `/hide`);
 * - the app-switcher snapshot showed the open sheet or photo instead of the cover.
 * A UIWindow at a level above alerts covers all of them; the keyboard (a system window above every app level) is
 * taken away from the app's windows while it is up. RootView keeps an opaque cover in its own ZStack as well, for
 * the first frame before this window exists.
 *
 * Usage: `.background(ShieldWindow(shown: …, shield: someView.environmentObject(model)))` — `shield` gets no
 * environment from RootView (it lives in another window), so pass what it needs.
 */
struct ShieldWindow<Shield: View>: UIViewRepresentable {
    /// The shield is up (locked, Hey not active, or the screen is being recorded).
    var shown: Bool
    /// Night 3: whether the app's keyboard is taken away while it is up. True for the lock screen and the recording cover;
    /// false for the plain cover shown while Hey is briefly inactive (Control Center, the AutoFill/Passwords bar, an
    /// alert from iOS): taking the keyboard then dropped focus from the field being typed in (CI: "Full name" lost focus
    /// mid-sign-up), and the field is not reachable behind the cover anyway.
    var takesKeyboard: Bool = true
    /// What it shows.
    var shield: Shield

    func makeUIView(context: Context) -> ShieldAnchor { ShieldAnchor(frame: .zero) }

    func updateUIView(_ anchor: ShieldAnchor, context: Context) {
        anchor.apply(shown: shown, takesKeyboard: takesKeyboard, content: AnyView(shield))
    }
}

/// An invisible view in RootView's window: it finds the window scene and owns the shield window for it.
final class ShieldAnchor: UIView {
    private var shieldWindow: UIWindow?
    private var host: UIHostingController<AnyView>?
    private var shown = false
    private var takesKeyboard = true
    private var content: AnyView?

    private var keyboardObserver: NSObjectProtocol?

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        // Night 2: SwiftUI gives a focused field its keyboard back when Hey returns to the foreground — under the lock
        // screen too. While the shield is up, any keyboard that starts to show is sent away again.
        keyboardObserver = NotificationCenter.default.addObserver(forName: UIResponder.keyboardWillShowNotification,
                                                                  object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.takeKeyboardAway() }
        }
    }

    deinit {
        if let keyboardObserver { NotificationCenter.default.removeObserver(keyboardObserver) }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("not used") }

    func apply(shown: Bool, takesKeyboard: Bool, content: AnyView) {
        self.shown = shown
        self.takesKeyboard = takesKeyboard
        self.content = content
        sync()
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        sync()
    }

    private func sync() {
        guard let content else { return }
        if let host {
            // Night 2 (CI stall investigation): only while it is up, or as it comes up. RootView updates on every model
            // change; re-rendering a hidden window's hosting controller each time was needless work on the main thread
            // (and accessibility churn while XCUITest waits for the app to settle).
            if shown || shieldWindow?.isHidden == false { host.rootView = content }
        } else {
            guard let scene = window?.windowScene else { return } // not in a window yet: next call
            let h = UIHostingController(rootView: content)
            h.view.backgroundColor = .clear
            let w = UIWindow(windowScene: scene)
            w.windowLevel = UIWindow.Level(rawValue: UIWindow.Level.alert.rawValue + 1)
            w.backgroundColor = .clear
            w.rootViewController = h
            w.isHidden = true
            host = h
            shieldWindow = w
        }
        guard let w = shieldWindow else { return }
        if shown { takeKeyboardAway() }
        if w.isHidden == shown { w.isHidden = !shown }
        // Hidden again: the app's own window takes the keyboard back if the shield had it.
        if !shown, w.isKeyWindow { window?.makeKey() }
    }

    /**
     * Night 2 bug fix (seen in the CI walk): typing in People search, leaving Hey with App lock "Immediately" and coming
     * back put "Enter your PIN" up with the search keyboard still over it — the bottom of the keypad (0, delete) hidden,
     * and keys typed into the search field behind the lock. The keyboard lives in a system window above any level an
     * app may use, so the app's own windows give up their first responder whenever the shield is up.
     */
    private func takeKeyboardAway() {
        guard shown, takesKeyboard, let scene = window?.windowScene else { return }
        for w in scene.windows where w !== shieldWindow { w.endEditing(true) }
    }
}
