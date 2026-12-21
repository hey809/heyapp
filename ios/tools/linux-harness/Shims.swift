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
struct PeopleTab: View { var body: some View { EmptyView() } }
struct CallOverlay: View { var body: some View { EmptyView() } }                                      // Calls/CallScreen.swift

// Hey/UI/Screens/Tabs/PeopleTab.swift (outside the checked set)
struct InviteCodeEntry: View { @EnvironmentObject var model: AppModel; var body: some View { EmptyView() } }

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
