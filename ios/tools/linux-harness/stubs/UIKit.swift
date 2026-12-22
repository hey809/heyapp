// Stand-in for the slice of UIKit (and QuartzCore) Hey's checked files use. Signatures follow Apple's SDK.
@_exported import CoreGraphics
@_exported import CoreMedia

open class CALayer: NSObject {
    public override init() {}
    open var frame: CGRect = .zero
    open var bounds: CGRect = .zero
    open var cornerRadius: CGFloat = 0
    open var masksToBounds = false
}

open class UIColor: NSObject, @unchecked Sendable {
    public init(red: CGFloat, green: CGFloat, blue: CGFloat, alpha: CGFloat) {}
    public init(white: CGFloat, alpha: CGFloat) {}
    open class var white: UIColor { UIColor(white: 1, alpha: 1) }
    open class var black: UIColor { UIColor(white: 0, alpha: 1) }
    open class var clear: UIColor { UIColor(white: 0, alpha: 0) }
    open func withAlphaComponent(_ alpha: CGFloat) -> UIColor { self }
    open var cgColor: CGColor { CGColor() }
}

// 8.1: VoiceOver announcements (Kit/Feedback.swift `Announce`). Apple: `UIAccessibility.post(notification:argument:)`,
// `UIAccessibility.Notification.announcement`, `UIAccessibility.isVoiceOverRunning`.
public enum UIAccessibility {
    public struct Notification: Hashable, Sendable {
        public init() {}
        public static let announcement = Notification()
    }
    public static func post(notification: Notification, argument: Any?) {}
    public static var isVoiceOverRunning: Bool { false }
}

open class UIFont: NSObject, @unchecked Sendable {
    public init?(name fontName: String, size fontSize: CGFloat) {}
    private override init() {}
    open class func systemFont(ofSize fontSize: CGFloat) -> UIFont { UIFont() }
    open class func systemFont(ofSize fontSize: CGFloat, weight: UIFont.Weight) -> UIFont { UIFont() }
    public struct Weight: Hashable { public static let regular = Weight(), medium = Weight(), semibold = Weight(), bold = Weight() }
}

extension NSAttributedString.Key {
    public static let foregroundColor = NSAttributedString.Key("NSColor"), font = NSAttributedString.Key("NSFont")
}

open class UIImage: NSObject, @unchecked Sendable {
    public init?(data: Data) {}
    public init?(contentsOfFile path: String) {}
    public init(cgImage: CGImage) {}
    public init(cgImage: CGImage, scale: CGFloat, orientation: UIImage.Orientation) {}
    public init?(named name: String) {}
    public init?(systemName name: String) {}
    open var size: CGSize { .zero }
    open var scale: CGFloat { 1 }
    open var cgImage: CGImage? { nil }
    open var imageOrientation: UIImage.Orientation { .up }
    open func jpegData(compressionQuality: CGFloat) -> Data? { nil }
    open func pngData() -> Data? { nil }
    open func draw(in rect: CGRect) {}
    open func draw(at point: CGPoint) {}
    public enum Orientation: Int { case up, down, left, right, upMirrored, downMirrored, leftMirrored, rightMirrored }
}

open class UIGraphicsImageRendererFormat: NSObject {
    open class func `default`() -> UIGraphicsImageRendererFormat { UIGraphicsImageRendererFormat() }
    open var scale: CGFloat = 1
    open var opaque = false
}
open class UIGraphicsImageRendererContext: NSObject { open var cgContext: CGContext { CGContext() } }
open class UIGraphicsImageRenderer: NSObject {
    public init(size: CGSize, format: UIGraphicsImageRendererFormat) {}
    public init(size: CGSize) {}
    open func image(actions: (UIGraphicsImageRendererContext) -> Void) -> UIImage { UIImage(cgImage: CGImage()) }
}

public struct UIRectCorner: OptionSet {
    public let rawValue: UInt
    public init(rawValue: UInt) { self.rawValue = rawValue }
    public static let topLeft = UIRectCorner(rawValue: 1), topRight = UIRectCorner(rawValue: 2)
    public static let bottomLeft = UIRectCorner(rawValue: 4), bottomRight = UIRectCorner(rawValue: 8), allCorners = UIRectCorner(rawValue: 15)
}
open class UIBezierPath: NSObject {
    public init(roundedRect rect: CGRect, byRoundingCorners corners: UIRectCorner, cornerRadii: CGSize) {}
    public init(roundedRect rect: CGRect, cornerRadius: CGFloat) {}
    public init(rect: CGRect) {}
    open var cgPath: CGPath { CGPath() }
}

open class UIResponder: NSObject {}
open class UIView: UIResponder {
    public override init() {}
    public init(frame: CGRect) {}
    open class var layerClass: AnyClass { CALayer.self }
    open var layer: CALayer { CALayer() }
    open var backgroundColor: UIColor?
    open var bounds: CGRect = .zero
    open var frame: CGRect = .zero
    open var isHidden = false
    open var alpha: CGFloat = 1
    open var clipsToBounds = false
    open func layoutSubviews() {}
    open func addSubview(_ view: UIView) {}
    open func setNeedsLayout() {}
    // Night 2 (iOS core): ShieldWindow
    open var window: UIWindow? { nil }
    open func didMoveToWindow() {}
    open var isUserInteractionEnabled = true
}
public protocol UIAppearance {}
extension UIAppearance { public static func appearance() -> Self { fatalError() } }
open class UIControl: UIView {}
open class UISwitch: UIControl, UIAppearance { open var onTintColor: UIColor? }
open class UIBarAppearance: NSObject {
    public override init() {}
    open func configureWithOpaqueBackground() {}
    open func configureWithTransparentBackground() {}
    open var backgroundColor: UIColor?
    open var shadowColor: UIColor?
}
open class UIBarButtonItemStateAppearance: NSObject {
    open var titleTextAttributes: [NSAttributedString.Key: Any] = [:]
    open var iconColor: UIColor?
    open var badgeBackgroundColor: UIColor?
}
open class UITabBarItemAppearance: NSObject {
    open var normal = UIBarButtonItemStateAppearance()
    open var selected = UIBarButtonItemStateAppearance()
}
open class UITabBarAppearance: UIBarAppearance {
    open var stackedLayoutAppearance = UITabBarItemAppearance()
    open var inlineLayoutAppearance = UITabBarItemAppearance()
    open var compactInlineLayoutAppearance = UITabBarItemAppearance()
}
open class UINavigationBarAppearance: UIBarAppearance {
    open var titleTextAttributes: [NSAttributedString.Key: Any] = [:]
    open var largeTitleTextAttributes: [NSAttributedString.Key: Any] = [:]
}
open class UITabBar: UIView, UIAppearance {
    open var standardAppearance = UITabBarAppearance()
    open var scrollEdgeAppearance: UITabBarAppearance?
    open var tintColor: UIColor!
    open var unselectedItemTintColor: UIColor?
}
open class UINavigationBar: UIView, UIAppearance {
    open var standardAppearance = UINavigationBarAppearance()
    open var scrollEdgeAppearance: UINavigationBarAppearance?
    open var compactAppearance: UINavigationBarAppearance?
    open var tintColor: UIColor!
}

open class UIDevice: NSObject {
    open class var current: UIDevice { UIDevice() }
    open var model: String { "iPhone" }
    open var name: String { "iPhone" }
    open var systemVersion: String { "17.0" }
}

open class UIApplication: UIResponder {
    open class var shared: UIApplication { UIApplication() }
    public static let openSettingsURLString = "app-settings:"
    public struct OpenExternalURLOptionsKey: Hashable { public var rawValue: String }
    open func open(_ url: URL, options: [UIApplication.OpenExternalURLOptionsKey: Any] = [:], completionHandler: ((Bool) -> Void)? = nil) {}
    open var applicationIconBadgeNumber = 0
    public enum State: Int { case active, inactive, background }
    open var applicationState: State { .active }
    public static let userDidTakeScreenshotNotification = Notification.Name("UIApplicationUserDidTakeScreenshotNotification")
}

open class UIFeedbackGenerator: NSObject { open func prepare() {} }
open class UIImpactFeedbackGenerator: UIFeedbackGenerator {
    public enum FeedbackStyle: Int { case light, medium, heavy, soft, rigid }
    public init(style: FeedbackStyle) {}
    open func impactOccurred() {}
    open func impactOccurred(intensity: CGFloat) {}
}
open class UINotificationFeedbackGenerator: UIFeedbackGenerator {
    public enum FeedbackType: Int { case success, warning, error }
    public override init() {}
    open func notificationOccurred(_ notificationType: FeedbackType) {}
}
open class UISelectionFeedbackGenerator: UIFeedbackGenerator { public override init() {}; open func selectionChanged() {} }

public enum UIKeyboardType: Int { case `default`, asciiCapable, numbersAndPunctuation, URL, numberPad, phonePad, namePhonePad, emailAddress, decimalPad }
public struct UITextContentType: Hashable, RawRepresentable {
    public var rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let name = UITextContentType(rawValue: "name"), username = UITextContentType(rawValue: "username")
    public static let telephoneNumber = UITextContentType(rawValue: "tel"), oneTimeCode = UITextContentType(rawValue: "one-time-code")
    public static let URL = UITextContentType(rawValue: "url"), password = UITextContentType(rawValue: "password")
    public static let emailAddress = UITextContentType(rawValue: "email"), givenName = UITextContentType(rawValue: "given-name")
}

open class UIScreen: NSObject {
    open class var main: UIScreen { UIScreen() }
    open var isCaptured: Bool { false }
    open var bounds: CGRect { .zero }
    open var scale: CGFloat { 3 }
    public static let capturedDidChangeNotification = Notification.Name("UIScreenCapturedDidChangeNotification")
}

// Keyboard notifications (onboarding/profile screens collapse chrome while the keyboard is up).
extension UIResponder {
    public static let keyboardWillShowNotification = Notification.Name("UIKeyboardWillShowNotification")
    public static let keyboardWillHideNotification = Notification.Name("UIKeyboardWillHideNotification")
}

// Night 2 (iOS core): protected data (Keychain / data-protected files) readable yet — false before the first unlock.
extension UIApplication {
    public var isProtectedDataAvailable: Bool { true }
    public static let protectedDataDidBecomeAvailableNotification = Notification.Name("UIApplicationProtectedDataDidBecomeAvailable")
}

// Night 2 (iOS core): ShieldWindow (Hey/App/ShieldWindow.swift) — a window above the app's own sheets and alerts.
open class UIViewController: UIResponder {
    public override init() {}
    open var view: UIView! { UIView() }
}
open class UIScene: UIResponder {}
open class UIWindowScene: UIScene {
    open var windows: [UIWindow] { [] }
}
open class UIWindow: UIView {
    public struct Level: RawRepresentable, Hashable {
        public var rawValue: CGFloat
        public init(rawValue: CGFloat) { self.rawValue = rawValue }
        public static let normal = Level(rawValue: 0)
        public static let alert = Level(rawValue: 2000)
    }
    public init(windowScene: UIWindowScene) { super.init() }
    open var windowScene: UIWindowScene? { nil }
    open var windowLevel: Level = .normal
    open var rootViewController: UIViewController?
    open var isKeyWindow: Bool { false }
    open func makeKey() {}
}

// Night 2 (iOS core): background time for a send in progress.
public struct UIBackgroundTaskIdentifier: Hashable {
    public var rawValue: Int
    public init(rawValue: Int) { self.rawValue = rawValue }
    public static let invalid = UIBackgroundTaskIdentifier(rawValue: 0)
}
extension UIApplication {
    public func beginBackgroundTask(withName taskName: String?, expirationHandler handler: (() -> Void)? = nil) -> UIBackgroundTaskIdentifier { .invalid }
    public func endBackgroundTask(_ identifier: UIBackgroundTaskIdentifier) {}
}

// Night 2 (iOS core): the shield takes the keyboard away from the app's windows.
extension UIView {
    @discardableResult public func endEditing(_ force: Bool) -> Bool { true }
}

// Night 3 (IU1): `UIAccessibility.isReduceMotionEnabled` (iOS 8); tab bar badge text attributes
// (`UITabBarItemStateAppearance.badgeTextAttributes`, iOS 13).
extension UIAccessibility {
    public static var isReduceMotionEnabled: Bool { false }
}
extension UIBarButtonItemStateAppearance {
    public var badgeTextAttributes: [NSAttributedString.Key: Any] { get { [:] } set {} }
}

// Night 3 (SEC4): SecureClipboard (Hey/Core/Security/LocalStores.swift) and the lock-timing observer (AppModel).
open class UIPasteboard: NSObject {
    nonisolated(unsafe) public static var general = UIPasteboard()
    public override init() {}
    open class func withUniqueName() -> UIPasteboard { UIPasteboard() }
    public struct OptionsKey: Hashable, RawRepresentable {
        public var rawValue: String
        public init(rawValue: String) { self.rawValue = rawValue }
        public static let localOnly = OptionsKey(rawValue: "UIPasteboardOptionLocalOnly")
        public static let expirationDate = OptionsKey(rawValue: "UIPasteboardOptionExpirationDate")
    }
    open var items: [[String: Any]] = []
    open var lastOptions: [OptionsKey: Any] = [:]
    open private(set) var changeCount = 0
    open func setItems(_ items: [[String: Any]], options: [OptionsKey: Any] = [:]) {
        self.items = items; lastOptions = options; changeCount += 1
    }
    open var string: String? {
        get { items.first?["public.utf8-plain-text"] as? String }
        set { items = newValue.map { [["public.utf8-plain-text": $0]] } ?? []; changeCount += 1 }
    }
}
extension UIApplication {
    public static let willEnterForegroundNotification = Notification.Name("UIApplicationWillEnterForegroundNotification")
}

// Day 4 (D2): orientation (Hey/App/OrientationLock.swift).
public struct UIInterfaceOrientationMask: OptionSet {
    public var rawValue: UInt
    public init(rawValue: UInt) { self.rawValue = rawValue }
    public static let portrait = UIInterfaceOrientationMask(rawValue: 1 << 1)
    public static let landscapeLeft = UIInterfaceOrientationMask(rawValue: 1 << 4)
    public static let landscapeRight = UIInterfaceOrientationMask(rawValue: 1 << 3)
    public static let portraitUpsideDown = UIInterfaceOrientationMask(rawValue: 1 << 2)
    public static let allButUpsideDown: UIInterfaceOrientationMask = [.portrait, .landscapeLeft, .landscapeRight]
}
public enum UIInterfaceOrientation: Int { case unknown, portrait, portraitUpsideDown, landscapeLeft, landscapeRight }
@MainActor public protocol UIApplicationDelegate: AnyObject {}
extension UIApplication { public var connectedScenes: Set<UIScene> { [] } }
extension UIViewController { public func setNeedsUpdateOfSupportedInterfaceOrientations() {} }
extension UIWindowScene {
    public var interfaceOrientation: UIInterfaceOrientation { .portrait }
    public class GeometryPreferences {
        public class iOS: GeometryPreferences { public init(interfaceOrientations: UIInterfaceOrientationMask) {} }
    }
    public func requestGeometryUpdate(_ p: GeometryPreferences, errorHandler: ((Error) -> Void)? = nil) {}
}
