import AVFoundation
import CoreImage
import ImageIO
import UIKit
import Vision

// Camera-frame analysis for identity verification (6.0, prod/VERIFY-CONTRACT.md). Everything here only *guides* the
// person (face in the oval, card in the frame, sharp enough) and picks which frames to send; the checks themselves —
// liveness, face match, reading the ID — run on the server. Frames are kept in memory only, never written to disk.

/// Seconds since boot (monotonic), the clock every sample is stamped with.
@inline(__always) func verifyClock() -> TimeInterval { ProcessInfo.processInfo.systemUptime }

// MARK: - JPEG helpers

enum VerifyImages {
    /// Face frames: longest side ≤ 720 px, each ≤ 600 KB (contract).
    static let faceMaxPixel: CGFloat = 720
    static let faceMaxBytes = 600 * 1024
    /// ID photos: longest side ≤ 2000 px, ≤ 3 MB (contract).
    static let idMaxPixel: CGFloat = 2000
    static let idMaxBytes = 3 * 1024 * 1024

    private static let context = CIContext(options: [.cacheIntermediates: false])

    /// An upright camera frame → JPEG (no metadata), scaled to `maxPixel`, re-encoded smaller until ≤ `maxBytes`.
    static func jpeg(_ pb: CVPixelBuffer, maxPixel: CGFloat = faceMaxPixel, maxBytes: Int = faceMaxBytes) -> Data? {
        var image = CIImage(cvPixelBuffer: pb)
        let longest = max(image.extent.width, image.extent.height)
        if longest > maxPixel {
            let s = maxPixel / longest
            image = image.transformed(by: CGAffineTransform(scaleX: s, y: s))
        }
        guard let space = CGColorSpace(name: CGColorSpace.sRGB) else { return nil }
        for quality in [0.8, 0.65, 0.5, 0.35] {
            let key = CIImageRepresentationOption(rawValue: kCGImageDestinationLossyCompressionQuality as String)
            guard let data = context.jpegRepresentation(of: image, colorSpace: space, options: [key: quality]) else { return nil }
            if data.count <= maxBytes { return data }
        }
        return nil
    }

    /// Extra room around the on-screen card frame kept in the crop (each side, as a share of the frame's size).
    static let idCropMargin: CGFloat = 0.06

    /**
     * A captured still (HEIC/JPEG from AVCapturePhotoOutput, full sensor resolution) → the card only: decoded upright
     * (the EXIF orientation is applied to the pixels first), cropped to `frame` + 6 % margin, THEN scaled to ≤ 2000 px
     * and encoded ≤ 3 MB without metadata — so the crop keeps the sensor's full detail. `frame` is the on-screen card
     * frame in the upright picture's own coordinates (0…1, origin top-left). The ID camera's preview shows the whole
     * camera frame (aspect-fit in a box of the frame's proportions), so that is the overlay rectangle divided by the
     * box size; if the still's proportions differ from the preview's (they don't with the `.photo` preset: both 4:3),
     * the picture is treated as centred on the same view and the difference is corrected here.
     */
    static func idJpeg(_ photo: Data, cropTo frame: CGRect, previewAspect: CGFloat = 3.0 / 4.0) -> Data? {
        guard let upright = ImageTools.downsample(photo, maxPixel: 12_000), let cg = upright.cgImage else { return nil }
        let w = CGFloat(cg.width), h = CGFloat(cg.height)
        guard w > 0, h > 0 else { return nil }
        // the part of the still that the preview box showed (all of it when the proportions match)
        var view = CGRect(x: 0, y: 0, width: w, height: h)
        let aspect = w / h
        if abs(aspect - previewAspect) > 0.01 {
            if aspect > previewAspect { let vw = h * previewAspect; view = CGRect(x: (w - vw) / 2, y: 0, width: vw, height: h) }
            else { let vh = w / previewAspect; view = CGRect(x: 0, y: (h - vh) / 2, width: w, height: vh) }
        }
        let card = CGRect(x: view.minX + frame.minX * view.width, y: view.minY + frame.minY * view.height,
                          width: frame.width * view.width, height: frame.height * view.height)
        let crop = card.insetBy(dx: -card.width * idCropMargin, dy: -card.height * idCropMargin)
            .intersection(CGRect(x: 0, y: 0, width: w, height: h)).integral
        guard crop.width >= 16, crop.height >= 16, let cut = cg.cropping(to: crop) else { return nil }
        let image = UIImage(cgImage: cut)
        for maxPixel in [idMaxPixel, 1600] {
            for quality: CGFloat in [0.88, 0.78, 0.65, 0.5] {
                guard let data = ImageTools.jpeg(from: image, maxPixel: maxPixel, quality: quality) else { return nil }
                if data.count <= idMaxBytes { return data }
            }
        }
        return nil
    }

    /// A photo picked from the library → upright JPEG ≤ 2000 px and ≤ 3 MB, metadata dropped, NOT cropped.
    static func idJpeg(_ photo: Data) -> Data? {
        guard let image = ImageTools.downsample(photo, maxPixel: idMaxPixel) else { return nil }
        for quality: CGFloat in [0.88, 0.78, 0.65, 0.5] {
            guard let data = image.jpegData(compressionQuality: quality) else { return nil }
            if data.count <= idMaxBytes { return data }
        }
        return nil
    }

    /// Average brightness 0…1 of a BGRA frame (every 16th pixel).
    static func meanLuma(_ pb: CVPixelBuffer) -> Double {
        guard CVPixelBufferGetPixelFormatType(pb) == kCVPixelFormatType_32BGRA else { return 0.5 }
        CVPixelBufferLockBaseAddress(pb, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(pb) else { return 0.5 }
        let w = CVPixelBufferGetWidth(pb), h = CVPixelBufferGetHeight(pb), bpr = CVPixelBufferGetBytesPerRow(pb)
        let p = base.assumingMemoryBound(to: UInt8.self)
        var sum = 0.0
        var n = 0
        var y = 0
        while y < h {
            var x = 0
            let row = p + y * bpr
            while x < w {
                let px = row + x * 4
                sum += 0.114 * Double(px[0]) + 0.587 * Double(px[1]) + 0.299 * Double(px[2])
                n += 1
                x += 16
            }
            y += 16
        }
        return n == 0 ? 0.5 : sum / Double(n) / 255
    }

    /**
     * Sharpness of a region of a BGRA frame: the variance of a 4-neighbour Laplacian over a grey grid of at most
     * 220 × 140 points (each the mean of a 2 × 2 block). Blur lowers it sharply; the number only makes sense compared
     * with other frames of the same scene, which is how the ID camera uses it. `box`: Vision coordinates (0…1,
     * origin bottom-left).
     */
    static func sharpness(_ pb: CVPixelBuffer, in box: CGRect) -> Double {
        guard CVPixelBufferGetPixelFormatType(pb) == kCVPixelFormatType_32BGRA else { return 0 }
        CVPixelBufferLockBaseAddress(pb, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(pb) else { return 0 }
        let w = CVPixelBufferGetWidth(pb), h = CVPixelBufferGetHeight(pb), bpr = CVPixelBufferGetBytesPerRow(pb)
        let p = base.assumingMemoryBound(to: UInt8.self)
        let r = box.intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
        guard !r.isNull, r.width > 0.05, r.height > 0.05 else { return 0 }
        let x0 = Int(r.minX * CGFloat(w)), x1 = Int(r.maxX * CGFloat(w)) - 2
        let y0 = Int((1 - r.maxY) * CGFloat(h)), y1 = Int((1 - r.minY) * CGFloat(h)) - 2
        guard x1 > x0 + 8, y1 > y0 + 8 else { return 0 }
        let gw = min(220, (x1 - x0) / 2), gh = min(140, (y1 - y0) / 2)
        guard gw >= 8, gh >= 8 else { return 0 }
        var grey = [Double](repeating: 0, count: gw * gh)
        func lum(_ x: Int, _ y: Int) -> Double {
            let px = p + y * bpr + x * 4
            return 0.114 * Double(px[0]) + 0.587 * Double(px[1]) + 0.299 * Double(px[2])
        }
        for j in 0..<gh {
            let y = y0 + j * (y1 - y0) / gh
            for i in 0..<gw {
                let x = x0 + i * (x1 - x0) / gw
                grey[j * gw + i] = (lum(x, y) + lum(x + 1, y) + lum(x, y + 1) + lum(x + 1, y + 1)) / 4
            }
        }
        var sum = 0.0, sumSq = 0.0
        var n = 0
        for j in 1..<(gh - 1) {
            for i in 1..<(gw - 1) {
                let c = grey[j * gw + i]
                let l = grey[j * gw + i - 1] + grey[j * gw + i + 1] + grey[(j - 1) * gw + i] + grey[(j + 1) * gw + i] - 4 * c
                sum += l
                sumSq += l * l
                n += 1
            }
        }
        guard n > 0 else { return 0 }
        let mean = sum / Double(n)
        return sumSq / Double(n) - mean * mean
    }
}

// MARK: - face

enum VerifyPose {
    /// Pose frames for `/api/verify/face/pose`: longest side ≤ 320 px, ≤ 60 KB.
    static let maxPixel: CGFloat = 320
    static let maxBytes = 60 * 1024
}

/**
 * Front-camera frames for the face check. 6.0.1: the SERVER decides every step (`/api/verify/face/pose`); this only
 * (a) hands out the newest frame on request as two JPEGs made from the same pixel buffer — a small one (≤ 320 px) to
 * ask the server about and the full one (≤ 720 px) to keep if the server says `ok` — and (b) gives a light Vision
 * hint ("Bring your face into the oval") for the moment before the check starts. Frames are upright and unmirrored
 * in their pixels (portrait, non-mirrored capture connection); no EXIF is written.
 */
final class FaceAnalyzer: @unchecked Sendable {
    /// What Vision saw (before the check starts only).
    struct Sample {
        var at: TimeInterval
        var faces: Int
        /// The biggest face, Vision coordinates (0…1, origin bottom-left, not mirrored).
        var box: CGRect?
        /// Brightness 0…1.
        var luma: Double
    }

    /// One camera instant, twice: `small` to send to /pose, `full` to keep when the server accepts it.
    struct Grab {
        var at: TimeInterval
        var small: Data
        var full: Data
    }

    private let lock = NSLock()
    private var _latest: Sample?
    private var lastRun: TimeInterval = 0
    private var busy = false
    private var hints = true
    private var waiter: CheckedContinuation<Grab?, Never>?
    private var ticket = 0

    /// The most recent Vision look (nil until the first frame).
    var latest: Sample? { lock.lock(); defer { lock.unlock() }; return _latest }

    func attach(_ camera: CameraSession) {
        camera.onFrame = { [weak self] pb in self?.frame(pb) }
    }

    /// Vision hints on (before the check) / off (during it: the server guides, the CPU goes to encoding).
    func setHints(_ on: Bool) { lock.lock(); hints = on; lock.unlock() }

    /// The next camera frame as a `Grab` (nil if none arrives within `timeout` or encoding fails). One at a time.
    func grab(timeout: TimeInterval = 1.5) async -> Grab? {
        let result: Grab? = await withCheckedContinuation { (c: CheckedContinuation<Grab?, Never>) in
            lock.lock()
            let old = waiter
            waiter = c
            ticket += 1
            let mine = ticket
            lock.unlock()
            old?.resume(returning: nil)
            DispatchQueue.global().asyncAfter(deadline: .now() + timeout) { [weak self] in self?.expire(mine) }
        }
        return result
    }

    private func expire(_ mine: Int) {
        lock.lock()
        guard ticket == mine, let w = waiter else { lock.unlock(); return } // a newer request owns the slot
        waiter = nil
        lock.unlock()
        w.resume(returning: nil)
    }

    /// Drops everything (the flow ends).
    func clear() {
        lock.lock()
        let w = waiter
        waiter = nil
        _latest = nil
        hints = true
        lock.unlock()
        w?.resume(returning: nil)
    }

    private func frame(_ pb: CVPixelBuffer) {
        let now = verifyClock()
        lock.lock()
        let w = waiter
        waiter = nil
        let look = hints && now - lastRun >= 0.2 && !busy
        if look { lastRun = now; busy = true }
        lock.unlock()

        if let w {
            if let small = VerifyImages.jpeg(pb, maxPixel: VerifyPose.maxPixel, maxBytes: VerifyPose.maxBytes),
               let full = VerifyImages.jpeg(pb) {
                w.resume(returning: Grab(at: now, small: small, full: full))
            } else {
                w.resume(returning: nil)
            }
        }
        guard look else { return }
        defer { lock.lock(); busy = false; lock.unlock() }
        let rects = VNDetectFaceRectanglesRequest()
        let handler = VNImageRequestHandler(cvPixelBuffer: pb, orientation: .up, options: [:])
        try? handler.perform([rects])
        let faces = (rects.results ?? []).filter { $0.confidence >= 0.5 && $0.boundingBox.width >= 0.1 }
        let main = faces.max { $0.boundingBox.width < $1.boundingBox.width }
        let sample = Sample(at: now, faces: faces.count, box: main?.boundingBox, luma: VerifyImages.meanLuma(pb))
        lock.lock(); _latest = sample; lock.unlock()
    }
}

/// What to tell the person about the live picture before the check starts, or nil when the face sits well.
func faceHint(_ s: FaceAnalyzer.Sample?) -> String? {
    guard let s else { return "Starting the camera…" }
    if s.luma < 0.16 { return "More light needed" }
    if s.faces == 0 { return "Bring your face into the oval" }
    if s.faces > 1 { return "Only one face please" }
    guard let b = s.box else { return "Bring your face into the oval" }
    if b.width < 0.3 { return "Move closer" }
    if b.width > 0.82 { return "Move back a little" }
    // The oval's centre is at 45 % from the top of the frame (y up in Vision → 0.55).
    if abs(b.midX - 0.5) > 0.16 || abs(b.midY - 0.55) > 0.18 { return "Centre your face in the oval" }
    return nil
}

/// The on-screen prompt for a server challenge step.
func faceStepPrompt(_ step: String) -> String {
    switch step {
    case "front": return "Look straight at the camera"
    case "turn_left": return "Turn your head left"
    case "turn_right": return "Turn your head right"
    case "nod": return "Nod your head"
    case "blink": return "Blink"
    default: return step.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

/// SF Symbol for a challenge step.
func faceStepIcon(_ step: String) -> String {
    switch step {
    case "turn_left": return "arrow.left"
    case "turn_right": return "arrow.right"
    case "nod": return "arrow.up.arrow.down"
    case "blink": return "eye"
    default: return "face.smiling"
    }
}

// MARK: - ID card

/**
 * Watches back-camera frames for the ID check (about 6 a second): the document's outline (Vision rectangle
 * detection, card-like proportions) and how sharp the picture is inside the on-screen card frame.
 */
final class CardDetector: @unchecked Sendable {
    struct Reading {
        var at: TimeInterval
        /// Corners top-left, top-right, bottom-right, bottom-left; 0…1 with the origin at the TOP left (view-like).
        var quad: [CGPoint]?
        /// Bounding box of `quad` in the same coordinates.
        var box: CGRect?
        /// `VerifyImages.sharpness` inside the on-screen card frame only (`region`).
        var sharpness: Double
        var luma: Double
    }

    private let lock = NSLock()
    private var _latest: Reading?
    private var lastRun: TimeInterval = 0
    private var busy = false

    private var _region = CGRect(x: 0.07, y: 0.3, width: 0.86, height: 0.4)

    var latest: Reading? { lock.lock(); defer { lock.unlock() }; return _latest }

    /// The on-screen card frame in frame coordinates (0…1, origin top-left): sharpness is measured inside it only.
    var region: CGRect {
        get { lock.lock(); defer { lock.unlock() }; return _region }
        set { lock.lock(); _region = newValue; _latest = nil; lock.unlock() }
    }

    func attach(_ camera: CameraSession) {
        camera.onFrame = { [weak self] pb in self?.analyse(pb) }
    }

    func clear() { lock.lock(); _latest = nil; lock.unlock() }

    private func analyse(_ pb: CVPixelBuffer) {
        let now = verifyClock()
        lock.lock()
        let due = now - lastRun >= 0.15 && !busy
        if due { lastRun = now; busy = true }
        lock.unlock()
        guard due else { return }
        defer { lock.lock(); busy = false; lock.unlock() }

        let request = VNDetectRectanglesRequest()
        request.minimumAspectRatio = 0.5   // short / long side: ID-1 0.63, passport page 0.70
        request.maximumAspectRatio = 0.85
        request.minimumSize = 0.3
        request.minimumConfidence = 0.6
        request.quadratureTolerance = 25
        request.maximumObservations = 1
        let handler = VNImageRequestHandler(cvPixelBuffer: pb, orientation: .up, options: [:])
        try? handler.perform([request])
        let r = request.results?.first
        let flip = { (p: CGPoint) in CGPoint(x: p.x, y: 1 - p.y) }
        let quad = r.map { [flip($0.topLeft), flip($0.topRight), flip($0.bottomRight), flip($0.bottomLeft)] }
        let box = r.map { CGRect(x: $0.boundingBox.minX, y: 1 - $0.boundingBox.maxY, width: $0.boundingBox.width, height: $0.boundingBox.height) }
        let frame = region // top-left origin → Vision's bottom-left origin
        let sharp = VerifyImages.sharpness(pb, in: CGRect(x: frame.minX, y: 1 - frame.maxY, width: frame.width, height: frame.height))
        let reading = Reading(at: now, quad: quad, box: box, sharpness: sharp, luma: VerifyImages.meanLuma(pb))
        lock.lock(); _latest = reading; lock.unlock()
    }
}

/**
 * Decides when to take the ID photo by itself: the document is found, big enough, roughly where the on-screen frame
 * is, held still for ~0.6 s, and at least as sharp as 85 % of the sharpest view seen in the last 2.5 s (sharpness is
 * relative to the scene, so no fixed number would fit every card and light).
 */
struct AutoShutter {
    private var history: [CardDetector.Reading] = []
    private(set) var hint: String = "Fit the card inside the frame"

    /// Feed the latest reading; true when it's time to take the photo.
    mutating func feed(_ r: CardDetector.Reading?, target: CGRect) -> Bool {
        guard let r else { hint = "Starting the camera…"; return false }
        if history.last?.at != r.at { history.append(r) }
        history.removeAll { r.at - $0.at > 2.5 }
        if r.luma < 0.15 { hint = "More light needed"; return false }
        guard let box = r.box, let quad = r.quad else { hint = "Fit the card inside the frame"; return false }
        if box.width < target.width * 0.72 { hint = "Move closer"; return false }
        if box.width > min(0.98, target.width * 1.18) { hint = "Move back a little"; return false }
        if abs(box.midX - target.midX) > 0.12 || abs(box.midY - target.midY) > 0.12 { hint = "Fit the card inside the frame"; return false }
        // still: corners moved less than 2 % over the last ~0.6 s
        let recent = history.filter { r.at - $0.at <= 0.65 && $0.quad != nil }
        guard recent.count >= 3, let first = recent.first?.quad else { hint = "Hold still"; return false }
        let moved = zip(first, quad).map { hypot($0.x - $1.x, $0.y - $1.y) }.max() ?? 1
        if moved > 0.02 { hint = "Hold still"; return false }
        let best = history.map(\.sharpness).max() ?? 0
        if r.sharpness < best * 0.85 || r.sharpness < 2 { hint = "Hold still — focusing"; return false }
        hint = "Hold still"
        return true
    }

    mutating func reset() { history = []; hint = "Fit the card inside the frame" }
}
