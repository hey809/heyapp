import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

extension View {
    /**
     * The attachment sheet for a chat composer: Photo or video (PhotosPicker), Camera (photo or video), Document
     * (Files), and — in 1:1 chats — View-once photo. Everything is encrypted and uploaded by AppModel; progress shows
     * through `model.sending`.
     */
    func mediaAttachSheet(isPresented: Binding<Bool>, chat: ChatRef) -> some View {
        modifier(MediaAttachModifier(isPresented: isPresented, chat: chat))
    }
}

private struct MediaAttachModifier: ViewModifier {
    @EnvironmentObject private var model: AppModel
    @Binding var isPresented: Bool
    let chat: ChatRef

    @State private var pickLibrary = false
    @State private var pickViewOnce = false
    @State private var libraryItem: PhotosPickerItem?
    @State private var viewOnceItem: PhotosPickerItem?
    @State private var camera = false
    @State private var files = false

    private var canViewOnce: Bool { !chat.isGroup && !(chat.userId.map(model.isSelf) ?? true) }

    func body(content: Content) -> some View {
        content
            .heySheet(isPresented: $isPresented) {
                VStack(spacing: 8) {
                    Text("Send").font(HeyFont.body(17, .semibold)).foregroundColor(HeyColors.ink)
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: canViewOnce ? 4 : 3)) {
                        SheetAction(icon: "photo.on.rectangle", label: "Photo or video") { after { pickLibrary = true } }
                        SheetAction(icon: "camera", label: "Camera") { after { openCamera() } }
                        SheetAction(icon: "doc", label: "Document") { after { files = true } }
                        if canViewOnce {
                            SheetAction(icon: "1.circle", label: "View once") { after { pickViewOnce = true } }
                        }
                    }
                    .padding(.horizontal, 12)
                    Text("Encrypted on this phone before it's uploaded.")
                        .font(HeyFont.body(12))
                        .foregroundColor(HeyColors.slate)
                        .padding(.top, 4)
                }
            }
            .photosPicker(isPresented: $pickLibrary, selection: $libraryItem, matching: .any(of: [.images, .videos]))
            .photosPicker(isPresented: $pickViewOnce, selection: $viewOnceItem, matching: .images)
            .onChange(of: libraryItem) { item in
                guard let item else { return }
                model.sendPicked(item, to: chat)
                libraryItem = nil
            }
            .onChange(of: viewOnceItem) { item in
                guard let item else { return }
                model.sendPicked(item, to: chat, viewOnce: true)
                viewOnceItem = nil
            }
            .fileImporter(isPresented: $files, allowedContentTypes: [.item], allowsMultipleSelection: false) { result in
                if case .success(let urls) = result, let url = urls.first { model.sendDocument(url, to: chat) }
            }
            .fullScreenCover(isPresented: $camera) {
                CameraCapture { result in
                    camera = false
                    switch result {
                    case .photo(let img): model.sendCameraPhoto(img, to: chat)
                    case .video(let url): model.run { [model] in try await model.sendVideoFile(url, to: chat) }
                    case .cancelled: break
                    }
                }
                .ignoresSafeArea()
                .portraitOnly() // Day 4: the system camera is laid out for portrait
            }
    }

    /// Closes the sheet first: two sheets can't be up at once.
    private func after(_ action: @escaping () -> Void) {
        isPresented = false
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 450_000_000)
            action()
        }
    }

    private func openCamera() {
        guard UIImagePickerController.isSourceTypeAvailable(.camera) else { model.showToast("This device has no camera."); return }
        Task {
            if await model.cameraAllowed() { camera = true } else {
                model.showToast("Allow the camera for Hey in Settings to take photos.")
            }
        }
    }
}

/// The system camera (photo or up to 3 minutes of video, medium quality). Day 4 (D4): `photosOnly` offers no video
/// mode at all (the profile photo).
struct CameraCapture: UIViewControllerRepresentable {
    enum Result {
        case photo(UIImage)
        case video(URL)
        case cancelled
    }

    var photosOnly: Bool = false
    let done: (Result) -> Void

    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let done: (Result) -> Void
        init(done: @escaping (Result) -> Void) { self.done = done }

        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            if let url = info[.mediaURL] as? URL {
                // The picker deletes its file when it goes away: keep a copy until it's sent.
                let dst = FileManager.default.temporaryDirectory.appendingPathComponent("hey-cam-\(UUID().uuidString).\(url.pathExtension.isEmpty ? "mov" : url.pathExtension)")
                if (try? FileManager.default.copyItem(at: url, to: dst)) != nil { done(.video(dst)) } else { done(.cancelled) }
            } else if let img = info[.originalImage] as? UIImage {
                done(.photo(img))
            } else {
                done(.cancelled)
            }
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { done(.cancelled) }
    }

    func makeCoordinator() -> Coordinator { Coordinator(done: done) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let p = UIImagePickerController()
        p.sourceType = .camera
        p.mediaTypes = photosOnly ? [UTType.image.identifier] : [UTType.image.identifier, UTType.movie.identifier]
        p.videoQuality = .typeMedium
        p.videoMaximumDuration = 180
        p.delegate = context.coordinator
        return p
    }

    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}
}
