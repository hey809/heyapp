import Foundation

/// A default for a JSON field that may be missing (older server) or null. See `Default`.
protocol DefaultValueProvider {
    associatedtype Value: Codable & Hashable
    static var defaultValue: Value { get }
}

/**
 * `@DefaultFalse var read: Bool` — decodes the field if present and not null, otherwise uses the default. Keeps the
 * models tolerant like Android's kotlinx settings (`coerceInputValues`, defaults for absent keys) while staying plain
 * Swift values: reading and writing the property works exactly like an ordinary `var`.
 */
@propertyWrapper
struct Default<P: DefaultValueProvider>: Codable, Hashable {
    var wrappedValue: P.Value

    init(wrappedValue: P.Value) { self.wrappedValue = wrappedValue }
    init() { wrappedValue = P.defaultValue }

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        wrappedValue = c.decodeNil() ? P.defaultValue : try c.decode(P.Value.self)
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        try c.encode(wrappedValue)
    }
}

extension KeyedDecodingContainer {
    /// A missing key decodes to the wrapper's default (instead of `keyNotFound`).
    func decode<P>(_ type: Default<P>.Type, forKey key: Key) throws -> Default<P> {
        try decodeIfPresent(type, forKey: key) ?? Default()
    }
}

enum DefaultProviders {
    enum False: DefaultValueProvider { static var defaultValue: Bool { false } }
    enum True: DefaultValueProvider { static var defaultValue: Bool { true } }
    enum Zero: DefaultValueProvider { static var defaultValue: Int { 0 } }
    enum Zero64: DefaultValueProvider { static var defaultValue: Int64 { 0 } }
    enum Empty: DefaultValueProvider { static var defaultValue: String { "" } }
    enum EmptyList<T: Codable & Hashable>: DefaultValueProvider { static var defaultValue: [T] { [] } }
}

/// Missing / null → false.
typealias DefaultFalse = Default<DefaultProviders.False>
/// Missing / null → true.
typealias DefaultTrue = Default<DefaultProviders.True>
/// Missing / null → 0.
typealias DefaultZero = Default<DefaultProviders.Zero>
/// Missing / null → 0 (64-bit).
typealias DefaultZero64 = Default<DefaultProviders.Zero64>
/// Missing / null → "".
typealias DefaultEmpty = Default<DefaultProviders.Empty>
// Lists: `@Default<DefaultProviders.EmptyList<HeyGroup>> var groups: [HeyGroup] = []` (missing / null → []).
