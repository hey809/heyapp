import Foundation

/**
 * Night 2 (parity with Android `media/Capped.kt`): reads a file the person picked without ever holding more of it than
 * Hey can send. `Data(contentsOf:)` read (or, where it can't map, copied) the whole file before the size was checked —
 * a document whose size the file provider didn't report, or a long exported video, could be gigabytes and end the app
 * for lack of memory. This stops one buffer past `max`.
 */
enum CappedRead {
    static let buffer = 64 * 1024

    /// All of the file at `url`, or nil as soon as it turns out to be longer than `max` bytes. Throws if it can't be read.
    static func read(_ url: URL, max: Int) throws -> Data? {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var out = Data()
        while true {
            guard let chunk = try handle.read(upToCount: buffer), !chunk.isEmpty else { break }
            if out.count + chunk.count > max { return nil }
            out.append(chunk)
        }
        return out
    }
}
