import CoreGraphics
import CoreVideo
import Foundation

/**
 * 7.3 A — the rules the view-once viewer applies to every analysis frame, and nothing else: no camera, no model, no
 * views, so every number and every message is tested (HeyTests/CoreTests). `ViewOnce.swift` runs them.
 *
 * Three checks per frame, **cheapest first, stopping at the first failure**:
 *  1. darkness — the mean luma of the frame. No model at all: `FrameLuma.mean` reads the pixel buffer and the viewer
 *     bails out before inference, so a dark room costs a few microseconds, not a forward pass.
 *  2. face ≥ 80 % visible — from the detector's face box: found, at most 20 % of its area clipped by an edge, and at
 *     least 18 % of the frame's height tall (a face across the room is not "showing your face").
 *  3. camera / phone pointed at the screen — the detector's phone box.
 *
 * Darkness and the face need **2 consecutive** bad frames, so a passing shadow or a blink of a missed detection never
 * destroys a photo. A camera closes on the **first** frame: by the time a second one arrives the photo is already on
 * someone else's sensor.
 */

/// Which check closed the viewer.
enum ViewOnceCheck: String, Equatable, CaseIterable {
    case darkness
    case face
    case camera
    /// Not one of the three rules: the room check itself stopped working while the photo was on screen, so the
    /// camera rule could no longer run. The photo closes, and nobody is accused of anything.
    case detector
}

/// Why the viewer closed: the check that failed, with the words the person sees.
struct ViewOnceFailure: Equatable {
    let check: ViewOnceCheck

    /// Shown to the viewer (as a toast on the chat they are dropped back into).
    var message: String {
        switch check {
        case .darkness: return "Move somewhere brighter to view this"
        case .face: return "Show your face to view this"
        case .camera: return "Camera detected. The photo was destroyed and the sender was told."
        case .detector: return "Hey can't check the room any more. The photo was closed."
        }
    }

    /// What the sender is told (`POST /api/messages/{id}/flag` `reason`), or nil when they are told nothing. 7.3 A:
    /// darkness and a hidden face are the viewer's own business — the photo is destroyed, nobody is accused.
    var flag: ViewOnceFlag? { check == .camera ? .camera : nil }
}

/// One analysis frame as the checks see it.
struct ViewOnceFrame {
    /// Mean luma, 0…1 (`FrameLuma.mean`).
    var meanLuma: Double
    /// What the detector saw, or nil when it did not run on this frame — no model in this build, or the frame could
    /// not be read. The face and camera checks then cannot run at all (they never pass or fail silently).
    var detection: Detection?
    /// The coordinate space `detection.faceBox` is in; the detector's boxes are fractions of the frame, so 1 × 1.
    var frameSize: CGSize = CGSize(width: 1, height: 1)

    struct Detection: Equatable {
        /// The face the detector found, or nil when it found none.
        var faceBox: CGRect?
        /// A phone / camera is pointed at the screen.
        var cameraSeen: Bool
    }
}

/// The thresholds, and the two decisions that need nothing but a number.
enum ViewOnceLimits {
    /// `DARK_LUMA`: below this mean luma the room is too dark to open a view-once photo.
    static let darkLuma = 55.0 / 255.0
    /// A face box must be at least this much of the frame's height.
    static let minFaceHeight: CGFloat = 0.18
    /// At most this much of a face box's area may be clipped by the frame's edges (so ≥ 80 % visible).
    static let maxFaceClipped: CGFloat = 0.20
    /// Frames the detector sees, square (the frame is stretched to it, as on Android).
    static let analysisSize = 320
    /// Analysis rate; one frame in flight, later frames are dropped while one is being checked.
    static let analysisFps = 10.0
    /// The shortest gap between two analysed frames.
    static var analysisInterval: Double { 1.0 / analysisFps }
    /// Consecutive bad frames before darkness or a hidden face closes the viewer (a camera needs one).
    static let badFramesToClose = 2

    /// Check 1. Too dark to show the photo? Sub-millisecond, and no model ran to decide it.
    static func isTooDark(meanLuma: Double) -> Bool { meanLuma < darkLuma }

    /**
     * Vision reports a face as a fraction of the image with the origin at the BOTTOM left (`VNFaceObservation`);
     * every rule here works top-left, like the camera frame. nil stays nil. Flipping twice is the identity.
     */
    static func topLeftBox(visionBox b: CGRect) -> CGRect {
        CGRect(x: b.minX, y: 1 - b.minY - b.height, width: b.width, height: b.height)
    }

    /// The biggest of the faces Vision found — the one looking at the screen; the others are people behind them.
    static func largest(_ boxes: [CGRect]) -> CGRect? {
        boxes.max { $0.width * $0.height < $1.width * $1.height }
    }

    /// What the room check feeds to `faceIsVisible`: the biggest face Vision found, in top-left coordinates. nil when
    /// Vision found none.
    static func faceBox(visionBoxes: [CGRect]) -> CGRect? {
        largest(visionBoxes).map { topLeftBox(visionBox: $0) }
    }

    /// Check 2. Is enough of the viewer's face in the frame, and near enough? `box` and `frame` share a coordinate
    /// space; nil (no face found) is never "visible".
    static func faceIsVisible(box: CGRect?, frame: CGSize) -> Bool {
        guard let box, box.width > 0, box.height > 0, frame.width > 0, frame.height > 0 else { return false }
        guard box.height >= minFaceHeight * frame.height else { return false } // too far away
        let whole = CGRect(origin: .zero, size: frame)
        let inside = box.intersection(whole)
        guard !inside.isNull, inside.width > 0, inside.height > 0 else { return false }
        let clipped = 1 - (inside.width * inside.height) / (box.width * box.height)
        return clipped <= maxFaceClipped + 1e-9
    }
}

/**
 * 7.3 A — whether a view-once photo may be opened on THIS phone, decided BEFORE the photo is fetched.
 *
 * The protection belongs to the sender, so the recipient has no switch for it: there is no "room check" preference
 * any more, and no "open it anyway". One door is left, and it costs something — if the camera PERMISSION is denied
 * no rule can run at all, so the photo opens once and the SENDER is told it was opened without the room check.
 * Everything else refuses, and leaves the photo UNOPENED so it can still be opened on a phone that can check.
 */
enum ViewOnceGate: Equatable {
    /// Every rule can run: open the photo and watch every frame.
    case checked
    /// The camera permission is denied. Opens once, and the sender is told (`ViewOnceFlag.unchecked`).
    case uncheckedCameraDenied
    /// No phone-detection model on this phone: the camera rule cannot run, so the photo does not open here.
    case refusedNoDetector
    /// The camera is missing or broken (not a permission): the photo does not open here either.
    case refusedNoCamera

    /// The photo may be shown at all.
    var opens: Bool { self == .checked || self == .uncheckedCameraDenied }

    /// The sender is told about this opening.
    var tellsSender: Bool { self == .uncheckedCameraDenied }

    /// What the sender is told, or nil. A refusal says nothing to anyone: nothing was shown.
    var flag: ViewOnceFlag? { tellsSender ? .unchecked : nil }

    /// The message is marked opened. A refusal must NOT, or the photo would be burnt by a phone that never showed it.
    var marksOpened: Bool { opens }

    /// Heading on the refusal / warning screen.
    var title: String {
        switch self {
        case .checked: return ""
        case .uncheckedCameraDenied: return "Camera access is off"
        case .refusedNoDetector: return "Can't check this room"
        case .refusedNoCamera: return "Camera needed"
        }
    }

    /// Said to the viewer BEFORE the photo opens — never after.
    var message: String {
        switch self {
        case .checked:
            return ""
        case .uncheckedCameraDenied:
            return "Without the camera, Hey can't check the light, your face or whether another camera is pointed at "
                + "the screen. You can still open this photo once, but the sender will be told it was opened without "
                + "the room check."
        case .refusedNoDetector:
            return "This phone can't run the check that looks for another camera pointed at the screen, so Hey won't "
                + "show the photo here. It hasn't been opened. Open it on a phone that can check."
        case .refusedNoCamera:
            return "A view-once photo only opens while the front camera can check the room. This phone's camera "
                + "isn't available, so the photo hasn't been opened. Try another phone."
        }
    }
}

enum ViewOnceAccess {
    /// `cameraDenied`: the permission was refused. `cameraBroken`: no camera, or it failed to start.
    /// `detectorReady`: the phone-detection model is loaded, so the camera rule can run.
    static func gate(cameraDenied: Bool, cameraBroken: Bool, detectorReady: Bool) -> ViewOnceGate {
        // A denied permission comes first: no rule can run either way, and this is the one case the owner's rules
        // let through — at the price of telling the sender.
        if cameraDenied { return .uncheckedCameraDenied }
        if cameraBroken { return .refusedNoCamera }
        if !detectorReady { return .refusedNoDetector }
        return .checked
    }
}

/// Runs the three checks over a run of frames and counts the consecutive bad ones. A value type: no locks, no camera,
/// no views — `ViewOnceRoomCheck` owns one and feeds it from the frame queue.
struct ViewOnceWatch {
    /// Consecutive frames that were too dark.
    private(set) var badDarkFrames = 0
    /// Consecutive frames without enough of a face.
    private(set) var badFaceFrames = 0
    /// Frames that passed every check that could run.
    private(set) var passedFrames = 0
    /// A frame has passed every check: the photo may be drawn.
    var passing: Bool { passedFrames > 0 }

    /**
     * Checks one frame. Returns the failure that must close the viewer (destroy the photo and leave), or nil.
     *
     * Cheapest first, stopping at the first failure: a dark frame is never put through the model, so it says nothing
     * about the face or a camera and leaves those counts where they were.
     */
    mutating func frame(_ f: ViewOnceFrame) -> ViewOnceFailure? {
        // 1. darkness — no model
        if ViewOnceLimits.isTooDark(meanLuma: f.meanLuma) {
            badDarkFrames += 1
            return badDarkFrames >= ViewOnceLimits.badFramesToClose ? ViewOnceFailure(check: .darkness) : nil
        }
        badDarkFrames = 0

        // The detector could not be run on this frame (it was unreadable). That decides NOTHING: it is not a
        // failure, and — this matters — it is not a pass either, so a run of frames the rules cannot read never
        // puts the photo on screen.
        guard let d = f.detection else { return nil }

        // 2. the face, from the box the detector already gave us (no second model)
        if !ViewOnceLimits.faceIsVisible(box: d.faceBox, frame: f.frameSize) {
            badFaceFrames += 1
            return badFaceFrames >= ViewOnceLimits.badFramesToClose ? ViewOnceFailure(check: .face) : nil
        }
        badFaceFrames = 0

        // 3. a camera pointed at the screen — closes on this one frame, no debounce
        if d.cameraSeen { return ViewOnceFailure(check: .camera) }

        passedFrames += 1
        return nil
    }

    /// The room check stopped working while the photo was on screen (the model unloaded): the camera rule cannot run
    /// any more, so the photo closes at once. No debounce — the protection is simply gone.
    mutating func detectorLost() -> ViewOnceFailure {
        passedFrames = 0
        return ViewOnceFailure(check: .detector)
    }
}

/// The mean luma of a camera frame, straight from the pixel buffer — the cheapest check there is, and the reason the
/// viewer can run the darkness rule without the model.
enum FrameLuma {
    /// Every `stride`-th pixel of every `stride`-th row is read: a 640 × 480 frame costs ~19 000 byte reads.
    static let stride = 4

    /**
     * 0…1, or nil when the frame can't be read.
     *
     * A bi-planar 4:2:0 buffer (the camera's native format) has luma ready-made in plane 0 and is read directly, as
     * the contract says. 32BGRA (what Hey's frame output is configured for, because the phone detector needs BGRA)
     * has no Y plane, so luma is computed from the colour bytes with the same Rec. 601 weights the Y plane holds —
     * still no model, still sub-millisecond.
     */
    static func mean(_ pb: CVPixelBuffer) -> Double? {
        let format = CVPixelBufferGetPixelFormatType(pb)
        CVPixelBufferLockBaseAddress(pb, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
        switch format {
        case kCVPixelFormatType_420YpCbCr8BiPlanarFullRange, kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange:
            return meanOfYPlane(pb, videoRange: format == kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange)
        case kCVPixelFormatType_32BGRA:
            return meanOfBGRA(pb)
        default:
            return nil
        }
    }

    /// Plane 0 of a bi-planar buffer IS the luma plane: one byte a pixel, nothing to compute.
    private static func meanOfYPlane(_ pb: CVPixelBuffer, videoRange: Bool) -> Double? {
        guard CVPixelBufferGetPlaneCount(pb) > 0, let base = CVPixelBufferGetBaseAddressOfPlane(pb, 0) else { return nil }
        let width = CVPixelBufferGetWidthOfPlane(pb, 0)
        let height = CVPixelBufferGetHeightOfPlane(pb, 0)
        let rowBytes = CVPixelBufferGetBytesPerRowOfPlane(pb, 0)
        guard width > 0, height > 0, rowBytes >= width else { return nil }
        let bytes = base.assumingMemoryBound(to: UInt8.self)
        var total = 0
        var count = 0
        var y = 0
        while y < height {
            let row = bytes + y * rowBytes
            var x = 0
            while x < width {
                total += Int(row[x])
                count += 1
                x += stride
            }
            y += stride
        }
        guard count > 0 else { return nil }
        let raw = Double(total) / Double(count)
        // Video range puts black at 16 and white at 235; full range uses the whole byte.
        return videoRange ? min(1, max(0, (raw - 16) / 219)) : raw / 255
    }

    /// BGRA: Rec. 601 luma (the same weights the Y plane carries) from every sampled pixel.
    private static func meanOfBGRA(_ pb: CVPixelBuffer) -> Double? {
        guard let base = CVPixelBufferGetBaseAddress(pb) else { return nil }
        let width = CVPixelBufferGetWidth(pb)
        let height = CVPixelBufferGetHeight(pb)
        let rowBytes = CVPixelBufferGetBytesPerRow(pb)
        guard width > 0, height > 0, rowBytes >= width * 4 else { return nil }
        let bytes = base.assumingMemoryBound(to: UInt8.self)
        // 0.114 B + 0.587 G + 0.299 R, in 1/1024ths so the loop stays in integers.
        var total = 0
        var count = 0
        var y = 0
        while y < height {
            let row = bytes + y * rowBytes
            var x = 0
            while x < width {
                let o = x * 4
                total += 117 * Int(row[o]) + 601 * Int(row[o + 1]) + 306 * Int(row[o + 2])
                count += 1
                x += stride
            }
            y += stride
        }
        guard count > 0 else { return nil }
        return Double(total) / Double(count) / 1024 / 255
    }
}
