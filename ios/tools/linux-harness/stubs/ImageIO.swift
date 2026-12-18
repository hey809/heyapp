@_exported import CoreGraphics
public final class CGImageSource { public init() {} }
public let kCGImageSourceShouldCache: CFString = "kCGImageSourceShouldCache"
public let kCGImageSourceCreateThumbnailFromImageAlways: CFString = "a"
public let kCGImageSourceCreateThumbnailWithTransform: CFString = "b"
public let kCGImageSourceShouldCacheImmediately: CFString = "c"
public let kCGImageSourceThumbnailMaxPixelSize: CFString = "d"
public let kCGImageDestinationLossyCompressionQuality: CFString = "kCGImageDestinationLossyCompressionQuality"
public func CGImageSourceCreateWithData(_ data: CFData, _ options: CFDictionary?) -> CGImageSource? { nil }
public func CGImageSourceCreateThumbnailAtIndex(_ isrc: CGImageSource, _ index: Int, _ options: CFDictionary?) -> CGImage? { nil }
