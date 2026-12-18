// What Foundation exposes on Apple platforms but not in Linux's swift-corelibs-foundation (harness only; imported
// into every checked file by run.sh). Keep tiny.
@_exported import Foundation
public typealias CFTypeID = UInt
public func CFGetTypeID(_ cf: AnyObject?) -> CFTypeID { 0 }
public func CFBooleanGetTypeID() -> CFTypeID { 1 }
public func CFNumberIsFloatType(_ number: NSNumber) -> Bool { false }
import FoundationNetworking
// Apple's completion-handler forms (corelibs has only the async ones).
extension URLSessionWebSocketTask {
    public func send(_ message: URLSessionWebSocketTask.Message, completionHandler: @escaping @Sendable (Error?) -> Void) {}
    public func receive(completionHandler: @escaping @Sendable (Result<URLSessionWebSocketTask.Message, Error>) -> Void) {}
}
#if !canImport(Darwin)
extension AttributedString { public init(markdown: String) throws { self.init(markdown) } }
#endif
