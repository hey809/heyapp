// Stand-ins for app code OUTSIDE the checked file set (other screens, calls, push, media helpers), with the real
// signatures copied from their files. The checked files only see these names; their real code is not checked here.
import SwiftUI

// Hey/Media/AppModel+Media.swift
enum MediaItem: Hashable {
    case direct(Message)
    case group(GroupMessage)
}
extension AppModel {
    func openAppSettings() {}
    func cameraAllowed() async -> Bool { true }
    func isMine(_ item: MediaItem) -> Bool { false }
}


// Hey/Calls/PushCenter.swift
extension AppModel { func unregisterPush() async {} }
@MainActor final class PushCenter {
    static let shared = PushCenter()
    func postLocalNotification(threadId: String?) {}
}


// Screens outside the checked set (RouteView / RootView name them; signatures as in their files).
struct GroupsTab: View { var body: some View { EmptyView() } }
// Day 4 (D4): PeopleTab (and its InviteCodeEntry) are checked now (run.sh), so their stand-ins are gone.
struct CallOverlay: View { var body: some View { EmptyView() } }                                      // Calls/CallScreen.swift


// Night 3 pass 2 (IU1): names ChatView reaches outside the checked set (signatures as in their files).
import PhotosUI
// Hey/Media/AppModel+Media.swift
extension AppModel {
    func sendPicked(_ item: PhotosPickerItem, to ref: ChatRef, viewOnce: Bool = false) {}
    func sendDocument(_ url: URL, to ref: ChatRef) {}
}
// Hey/Media/VoiceRecorderBar.swift
struct VoiceRecorderBar: View {
    let chat: ChatRef
    var onClose: (() -> Void)? = nil
    init(chat: ChatRef, onClose: (() -> Void)? = nil) { self.chat = chat; self.onClose = onClose }
    var body: some View { EmptyView() }
}
// Hey/Media/MediaBubbleContent.swift, Hey/Media/VoiceNoteBubble.swift (Bubbles.swift)
struct MediaBubbleContent: View {
    init(message: Message, showCaption: Bool = false) {}
    init(message: GroupMessage, showCaption: Bool = false) {}
    var body: some View { EmptyView() }
}
struct VoiceNoteBubble: View {
    init(message: Message) {}
    init(message: GroupMessage) {}
    var body: some View { EmptyView() }
}
// Day 4 (D4): Hey/Media/AttachSheet.swift's system camera, used by the profile photo options (ProfileScreens.swift).
struct CameraCapture: View {
    enum Result {
        case photo(UIImage)
        case video(URL)
        case cancelled
    }
    var photosOnly: Bool = false
    let done: (Result) -> Void
    var body: some View { EmptyView() }
}
// UIKit's picker, which the UIKit stub doesn't have: only the camera check is used outside AttachSheet.swift.
final class UIImagePickerController {
    enum SourceType { case photoLibrary, camera, savedPhotosAlbum }
    static func isSourceTypeAvailable(_ sourceType: SourceType) -> Bool { true }
}

// Day 4 (D2): Hey/Calls/PushCenter.swift (outside the checked set); Hey/App/OrientationLock.swift extends it.
final class HeyAppDelegate: NSObject, UIApplicationDelegate {}
