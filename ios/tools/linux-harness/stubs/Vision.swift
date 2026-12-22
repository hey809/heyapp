// Stand-in for the slice of Vision Hey uses (iOS 15+ SDK signatures).
@_exported import CoreImage
@_exported import CoreML
@_exported import ImageIO

open class VNObservation: NSObject { open var confidence: Float { 0 } }
open class VNDetectedObjectObservation: VNObservation { open var boundingBox: CGRect { .zero } }
open class VNFaceLandmarkRegion: NSObject { open var pointCount: Int { 0 } }
open class VNFaceLandmarkRegion2D: VNFaceLandmarkRegion { open var normalizedPoints: [CGPoint] { [] } }
open class VNFaceLandmarks: NSObject {}
open class VNFaceLandmarks2D: VNFaceLandmarks {
    open var leftEye: VNFaceLandmarkRegion2D? { nil }
    open var rightEye: VNFaceLandmarkRegion2D? { nil }
    open var nose: VNFaceLandmarkRegion2D? { nil }
    open var noseCrest: VNFaceLandmarkRegion2D? { nil }
    open var outerLips: VNFaceLandmarkRegion2D? { nil }
}
open class VNFaceObservation: VNDetectedObjectObservation {
    open var landmarks: VNFaceLandmarks2D? { nil }
    open var yaw: NSNumber? { nil }
    open var roll: NSNumber? { nil }
    open var pitch: NSNumber? { nil }
}
open class VNRectangleObservation: VNDetectedObjectObservation {
    open var topLeft: CGPoint { .zero }
    open var topRight: CGPoint { .zero }
    open var bottomLeft: CGPoint { .zero }
    open var bottomRight: CGPoint { .zero }
}
open class VNRequest: NSObject {
    public override init() {}
    open var revision: Int = 1
}
open class VNImageBasedRequest: VNRequest {
    open var regionOfInterest: CGRect = CGRect(x: 0, y: 0, width: 1, height: 1)
}
open class VNDetectFaceRectanglesRequest: VNImageBasedRequest {
    open var results: [VNFaceObservation]? { nil }
}
public let VNDetectFaceRectanglesRequestRevision3: Int = 3
open class VNDetectFaceLandmarksRequest: VNImageBasedRequest {
    open var results: [VNFaceObservation]? { nil }
}
open class VNDetectRectanglesRequest: VNImageBasedRequest {
    open var minimumAspectRatio: Float = 0.5
    open var maximumAspectRatio: Float = 0.5
    open var quadratureTolerance: Float = 30
    open var minimumSize: Float = 0.2
    open var minimumConfidence: Float = 0
    open var maximumObservations: Int = 1
    open var results: [VNRectangleObservation]? { nil }
}
// 7.3 A: the view-once room check runs the converted phone detector through Vision.
public enum VNImageCropAndScaleOption: UInt {
    case centerCrop
    case scaleFit
    case scaleFill
    case scaleFitRotate90CCW
    case scaleFillRotate90CCW
}
open class VNCoreMLModel: NSObject {
    public init(for model: MLModel) throws {}
    open var inputImageFeatureName: String?
    open var featureProvider: AnyObject?
}
open class VNCoreMLRequest: VNImageBasedRequest {
    public init(model: VNCoreMLModel) {}
    public init(model: VNCoreMLModel, completionHandler: ((VNRequest, Error?) -> Void)?) {}
    open var imageCropAndScaleOption: VNImageCropAndScaleOption = .centerCrop
    open var model: VNCoreMLModel { VNCoreMLModel.self as! VNCoreMLModel } // swiftlint:disable:this force_cast
    open var results: [VNObservation]? { nil }
}
open class VNCoreMLFeatureValueObservation: VNObservation {
    open var featureValue: MLFeatureValue { MLFeatureValue() }
    open var featureName: String { "" }
}

public typealias VNImageOption = String
open class VNImageRequestHandler: NSObject {
    public init(cvPixelBuffer pixelBuffer: CVPixelBuffer, orientation: CGImagePropertyOrientation, options: [VNImageOption: Any] = [:]) {}
    public init(cvPixelBuffer pixelBuffer: CVPixelBuffer, options: [VNImageOption: Any] = [:]) {}
    open func perform(_ requests: [VNRequest]) throws {}
}
// Day 4 (D7, ID auto-capture): reading the text inside the card.
public enum VNRequestTextRecognitionLevel: Int { case accurate = 0, fast = 1 }
open class VNRecognizedText: NSObject {
    open var string: String { "" }
    open var confidence: Float { 0 }
}
open class VNRecognizedTextObservation: VNRectangleObservation {
    open func topCandidates(_ maxCandidateCount: Int) -> [VNRecognizedText] { [] }
}
open class VNRecognizeTextRequest: VNImageBasedRequest {
    open var recognitionLevel: VNRequestTextRecognitionLevel = .accurate
    open var usesLanguageCorrection: Bool = true
    open var minimumTextHeight: Float = 0
    open var results: [VNRecognizedTextObservation]? { nil }
}
