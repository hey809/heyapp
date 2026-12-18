@_exported import Foundation
public struct CMAcceleration { public var x: Double; public var y: Double; public var z: Double }
open class CMDeviceMotion: NSObject { open var gravity: CMAcceleration { CMAcceleration(x: 0, y: 0, z: 0) } }
public typealias CMDeviceMotionHandler = (CMDeviceMotion?, Error?) -> Void
open class CMMotionManager: NSObject {
    open var isDeviceMotionAvailable: Bool { false }
    open var isDeviceMotionActive: Bool { false }
    open var deviceMotionUpdateInterval: TimeInterval = 0
    open func startDeviceMotionUpdates(to queue: OperationQueue, withHandler handler: @escaping CMDeviceMotionHandler) {}
    open func stopDeviceMotionUpdates() {}
    public override init() {}
}
