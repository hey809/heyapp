import SwiftUI

/// The screen for a pushed route (RootView's `navigationDestination`). Media-owned routes use the media hooks.
struct RouteView: View {
    let route: Route

    var body: some View {
        switch route {
        case .chat(let userId): ChatView(ref: .user(userId))
        case .groupChat(let groupId): ChatView(ref: .group(groupId))
        case .faceGate(let userId): FaceGateScreen(userId: userId)
        case .viewOnce(let messageId, let userId): ViewOnceScreen(messageId: messageId, userId: userId)
        case .profile(let userId): ProfileView(userId: userId)
        case .permissions(let userId): PermissionsView(userId: userId)
        case .groupInfo(let groupId): GroupInfoView(groupId: groupId)
        case .createGroup(let parentId, let community): CreateGroupView(parentId: parentId, community: community)
        case .me: MeView()
        case .settings: SettingsView()
        case .editProfile: EditProfileView()
        case .myCode: MyCodeView()
        case .scan(let mode, let target): ScanView(mode: mode, target: target)
        case .line(let userId): LineView(userId: userId)
        case .privacy: PrivacyView()
        case .blocked: BlockedView()
        case .linkedDevices: LinkedDevicesView()
        case .lockSettings: LockSettingsView()
        case .sos: SosView()
        case .flipHide: FlipHideView()
        case .scheduled: ScheduledView()
        case .verification: VerificationSettingsView()
        case .connections: MyConnectionsView()
        }
    }
}
