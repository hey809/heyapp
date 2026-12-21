@_exported import Foundation
public enum LAPolicy: Int { case deviceOwnerAuthenticationWithBiometrics = 1, deviceOwnerAuthentication = 2 }
public enum LABiometryType: Int { case none = 0, touchID = 1, faceID = 2, opticID = 4 }
open class LAContext: NSObject {
    public override init() {}
    open func canEvaluatePolicy(_ policy: LAPolicy, error: UnsafeMutablePointer<NSError?>?) -> Bool { false }
    open func evaluatePolicy(_ policy: LAPolicy, localizedReason: String) async throws -> Bool { false }
    open var biometryType: LABiometryType { .none }
    open var localizedFallbackTitle: String?
    open var localizedCancelTitle: String?
}
// Night 3 (SEC4): the biometric enrolment AppLock compares (Face ID added/removed since the PIN was typed).
extension LAContext {
    public var evaluatedPolicyDomainState: Data? { nil }
}
