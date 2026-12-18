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

// Hey/UI/Screens/Chat/ChatTools.swift
struct VoiceMaskSheet: View { @EnvironmentObject var model: AppModel; var body: some View { EmptyView() } }
struct NotifyModeSheet: View { @EnvironmentObject var model: AppModel; var body: some View { EmptyView() } }

// Hey/Calls/PushCenter.swift
extension AppModel { func unregisterPush() async {} }
@MainActor final class PushCenter {
    static let shared = PushCenter()
    func postLocalNotification(threadId: String?) {}
}

// Hey/UI/Screens/Chat/ChatTools.swift
struct ReportTarget: Identifiable {
    let id = UUID()
    let userId: String
    let name: String
    let ref: ChatRef?
    let selected: Int?
}
struct ReportSheet: View { @EnvironmentObject var model: AppModel; let target: ReportTarget; var body: some View { EmptyView() } }

// Screens outside the checked set (RouteView / RootView name them; signatures as in their files).
struct ChatView: View { let ref: ChatRef; var body: some View { EmptyView() } }                       // Chat/ChatView.swift
struct GroupInfoView: View { let groupId: String; var body: some View { EmptyView() } }               // Groups/GroupScreens.swift
struct CreateGroupView: View { let parentId: String?; let community: Bool; var body: some View { EmptyView() } }
struct ChatsTab: View { var body: some View { EmptyView() } }                                         // Tabs/*
struct GroupsTab: View { var body: some View { EmptyView() } }
struct PeopleTab: View { var body: some View { EmptyView() } }
struct CallsTab: View { var body: some View { EmptyView() } }
struct CallOverlay: View { var body: some View { EmptyView() } }                                      // Calls/CallScreen.swift

// Hey/UI/Screens/Tabs/PeopleTab.swift (outside the checked set)
struct InviteCodeEntry: View { @EnvironmentObject var model: AppModel; var body: some View { EmptyView() } }
