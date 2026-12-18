// Stand-in for the slice of Accelerate / vImage that Hey touches (PhoneDetector's frame scaling), with the
// signatures from Apple's documentation. Behaviour is NOT modelled: these only prove the calls line up.
@_exported import CoreGraphics
@_exported import Foundation

public typealias vImagePixelCount = UInt
public typealias vImage_Flags = UInt32
public typealias vImage_Error = Int

public struct vImage_Buffer {
    public var data: UnsafeMutableRawPointer?
    public var height: vImagePixelCount
    public var width: vImagePixelCount
    public var rowBytes: Int
    public init() { data = nil; height = 0; width = 0; rowBytes = 0 }
    public init(data: UnsafeMutableRawPointer?, height: vImagePixelCount, width: vImagePixelCount, rowBytes: Int) {
        self.data = data; self.height = height; self.width = width; self.rowBytes = rowBytes
    }
}

public let kvImageNoFlags: Int = 0
public let kvImageNoError: vImage_Error = 0
public let kvImageDoNotTile: Int = 2

public func vImageScale_ARGB8888(_ src: UnsafePointer<vImage_Buffer>, _ dest: UnsafePointer<vImage_Buffer>,
                                 _ tempBuffer: UnsafeMutableRawPointer?, _ flags: vImage_Flags) -> vImage_Error { kvImageNoError }
