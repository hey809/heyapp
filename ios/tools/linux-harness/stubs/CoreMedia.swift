@_exported import CoreVideo
public final class CMSampleBuffer { public init() {} }
public func CMSampleBufferGetImageBuffer(_ sbuf: CMSampleBuffer) -> CVImageBuffer? { nil }
public struct CMVideoDimensions { public var width: Int32; public var height: Int32 }
public final class CMFormatDescription { public init() {} }
public func CMVideoFormatDescriptionGetDimensions(_ f: CMFormatDescription) -> CMVideoDimensions { CMVideoDimensions(width: 0, height: 0) }
public struct CMTime { public init(value: Int64, timescale: Int32) {} ; public static var zero: CMTime { CMTime(value: 0, timescale: 1) } }
