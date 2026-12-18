import AVFoundation
import CoreImage
import CoreImage.CIFilterBuiltins
import SwiftUI

/// A QR code for `text` (CoreImage CIQRCodeGenerator, correction level M), Ink on white, crisp at any size.
struct QRCodeImage: View {
    let text: String

    var body: some View {
        Group {
            if let img = QRRenderer.image(for: text) {
                Image(uiImage: img)
                    .interpolation(.none)
                    .resizable()
                    .scaledToFit()
            } else {
                Image(systemName: "qrcode").resizable().scaledToFit().foregroundColor(HeyColors.slateLight)
            }
        }
        .accessibilityLabel("QR code")
    }
}

/// Renders QR codes (cached by text).
enum QRRenderer {
    private static let context = CIContext(options: [.useSoftwareRenderer: false])
    private static let cache = NSCache<NSString, UIImage>()

    /// A UIImage of the QR code: one pixel per module plus a 2-module quiet zone, Ink (#111A2E) on white.
    static func image(for text: String) -> UIImage? {
        if let hit = cache.object(forKey: text as NSString) { return hit }
        let f = CIFilter.qrCodeGenerator()
        f.message = Data(text.utf8)
        f.correctionLevel = "M"
        guard let raw = f.outputImage else { return nil }
        let colored = raw.applyingFilter("CIFalseColor", parameters: [
            "inputColor0": CIColor(red: 0x11 / 255.0, green: 0x1A / 255.0, blue: 0x2E / 255.0),
            "inputColor1": CIColor(red: 1, green: 1, blue: 1),
        ])
        let scaled = colored.transformed(by: CGAffineTransform(scaleX: 8, y: 8))
        guard let cg = context.createCGImage(scaled, from: scaled.extent) else { return nil }
        let img = UIImage(cgImage: cg)
        cache.setObject(img, forKey: text as NSString)
        return img
    }
}

/**
 * The camera looking for a QR code. `onCode` is called once per distinct code (main thread), with a light haptic;
 * it fires again only for a different code or after `rearmAfter` seconds.
 */
struct QRScannerView: View {
    let onCode: (String) -> Void
    var rearmAfter: TimeInterval = 2.5
    @StateObject private var camera = CameraController(.init(position: .back, codes: true))
    @Environment(\.scenePhase) private var scenePhase
    @State private var last: (text: String, at: Date)?

    init(rearmAfter: TimeInterval = 2.5, onCode: @escaping (String) -> Void) {
        self.rearmAfter = rearmAfter
        self.onCode = onCode
    }

    var body: some View {
        ZStack {
            Color.black
            if camera.unavailable {
                CameraBlockedNote(denied: camera.state == .denied, message: "Allow the camera to scan Hey codes.")
            } else {
                CameraPreview(session: camera.camera.session)
                RoundedRectangle(cornerRadius: 24)
                    .stroke(Color.white.opacity(0.9), lineWidth: 3)
                    .frame(width: 240, height: 240)
                    .allowsHitTesting(false)
            }
        }
        .onAppear {
            camera.camera.onCode = { text in deliver(text) }
            camera.start()
        }
        .onDisappear { camera.stop() }
        .onChange(of: scenePhase) { phase in
            if phase == .active { camera.start() } else { camera.stop() }
        }
    }

    private func deliver(_ text: String) {
        if let l = last, l.text == text, Date().timeIntervalSince(l.at) < rearmAfter { return }
        last = (text, Date())
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
        onCode(text)
    }
}
