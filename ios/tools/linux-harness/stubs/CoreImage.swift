@_exported import CoreVideo
open class CIImage: NSObject {
    public init(cvPixelBuffer pixelBuffer: CVPixelBuffer) {}
    public init(cvPixelBuffer pixelBuffer: CVPixelBuffer, options: [CIImageOption: Any]?) {}
    public init(cgImage image: CGImage) {}
    open var extent: CGRect { .zero }
    open func transformed(by matrix: CGAffineTransform) -> CIImage { self }
    open func oriented(_ orientation: CGImagePropertyOrientation) -> CIImage { self }
}
public enum CGImagePropertyOrientation: UInt32 { case up = 1, upMirrored, down, downMirrored, leftMirrored, right, rightMirrored, left }
public struct CIImageOption: Hashable, RawRepresentable { public var rawValue: String; public init(rawValue: String) { self.rawValue = rawValue } }
public struct CIContextOption: Hashable, RawRepresentable {
    public var rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let cacheIntermediates = CIContextOption(rawValue: "kCIContextCacheIntermediates")
    public static let useSoftwareRenderer = CIContextOption(rawValue: "kCIContextUseSoftwareRenderer")
}
public struct CIImageRepresentationOption: Hashable, RawRepresentable { public var rawValue: String; public init(rawValue: String) { self.rawValue = rawValue } }
open class CIContext: NSObject {
    public init(options: [CIContextOption: Any]? = nil) {}
    open func jpegRepresentation(of image: CIImage, colorSpace: CGColorSpace, options: [CIImageRepresentationOption: Any] = [:]) -> Data? { nil }
    open func createCGImage(_ image: CIImage, from fromRect: CGRect) -> CGImage? { nil }
}

// CoreImage.CIFilterBuiltins: the submodule import is dropped from the Linux copy (run.sh), so the builtin lives here.
public final class CIQRCodeGenerator {
    public var message: Data = Data()
    public var correctionLevel: String = "M"
    public var outputImage: CIImage? { nil }
    public init() {}
}
public enum CIFilter {
    public static func qrCodeGenerator() -> CIQRCodeGenerator { CIQRCodeGenerator() }
}
public final class CIColor {
    public init(red: CGFloat, green: CGFloat, blue: CGFloat) {}
}
extension CIImage {
    public func applyingFilter(_ name: String, parameters: [String: Any]) -> CIImage { self }
}
