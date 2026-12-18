import Foundation

/// Any JSON value. Used where the server passes data through untouched (WebRTC signals, Fun Room events).
enum JSONValue: Codable, Equatable, Hashable {
    case null
    case bool(Bool)
    case int(Int64)
    case double(Double)
    case string(String)
    case array([JSONValue])
    case object([String: JSONValue])

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null; return }
        if let b = try? c.decode(Bool.self) { self = .bool(b); return }
        if let i = try? c.decode(Int64.self) { self = .int(i); return }
        if let d = try? c.decode(Double.self) { self = .double(d); return }
        if let s = try? c.decode(String.self) { self = .string(s); return }
        if let a = try? c.decode([JSONValue].self) { self = .array(a); return }
        if let o = try? c.decode([String: JSONValue].self) { self = .object(o); return }
        throw DecodingError.dataCorruptedError(in: c, debugDescription: "Not JSON")
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null: try c.encodeNil()
        case .bool(let b): try c.encode(b)
        case .int(let i): try c.encode(i)
        case .double(let d): try c.encode(d)
        case .string(let s): try c.encode(s)
        case .array(let a): try c.encode(a)
        case .object(let o): try c.encode(o)
        }
    }

    /// The value at `key` of an object, or nil.
    subscript(key: String) -> JSONValue? {
        if case .object(let o) = self { return o[key] }
        return nil
    }

    /// The string, or nil.
    var string: String? { if case .string(let s) = self { return s }; return nil }

    /// The number as an Int (whole doubles too), or nil.
    var int: Int? {
        switch self {
        case .int(let i): return Int(i)
        case .double(let d) where d == d.rounded(): return Int(d)
        default: return nil
        }
    }

    /// The bool, or nil.
    var bool: Bool? { if case .bool(let b) = self { return b }; return nil }

    /// The array, or nil.
    var array: [JSONValue]? { if case .array(let a) = self { return a }; return nil }

    /// The object, or nil.
    var object: [String: JSONValue]? { if case .object(let o) = self { return o }; return nil }

    /// Re-encodes this value (keys untouched) and decodes it as `T` with the API decoder (snake_case → camelCase, ISO
    /// dates). Never encode / decode a JSONValue itself with `Api.encoder` / `Api.decoder`: their key strategies also
    /// rewrite dictionary keys.
    func decode<T: Decodable>(_ type: T.Type) throws -> T {
        let data = try JSONEncoder().encode(self)
        return try Api.decoder.decode(T.self, from: data)
    }

    /// This value as Foundation objects (`[String: Any]`, `[Any]`, `NSNull`…), e.g. for WebRTC SDP / ICE dictionaries.
    var foundation: Any {
        switch self {
        case .null: return NSNull()
        case .bool(let b): return b
        case .int(let i): return i
        case .double(let d): return d
        case .string(let s): return s
        case .array(let a): return a.map { $0.foundation }
        case .object(let o): return o.mapValues { $0.foundation }
        }
    }

    /// Builds a JSONValue from Foundation objects (the reverse of `foundation`). Unknown types become `.null`.
    static func from(_ any: Any?) -> JSONValue {
        switch any {
        case nil: return .null
        case is NSNull: return .null
        case let n as NSNumber:
            if CFGetTypeID(n) == CFBooleanGetTypeID() { return .bool(n.boolValue) }
            if CFNumberIsFloatType(n) { return .double(n.doubleValue) }
            return .int(n.int64Value)
        case let s as String: return .string(s)
        case let a as [Any]: return .array(a.map { from($0) })
        case let o as [String: Any]: return .object(o.mapValues { from($0) })
        default: return .null
        }
    }
}
