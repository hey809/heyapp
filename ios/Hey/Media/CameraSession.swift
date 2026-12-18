import AVFoundation
import SwiftUI
import UIKit

/**
 * One AVCaptureSession for the media screens: a preview layer plus, as needed, video frames (room check, face scan),
 * still photos (ID capture) or QR codes (scanner). All session work runs on a private serial queue (Apple: never on
 * the main thread); frames arrive on a second queue and late frames are dropped.
 */
final class CameraSession: NSObject, @unchecked Sendable {
    enum Position { case front, back }

    struct Options {
        var position: Position
        var frames = false
        var photo = false
        var codes = false
        /// Documents held close (ID check): continuous autofocus, and on phones whose lens can't focus that close
        /// (minimum focus distance) zoom in so the card fills the frame from a distance it can focus at.
        var closeUp = false
    }

    let session = AVCaptureSession()
    private let queue = DispatchQueue(label: "co.peacehaven.hey.camera")
    private let frameQueue = DispatchQueue(label: "co.peacehaven.hey.camera.frames")
    private let videoOutput = AVCaptureVideoDataOutput()
    private let photoOutput = AVCapturePhotoOutput()
    private let metadataOutput = AVCaptureMetadataOutput()
    private var configured = false
    private var device: AVCaptureDevice?
    private var photoDone: ((Data?) -> Void)?

    /// Every camera frame (upright, BGRA), on the frame queue.
    var onFrame: ((CVPixelBuffer) -> Void)?
    /// A QR code's text, on the main queue.
    var onCode: ((String) -> Void)?
    /// The camera couldn't start (main queue).
    var onFailure: (() -> Void)?
    /// The session is running (main queue).
    var onRunning: (() -> Void)?

    /// Configures (once) and starts the session.
    func start(_ options: Options) {
        queue.async { [self] in
            if !configured {
                guard configure(options) else {
                    DispatchQueue.main.async { self.onFailure?() }
                    return
                }
                configured = true
                // after commitConfiguration: the preset has picked the active format the zoom is worked out from
                if let device { Self.tuneFocus(device, closeUp: options.closeUp) }
            }
            if !session.isRunning { session.startRunning() }
            let running = session.isRunning
            DispatchQueue.main.async { running ? self.onRunning?() : self.onFailure?() }
        }
    }

    /// Stops the session (keeps the configuration).
    func stop() {
        queue.async { [self] in
            if session.isRunning { session.stopRunning() }
        }
    }

    /// Takes a still photo; `done` gets the encoded photo data (or nil) on the main queue.
    func capturePhoto(_ done: @escaping (Data?) -> Void) {
        queue.async { [self] in
            guard session.isRunning, photoDone == nil else {
                DispatchQueue.main.async { done(nil) }
                return
            }
            photoDone = done
            let settings = AVCapturePhotoSettings()
            photoOutput.capturePhoto(with: settings, delegate: self)
        }
    }

    private func configure(_ o: Options) -> Bool {
        session.beginConfiguration()
        defer { session.commitConfiguration() }
        session.sessionPreset = o.photo ? .photo : (o.codes ? .high : .vga640x480)
        let wanted: AVCaptureDevice.Position = o.position == .front ? .front : .back
        guard let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: wanted)
                ?? AVCaptureDevice.default(for: .video),
              let input = try? AVCaptureDeviceInput(device: device),
              session.canAddInput(input) else { return false }
        session.addInput(input)
        self.device = device

        if o.frames {
            videoOutput.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
            videoOutput.alwaysDiscardsLateVideoFrames = true
            videoOutput.setSampleBufferDelegate(self, queue: frameQueue)
            guard session.canAddOutput(videoOutput) else { return false }
            session.addOutput(videoOutput)
            if let c = videoOutput.connection(with: .video) {
                Self.portrait(c)
                // frames as the sensor sees them, never the selfie mirror (the preview layer mirrors by itself)
                if c.isVideoMirroringSupported {
                    c.automaticallyAdjustsVideoMirroring = false
                    c.isVideoMirrored = false
                }
            }
        }
        if o.photo {
            guard session.canAddOutput(photoOutput) else { return false }
            session.addOutput(photoOutput)
            if let c = photoOutput.connection(with: .video) { Self.portrait(c) }
        }
        if o.codes {
            guard session.canAddOutput(metadataOutput) else { return false }
            session.addOutput(metadataOutput)
            metadataOutput.setMetadataObjectsDelegate(self, queue: .main)
            if metadataOutput.availableMetadataObjectTypes.contains(.qr) { metadataOutput.metadataObjectTypes = [.qr] }
        }
        return true
    }

    /**
     * Continuous autofocus; for `closeUp`, Apple's AVCamBarcode approach: if holding a card so it fills ~85 % of the
     * portrait width would put it nearer than the lens can focus, zoom in by minimumFocusDistance / thatDistance.
     */
    private static func tuneFocus(_ device: AVCaptureDevice, closeUp: Bool) {
        guard (try? device.lockForConfiguration()) != nil else { return }
        defer { device.unlockForConfiguration() }
        if device.isFocusModeSupported(.continuousAutoFocus) { device.focusMode = .continuousAutoFocus }
        if device.isExposureModeSupported(.continuousAutoExposure) { device.exposureMode = .continuousAutoExposure }
        guard closeUp else { return }
        if device.isAutoFocusRangeRestrictionSupported { device.autoFocusRangeRestriction = .near }
        let minFocusMm = Float(device.minimumFocusDistance) // -1 when unknown
        guard minFocusMm > 0 else { return }
        // videoFieldOfView is across the sensor's long side; in portrait the card spans the short side (4:3 → × 3/4).
        let longFov = device.activeFormat.videoFieldOfView * .pi / 180
        let shortHalf = atan(tan(longFov / 2) * 0.75)
        let cardMm: Float = 85.6 / 0.85
        let distanceMm = (cardMm / 2) / tan(shortHalf)
        guard distanceMm < minFocusMm else { return }
        let zoom = min(CGFloat(minFocusMm / distanceMm), device.activeFormat.videoMaxZoomFactor, 3)
        if zoom > 1 { device.videoZoomFactor = zoom }
    }

    /// Frames and photos come out upright (portrait).
    private static func portrait(_ c: AVCaptureConnection) {
        if #available(iOS 17.0, *) {
            if c.isVideoRotationAngleSupported(90) { c.videoRotationAngle = 90 }
        } else if c.isVideoOrientationSupported {
            c.videoOrientation = .portrait
        }
    }
}

extension CameraSession: AVCaptureVideoDataOutputSampleBufferDelegate {
    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard let pb = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        onFrame?(pb)
    }
}

extension CameraSession: AVCaptureMetadataOutputObjectsDelegate {
    func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput metadataObjects: [AVMetadataObject], from connection: AVCaptureConnection) {
        for o in metadataObjects {
            if let code = o as? AVMetadataMachineReadableCodeObject, code.type == .qr, let text = code.stringValue, !text.isEmpty {
                onCode?(text)
                return
            }
        }
    }
}

extension CameraSession: AVCapturePhotoCaptureDelegate {
    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        let data = error == nil ? photo.fileDataRepresentation() : nil
        queue.async { [self] in
            let done = photoDone
            photoDone = nil
            DispatchQueue.main.async { done?(data) }
        }
    }
}

/// Camera permission + session lifecycle for a SwiftUI screen.
@MainActor
final class CameraController: ObservableObject {
    enum State: Equatable { case idle, asking, denied, starting, running, failed }

    @Published private(set) var state: State = .idle
    let camera = CameraSession()
    private let options: CameraSession.Options

    init(_ options: CameraSession.Options) {
        self.options = options
        camera.onRunning = { [weak self] in Task { @MainActor in self?.state = .running } }
        camera.onFailure = { [weak self] in Task { @MainActor in self?.state = .failed } }
    }

    /// Asks for the camera if needed, then starts it.
    func start() {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            state = .starting
            camera.start(options)
        case .notDetermined:
            state = .asking
            Task {
                let ok = await AVCaptureDevice.requestAccess(for: .video)
                if ok { state = .starting; camera.start(options) } else { state = .denied }
            }
        default:
            state = .denied
        }
    }

    /// Stops the camera (screen closing / app in the background).
    func stop() {
        camera.stop()
        if state == .running || state == .starting { state = .idle }
    }

    /// The camera can't be used (denied, missing, failed).
    var unavailable: Bool { state == .denied || state == .failed }
}

/// The live camera picture (aspect fill). Front camera previews are mirrored like a mirror.
struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession
    /// `.resizeAspect` shows the whole frame (the verification screens draw guides in frame coordinates).
    var gravity: AVLayerVideoGravity = .resizeAspectFill

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var previewLayer: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }

    func makeUIView(context: Context) -> PreviewView {
        let v = PreviewView()
        v.backgroundColor = .black
        v.previewLayer.session = session
        v.previewLayer.videoGravity = gravity
        return v
    }

    func updateUIView(_ uiView: PreviewView, context: Context) {}
}

/// "Camera needed" panel with the right action for the permission state.
struct CameraBlockedNote: View {
    @EnvironmentObject private var model: AppModel
    let denied: Bool
    var onDark: Bool = true
    var message: String

    init(denied: Bool, onDark: Bool = true, message: String) {
        self.denied = denied
        self.onDark = onDark
        self.message = message
    }

    var body: some View {
        VStack(spacing: 10) {
            Image(systemName: "camera")
                .font(.system(size: 26))
                .foregroundColor(onDark ? HeyColors.onDarkMuted : HeyColors.slate)
            Text(denied ? "Camera access is off" : "The camera isn't available")
                .font(HeyFont.body(16, .semibold))
                .foregroundColor(onDark ? .white : HeyColors.ink)
            Text(message)
                .font(HeyFont.body(14))
                .foregroundColor(onDark ? HeyColors.onDarkMuted : HeyColors.slate)
                .multilineTextAlignment(.center)
            if denied {
                HeyButton("Open Settings", variant: onDark ? .white : .outline, small: true) { model.openAppSettings() }
            }
        }
        .padding(20)
    }
}
