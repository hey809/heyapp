@_exported import Foundation
public typealias CLLocationDegrees = Double
public typealias CLLocationAccuracy = Double
public typealias CLLocationDistance = Double
public struct CLLocationCoordinate2D { public var latitude: CLLocationDegrees; public var longitude: CLLocationDegrees
    public init(latitude: CLLocationDegrees, longitude: CLLocationDegrees) { self.latitude = latitude; self.longitude = longitude } }
public let kCLLocationAccuracyHundredMeters: CLLocationAccuracy = 100
public let kCLLocationAccuracyBest: CLLocationAccuracy = -1
public enum CLAuthorizationStatus: Int32 { case notDetermined, restricted, denied, authorizedAlways, authorizedWhenInUse }
open class CLLocation: NSObject, @unchecked Sendable {
    open var coordinate: CLLocationCoordinate2D { CLLocationCoordinate2D(latitude: 0, longitude: 0) }
    open var timestamp: Date { Date() }
    open var horizontalAccuracy: CLLocationAccuracy { 0 }
    public init(latitude: CLLocationDegrees, longitude: CLLocationDegrees) {}
    open func distance(from location: CLLocation) -> CLLocationDistance { 0 }
}
public protocol CLLocationManagerDelegate: NSObjectProtocol {}
open class CLLocationManager: NSObject {
    weak open var delegate: CLLocationManagerDelegate?
    open var desiredAccuracy: CLLocationAccuracy = 0
    open var authorizationStatus: CLAuthorizationStatus { .notDetermined }
    open var location: CLLocation? { nil }
    open func requestWhenInUseAuthorization() {}
    open func requestLocation() {}
    public override init() {}
}
