import AVKit
import QuickLook
import SwiftUI

/**
 * What goes inside a chat bubble for a message with an attachment: photo, video, voice note, view-once photo or file.
 * Decryption, hash check and caching are AppModel's (`image(for:)`, `download(_:)`); this view only shows and opens.
 * The caption (`plain.text`) is drawn only with `showCaption: true` (the bubble usually draws text itself).
 */
struct MediaBubbleContent: View {
    @EnvironmentObject private var model: AppModel
    let item: MediaItem
    var showCaption = false

    init(message: Message, showCaption: Bool = false) {
        item = .direct(message)
        self.showCaption = showCaption
    }

    init(message: GroupMessage, showCaption: Bool = false) {
        item = .group(message)
        self.showCaption = showCaption
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            switch item.kind {
            case "image": PhotoThumb(item: item)
            case "video": VideoThumb(item: item)
            case "audio": voice
            case "viewonce": viewOnce
            default: FileRow(item: item)
            }
            if showCaption, let text = model.openedOf(item)?.plain?.text, !text.isEmpty, item.kind != "text" {
                Text(text)
                    .font(HeyFont.body(HeyType.body))
                    .foregroundColor(model.isMine(item) ? .white : HeyColors.ink)
            }
        }
    }

    @ViewBuilder private var voice: some View {
        switch item {
        case .direct(let m): VoiceNoteBubble(message: m)
        case .group(let m): VoiceNoteBubble(message: m)
        }
    }

    @ViewBuilder private var viewOnce: some View {
        if case .direct(let m) = item { ViewOnceBubble(message: m) } else { FileRow(item: item) }
    }
}

// MARK: - photo

/// A decrypted photo thumbnail; tap opens the full-screen viewer.
struct PhotoThumb: View {
    @EnvironmentObject private var model: AppModel
    let item: MediaItem
    @State private var image: UIImage?
    @State private var failed = false
    @State private var viewing = false

    var body: some View {
        Group {
            if let image {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(width: size(image).width, height: size(image).height)
                    .clipped()
                    .contentShape(Rectangle())
                    .onTapGesture { viewing = true }
                    .accessibilityLabel("Photo")
                    .accessibilityAddTraits(.isButton)
            } else {
                ZStack {
                    RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground)
                    if failed || item.deleted || item.attachmentId == nil {
                        VStack(spacing: 6) {
                            Image(systemName: "photo").foregroundColor(HeyColors.slate)
                            Text("Photo unavailable").font(HeyFont.body(12)).foregroundColor(HeyColors.slate)
                        }
                    } else {
                        ProgressView()
                    }
                }
                .frame(width: 220, height: 180)
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .task(id: item.attachmentId) {
            guard item.attachmentId != nil, image == nil else { return }
            image = await model.image(for: item)
            failed = image == nil
        }
        .fullScreenCover(isPresented: $viewing) {
            if let image { ImageViewer(image: image) }
        }
    }

    private func size(_ img: UIImage) -> CGSize {
        let maxW: CGFloat = 240, maxH: CGFloat = 300
        let w = max(1, img.size.width), h = max(1, img.size.height)
        let scale = min(maxW / w, maxH / h)
        return CGSize(width: max(120, w * scale), height: max(90, h * scale))
    }
}

/// Full-screen photo: pinch / double-tap zoom, share sheet (Save Image, AirDrop…), close.
struct ImageViewer: View {
    @Environment(\.dismiss) private var dismiss
    let image: UIImage
    @State private var sharing = false

    var body: some View {
        ZStack(alignment: .top) {
            Color.black.ignoresSafeArea()
            ZoomableImage(image: image).ignoresSafeArea()
            HStack {
                IconBtn("xmark", label: "Close", tint: .white, background: Color.black.opacity(0.35)) { dismiss() }
                Spacer()
                IconBtn("square.and.arrow.up", label: "Share or save", tint: .white, background: Color.black.opacity(0.35)) { sharing = true }
            }
            .padding(.horizontal, 12)
        }
        .statusBarHidden()
        .sheet(isPresented: $sharing) { ShareSheet(items: [image]) }
    }
}

/// UIScrollView-backed zoom (pinch, double tap), so panning and zoom feel native.
struct ZoomableImage: UIViewRepresentable {
    let image: UIImage

    final class Coordinator: NSObject, UIScrollViewDelegate {
        let imageView = UIImageView()
        func viewForZooming(in scrollView: UIScrollView) -> UIView? { imageView }

        @objc func doubleTap(_ g: UITapGestureRecognizer) {
            guard let sv = g.view as? UIScrollView else { return }
            if sv.zoomScale > 1.01 {
                sv.setZoomScale(1, animated: true)
            } else {
                let p = g.location(in: imageView)
                let size = CGSize(width: sv.bounds.width / 2.5, height: sv.bounds.height / 2.5)
                sv.zoom(to: CGRect(x: p.x - size.width / 2, y: p.y - size.height / 2, width: size.width, height: size.height), animated: true)
            }
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> UIScrollView {
        let sv = UIScrollView()
        sv.delegate = context.coordinator
        sv.minimumZoomScale = 1
        sv.maximumZoomScale = 5
        sv.showsVerticalScrollIndicator = false
        sv.showsHorizontalScrollIndicator = false
        sv.backgroundColor = .black
        let iv = context.coordinator.imageView
        iv.image = image
        iv.contentMode = .scaleAspectFit
        iv.isUserInteractionEnabled = true
        iv.translatesAutoresizingMaskIntoConstraints = false
        sv.addSubview(iv)
        NSLayoutConstraint.activate([
            iv.widthAnchor.constraint(equalTo: sv.frameLayoutGuide.widthAnchor),
            iv.heightAnchor.constraint(equalTo: sv.frameLayoutGuide.heightAnchor),
            iv.leadingAnchor.constraint(equalTo: sv.contentLayoutGuide.leadingAnchor),
            iv.trailingAnchor.constraint(equalTo: sv.contentLayoutGuide.trailingAnchor),
            iv.topAnchor.constraint(equalTo: sv.contentLayoutGuide.topAnchor),
            iv.bottomAnchor.constraint(equalTo: sv.contentLayoutGuide.bottomAnchor),
        ])
        let tap = UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.doubleTap(_:)))
        tap.numberOfTapsRequired = 2
        sv.addGestureRecognizer(tap)
        iv.accessibilityLabel = "Photo"
        iv.isAccessibilityElement = true
        return sv
    }

    func updateUIView(_ uiView: UIScrollView, context: Context) {
        context.coordinator.imageView.image = image
    }
}

/// UIActivityViewController (includes "Save Image" / "Save Video"; saving uses NSPhotoLibraryAddUsageDescription).
struct ShareSheet: UIViewControllerRepresentable {
    let items: [Any]

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }

    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}

// MARK: - video

/// Video placeholder with duration; tap downloads, decrypts and plays it full screen.
struct VideoThumb: View {
    @EnvironmentObject private var model: AppModel
    let item: MediaItem
    @State private var loading = false
    @State private var playing: PlayableFile?

    var body: some View {
        Button(action: open) {
            ZStack {
                RoundedRectangle(cornerRadius: 12).fill(HeyColors.navy950)
                if loading {
                    ProgressView().tint(.white)
                } else {
                    Image(systemName: "play.fill")
                        .font(.system(size: 22))
                        .foregroundColor(.white)
                        .frame(width: 52, height: 52)
                        .background(Circle().fill(Color.white.opacity(0.18)))
                }
                VStack {
                    Spacer()
                    HStack {
                        Image(systemName: "video.fill").font(.system(size: 11))
                        Text(item.durationMs > 0 ? HeyTime.durationText(ms: item.durationMs) : "Video")
                            .font(HeyFont.body(12, .medium))
                        Spacer()
                        if item.size > 0 { Text(HeyTime.sizeText(item.size)).font(HeyFont.body(12)) }
                    }
                    .foregroundColor(.white)
                    .padding(8)
                }
            }
            .frame(width: 220, height: 150)
        }
        .buttonStyle(PressFadeStyle())
        .disabled(loading || item.deleted || item.attachmentId == nil)
        .accessibilityLabel("Play video")
        .fullScreenCover(item: $playing) { file in
            VideoPlayerScreen(file: file)
        }
    }

    private func open() {
        loading = true
        Task {
            defer { loading = false }
            do {
                let url = try await model.download(item)
                playing = PlayableFile.prepare(url, attachmentId: item.attachmentId, mime: model.openedOf(item)?.plain?.mime)
            } catch {
                model.showToast((error as? ApiError)?.message ?? "Couldn't open this video.")
            }
        }
    }
}

/// A decrypted video ready for AVPlayer; the decrypted copies are deleted when the player closes.
struct PlayableFile: Identifiable {
    let id = UUID()
    let url: URL
    let cleanup: [URL]
    let attachmentId: String?

    /// AVPlayer needs a known extension: copies to tmp with one when the sealed name has none.
    static func prepare(_ url: URL, attachmentId: String?, mime: String?) -> PlayableFile {
        // Night 2 (N2-M2): the decrypted copy is kept under the sealed file's id, not `attachmentId`, so it is
        // deleted by its own URL.
        let cached: [URL] = url.deletingLastPathComponent().standardizedFileURL.path == MediaStore.directory.standardizedFileURL.path ? [url] : []
        let known: Set<String> = ["mp4", "mov", "m4v", "3gp"]
        if known.contains(url.pathExtension.lowercased()) {
            return PlayableFile(url: url, cleanup: cached, attachmentId: attachmentId)
        }
        let ext = (mime ?? "").contains("quicktime") ? "mov" : "mp4"
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("hey-play-\(UUID().uuidString).\(ext)")
        if (try? FileManager.default.copyItem(at: url, to: tmp)) != nil {
            // Night 3 (SEC4): the playable copy is as protected as the decrypted original (MediaStore) — readable
            // while open, its key dropped ~10 s after the phone locks.
            try? FileManager.default.setAttributes([.protectionKey: MediaStore.protection], ofItemAtPath: tmp.path)
            return PlayableFile(url: tmp, cleanup: [tmp] + cached, attachmentId: attachmentId)
        }
        return PlayableFile(url: url, cleanup: cached, attachmentId: attachmentId)
    }

    /// Deletes the temp copy and the decrypted cache copy (it is downloaded and decrypted again next time).
    func discard() {
        for u in cleanup { try? FileManager.default.removeItem(at: u) }
        if let id = attachmentId { MediaStore.remove(attachmentId: id) }
    }
}

/// Full-screen AVPlayer.
struct VideoPlayerScreen: View {
    @Environment(\.dismiss) private var dismiss
    let file: PlayableFile
    @State private var player: AVPlayer?

    var body: some View {
        ZStack(alignment: .topLeading) {
            Color.black.ignoresSafeArea()
            if let player { VideoPlayer(player: player).ignoresSafeArea() }
            IconBtn("xmark", label: "Close", tint: .white, background: Color.black.opacity(0.35)) { dismiss() }
                .padding(12)
        }
        .onAppear {
            if !CallCoordinator.shared.inCall {
                try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .moviePlayback, options: [])
                try? AVAudioSession.sharedInstance().setActive(true)
            }
            VoicePlayback.shared.stop()
            let p = AVPlayer(url: file.url)
            player = p
            p.play()
        }
        .onDisappear {
            player?.pause()
            player = nil
            file.discard()
        }
    }
}

// MARK: - files

/// File name, size and type; tap downloads, decrypts and previews it with Quick Look (share / save from there).
struct FileRow: View {
    @EnvironmentObject private var model: AppModel
    let item: MediaItem
    @State private var loading = false
    @State private var preview: PreviewFile?

    private var name: String { model.openedOf(item)?.plain?.name ?? "File" }
    private var mine: Bool { model.isMine(item) }

    var body: some View {
        Button(action: open) {
            HStack(spacing: 12) {
                ZStack {
                    RoundedRectangle(cornerRadius: 10).fill(mine ? Color.white.opacity(0.14) : HeyColors.cobaltSoft)
                    if loading { ProgressView().tint(mine ? .white : HeyColors.cobalt) } else {
                        Image(systemName: icon).foregroundColor(mine ? .white : HeyColors.cobalt)
                    }
                }
                .frame(width: 44, height: 44)
                VStack(alignment: .leading, spacing: 2) {
                    Text(name)
                        .font(HeyFont.body(15, .medium))
                        .foregroundColor(mine ? .white : HeyColors.ink)
                        .lineLimit(2)
                    Text(item.size > 0 ? HeyTime.sizeText(item.size) : "File")
                        .font(HeyFont.body(12))
                        .foregroundColor(mine ? HeyColors.onDarkMuted : HeyColors.slate)
                }
                Spacer(minLength: 0)
            }
            .frame(maxWidth: 260)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
        .disabled(loading || item.deleted || item.attachmentId == nil)
        .accessibilityLabel("File \(name)")
        .sheet(item: $preview) { f in
            QuickLookPreview(url: f.url).ignoresSafeArea()
        }
    }

    private var icon: String {
        let n = name.lowercased()
        if n.hasSuffix(".pdf") { return "doc.richtext" }
        if n.hasSuffix(".zip") { return "doc.zipper" }
        if ["png", "jpg", "jpeg", "heic", "gif"].contains((n as NSString).pathExtension) { return "photo" }
        return "doc"
    }

    private func open() {
        loading = true
        Task {
            defer { loading = false }
            do {
                preview = PreviewFile(url: try await model.download(item))
            } catch {
                model.showToast((error as? ApiError)?.message ?? "Couldn't open this file.")
            }
        }
    }
}

/// A file to preview.
struct PreviewFile: Identifiable {
    let id = UUID()
    let url: URL
}

/// QLPreviewController for one file.
struct QuickLookPreview: UIViewControllerRepresentable {
    let url: URL

    final class Coordinator: NSObject, QLPreviewControllerDataSource {
        let url: URL
        init(url: URL) { self.url = url }
        func numberOfPreviewItems(in controller: QLPreviewController) -> Int { 1 }
        func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> QLPreviewItem { url as NSURL }
    }

    func makeCoordinator() -> Coordinator { Coordinator(url: url) }

    func makeUIViewController(context: Context) -> UINavigationController {
        let ql = QLPreviewController()
        ql.dataSource = context.coordinator
        return UINavigationController(rootViewController: ql)
    }

    func updateUIViewController(_ uiViewController: UINavigationController, context: Context) {}
}
