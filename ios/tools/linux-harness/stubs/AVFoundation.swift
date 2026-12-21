// Stand-in for the capture slice of AVFoundation (iOS 16/17 SDK signatures).
@_exported import UIKit
@_exported import CoreMedia

public enum AVMediaType: String { case video = "vide", audio = "soun" }
public enum AVAuthorizationStatus: Int { case notDetermined, restricted, denied, authorized }
public struct AVLayerVideoGravity: Hashable, RawRepresentable {
    public var rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let resizeAspect = AVLayerVideoGravity(rawValue: "AVLayerVideoGravityResizeAspect")
    public static let resizeAspectFill = AVLayerVideoGravity(rawValue: "AVLayerVideoGravityResizeAspectFill")
    public static let resize = AVLayerVideoGravity(rawValue: "AVLayerVideoGravityResize")
}
public enum AVCaptureVideoOrientation: Int { case portrait = 1, portraitUpsideDown, landscapeRight, landscapeLeft }

open class AVCaptureDeviceFormat: NSObject {
    open var videoFieldOfView: Float { 0 }
    open var videoMaxZoomFactor: CGFloat { 1 }
    open var formatDescription: CMFormatDescription { CMFormatDescription() }
}
open class AVCaptureDevice: NSObject {
    public enum Position: Int { case unspecified, back, front }
    public enum FocusMode: Int { case locked, autoFocus, continuousAutoFocus }
    public enum ExposureMode: Int { case locked, autoExpose, continuousAutoExposure, custom }
    public enum AutoFocusRangeRestriction: Int { case none, near, far }
    public struct DeviceType: Hashable, RawRepresentable {
        public var rawValue: String
        public init(rawValue: String) { self.rawValue = rawValue }
        public static let builtInWideAngleCamera = DeviceType(rawValue: "wide"), builtInTrueDepthCamera = DeviceType(rawValue: "td")
    }
    open class func `default`(_ deviceType: DeviceType, for mediaType: AVMediaType?, position: Position) -> AVCaptureDevice? { nil }
    open class func `default`(for mediaType: AVMediaType) -> AVCaptureDevice? { nil }
    open class func authorizationStatus(for mediaType: AVMediaType) -> AVAuthorizationStatus { .notDetermined }
    open class func requestAccess(for mediaType: AVMediaType) async -> Bool { false }
    open class func requestAccess(for mediaType: AVMediaType, completionHandler handler: @escaping (Bool) -> Void) {}
    open func lockForConfiguration() throws {}
    open func unlockForConfiguration() {}
    open func isFocusModeSupported(_ focusMode: FocusMode) -> Bool { false }
    open var focusMode: FocusMode = .locked
    open func isExposureModeSupported(_ exposureMode: ExposureMode) -> Bool { false }
    open var exposureMode: ExposureMode = .locked
    open var isAutoFocusRangeRestrictionSupported: Bool { false }
    open var autoFocusRangeRestriction: AutoFocusRangeRestriction = .none
    open var minimumFocusDistance: Int { -1 }
    open var activeFormat: AVCaptureDeviceFormat = AVCaptureDeviceFormat()
    open var videoZoomFactor: CGFloat = 1
    open var position: Position { .unspecified }
    open var hasTorch: Bool { false }
}

open class AVCaptureInput: NSObject {}
open class AVCaptureDeviceInput: AVCaptureInput {
    public init(device: AVCaptureDevice) throws {}
}
open class AVCaptureConnection: NSObject {
    open func isVideoRotationAngleSupported(_ videoRotationAngle: CGFloat) -> Bool { false }
    open var videoRotationAngle: CGFloat = 0
    open var isVideoOrientationSupported: Bool { false }
    open var videoOrientation: AVCaptureVideoOrientation = .portrait
    open var isVideoMirroringSupported: Bool { false }
    open var isVideoMirrored = false
    open var automaticallyAdjustsVideoMirroring = true
}
open class AVCaptureOutput: NSObject {
    open func connection(with mediaType: AVMediaType) -> AVCaptureConnection? { nil }
}
public protocol AVCaptureVideoDataOutputSampleBufferDelegate: NSObjectProtocol {}
open class AVCaptureVideoDataOutput: AVCaptureOutput {
    public override init() {}
    open var videoSettings: [String: Any]! = [:]
    open var alwaysDiscardsLateVideoFrames = true
    open func setSampleBufferDelegate(_ sampleBufferDelegate: AVCaptureVideoDataOutputSampleBufferDelegate?, queue sampleBufferCallbackQueue: DispatchQueue?) {}
}
open class AVCapturePhotoSettings: NSObject {
    public override init() {}
    public init(format: [String: Any]?) {}
}
open class AVCapturePhoto: NSObject {
    open func fileDataRepresentation() -> Data? { nil }
}
public protocol AVCapturePhotoCaptureDelegate: NSObjectProtocol {}
open class AVCapturePhotoOutput: AVCaptureOutput {
    public override init() {}
    open func capturePhoto(with settings: AVCapturePhotoSettings, delegate: AVCapturePhotoCaptureDelegate) {}
}
public struct AVMetadataObjectType: Hashable, RawRepresentable {
    public var rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let qr = AVMetadataObjectType(rawValue: "org.iso.QRCode")
}
open class AVMetadataObject: NSObject { open var type: AVMetadataObjectType { .qr } }
open class AVMetadataMachineReadableCodeObject: AVMetadataObject { open var stringValue: String? { nil } }
public protocol AVCaptureMetadataOutputObjectsDelegate: NSObjectProtocol {}
open class AVCaptureMetadataOutput: AVCaptureOutput {
    public override init() {}
    open func setMetadataObjectsDelegate(_ objectsDelegate: AVCaptureMetadataOutputObjectsDelegate?, queue objectsCallbackQueue: DispatchQueue?) {}
    open var availableMetadataObjectTypes: [AVMetadataObjectType] { [] }
    open var metadataObjectTypes: [AVMetadataObjectType]! = []
}
open class AVCaptureSession: NSObject {
    public struct Preset: Hashable, RawRepresentable {
        public var rawValue: String
        public init(rawValue: String) { self.rawValue = rawValue }
        public static let photo = Preset(rawValue: "photo"), high = Preset(rawValue: "high"), vga640x480 = Preset(rawValue: "vga"), medium = Preset(rawValue: "medium")
    }
    public override init() {}
    open var sessionPreset: Preset = .high
    open func beginConfiguration() {}
    open func commitConfiguration() {}
    open func canAddInput(_ input: AVCaptureInput) -> Bool { true }
    open func addInput(_ input: AVCaptureInput) {}
    open func canAddOutput(_ output: AVCaptureOutput) -> Bool { true }
    open func addOutput(_ output: AVCaptureOutput) {}
    open func startRunning() {}
    open func stopRunning() {}
    open var isRunning: Bool { false }
}
open class AVCaptureVideoPreviewLayer: CALayer {
    open var session: AVCaptureSession?
    open var videoGravity: AVLayerVideoGravity = .resizeAspect
    open var connection: AVCaptureConnection? { nil }
}

// Night 3 pass 2 (IU1, for IU3/IU4): `AVAudioSession` (iOS 3+) — the calls the app makes: shared instance, category /
// mode / options, activation, speaker override, record permission (`recordPermission`, `requestRecordPermission`,
// deprecated in iOS 17 but the iOS 16 target uses them), interruptions. Signatures follow Apple's SDK.
open class AVAudioSession: NSObject {
    open class func sharedInstance() -> AVAudioSession { AVAudioSession() }
    public struct Category: Hashable, RawRepresentable, Sendable {
        public let rawValue: String
        public init(rawValue: String) { self.rawValue = rawValue }
        public static let ambient = Category(rawValue: "ambient"), soloAmbient = Category(rawValue: "soloAmbient")
        public static let playback = Category(rawValue: "playback"), record = Category(rawValue: "record")
        public static let playAndRecord = Category(rawValue: "playAndRecord")
    }
    public struct Mode: Hashable, RawRepresentable, Sendable {
        public let rawValue: String
        public init(rawValue: String) { self.rawValue = rawValue }
        public static let `default` = Mode(rawValue: "default"), voiceChat = Mode(rawValue: "voiceChat")
        public static let videoChat = Mode(rawValue: "videoChat"), spokenAudio = Mode(rawValue: "spokenAudio")
        public static let moviePlayback = Mode(rawValue: "moviePlayback"), measurement = Mode(rawValue: "measurement")
    }
    public struct CategoryOptions: OptionSet, Sendable {
        public let rawValue: UInt
        public init(rawValue: UInt) { self.rawValue = rawValue }
        public static let mixWithOthers = CategoryOptions(rawValue: 1), duckOthers = CategoryOptions(rawValue: 2)
        public static let allowBluetooth = CategoryOptions(rawValue: 4), defaultToSpeaker = CategoryOptions(rawValue: 8)
        public static let allowBluetoothA2DP = CategoryOptions(rawValue: 32), allowAirPlay = CategoryOptions(rawValue: 64)
    }
    public struct SetActiveOptions: OptionSet, Sendable {
        public let rawValue: UInt
        public init(rawValue: UInt) { self.rawValue = rawValue }
        public static let notifyOthersOnDeactivation = SetActiveOptions(rawValue: 1)
    }
    public enum PortOverride: UInt, Sendable { case none = 0, speaker = 1936747378 }
    public enum RecordPermission: UInt, Sendable { case undetermined = 1970168948, denied = 1684369017, granted = 1735552628 }
    public enum InterruptionType: UInt, Sendable { case began = 1, ended = 0 }
    public struct InterruptionOptions: OptionSet, Sendable {
        public let rawValue: UInt
        public init(rawValue: UInt) { self.rawValue = rawValue }
        public static let shouldResume = InterruptionOptions(rawValue: 1)
    }
    public static let interruptionNotification = Notification.Name("AVAudioSessionInterruptionNotification")
    open var recordPermission: RecordPermission { .undetermined }
    open func requestRecordPermission(_ response: @escaping (Bool) -> Void) {}
    open func setCategory(_ category: Category, mode: Mode, options: CategoryOptions = []) throws {}
    open func setCategory(_ category: Category) throws {}
    open func setActive(_ active: Bool, options: SetActiveOptions = []) throws {}
    open func overrideOutputAudioPort(_ portOverride: PortOverride) throws {}
    open var category: Category { .soloAmbient }
}
public let AVAudioSessionInterruptionTypeKey = "AVAudioSessionInterruptionTypeKey"
public let AVAudioSessionInterruptionOptionKey = "AVAudioSessionInterruptionOptionKey"
