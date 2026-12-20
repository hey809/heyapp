import AVFoundation
import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

/// A message with an attachment, from a 1:1 chat or a group. Lets the media views take either kind of message.
enum MediaItem: Hashable {
    case direct(Message)
    case group(GroupMessage)

    /// "m:<id>" / "g:<id>" (the same keys as `AppModel.opened`).
    var key: String {
        switch self {
        case .direct(let m): return "m:\(m.id)"
        case .group(let m): return "g:\(m.id)"
        }
    }

    var kind: String {
        switch self {
        case .direct(let m): return m.kind
        case .group(let m): return m.kind
        }
    }

    var attachmentId: String? {
        switch self {
        case .direct(let m): return m.attachmentId
        case .group(let m): return m.attachmentId
        }
    }

    var durationMs: Int {
        switch self {
        case .direct(let m): return m.durationMs
        case .group(let m): return m.durationMs
        }
    }

    var size: Int {
        switch self {
        case .direct(let m): return m.size
        case .group(let m): return m.size
        }
    }

    var deleted: Bool {
        switch self {
        case .direct(let m): return m.deleted
        case .group(let m): return m.deleted
        }
    }

    var senderId: String? {
        switch self {
        case .direct(let m): return m.senderId
        case .group(let m): return m.senderId
        }
    }
}

extension AppModel {

    // MARK: - reading media of a message

    /// What this phone opened the message to so far (nil = still opening).
    func openedOf(_ item: MediaItem) -> Opened? {
        switch item {
        case .direct(let m): return openedOf(m)
        case .group(let m): return openedOf(m)
        }
    }

    /// Opens the message now if needed.
    func openNow(_ item: MediaItem) async -> Opened {
        switch item {
        case .direct(let m): return await openNow(m)
        case .group(let m): return await openNow(m)
        }
    }

    /// The decrypted photo (cached).
    func image(for item: MediaItem) async -> UIImage? {
        switch item {
        case .direct(let m): return await image(for: m)
        case .group(let m): return await image(for: m)
        }
    }

    /// The decrypted file in the private cache.
    func download(_ item: MediaItem) async throws -> URL {
        switch item {
        case .direct(let m): return try await download(m)
        case .group(let m): return try await download(m)
        }
    }

    /// I sent it.
    func isMine(_ item: MediaItem) -> Bool { item.senderId != nil && item.senderId == me?.id }

    // MARK: - sending picked media

    /**
     * A photo or video picked with `PhotosPicker`. Photos go through `sendPhoto` (1600 px JPEG, no metadata; view once
     * only in 1:1 chats). Videos are re-encoded to H.264 MP4 (≤ 720p, location and camera metadata removed) so Android
     * and browsers can play them, then sent as `video`.
     */
    func sendPicked(_ item: PhotosPickerItem, to ref: ChatRef, viewOnce: Bool = false) {
        let isVideo = item.supportedContentTypes.contains { $0.conforms(to: .movie) || $0.conforms(to: .video) }
        if isVideo && !viewOnce {
            run { [self] in
                guard let movie = try await item.loadTransferable(type: PickedMovie.self) else {
                    throw ApiError("Couldn't read that video. Try another one.")
                }
                try await sendVideoFile(movie.url, to: ref)
            }
        } else if isVideo {
            showToast("View once is for photos only.")
        } else {
            run { [self] in
                guard let data = try await item.loadTransferable(type: Data.self) else {
                    throw ApiError("Couldn't read that photo. Try another one.")
                }
                sendPhoto(data, to: ref, viewOnce: viewOnce)
            }
        }
    }

    /// A video file on this phone (camera or picker): re-encoded for every platform, sent, and the temporary copies deleted.
    func sendVideoFile(_ url: URL, to ref: ChatRef) async throws {
        defer { try? FileManager.default.removeItem(at: url) }
        let prepared = try await MediaExport.shareableVideo(from: url)
        defer { try? FileManager.default.removeItem(at: prepared.url) }
        // Night 2: read at most 60 MB (CappedRead) — never the whole of a long video first.
        guard let data = try CappedRead.read(prepared.url, max: HeyCrypto.maxFileBytes) else {
            throw ApiError("Videos can be up to 60 MB. Try a shorter one.")
        }
        sendData(data, name: "video.mp4", mime: "video/mp4", kind: "video", to: ref, durationMs: prepared.durationMs)
    }

    /// A document chosen with `.fileImporter` (security-scoped URL). Up to 60 MB, sent as `file` with its own name.
    func sendDocument(_ url: URL, to ref: ChatRef) {
        run { [self] in
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            let values = try? url.resourceValues(forKeys: [.fileSizeKey])
            if let size = values?.fileSize, size > HeyCrypto.maxFileBytes { throw ApiError("Files can be up to 60 MB.") }
            // Night 2: the size above isn't always known (file providers) — read at most 60 MB whatever it says.
            guard let data = try CappedRead.read(url, max: HeyCrypto.maxFileBytes) else { throw ApiError("Files can be up to 60 MB.") }
            let name = url.lastPathComponent.isEmpty ? "file" : url.lastPathComponent
            let mime = UTType(filenameExtension: url.pathExtension)?.preferredMIMEType ?? "application/octet-stream"
            sendData(data, name: name, mime: mime, kind: "file", to: ref)
        }
    }

    /// A photo taken with the camera.
    func sendCameraPhoto(_ image: UIImage, to ref: ChatRef, viewOnce: Bool = false) {
        guard let jpeg = ImageTools.jpeg(from: image, maxPixel: 1600) else { showToast("Couldn't read that photo."); return }
        sendPhoto(jpeg, to: ref, viewOnce: viewOnce)
    }

    // MARK: - permissions

    /// Asks for the microphone if needed. True when allowed.
    func microphoneAllowed() async -> Bool {
        switch AVAudioSession.sharedInstance().recordPermission {
        case .granted: return true
        case .denied: return false
        default:
            return await withCheckedContinuation { cont in
                AVAudioSession.sharedInstance().requestRecordPermission { cont.resume(returning: $0) }
            }
        }
    }

    /// Asks for the camera if needed. True when allowed.
    func cameraAllowed() async -> Bool {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: return true
        case .notDetermined: return await AVCaptureDevice.requestAccess(for: .video)
        default: return false
        }
    }

    /// Opens Hey's page in the Settings app (to allow the camera or microphone).
    func openAppSettings() {
        if let u = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(u) }
    }
}

/// A movie from `PhotosPicker`, copied into tmp (the picker's own copy is deleted when the import returns).
struct PickedMovie: Transferable {
    let url: URL

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(contentType: .movie) { movie in
            SentTransferredFile(movie.url)
        } importing: { received in
            let ext = received.file.pathExtension.isEmpty ? "mov" : received.file.pathExtension
            let dst = FileManager.default.temporaryDirectory.appendingPathComponent("hey-pick-\(UUID().uuidString).\(ext)")
            try FileManager.default.copyItem(at: received.file, to: dst)
            return PickedMovie(url: dst)
        }
    }
}

/// Re-encoding helpers.
enum MediaExport {
    /// An exported video ready to send.
    struct Video {
        let url: URL
        let durationMs: Int
    }

    /// H.264 MP4 at most 1280×720, metadata filtered for sharing (no location), optimised for streaming.
    static func shareableVideo(from url: URL) async throws -> Video {
        let asset = AVURLAsset(url: url)
        let duration = (try? await asset.load(.duration)).map { CMTimeGetSeconds($0) } ?? 0
        let ms = duration.isFinite ? Int(duration * 1000) : 0
        // iOS 16+ API (exportPresets(compatibleWith:) is deprecated): ask whether 720p can produce an MP4 here.
        let can720 = await AVAssetExportSession.compatibility(ofExportPreset: AVAssetExportPreset1280x720, with: asset, outputFileType: .mp4)
        let preset = can720 ? AVAssetExportPreset1280x720 : AVAssetExportPresetMediumQuality
        guard let session = AVAssetExportSession(asset: asset, presetName: preset) else {
            throw ApiError("Couldn't prepare that video.")
        }
        let out = FileManager.default.temporaryDirectory.appendingPathComponent("hey-video-\(UUID().uuidString).mp4")
        session.outputURL = out
        session.outputFileType = .mp4
        session.shouldOptimizeForNetworkUse = true
        session.metadataItemFilter = AVMetadataItemFilter.forSharing()
        await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
            session.exportAsynchronously { cont.resume() }
        }
        guard session.status == .completed else {
            try? FileManager.default.removeItem(at: out)
            throw ApiError("Couldn't prepare that video\(session.error.map { ": \($0.localizedDescription)" } ?? ".")")
        }
        return Video(url: out, durationMs: ms)
    }
}
