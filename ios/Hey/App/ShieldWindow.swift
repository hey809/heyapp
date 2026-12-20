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
 * A UIWindow at a level above alerts covers all of them. RootView keeps an opaque cover in its own ZStack as well, for
 * the first frame before this window exists.
 *
 * Usage: `.background(ShieldWindow(shown: …, shield: someView.environmentObject(model)))` — `shield` gets no
 * environment from RootView (it lives in another window), so pass what it needs.
 */
struct ShieldWindow<Shield: View>: UIViewRepresentable {
    /// The shield is up (locked, Hey not active, or the screen is being recorded).
    var shown: Bool
    /// What it shows.
    var shield: Shield

    func makeUIView(context: Context) -> ShieldAnchor { ShieldAnchor(frame: .zero) }

    func updateUIView(_ anchor: ShieldAnchor, context: Context) {
        anchor.apply(shown: shown, content: AnyView(shield))
    }
}

/// An invisible view in RootView's window: it finds the window scene and owns the shield window for it.
final class ShieldAnchor: UIView {
    private var shieldWindow: UIWindow?
    private var host: UIHostingController<AnyView>?
    private var shown = false
    private var content: AnyView?

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("not used") }

    func apply(shown: Bool, content: AnyView) {
        self.shown = shown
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
            host.rootView = content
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
        if w.isHidden == shown { w.isHidden = !shown }
        // Hidden again: the app's own window takes the keyboard back if the shield had it.
        if !shown, w.isKeyWindow { window?.makeKey() }
    }
}
