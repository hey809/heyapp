// Stand-in for the slice of SwiftUI (iOS 16 SDK) that Hey's checked files use, for type-checking on Linux.
// Signatures (labels, parameter types, generic constraints, optionality) follow Apple's SDK; bodies are dummies.
// Modifiers return a wrapper view, which is enough for type-checking: SwiftUI's own return types are opaque to the
// app too. If Xcode rejects something this accepts, this file is what's wrong — fix it here as well.
@_exported import UIKit
@_exported import Combine
@_exported import UniformTypeIdentifiers

// MARK: - View, builders

public protocol View {
    associatedtype Body: View
    @ViewBuilder @MainActor var body: Body { get }
}
extension Never: View { public typealias Body = Never; public var body: Never { fatalError() } }

public struct _M<Content>: View { public init() {}; public var body: Never { fatalError() } }
public struct EmptyView: View { public init() {}; public var body: Never { fatalError() } }
public struct AnyView: View { public init<V: View>(_ view: V) {}; public var body: Never { fatalError() } }
public struct TupleView<T>: View { public init(_ value: T) {}; public var body: Never { fatalError() } }
public struct _ConditionalContent<T, F>: View { public var body: Never { fatalError() } }
extension Optional: View where Wrapped: View { public var body: Never { fatalError() } }

@resultBuilder public struct ViewBuilder {
    public static func buildExpression<C: View>(_ content: C) -> C { content }
    public static func buildBlock() -> EmptyView { EmptyView() }
    public static func buildBlock<C: View>(_ content: C) -> C { content }
    public static func buildBlock<each C: View>(_ content: repeat each C) -> TupleView<(repeat each C)> { TupleView((repeat each content)) }
    public static func buildIf<C: View>(_ content: C?) -> C? { content }
    public static func buildOptional<C: View>(_ content: C?) -> C? { content }
    public static func buildEither<T: View, F: View>(first: T) -> _ConditionalContent<T, F> { _ConditionalContent() }
    public static func buildEither<T: View, F: View>(second: F) -> _ConditionalContent<T, F> { _ConditionalContent() }
    public static func buildLimitedAvailability<C: View>(_ content: C) -> AnyView { AnyView(content) }
}

// MARK: - property wrappers

@propertyWrapper public struct State<Value>: DynamicProperty {
    public init(wrappedValue: Value) { self.wrappedValue = wrappedValue }
    public init(initialValue: Value) { self.wrappedValue = initialValue }
    public var wrappedValue: Value { get { fatalError() } nonmutating set {} }
    public var projectedValue: Binding<Value> { fatalError() }
}
extension State where Value: ExpressibleByNilLiteral { public init() { self.init(wrappedValue: nil) } }

@propertyWrapper @dynamicMemberLookup public struct Binding<Value> {
    public init(get: @escaping () -> Value, set: @escaping (Value) -> Void) {}
    public static func constant(_ value: Value) -> Binding<Value> { fatalError() }
    public var wrappedValue: Value { get { fatalError() } nonmutating set {} }
    public var projectedValue: Binding<Value> { self }
    public subscript<T>(dynamicMember keyPath: WritableKeyPath<Value, T>) -> Binding<T> { fatalError() }
}

@propertyWrapper public struct StateObject<ObjectType: ObservableObject>: DynamicProperty {
    public init(wrappedValue thunk: @autoclosure @escaping () -> ObjectType) {}
    @MainActor public var wrappedValue: ObjectType { fatalError() }
    @MainActor public var projectedValue: ObservedObject<ObjectType>.Wrapper { fatalError() }
}
@propertyWrapper public struct ObservedObject<ObjectType: ObservableObject>: DynamicProperty {
    public init(wrappedValue: ObjectType) {}
    @MainActor public var wrappedValue: ObjectType { fatalError() }
    @dynamicMemberLookup public struct Wrapper {
        public subscript<T>(dynamicMember keyPath: ReferenceWritableKeyPath<ObjectType, T>) -> Binding<T> { fatalError() }
    }
    @MainActor public var projectedValue: Wrapper { fatalError() }
}
@propertyWrapper public struct EnvironmentObject<ObjectType: ObservableObject>: DynamicProperty {
    public init() {}
    @MainActor public var wrappedValue: ObjectType { fatalError() }
    @MainActor public var projectedValue: ObservedObject<ObjectType>.Wrapper { fatalError() }
}
@propertyWrapper public struct Environment<Value>: DynamicProperty {
    public init(_ keyPath: KeyPath<EnvironmentValues, Value>) {}
    public var wrappedValue: Value { fatalError() }
}
@propertyWrapper public struct FocusState<Value: Hashable>: DynamicProperty {
    public init() where Value == Bool {}
    public init<T: Hashable>() where Value == T? {}
    public var wrappedValue: Value { get { fatalError() } nonmutating set {} }
    public var projectedValue: Binding { fatalError() }
    public struct Binding {}
}
public protocol DynamicProperty {}

public struct DismissAction { public func callAsFunction() {} }
public struct OpenURLAction { public func callAsFunction(_ url: URL) {} }
public enum ScenePhase: Hashable { case background, inactive, active }
public enum ColorScheme: Hashable { case light, dark }
public struct EnvironmentValues {
    public var dismiss: DismissAction { fatalError() }
    public var scenePhase: ScenePhase { fatalError() }
    public var openURL: OpenURLAction { fatalError() }
    public var colorScheme: ColorScheme { fatalError() }
    public var isEnabled: Bool { fatalError() }
    public var dynamicTypeSize: DynamicTypeSize { fatalError() }
}

/// iOS 15+. The cases the app uses, plus isAccessibilitySize.
public enum DynamicTypeSize: Hashable, Comparable {
    case xSmall, small, medium, large, xLarge, xxLarge, xxxLarge
    case accessibility1, accessibility2, accessibility3, accessibility4, accessibility5
    public var isAccessibilitySize: Bool { self >= .accessibility1 }
}

// MARK: - values

public struct Color: View, Hashable, ShapeStyle {
    public init(_ uiColor: UIColor) {}
    public init(red: Double, green: Double, blue: Double, opacity: Double = 1) {}
    public enum RGBColorSpace: Hashable { case sRGB, sRGBLinear, displayP3 }
    public init(_ colorSpace: Color.RGBColorSpace = .sRGB, red: Double, green: Double, blue: Double, opacity: Double = 1) {}
    public init(white: Double, opacity: Double = 1) {}
    public init(_ name: String) {}
    public static let white = Color(white: 1), black = Color(white: 0), clear = Color(white: 0, opacity: 0)
    public static let red = Color(white: 0), green = Color(white: 0), blue = Color(white: 0), gray = Color(white: 0)
    public static let primary = Color(white: 0), secondary = Color(white: 0), accentColor = Color(white: 0), orange = Color(white: 0)
    public func opacity(_ opacity: Double) -> Color { self }
    public var body: Never { fatalError() }
}
public protocol ShapeStyle {}
public struct LinearGradient: ShapeStyle, View {
    public init(colors: [Color], startPoint: UnitPoint, endPoint: UnitPoint) {}
    public var body: Never { fatalError() }
}
public struct UnitPoint: Hashable {
    public init(x: CGFloat, y: CGFloat) {}
    public static let top = UnitPoint(x: 0.5, y: 0), bottom = UnitPoint(x: 0.5, y: 1), center = UnitPoint(x: 0.5, y: 0.5)
    public static let leading = UnitPoint(x: 0, y: 0.5), trailing = UnitPoint(x: 1, y: 0.5)
    public static let topLeading = UnitPoint(x: 0, y: 0), bottomTrailing = UnitPoint(x: 1, y: 1)
}

public struct Font: Hashable {
    public enum TextStyle: Hashable { case largeTitle, title, title2, title3, headline, subheadline, body, callout, footnote, caption, caption2 }
    public struct Weight: Hashable { public static let ultraLight = Weight(), thin = Weight(), light = Weight(), regular = Weight(), medium = Weight(), semibold = Weight(), bold = Weight(), heavy = Weight(), black = Weight() }
    public enum Design: Hashable { case `default`, serif, rounded, monospaced }
    public static func custom(_ name: String, size: CGFloat, relativeTo textStyle: Font.TextStyle) -> Font { Font() }
    public static func custom(_ name: String, size: CGFloat) -> Font { Font() }
    public static func custom(_ name: String, fixedSize: CGFloat) -> Font { Font() }
    public static func system(size: CGFloat, weight: Font.Weight = .regular, design: Font.Design = .default) -> Font { Font() }
    public static func system(_ style: Font.TextStyle, design: Font.Design = .default) -> Font { Font() }
    public static let body = Font(), headline = Font(), caption = Font(), title = Font(), largeTitle = Font(), footnote = Font()
    public func weight(_ weight: Font.Weight) -> Font { self }
    public func monospacedDigit() -> Font { self }
}

public struct Animation: Equatable {
    public static func timingCurve(_ c0x: Double, _ c0y: Double, _ c1x: Double, _ c1y: Double, duration: Double = 0.35) -> Animation { Animation() }
    public static let `default` = Animation(), linear = Animation(), easeInOut = Animation(), easeOut = Animation(), spring = Animation()
    public static func easeInOut(duration: Double) -> Animation { Animation() }
    public static func linear(duration: Double) -> Animation { Animation() }
    public static func easeOut(duration: Double) -> Animation { Animation() }
    public func repeatForever(autoreverses: Bool = true) -> Animation { self }
    public func delay(_ delay: Double) -> Animation { self }
}
public func withAnimation<Result>(_ animation: Animation? = .default, _ body: () throws -> Result) rethrows -> Result { try body() }

public struct AnyTransition {
    public static let opacity = AnyTransition(), identity = AnyTransition(), scale = AnyTransition()
    public static func move(edge: Edge) -> AnyTransition { AnyTransition() }
    public func combined(with other: AnyTransition) -> AnyTransition { self }
    public static func asymmetric(insertion: AnyTransition, removal: AnyTransition) -> AnyTransition { AnyTransition() }
}

public enum Edge: Int8, Hashable {
    case top, leading, bottom, trailing
    public struct Set: OptionSet {
        public let rawValue: Int8
        public init(rawValue: Int8) { self.rawValue = rawValue }
        public init(_ e: Edge) { self.rawValue = 1 << e.rawValue }
        public static let top = Set(.top), leading = Set(.leading), bottom = Set(.bottom), trailing = Set(.trailing)
        public static let all = Set(rawValue: 15), horizontal = Set(rawValue: 10), vertical = Set(rawValue: 5)
    }
}
public struct Alignment: Hashable {
    public static let center = Alignment(), leading = Alignment(), trailing = Alignment(), top = Alignment(), bottom = Alignment()
    public static let topLeading = Alignment(), topTrailing = Alignment(), bottomLeading = Alignment(), bottomTrailing = Alignment()
}
public struct HorizontalAlignment: Hashable { public static let center = HorizontalAlignment(), leading = HorizontalAlignment(), trailing = HorizontalAlignment() }
public struct VerticalAlignment: Hashable {
    public static let center = VerticalAlignment(), top = VerticalAlignment(), bottom = VerticalAlignment()
    public static let firstTextBaseline = VerticalAlignment(), lastTextBaseline = VerticalAlignment()
}
public enum TextAlignment: Hashable { case leading, center, trailing }
public enum ContentMode: Hashable { case fit, fill }
public enum Visibility: Hashable { case automatic, visible, hidden }
public struct TextInputAutocapitalization { public static let never = TextInputAutocapitalization(), words = TextInputAutocapitalization(), sentences = TextInputAutocapitalization(), characters = TextInputAutocapitalization() }
public struct SubmitLabel { public static let done = SubmitLabel(), go = SubmitLabel(), send = SubmitLabel(), search = SubmitLabel(), next = SubmitLabel(), `continue` = SubmitLabel() }
public struct AccessibilityTraits: OptionSet {
    public let rawValue: Int
    public init(rawValue: Int) { self.rawValue = rawValue }
    public static let isHeader = AccessibilityTraits(rawValue: 1), updatesFrequently = AccessibilityTraits(rawValue: 2), isButton = AccessibilityTraits(rawValue: 4)
    public static let isSelected = AccessibilityTraits(rawValue: 8), isImage = AccessibilityTraits(rawValue: 16), isStaticText = AccessibilityTraits(rawValue: 32)
}
public enum AccessibilityChildBehavior { case ignore, contain, combine }
public struct AccessibilityActionKind: Equatable {
    public static let `default` = AccessibilityActionKind()
    public static let escape = AccessibilityActionKind()
    public static let magicTap = AccessibilityActionKind()
}
public struct PresentationDetent: Hashable {
    public static let medium = PresentationDetent(), large = PresentationDetent()
    public static func height(_ height: CGFloat) -> PresentationDetent { PresentationDetent() }
    public static func fraction(_ fraction: CGFloat) -> PresentationDetent { PresentationDetent() }
}
public struct Angle { public static func degrees(_ d: Double) -> Angle { Angle() }; public static func radians(_ r: Double) -> Angle { Angle() } }
public enum RoundedCornerStyle: Hashable { case circular, continuous }
public struct StrokeStyle: Equatable {
    public init(lineWidth: CGFloat = 1, lineCap: CGLineCap = .butt, lineJoin: CGLineJoin = .miter, miterLimit: CGFloat = 10, dash: [CGFloat] = [], dashPhase: CGFloat = 0) {}
}
public enum CGLineCap: Int32 { case butt, round, square }
public enum CGLineJoin: Int32 { case miter, round, bevel }
public struct FillStyle: Equatable { public init(eoFill: Bool = false, antialiased: Bool = true) {} }

// MARK: - modifiers on every view

extension View {
    public func font(_ font: Font?) -> some View { _M<Self>() }
    public func foregroundColor(_ color: Color?) -> some View { _M<Self>() }
    public func foregroundStyle<S: ShapeStyle>(_ style: S) -> some View { _M<Self>() }
    public func tint(_ tint: Color?) -> some View { _M<Self>() }
    public func padding(_ insets: Edge.Set = .all, _ length: CGFloat? = nil) -> some View { _M<Self>() }
    public func padding(_ length: CGFloat) -> some View { _M<Self>() }
    public func frame(width: CGFloat? = nil, height: CGFloat? = nil, alignment: Alignment = .center) -> some View { _M<Self>() }
    public func frame(minWidth: CGFloat? = nil, idealWidth: CGFloat? = nil, maxWidth: CGFloat? = nil, minHeight: CGFloat? = nil,
                      idealHeight: CGFloat? = nil, maxHeight: CGFloat? = nil, alignment: Alignment = .center) -> some View { _M<Self>() }
    @_disfavoredOverload public func background<V: View>(_ background: V, alignment: Alignment = .center) -> some View { _M<Self>() }
    public func background<V: View>(alignment: Alignment = .center, @ViewBuilder content: () -> V) -> some View { _M<Self>() }
    public func background<S: ShapeStyle>(_ style: S, ignoresSafeAreaEdges edges: Edge.Set = .all) -> some View { _M<Self>() }
    @_disfavoredOverload public func overlay<V: View>(_ overlay: V, alignment: Alignment = .center) -> some View { _M<Self>() }
    public func overlay<S: ShapeStyle>(_ style: S, ignoresSafeAreaEdges edges: Edge.Set = .all) -> some View { _M<Self>() }
    public func overlay<V: View>(alignment: Alignment = .center, @ViewBuilder content: () -> V) -> some View { _M<Self>() }
    public func clipShape<S: Shape>(_ shape: S, style: FillStyle = FillStyle()) -> some View { _M<Self>() }
    public func cornerRadius(_ radius: CGFloat, antialiased: Bool = true) -> some View { _M<Self>() }
    public func opacity(_ opacity: Double) -> some View { _M<Self>() }
    public func offset(x: CGFloat = 0, y: CGFloat = 0) -> some View { _M<Self>() }
    public func offset(_ offset: CGSize) -> some View { _M<Self>() }
    public func position(x: CGFloat = 0, y: CGFloat = 0) -> some View { _M<Self>() }
    public func position(_ position: CGPoint) -> some View { _M<Self>() }
    public func rotationEffect(_ angle: Angle, anchor: UnitPoint = .center) -> some View { _M<Self>() }
    public func scaleEffect(_ s: CGFloat, anchor: UnitPoint = .center) -> some View { _M<Self>() }
    public func shadow(color: Color = .black, radius: CGFloat, x: CGFloat = 0, y: CGFloat = 0) -> some View { _M<Self>() }
    public func aspectRatio(_ aspectRatio: CGFloat? = nil, contentMode: ContentMode) -> some View { _M<Self>() }
    public func fixedSize() -> some View { _M<Self>() }
    public func fixedSize(horizontal: Bool, vertical: Bool) -> some View { _M<Self>() }
    public func lineLimit(_ number: Int?) -> some View { _M<Self>() }
    public func lineLimit<R: RangeExpression>(_ limit: R) -> some View where R.Bound == Int { _M<Self>() }
    public func multilineTextAlignment(_ alignment: TextAlignment) -> some View { _M<Self>() }
    public func minimumScaleFactor(_ factor: CGFloat) -> some View { _M<Self>() }
    public func hidden() -> some View { _M<Self>() }
    public func disabled(_ disabled: Bool) -> some View { _M<Self>() }
    public func allowsHitTesting(_ enabled: Bool) -> some View { _M<Self>() }
    public func contentShape<S: Shape>(_ shape: S, eoFill: Bool = false) -> some View { _M<Self>() }
    public func ignoresSafeArea(_ regions: SafeAreaRegions = .all, edges: Edge.Set = .all) -> some View { _M<Self>() }
    public func id<ID: Hashable>(_ id: ID) -> some View { _M<Self>() }
    public func animation<V: Equatable>(_ animation: Animation?, value: V) -> some View { _M<Self>() }
    public func transition(_ t: AnyTransition) -> some View { _M<Self>() }
    public func zIndex(_ value: Double) -> some View { _M<Self>() }
    public func labelsHidden() -> some View { _M<Self>() }
    public func labelStyle<S: LabelStyle>(_ style: S) -> some View { _M<Self>() }
    public func buttonStyle<S: ButtonStyle>(_ style: S) -> some View { _M<Self>() }
    public func environmentObject<T: ObservableObject>(_ object: T) -> some View { _M<Self>() }

    public func onAppear(perform action: (() -> Void)? = nil) -> some View { _M<Self>() }
    public func onDisappear(perform action: (() -> Void)? = nil) -> some View { _M<Self>() }
    public func onChange<V: Equatable>(of value: V, perform action: @escaping (_ newValue: V) -> Void) -> some View { _M<Self>() }
    public func onReceive<P: Publisher>(_ publisher: P, perform action: @escaping (P.Output) -> Void) -> some View where P.Failure == Never { _M<Self>() }
    public func onOpenURL(perform action: @escaping (URL) -> ()) -> some View { _M<Self>() }
    public func tabItem<V: View>(@ViewBuilder _ label: () -> V) -> some View { _M<Self>() }
    public func tag<V: Hashable>(_ tag: V) -> some View { _M<Self>() }
    public func badge(_ count: Int) -> some View { _M<Self>() }
    public func toolbar(_ visibility: Visibility, for bars: ToolbarPlacement...) -> some View { _M<Self>() }
    public func toolbar<Content: View>(@ViewBuilder content: () -> Content) -> some View { _M<Self>() }
    public func navigationDestination<D: Hashable, C: View>(for data: D.Type, @ViewBuilder destination: @escaping (D) -> C) -> some View { _M<Self>() }
    public func onTapGesture(count: Int = 1, perform action: @escaping () -> Void) -> some View { _M<Self>() }
    public func onLongPressGesture(minimumDuration: Double = 0.5, maximumDistance: CGFloat = 10, perform action: @escaping () -> Void,
                                   onPressingChanged: ((Bool) -> Void)? = nil) -> some View { _M<Self>() }
    public func onSubmit(of triggers: SubmitTriggers = .text, _ action: @escaping () -> Void) -> some View { _M<Self>() }
    public func task(priority: TaskPriority = .userInitiated, @_inheritActorContext _ action: @escaping @Sendable () async -> Void) -> some View { _M<Self>() }
    public func task<T: Equatable>(id value: T, priority: TaskPriority = .userInitiated, @_inheritActorContext _ action: @escaping @Sendable () async -> Void) -> some View { _M<Self>() }
    public func refreshable(@_inheritActorContext action: @escaping @Sendable () async -> Void) -> some View { _M<Self>() }

    public func sheet<Content: View>(isPresented: Binding<Bool>, onDismiss: (() -> Void)? = nil, @ViewBuilder content: @escaping () -> Content) -> some View { _M<Self>() }
    public func sheet<Item: Identifiable, Content: View>(item: Binding<Item?>, onDismiss: (() -> Void)? = nil, @ViewBuilder content: @escaping (Item) -> Content) -> some View { _M<Self>() }
    public func fullScreenCover<Content: View>(isPresented: Binding<Bool>, onDismiss: (() -> Void)? = nil, @ViewBuilder content: @escaping () -> Content) -> some View { _M<Self>() }
    public func fullScreenCover<Item: Identifiable, Content: View>(item: Binding<Item?>, onDismiss: (() -> Void)? = nil, @ViewBuilder content: @escaping (Item) -> Content) -> some View { _M<Self>() }
    public func alert<A: View>(_ title: String, isPresented: Binding<Bool>, @ViewBuilder actions: () -> A) -> some View { _M<Self>() }
    public func alert<A: View, M: View>(_ title: String, isPresented: Binding<Bool>, @ViewBuilder actions: () -> A, @ViewBuilder message: () -> M) -> some View { _M<Self>() }
    public func alert<A: View, M: View, T>(_ title: String, isPresented: Binding<Bool>, presenting data: T?,
                                          @ViewBuilder actions: (T) -> A, @ViewBuilder message: (T) -> M) -> some View { _M<Self>() }
    public func alert<A: View, T>(_ title: String, isPresented: Binding<Bool>, presenting data: T?, @ViewBuilder actions: (T) -> A) -> some View { _M<Self>() }
    public func presentationDetents(_ detents: Set<PresentationDetent>) -> some View { _M<Self>() }
    public func presentationDragIndicator(_ visibility: Visibility) -> some View { _M<Self>() }
    public func interactiveDismissDisabled(_ isDisabled: Bool = true) -> some View { _M<Self>() }

    public func textSelection<S: TextSelectability>(_ selectability: S) -> some View { _M<Self>() }
    public func accessibilityLabel(_ label: String) -> some View { _M<Self>() }
    public func accessibilityLabel(_ label: Text) -> some View { _M<Self>() }
    public func accessibilityHint(_ hint: String) -> some View { _M<Self>() }
    public func accessibilityValue(_ value: String) -> some View { _M<Self>() }
    public func accessibilityAddTraits(_ traits: AccessibilityTraits) -> some View { _M<Self>() }
    public func accessibilityHidden(_ hidden: Bool) -> some View { _M<Self>() }
    public func accessibilityElement(children: AccessibilityChildBehavior = .ignore) -> some View { _M<Self>() }
    public func accessibilityAction(_ actionKind: AccessibilityActionKind = .default, _ handler: @escaping () -> Void) -> some View { _M<Self>() }
    public func accessibilityAction(named name: Text, _ handler: @escaping () -> Void) -> some View { _M<Self>() }
    public func accessibilityAction<S: StringProtocol>(named name: S, _ handler: @escaping () -> Void) -> some View { _M<Self>() }

    public func keyboardType(_ type: UIKeyboardType) -> some View { _M<Self>() }
    public func textContentType(_ textContentType: UITextContentType?) -> some View { _M<Self>() }
    public func textInputAutocapitalization(_ autocapitalization: TextInputAutocapitalization?) -> some View { _M<Self>() }
    public func autocorrectionDisabled(_ disable: Bool = true) -> some View { _M<Self>() }
    public func submitLabel(_ submitLabel: SubmitLabel) -> some View { _M<Self>() }
    public func focused(_ condition: FocusState<Bool>.Binding) -> some View { _M<Self>() }
    public func scrollDismissesKeyboard(_ mode: ScrollDismissesKeyboardMode) -> some View { _M<Self>() }
    public func confirmationDialog<A: View, T>(_ title: String, isPresented: Binding<Bool>, titleVisibility: Visibility = .automatic,
                                               presenting data: T?, @ViewBuilder actions: (T) -> A) -> some View { _M<Self>() }
    public func confirmationDialog<A: View, M: View, T>(_ title: String, isPresented: Binding<Bool>, titleVisibility: Visibility = .automatic,
                                               presenting data: T?, @ViewBuilder actions: (T) -> A, @ViewBuilder message: (T) -> M) -> some View { _M<Self>() }
    public func confirmationDialog<A: View>(_ title: String, isPresented: Binding<Bool>, titleVisibility: Visibility = .automatic,
                                            @ViewBuilder actions: () -> A) -> some View { _M<Self>() }
    public func listRowSeparator(_ visibility: Visibility, edges: VerticalEdge.Set = .all) -> some View { _M<Self>() }
    public func listRowInsets(_ insets: EdgeInsets?) -> some View { _M<Self>() }
    public func listRowBackground<V: View>(_ view: V?) -> some View { _M<Self>() }
    public func listStyle<S: ListStyle>(_ style: S) -> some View { _M<Self>() }
    public func scrollContentBackground(_ visibility: Visibility) -> some View { _M<Self>() }
    public func swipeActions<T: View>(edge: HorizontalEdge = .trailing, allowsFullSwipe: Bool = true, @ViewBuilder content: () -> T) -> some View { _M<Self>() }
    public func navigationBarHidden(_ hidden: Bool) -> some View { _M<Self>() }
    public func statusBarHidden(_ hidden: Bool = true) -> some View { _M<Self>() }
    public func searchable(text: Binding<String>, placement: SearchFieldPlacement = .automatic, prompt: String = "") -> some View { _M<Self>() }
    public func navigationTitle(_ title: String) -> some View { _M<Self>() }
    public func navigationBarTitleDisplayMode(_ displayMode: NavigationBarItem.TitleDisplayMode) -> some View { _M<Self>() }
}
public struct SearchFieldPlacement {
    public static let automatic = SearchFieldPlacement()
    public static func navigationBarDrawer(displayMode: SearchFieldPlacement.DisplayMode) -> SearchFieldPlacement { SearchFieldPlacement() }
    public enum DisplayMode { case always, automatic }
}
public enum NavigationBarItem {
    public enum TitleDisplayMode { case automatic, inline, large }
}
public struct SafeAreaRegions: OptionSet { public let rawValue: Int; public init(rawValue: Int) { self.rawValue = rawValue }; public static let all = SafeAreaRegions(rawValue: 3), keyboard = SafeAreaRegions(rawValue: 2), container = SafeAreaRegions(rawValue: 1) }
public struct SubmitTriggers: OptionSet { public let rawValue: Int; public init(rawValue: Int) { self.rawValue = rawValue }; public static let text = SubmitTriggers(rawValue: 1) }

// MARK: - views

public struct Text: View, Equatable {
    public init(_ content: String) {}
    @_disfavoredOverload public init<S: StringProtocol>(_ content: S) {}
    public init(verbatim content: String) {}
    public init(_ attributedContent: AttributedString) {}
    public var body: Never { fatalError() }
    public func font(_ font: Font?) -> Text { self }
    public func foregroundColor(_ color: Color?) -> Text { self }
    public func fontWeight(_ weight: Font.Weight?) -> Text { self }
    public func tracking(_ tracking: CGFloat) -> Text { self }
    public func kerning(_ kerning: CGFloat) -> Text { self }
    public func bold() -> Text { self }
    public func italic() -> Text { self }
    public func underline(_ isActive: Bool = true, color: Color? = nil) -> Text { self }
    public func monospacedDigit() -> Text { self }
    public static func + (lhs: Text, rhs: Text) -> Text { lhs }
}
public struct Image: View {
    public init(systemName: String) {}
    public init(_ name: String) {}
    public init(uiImage: UIImage) {}
    public var body: Never { fatalError() }
    public func resizable() -> Image { self }
    public func renderingMode(_ mode: TemplateRenderingMode?) -> Image { self }
    public enum TemplateRenderingMode { case original, template }
    public enum Interpolation { case none, low, medium, high }
    public func interpolation(_ interpolation: Interpolation) -> Image { self }
}
extension View {
    public func scaledToFit() -> some View { _M<Self>() }
    public func scaledToFill() -> some View { _M<Self>() }
}
public struct Spacer: View { public init(minLength: CGFloat? = nil) {}; public var body: Never { fatalError() } }
public struct Divider: View { public init() {}; public var body: Never { fatalError() } }
public struct HStack<Content: View>: View { public init(alignment: VerticalAlignment = .center, spacing: CGFloat? = nil, @ViewBuilder content: () -> Content) {}; public var body: Never { fatalError() } }
public struct VStack<Content: View>: View { public init(alignment: HorizontalAlignment = .center, spacing: CGFloat? = nil, @ViewBuilder content: () -> Content) {}; public var body: Never { fatalError() } }
public struct ZStack<Content: View>: View { public init(alignment: Alignment = .center, @ViewBuilder content: () -> Content) {}; public var body: Never { fatalError() } }
public struct LazyVStack<Content: View>: View { public init(alignment: HorizontalAlignment = .center, spacing: CGFloat? = nil, @ViewBuilder content: () -> Content) {}; public var body: Never { fatalError() } }
public struct Group<Content: View>: View { public init(@ViewBuilder content: () -> Content) {}; public var body: Never { fatalError() } }
public enum Axis { case horizontal, vertical; public struct Set: OptionSet { public let rawValue: Int; public init(rawValue: Int) { self.rawValue = rawValue }; public static let vertical = Set(rawValue: 1), horizontal = Set(rawValue: 2) } }
public struct ScrollView<Content: View>: View { public init(_ axes: Axis.Set = .vertical, showsIndicators: Bool = true, @ViewBuilder content: () -> Content) {}; public var body: Never { fatalError() } }
public struct GeometryProxy { public var size: CGSize { .zero }; public var safeAreaInsets: EdgeInsets { EdgeInsets() } }
public struct EdgeInsets { public init() {}; public init(top: CGFloat, leading: CGFloat, bottom: CGFloat, trailing: CGFloat) {}; public var top: CGFloat = 0, bottom: CGFloat = 0 }
public struct GeometryReader<Content: View>: View { public init(@ViewBuilder content: @escaping (GeometryProxy) -> Content) {}; public var body: Never { fatalError() } }
public struct ForEach<Data: RandomAccessCollection, ID: Hashable, Content: View>: View {
    public var body: Never { fatalError() }
}
extension ForEach where Data.Element: Identifiable, ID == Data.Element.ID {
    public init(_ data: Data, @ViewBuilder content: @escaping (Data.Element) -> Content) {}
}
extension ForEach {
    public init(_ data: Data, id: KeyPath<Data.Element, ID>, @ViewBuilder content: @escaping (Data.Element) -> Content) {}
}
extension ForEach where Data == Range<Int>, ID == Int {
    public init(_ data: Range<Int>, @ViewBuilder content: @escaping (Int) -> Content) {}
}
public struct Button<Label: View>: View {
    public init(action: @escaping () -> Void, @ViewBuilder label: () -> Label) {}
    public init(role: ButtonRole?, action: @escaping () -> Void, @ViewBuilder label: () -> Label) {}
    public var body: Never { fatalError() }
}
extension Button where Label == Text {
    public init(_ titleKey: String, action: @escaping () -> Void) {}
    public init(_ titleKey: String, role: ButtonRole?, action: @escaping () -> Void) {}
}
public struct ButtonRole: Equatable { public static let destructive = ButtonRole(), cancel = ButtonRole() }
public protocol ButtonStyle { associatedtype Body: View; typealias Configuration = ButtonStyleConfiguration; @ViewBuilder func makeBody(configuration: Configuration) -> Body }
public struct ButtonStyleConfiguration { public struct Label: View { public var body: Never { fatalError() } }; public let label: Label; public let isPressed: Bool }
public struct PlainButtonStyle: ButtonStyle { public init() {}; public func makeBody(configuration: Configuration) -> some View { configuration.label } }
extension ButtonStyle where Self == PlainButtonStyle { public static var plain: PlainButtonStyle { PlainButtonStyle() } }
public protocol LabelStyle {}
public struct TitleAndIconLabelStyle: LabelStyle {}
extension LabelStyle where Self == TitleAndIconLabelStyle { public static var titleAndIcon: TitleAndIconLabelStyle { TitleAndIconLabelStyle() } }
public struct Label<Title: View, Icon: View>: View { public var body: Never { fatalError() } }
extension Label where Title == Text, Icon == Image { public init(_ title: String, systemImage name: String) {} }
public struct Link<Label: View>: View { public init(destination: URL, @ViewBuilder label: () -> Label) {}; public var body: Never { fatalError() } }
extension Link where Label == Text { public init(_ title: String, destination: URL) {} }
public struct Menu<Label: View, Content: View>: View { public init(@ViewBuilder content: () -> Content, @ViewBuilder label: () -> Label) {}; public var body: Never { fatalError() } }
public struct ProgressView<Label: View, CurrentValueLabel: View>: View { public var body: Never { fatalError() } }
extension ProgressView where Label == EmptyView, CurrentValueLabel == EmptyView {
    public init() {}
    public init<V: BinaryFloatingPoint>(value: V?, total: V = 1.0) {}
}
public struct TextField<Label: View>: View { public var body: Never { fatalError() } }
extension TextField where Label == Text {
    public init(_ titleKey: String, text: Binding<String>) {}
    public init(_ titleKey: String, text: Binding<String>, prompt: Text?) {}
    public init(_ titleKey: String, text: Binding<String>, axis: Axis) {}
    public init(_ titleKey: String, text: Binding<String>, prompt: Text?, axis: Axis) {}
}
public struct SecureField<Label: View>: View { public var body: Never { fatalError() } }
extension SecureField where Label == Text { public init(_ titleKey: String, text: Binding<String>, prompt: Text?) {}; public init(_ titleKey: String, text: Binding<String>) {} }
public struct Toggle<Label: View>: View { public init(isOn: Binding<Bool>, @ViewBuilder label: () -> Label) {}; public var body: Never { fatalError() } }
extension Toggle where Label == Text { public init(_ titleKey: String, isOn: Binding<Bool>) {} }
public struct DatePickerComponents: OptionSet, Sendable {
    public let rawValue: UInt
    public init(rawValue: UInt) { self.rawValue = rawValue }
    public static let hourAndMinute = DatePickerComponents(rawValue: 1)
    public static let date = DatePickerComponents(rawValue: 2)
}
public struct DatePicker<Label: View>: View { public var body: Never { fatalError() } }
extension DatePicker where Label == Text {
    public init(_ titleKey: String, selection: Binding<Date>, displayedComponents: DatePickerComponents = [.hourAndMinute, .date]) {}
    public init(_ titleKey: String, selection: Binding<Date>, in range: ClosedRange<Date>, displayedComponents: DatePickerComponents = [.hourAndMinute, .date]) {}
    public init(_ titleKey: String, selection: Binding<Date>, in range: PartialRangeFrom<Date>, displayedComponents: DatePickerComponents = [.hourAndMinute, .date]) {}
}
public protocol DatePickerStyle {}
public struct WheelDatePickerStyle: DatePickerStyle { public init() {} }
public struct CompactDatePickerStyle: DatePickerStyle { public init() {} }
extension DatePickerStyle where Self == WheelDatePickerStyle { public static var wheel: WheelDatePickerStyle { WheelDatePickerStyle() } }
extension DatePickerStyle where Self == CompactDatePickerStyle { public static var compact: CompactDatePickerStyle { CompactDatePickerStyle() } }
extension View {
    public func datePickerStyle<S: DatePickerStyle>(_ style: S) -> some View { _M<Self>() }
    public func clipped(antialiased: Bool = false) -> some View { _M<Self>() }
}
public struct PasteButton: View {
    public init<T: Transferable>(payloadType: T.Type, onPaste: @escaping ([T]) -> Void) {}
    public var body: Never { fatalError() }
}
public protocol Transferable {}
extension String: Transferable {}
extension Data: Transferable {}

// MARK: - shapes

public protocol Shape: View {
    func path(in rect: CGRect) -> Path
}
extension Shape { public var body: Never { fatalError() } }
extension Shape {
    public func fill<S: ShapeStyle>(_ content: S, style: FillStyle = FillStyle()) -> some View { _M<Self>() }
    public func fill(style: FillStyle = FillStyle()) -> some View { _M<Self>() }
    public func stroke<S: ShapeStyle>(_ content: S, lineWidth: CGFloat = 1) -> some View { _M<Self>() }
    public func stroke<S: ShapeStyle>(_ content: S, style: StrokeStyle) -> some View { _M<Self>() }
    public func strokeBorder<S: ShapeStyle>(_ content: S, lineWidth: CGFloat = 1) -> some View { _M<Self>() }
    public func trim(from startFraction: CGFloat = 0, to endFraction: CGFloat = 1) -> some Shape { self }
    public func rotation(_ angle: Angle) -> some Shape { self }
}
public struct Rectangle: Shape { public init() {}; public func path(in rect: CGRect) -> Path { Path() } }
public struct Circle: Shape { public init() {}; public func path(in rect: CGRect) -> Path { Path() } }
public struct Ellipse: Shape { public init() {}; public func path(in rect: CGRect) -> Path { Path() } }
public struct Capsule: Shape { public init(style: RoundedCornerStyle = .circular) {}; public func path(in rect: CGRect) -> Path { Path() } }
public struct RoundedRectangle: Shape {
    public init(cornerRadius: CGFloat, style: RoundedCornerStyle = .circular) {}
    public init(cornerSize: CGSize, style: RoundedCornerStyle = .circular) {}
    public func path(in rect: CGRect) -> Path { Path() }
}
public struct Path: Shape {
    public init() {}
    public init(_ path: CGPath) {}
    public init(_ callback: (inout Path) -> ()) {}
    public init(roundedRect rect: CGRect, cornerRadius: CGFloat, style: RoundedCornerStyle = .circular) {}
    public init(ellipseIn rect: CGRect) {}
    public func path(in rect: CGRect) -> Path { self }
    public mutating func move(to end: CGPoint) {}
    public mutating func addLine(to end: CGPoint) {}
    public mutating func addLines(_ lines: [CGPoint]) {}
    public mutating func addRect(_ rect: CGRect, transform: CGAffineTransform = .identity) {}
    public mutating func addRoundedRect(in rect: CGRect, cornerSize: CGSize, style: RoundedCornerStyle = .circular, transform: CGAffineTransform = .identity) {}
    public mutating func addEllipse(in rect: CGRect, transform: CGAffineTransform = .identity) {}
    public mutating func addArc(center: CGPoint, radius: CGFloat, startAngle: Angle, endAngle: Angle, clockwise: Bool, transform: CGAffineTransform = .identity) {}
    public mutating func addQuadCurve(to end: CGPoint, control: CGPoint) {}
    public mutating func addCurve(to end: CGPoint, control1: CGPoint, control2: CGPoint) {}
    public mutating func closeSubpath() {}
}

// MARK: - UIKit bridge

public struct UIViewRepresentableContext<R> { public var coordinator: Void { () } }
public protocol UIViewRepresentable: View where Body == Never {
    associatedtype UIViewType: UIView
    typealias Context = UIViewRepresentableContext<Self>
    func makeUIView(context: Context) -> UIViewType
    func updateUIView(_ uiView: UIViewType, context: Context)
}
extension UIViewRepresentable { public var body: Never { fatalError() } }

// MARK: - Timer.publish (VerifyCodeView)

extension Timer {
    public struct TimerPublisher: Publisher { public typealias Output = Date; public typealias Failure = Never; public func autoconnect() -> TimerPublisher { self } }
    public static func publish(every interval: TimeInterval, on runLoop: RunLoop, in mode: RunLoop.Mode) -> TimerPublisher { TimerPublisher() }
}

public struct ScrollDismissesKeyboardMode { public static let interactively = ScrollDismissesKeyboardMode(), immediately = ScrollDismissesKeyboardMode(), never = ScrollDismissesKeyboardMode(), automatic = ScrollDismissesKeyboardMode() }
public enum VerticalEdge { case top, bottom; public struct Set: OptionSet { public let rawValue: Int; public init(rawValue: Int) { self.rawValue = rawValue }; public static let all = Set(rawValue: 3), top = Set(rawValue: 1), bottom = Set(rawValue: 2) } }
public enum HorizontalEdge { case leading, trailing }
public protocol ListStyle {}
public struct PlainListStyle: ListStyle { public init() {} }
extension ListStyle where Self == PlainListStyle { public static var plain: PlainListStyle { PlainListStyle() } }
public struct List<SelectionValue: Hashable, Content: View>: View { public var body: Never { fatalError() } }
extension List where SelectionValue == Never { public init(@ViewBuilder content: () -> Content) {} }
extension List where SelectionValue == Never {
    public init<D: RandomAccessCollection, Row: View>(_ data: D, @ViewBuilder rowContent: @escaping (D.Element) -> Row) where D.Element: Identifiable, Content == ForEach<D, D.Element.ID, Row> {}
}

public struct ToolbarPlacement { public static let navigationBar = ToolbarPlacement(), tabBar = ToolbarPlacement(), cancellationAction = ToolbarPlacement() }
public struct ToolbarItemPlacement { public static let navigationBarLeading = ToolbarItemPlacement(), navigationBarTrailing = ToolbarItemPlacement(), cancellationAction = ToolbarItemPlacement() }
public struct ToolbarItem<ID, Content: View>: View {
    public var body: Never { fatalError() }
}
extension ToolbarItem where ID == Void {
    public init(placement: ToolbarItemPlacement, @ViewBuilder content: () -> Content) {}
}
public struct NavigationView<Content: View>: View {
    public init(@ViewBuilder content: () -> Content) {}
    public var body: Never { fatalError() }
}
public struct NavigationStack<Data, Root: View>: View { public var body: Never { fatalError() } }
extension NavigationStack {
    public init<E: Hashable>(path: Binding<[E]>, @ViewBuilder root: () -> Root) where Data == [E] {}
}
public struct TabView<SelectionValue: Hashable, Content: View>: View {
    public init(selection: Binding<SelectionValue>?, @ViewBuilder content: () -> Content) {}
    public var body: Never { fatalError() }
}

public protocol TextSelectability {}
public struct EnabledTextSelectability: TextSelectability { public static let enabled = EnabledTextSelectability() }
public struct DisabledTextSelectability: TextSelectability { public static let disabled = DisabledTextSelectability() }
extension TextSelectability where Self == EnabledTextSelectability {
    public static var enabled: EnabledTextSelectability { EnabledTextSelectability.enabled }
}
extension TextSelectability where Self == DisabledTextSelectability {
    public static var disabled: DisabledTextSelectability { DisabledTextSelectability.disabled }
}

/// SwiftUI's share sheet button (iOS 16+). Only the shapes Hey uses.
public struct ShareLink<Label: View>: View {
    public init(item: String, subject: Text? = nil, message: Text? = nil, @ViewBuilder label: () -> Label) {}
    public init(item: URL, subject: Text? = nil, message: Text? = nil, @ViewBuilder label: () -> Label) {}
    public var body: some View { EmptyView() }
}
extension ShareLink where Label == Text {
    public init(_ title: String, item: String) {}
    public init(_ title: String, item: URL) {}
}

/// iOS 14+: scroll a ScrollView to a view by its `.id`.
public struct ScrollViewProxy { public func scrollTo<ID: Hashable>(_ id: ID, anchor: UnitPoint? = nil) {} }
public struct ScrollViewReader<Content: View>: View {
    public init(@ViewBuilder content: @escaping (ScrollViewProxy) -> Content) {}
    public var body: Never { fatalError() }
}

// Night 2 (iOS core): ShieldWindow
open class UIHostingController<Content: View>: UIViewController {
    public init(rootView: Content) { self.rootView = rootView; super.init() }
    open var rootView: Content
}
extension View {
    public func preferredColorScheme(_ colorScheme: ColorScheme?) -> some View { _M<Self>() }
}

// Night 3 (IU1, design system): view modifiers, Reduce Motion, redaction (skeleton loading). Apple: `ViewModifier`
// (iOS 13), `EnvironmentValues.accessibilityReduceMotion` (iOS 13), `View.redacted(reason:)` / `RedactionReasons`
// (iOS 14), `View.unredacted()` (iOS 14).
public protocol ViewModifier {
    associatedtype Body: View
    typealias Content = _ViewModifier_Content<Self>
    @ViewBuilder @MainActor func body(content: Content) -> Body
}
public struct _ViewModifier_Content<Modifier>: View { public var body: Never { fatalError() } }
extension View {
    public func modifier<T: ViewModifier>(_ modifier: T) -> some View { _M<Self>() }
    public func redacted(reason: RedactionReasons) -> some View { _M<Self>() }
    public func unredacted() -> some View { _M<Self>() }
}
public struct RedactionReasons: OptionSet {
    public let rawValue: Int
    public init(rawValue: Int) { self.rawValue = rawValue }
    public static let placeholder = RedactionReasons(rawValue: 1)
}
extension EnvironmentValues {
    public var accessibilityReduceMotion: Bool { fatalError() }
}

// Night 3 pass 2 (IU1): for ChatView / Bubbles / ChatsTab / GroupScreens / CallsTab joining run.sh. Apple:
// `View.contextMenu(menuItems:)` (iOS 13), `View.contentShape(_:_:eoFill:)` + `ContentShapeKinds` (iOS 15),
// `View.fileImporter(isPresented:allowedContentTypes:onCompletion:)` (iOS 14).
extension View {
    public func contextMenu<MenuItems: View>(@ViewBuilder menuItems: () -> MenuItems) -> some View { _M<Self>() }
    public func contentShape<S: Shape>(_ kind: ContentShapeKinds, _ shape: S, eoFill: Bool = false) -> some View { _M<Self>() }
    public func fileImporter(isPresented: Binding<Bool>, allowedContentTypes: [UTType],
                             onCompletion: @escaping (Result<URL, Error>) -> Void) -> some View { _M<Self>() }
}
public struct ContentShapeKinds: OptionSet {
    public let rawValue: Int
    public init(rawValue: Int) { self.rawValue = rawValue }
    public static let interaction = ContentShapeKinds(rawValue: 1), dragPreview = ContentShapeKinds(rawValue: 2)
    public static let contextMenuPreview = ContentShapeKinds(rawValue: 4), hoverEffect = ContentShapeKinds(rawValue: 8)
}
// `Path.addArc(tangent1End:tangent2End:radius:transform:)` (iOS 13), `View.environment(_:_:)` (iOS 13; Apple's takes a
// WritableKeyPath — a KeyPath here, since the stub's EnvironmentValues are read-only), `OpenURLAction(handler:)` (iOS 16).
extension Path {
    public mutating func addArc(tangent1End p1: CGPoint, tangent2End p2: CGPoint, radius: CGFloat, transform: CGAffineTransform = .identity) {}
}
extension View {
    public func environment<V>(_ keyPath: KeyPath<EnvironmentValues, V>, _ value: V) -> some View { _M<Self>() }
}
extension OpenURLAction {
    public init(handler: @escaping (URL) -> OpenURLAction.Result) { }
    public struct Result {
        public static let handled = Result(), discarded = Result(), systemAction = Result()
        public static func systemAction(_ url: URL) -> Result { Result() }
    }
}
// `Layout` (iOS 16): the custom-layout protocol, with its proposal and subview proxies.
public struct ProposedViewSize: Equatable {
    public var width: CGFloat?, height: CGFloat?
    public init(width: CGFloat?, height: CGFloat?) { self.width = width; self.height = height }
    public init(_ size: CGSize) { width = size.width; height = size.height }
    public static let zero = ProposedViewSize(width: 0, height: 0), unspecified = ProposedViewSize(width: nil, height: nil)
    public static let infinity = ProposedViewSize(width: .infinity, height: .infinity)
    public func replacingUnspecifiedDimensions(by size: CGSize = CGSize(width: 10, height: 10)) -> CGSize { size }
}
public struct LayoutSubview: Equatable {
    public func sizeThatFits(_ proposal: ProposedViewSize) -> CGSize { .zero }
    public func place(at position: CGPoint, anchor: UnitPoint = .topLeading, proposal: ProposedViewSize) {}
    public func dimensions(in proposal: ProposedViewSize) -> ViewDimensions { ViewDimensions() }
}
public struct ViewDimensions { public var width: CGFloat { 0 }; public var height: CGFloat { 0 } }
public struct LayoutSubviews: RandomAccessCollection, Equatable {
    public var startIndex: Int { 0 }
    public var endIndex: Int { 0 }
    public subscript(index: Int) -> LayoutSubview { LayoutSubview() }
}
public protocol Layout: Animatable {
    associatedtype Cache = Void
    typealias Subviews = LayoutSubviews
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout Cache) -> CGSize
    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout Cache)
}
public protocol Animatable {}
extension Layout {
    public func callAsFunction<V: View>(@ViewBuilder _ content: () -> V) -> some View { EmptyView() }
}
extension Layout where Cache == () { public func makeCache(subviews: Subviews) -> Cache { () } }
// `TimelineView` + `TimelineSchedule.periodic(from:by:)` (iOS 15).
public protocol TimelineSchedule {}
public struct PeriodicTimelineSchedule: TimelineSchedule { public init(from startDate: Date, by interval: TimeInterval) {} }
extension TimelineSchedule where Self == PeriodicTimelineSchedule {
    public static func periodic(from startDate: Date, by interval: TimeInterval) -> PeriodicTimelineSchedule { PeriodicTimelineSchedule(from: startDate, by: interval) }
}
public struct EveryMinuteTimelineSchedule: TimelineSchedule { public init() {} }
extension TimelineSchedule where Self == EveryMinuteTimelineSchedule { public static var everyMinute: EveryMinuteTimelineSchedule { EveryMinuteTimelineSchedule() } }
public struct TimelineViewDefaultContext { public let date: Date }
public struct TimelineView<Schedule: TimelineSchedule, Content: View>: View {
    public typealias Context = TimelineViewDefaultContext
    public init(_ schedule: Schedule, @ViewBuilder content: @escaping (TimelineViewDefaultContext) -> Content) {}
    public var body: Never { fatalError() }
}
// `Section` (iOS 13) — as used inside a context menu.
public struct Section<Parent: View, Content: View, Footer: View>: View { public var body: Never { fatalError() } }
extension Section where Parent == EmptyView, Footer == EmptyView {
    public init(@ViewBuilder content: () -> Content) {}
}
extension Section where Footer == EmptyView {
    public init(header: Parent, @ViewBuilder content: () -> Content) {}
    public init(@ViewBuilder content: () -> Content, @ViewBuilder header: () -> Parent) {}
}
// SwiftUI's AttributedString attributes (iOS 15): `underlineStyle` (Text.LineStyle).
extension Text {
    public struct LineStyle: Hashable, Sendable {
        public static let single = LineStyle()
        public init() {}
    }
}
extension AttributeScopes {
    public struct SwiftUIAttributes: AttributeScope {
        public let underlineStyle: UnderlineStyleAttribute
        public let foundation: AttributeScopes.FoundationAttributes
        public enum UnderlineStyleAttribute: AttributedStringKey {
            public typealias Value = Text.LineStyle
            public static let name = "SwiftUI.UnderlineStyle"
        }
    }
    public var swiftUI: SwiftUIAttributes.Type { SwiftUIAttributes.self }
}
extension AttributeDynamicLookup {
    public subscript<T: AttributedStringKey>(dynamicMember keyPath: KeyPath<AttributeScopes.SwiftUIAttributes, T>) -> T {
        self[T.self]
    }
}
// Night 3 pass 2 (IU1, for IU3/IU4): gestures — `Gesture`, `DragGesture` (+ Value), `.onChanged` / `.onEnded`,
// `View.gesture` / `simultaneousGesture` / `highPriorityGesture` (iOS 13); `View.controlSize` + `ControlSize` (iOS 15).
public protocol Gesture { associatedtype Value }
public struct GestureMask: OptionSet {
    public let rawValue: Int
    public init(rawValue: Int) { self.rawValue = rawValue }
    public static let all = GestureMask(rawValue: 3), gesture = GestureMask(rawValue: 1), subviews = GestureMask(rawValue: 2), none = GestureMask(rawValue: 0)
}
public enum CoordinateSpace: Hashable { case global, local, named(String) }
public struct DragGesture: Gesture {
    public struct Value: Equatable {
        public var time: Date { Date() }
        public var location: CGPoint { .zero }
        public var startLocation: CGPoint { .zero }
        public var translation: CGSize { .zero }
        public var predictedEndLocation: CGPoint { .zero }
        public var predictedEndTranslation: CGSize { .zero }
        public var velocity: CGSize { .zero }
    }
    public init(minimumDistance: CGFloat = 10, coordinateSpace: CoordinateSpace = .local) {}
}
public struct _ChangedGesture<G: Gesture>: Gesture { public typealias Value = G.Value }
public struct _EndedGesture<G: Gesture>: Gesture { public typealias Value = G.Value }
extension Gesture {
    public func onChanged(_ action: @escaping (Value) -> Void) -> _ChangedGesture<Self> { _ChangedGesture() }
    public func onEnded(_ action: @escaping (Value) -> Void) -> _EndedGesture<Self> { _EndedGesture() }
}
extension View {
    public func gesture<T: Gesture>(_ gesture: T, including mask: GestureMask = .all) -> some View { _M<Self>() }
    public func simultaneousGesture<T: Gesture>(_ gesture: T, including mask: GestureMask = .all) -> some View { _M<Self>() }
    public func highPriorityGesture<T: Gesture>(_ gesture: T, including mask: GestureMask = .all) -> some View { _M<Self>() }
    public func controlSize(_ controlSize: ControlSize) -> some View { _M<Self>() }
}
public enum ControlSize: Hashable, CaseIterable { case mini, small, regular, large }
