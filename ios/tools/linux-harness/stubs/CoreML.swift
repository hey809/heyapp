// Stand-in for the slice of Core ML Hey uses (the view-once phone detector), with the signatures from Apple's
// documentation. Behaviour is NOT modelled: these only prove the calls line up.
@_exported import Foundation

public enum MLComputeUnits: Int {
    case cpuOnly
    case cpuAndGPU
    case all
    case cpuAndNeuralEngine
}

open class MLModelConfiguration: NSObject {
    public override init() {}
    open var computeUnits: MLComputeUnits = .all
    open var modelDisplayName: String?
    open var allowLowPrecisionAccumulationOnGPU: Bool = false
}

public enum MLMultiArrayDataType: Int {
    case double
    case float64
    case float32
    case float16
    case int32
}

open class MLMultiArray: NSObject {
    open var shape: [NSNumber] { [] }
    open var strides: [NSNumber] { [] }
    open var count: Int { 0 }
    open var dataType: MLMultiArrayDataType { .float32 }
    open subscript(key: [NSNumber]) -> NSNumber { NSNumber(value: 0) }
    open subscript(offset: Int) -> NSNumber { NSNumber(value: 0) }
    open func withUnsafeBufferPointer<S, R>(ofType type: S.Type,
                                            _ body: (UnsafeBufferPointer<S>) throws -> R) rethrows -> R {
        try withUnsafeTemporaryAllocation(of: S.self, capacity: 0) { buf in
            try body(UnsafeBufferPointer(start: buf.baseAddress, count: 0))
        }
    }
}

open class MLFeatureValue: NSObject {
    open var multiArrayValue: MLMultiArray? { nil }
    open var stringValue: String { "" }
    open var int64Value: Int64 { 0 }
    open var doubleValue: Double { 0 }
}

open class MLModel: NSObject {
    public init(contentsOf url: URL, configuration: MLModelConfiguration) throws {}
    public init(contentsOf url: URL) throws {}
    open class func compileModel(at url: URL) throws -> URL { url }
}
