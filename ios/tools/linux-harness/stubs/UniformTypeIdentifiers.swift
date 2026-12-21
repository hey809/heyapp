// Night 3 pass 2 (IU1): stand-in for UniformTypeIdentifiers (iOS 14) — the slice ChatView uses (`UTType.item` for
// `.fileImporter`). Signatures follow Apple's SDK; bodies are dummies.
import Foundation
public struct UTType: Hashable, Sendable {
    public init?(_ identifier: String) { self.identifier = identifier }
    public init?(filenameExtension: String) { self.identifier = filenameExtension }
    public let identifier: String
    public var preferredMIMEType: String? { nil }
    public var preferredFilenameExtension: String? { nil }
    public func conforms(to type: UTType) -> Bool { false }
    private init(raw: String) { identifier = raw }
    public static let item = UTType(raw: "public.item"), data = UTType(raw: "public.data"), content = UTType(raw: "public.content")
    public static let image = UTType(raw: "public.image"), movie = UTType(raw: "public.movie"), audio = UTType(raw: "public.audio")
    public static let video = UTType(raw: "public.video"), mpeg4Movie = UTType(raw: "public.mpeg-4"), quickTimeMovie = UTType(raw: "com.apple.quicktime-movie")
    public static let pdf = UTType(raw: "com.adobe.pdf"), plainText = UTType(raw: "public.plain-text")
}
