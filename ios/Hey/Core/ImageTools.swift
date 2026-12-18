import UIKit
import ImageIO

/// Decoding and re-encoding photos without blowing memory, and without leaking metadata.
enum ImageTools {

    /// Decodes `data` into an image at most `maxPixel` on its long side (ImageIO thumbnail, EXIF orientation applied).
    static func downsample(_ data: Data, maxPixel: CGFloat) -> UIImage? {
        let opts = [kCGImageSourceShouldCache: false] as CFDictionary
        guard let src = CGImageSourceCreateWithData(data as CFData, opts) else { return nil }
        let thumb: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: maxPixel,
        ]
        guard let cg = CGImageSourceCreateThumbnailAtIndex(src, 0, thumb as CFDictionary) else { return nil }
        return UIImage(cgImage: cg)
    }

    /// A JPEG at most `maxPixel` on its long side, upright, with no location or camera metadata (like Android's jpegOf).
    static func jpeg(from data: Data, maxPixel: CGFloat = 1600, quality: CGFloat = 0.82) -> Data? {
        guard let img = downsample(data, maxPixel: maxPixel) else { return nil }
        return img.jpegData(compressionQuality: quality)
    }

    /// A JPEG of `image` at most `maxPixel` on its long side.
    static func jpeg(from image: UIImage, maxPixel: CGFloat = 1600, quality: CGFloat = 0.82) -> Data? {
        let size = image.size
        let scale = min(1, maxPixel / max(size.width, size.height, 1))
        let target = CGSize(width: floor(size.width * scale), height: floor(size.height * scale))
        let format = UIGraphicsImageRendererFormat.default()
        format.scale = 1
        let resized = UIGraphicsImageRenderer(size: target, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: target))
        }
        return resized.jpegData(compressionQuality: quality)
    }

    /// Centre-crops `data` to a square, then renders to `outputPixel` x `outputPixel` JPEG.
    /// Used for avatar uploads: the user picks any photo and we crop to square before uploading.
    /// Note: this is a programmatic centre-crop; a future version should show a movable/zoomable
    /// circular crop overlay so the user can choose the framing.
    static func squareCropJpeg(from data: Data, outputPixel: CGFloat = 512, quality: CGFloat = 0.85) -> Data? {
        guard let image = downsample(data, maxPixel: max(outputPixel * 2, 1024)) else { return nil }
        let size = image.size
        let side = min(size.width, size.height)
        let cropRect = CGRect(x: (size.width - side) / 2, y: (size.height - side) / 2, width: side, height: side)
        guard let cgImage = image.cgImage,
              let cropped = cgImage.cropping(to: cropRect) else { return nil }
        let croppedImage = UIImage(cgImage: cropped, scale: image.scale, orientation: image.imageOrientation)
        let target = CGSize(width: outputPixel, height: outputPixel)
        let format = UIGraphicsImageRendererFormat.default()
        format.scale = 1
        let rendered = UIGraphicsImageRenderer(size: target, format: format).image { _ in
            croppedImage.draw(in: CGRect(origin: .zero, size: target))
        }
        return rendered.jpegData(compressionQuality: quality)
    }
}
