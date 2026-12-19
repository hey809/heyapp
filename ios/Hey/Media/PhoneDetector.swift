import CoreGraphics
import CoreML
import CoreVideo
import Foundation
import Vision

/**
 * 7.3 A — the two model-backed rules of the view-once room check, both on frameworks built into iOS. **No Swift
 * package is downloaded for this, at build time or ever**: ONNX Runtime was removed from `project.yml` in 6.0.3
 * because Xcode could not fetch it on the owner's Mac, and nothing here brings that back.
 *
 *  - **face ≥ 80 % visible** → `VNDetectFaceRectanglesRequest`, Apple's own face detector (the same framework the
 *    6.0 verification face scan already uses). It needs no model file, so this rule works on every iPhone.
 *  - **another camera pointed at the screen** → the trained YOLOv8n from `Resources/PhoneDetector.mlpackage`
 *    (classes 0 = phone, 1 = face) through `VNCoreMLRequest`. Xcode compiles the package into
 *    `PhoneDetector.mlmodelc` inside the app, so the weights ship with the binary.
 *    That package was converted from `Resources/phone_detector.onnx` — the same file Android and the web load —
 *    with the scripts in `tools/coreml/`; `tools/coreml/verify_on_mac.py` re-checks the two agree on a real device.
 *
 * Both requests run on ONE `VNImageRequestHandler` over the same frame: one pass over the pixels, two rules.
 * `imageCropAndScaleOption = .scaleFill` reproduces the ONNX path's STRETCH to 320 × 320 (no letterbox), so the
 * boxes are fractions of the whole frame exactly as before.
 *
 * `shared` is nil only if the compiled model is missing from the bundle. The viewer then REFUSES to open the photo
 * (`ViewOnceGate.refusedNoDetector`) rather than opening it with the camera rule silently absent.
 */
final class PhoneDetector: @unchecked Sendable {
    static let size = 320
    static let phoneThreshold: Float = 0.45
    static let faceThreshold: Float = 0.40
    /// The classes the model was trained on, in output-row order after the four box rows.
    static let phoneClass = 0
    static let faceClass = 1

    /// One frame's verdict.
    struct Result {
        /// Highest "phone" confidence in the frame.
        let phone: Float
        /**
         * Where the viewer's face is, as fractions of the frame (0…1, top-left origin), or nil when Vision found
         * none. From `VNDetectFaceRectanglesRequest`, not from the YOLO's own face class: Apple's detector is better
         * at this and needs no model file. A box may run past 0 or 1 — that is exactly what the "at most 20 %
         * clipped" rule measures. `ViewOnceLimits.faceIsVisible` reads it.
         */
        let faceBox: CGRect?

        var phoneSeen: Bool { phone >= PhoneDetector.phoneThreshold }
        var faceSeen: Bool { faceBox != nil }
    }

    private static let lock = NSLock()
    private static var instance: PhoneDetector?
    private static var failed = false

    /// The model, compiled and loaded once (first call takes a moment: call off the main thread). Nil if the
    /// compiled model isn't in the bundle — never a silent pass.
    static var shared: PhoneDetector? {
        lock.lock()
        defer { lock.unlock() }
        if let instance { return instance }
        if failed { return nil }
        if let d = PhoneDetector() { instance = d; return d }
        failed = true
        return nil
    }

    /// True once the model has loaded, without blocking: the viewer asks before it opens anything.
    static func prepare(_ done: @escaping (Bool) -> Void) {
        DispatchQueue.global(qos: .userInitiated).async {
            let ok = shared != nil
            DispatchQueue.main.async { done(ok) }
        }
    }

    private let runLock = NSLock()
    private let phoneRequest: VNCoreMLRequest
    private let faceRequest = VNDetectFaceRectanglesRequest()

    private init?() {
        // Xcode compiles Resources/PhoneDetector.mlpackage to PhoneDetector.mlmodelc in the bundle.
        guard let url = Bundle.main.url(forResource: "PhoneDetector", withExtension: "mlmodelc") else { return nil }
        do {
            let config = MLModelConfiguration()
            config.computeUnits = .all // Neural Engine when there is one, else GPU, else CPU
            let model = try MLModel(contentsOf: url, configuration: config)
            let vn = try VNCoreMLModel(for: model)
            phoneRequest = VNCoreMLRequest(model: vn)
            // STRETCH the frame to the model's 320 × 320, exactly as the ONNX path did (no letterbox), so a box's
            // fractions are the whole frame's fractions.
            phoneRequest.imageCropAndScaleOption = .scaleFill
        } catch {
            return nil
        }
    }

    /**
     * Runs both rules on one upright camera frame. Nil if the frame can't be read at all. Call from a background
     * queue — `RoomCheck` calls it from the camera's frame queue, one frame at a time.
     */
    func detect(_ pixelBuffer: CVPixelBuffer) -> Result? {
        runLock.lock()
        defer { runLock.unlock() }
        // The frames arrive upright (CameraSession rotates the connection) and unmirrored, so .up is right.
        let handler = VNImageRequestHandler(cvPixelBuffer: pixelBuffer, orientation: .up, options: [:])
        do {
            try handler.perform([faceRequest, phoneRequest])
        } catch {
            return nil
        }
        let faces = faceRequest.results?.map(\.boundingBox) ?? []  // already [VNFaceObservation]?; the cast did nothing
        return Result(phone: highestPhoneScore(), faceBox: ViewOnceLimits.faceBox(visionBoxes: faces))
    }

    /**
     * The YOLO head, as `VNCoreMLRequest` hands it over: one `output0` of shape [1, 4 + classes, boxes] — rows 0…3
     * are cx, cy, w, h in the model's 320 px space, row 4 is "phone", row 5 is "face". Only the phone row is read:
     * the face comes from Vision.
     */
    private func highestPhoneScore() -> Float {
        guard let obs = phoneRequest.results?.first as? VNCoreMLFeatureValueObservation,
              let array = obs.featureValue.multiArrayValue,
              array.shape.count == 3 else { return 0 }
        let classes = array.shape[1].intValue
        let boxes = array.shape[2].intValue
        guard classes >= 4 + Self.faceClass + 1, boxes > 0 else { return 0 }
        let row = 4 + Self.phoneClass
        var best: Float = 0
        // The converted model's output is float32 (tools/coreml/2-torch-to-coreml.py asks for it), but read defensively:
        // an older or re-converted package could be float16 or double.
        switch array.dataType {
        case .float32:
            array.withUnsafeBufferPointer(ofType: Float.self) { buf in
                let base = row * boxes
                guard base + boxes <= buf.count else { return }
                for b in 0..<boxes where buf[base + b] > best { best = buf[base + b] }
            }
        case .double:
            array.withUnsafeBufferPointer(ofType: Double.self) { buf in
                let base = row * boxes
                guard base + boxes <= buf.count else { return }
                for b in 0..<boxes where Float(buf[base + b]) > best { best = Float(buf[base + b]) }
            }
        default:
            // float16 and anything else: the subscript path converts for us (slower, but never wrong).
            for b in 0..<boxes {
                let v = array[[0, NSNumber(value: row), NSNumber(value: b)]].floatValue
                if v > best { best = v }
            }
        }
        return best
    }
}
