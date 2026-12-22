import SwiftUI

/// One-line preview of a group's last message, from the text this phone decrypted (system lines are server-made).
/// `@MainActor` because it reads AppModel, which is main-actor isolated (first real Xcode build).
@MainActor
func groupPreview(_ model: AppModel, _ m: GroupMessage?) -> String {
    guard let m else { return "No messages yet" }
    if model.clearedBefore("g:\(m.groupId)", m.createdAt) { return "" }
    if m.kind == "system" { return m.text ?? "" }
    let senderFirst = m.senderName.split(separator: " ").first.map(String.init) ?? ""
    let who: String
    if let sid = m.senderId, sid == model.me?.id { who = "You: " }
    else if !senderFirst.isEmpty { who = "\(senderFirst): " }
    else { who = "" }
    if m.deleted { return who + "Message deleted" }
    return who + model.previewText(model.openedOf(m), kind: m.kind)
}

/**
 * Groups tab: communities (header row + their groups indented, "Add group" for admins), then plain groups. Tap opens
 * the chat (or the info page to join); swipe or long-press to mute; FAB → New group / New community.
 */
struct GroupsTab: View {
    @EnvironmentObject var model: AppModel
    @State private var actionsFor: HeyGroup? = nil
    @State private var newSheet = false

    var body: some View {
        // location-locked groups (5.1 §8) are hidden on this phone away from their place
        let visible = model.groups.filter { !model.lockedOut("g:\($0.id)") }.map { c -> HeyGroup in
            var x = c
            x.groups = c.groups.filter { !model.lockedOut("g:\($0.id)") }
            return x
        }
        let communities = visible.filter { $0.isCommunity }
        let childIds = Set(communities.flatMap { $0.groups.map { $0.id } })
        let plain = visible.filter { !$0.isCommunity && !childIds.contains($0.id) }

        ZStack(alignment: .bottomTrailing) {
            VStack(spacing: 0) {
                TabTopBar("Groups") { TabMenu() }
                if visible.isEmpty && !model.groupsLoaded {
                    LoadingState(skeleton: .square) // night 3 (pass 2): the list's shape, not "No groups yet", while it loads
                } else if visible.isEmpty {
                    ScrollView {
                        EmptyState(icon: "person.3", title: "No groups yet", message: "Start a group with your connections.",
                                   actionLabel: "New group") { model.open(.createGroup(parentId: nil, community: false)) }
                    }
                    .refreshable { model.refreshGroups() }
                } else {
                    List {
                        ForEach(communities) { c in
                            Section {
                                groupRow(c, indent: false)
                                ForEach(c.groups) { child in groupRow(child, indent: true) }
                                if c.isAdmin {
                                    AddRow(label: "Add group", leadingInset: 80) { model.open(.createGroup(parentId: c.id, community: false)) }
                                        .listRowInsets(EdgeInsets())
                                        .listRowSeparator(.hidden)
                                }
                            }
                        }
                        if !plain.isEmpty {
                            Section {
                                ForEach(plain) { g in groupRow(g, indent: false) }
                            }
                        }
                        Color.clear.frame(height: HeySpace.listBottomPadding)
                            .listRowInsets(EdgeInsets())
                            .listRowSeparator(.hidden)
                    }
                    .listStyle(.plain)
                    .scrollContentBackground(.hidden)
                    .background(HeyColors.surface)
                    .refreshable { model.refreshGroups() }
                }
            }
            Fab("person.2.badge.plus", label: "New group") { newSheet = true }
        }
        .background(HeyColors.surface)
        .onAppear { model.refreshGroups() }
        .heySheet(item: $actionsFor) { g in GroupActionsSheet(group: g).environmentObject(model) }
        .heySheet(isPresented: $newSheet) {
            VStack(spacing: 0) {
                SettingsRow(icon: "person.2", title: "New group", subtitle: "Chat with a few people") {
                    newSheet = false
                    model.open(.createGroup(parentId: nil, community: false))
                }
                SettingsRow(icon: "megaphone", title: "New community", subtitle: "Groups and announcements under one name") {
                    newSheet = false
                    model.open(.createGroup(parentId: nil, community: true))
                }
            }
        }
    }

    /// A member opens the chat (a community's is its announcements); otherwise the info page, to join.
    private func open(_ g: HeyGroup) {
        if g.isMember { model.open(.groupChat(groupId: g.id)) } else { model.open(.groupInfo(groupId: g.id)) }
    }

    private func groupRow(_ g: HeyGroup, indent: Bool) -> some View {
        let muted = model.mutedChats.contains(g.id)
        let subtitle: String = {
            if g.isCommunity { return "Community · \(membersText(g.memberCount))" }
            if !g.isMember { return "Not joined · \(membersText(g.memberCount))" }
            return groupPreview(model, g.lastMessage)
        }()
        return ListRow {
            GroupAvatarView(group: g, size: indent ? 40 : HeySpace.listAvatar)
        } content: {
            RowTitle(g.name)
            RowSubtitle(subtitle)
        } trailing: {
            if g.isMember {
                Text(HeyTime.shortTime(g.lastMessage?.createdAt ?? g.createdAt))
                    .font(HeyFont.body(HeyType.caption, g.unread > 0 ? .semibold : .regular, relativeTo: .caption))
                    .foregroundColor(g.unread > 0 ? HeyColors.cobalt : HeyColors.slateLight)
                HStack(spacing: 4) {
                    if muted { Image(systemName: "bell.slash.fill").font(.system(size: 12)).foregroundColor(HeyColors.slate).accessibilityLabel("Muted") }
                    UnreadBadge(count: g.unread, muted: muted) // night 3: a muted group's count doesn't ask for attention
                }
                .frame(minHeight: 20)
            } else {
                Chip(label: "Join", bg: HeyColors.cobaltSoft, fg: HeyColors.cobaltDeep)
            }
        }
        .onTap { open(g) }
        .onLongPress {
            Haptics.press()
            actionsFor = g
        }
        .padding(.leading, indent ? 64 : 0)
        .overlay(alignment: .bottom) { InsetDivider(leading: indent ? 144 : 80) }
        .listRowInsets(EdgeInsets())
        .listRowSeparator(.hidden)
        .listRowBackground(HeyColors.surface)
        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
            if g.isMember {
                Button { model.toggleMute(g.id) } label: {
                    Label(muted ? "Unmute" : "Mute", systemImage: muted ? "bell" : "bell.slash")
                }
                .tint(HeyColors.inkSoft)
            }
            Button { model.open(.groupInfo(groupId: g.id)) } label: { Label("Info", systemImage: "info.circle") }
                .tint(HeyColors.slate)
        }
    }
}

/// Long-press on a group: mute, info.
private struct GroupActionsSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let group: HeyGroup

    var body: some View {
        let muted = model.mutedChats.contains(group.id)
        VStack(spacing: 0) {
            SheetTitleRow(group.name) { GroupAvatarView(group: group, size: 40) }
            if group.isMember {
                SettingsRow(icon: muted ? "bell" : "bell.slash", title: muted ? "Unmute" : "Mute") {
                    dismiss(); model.toggleMute(group.id)
                }
            }
            SettingsRow(icon: "info.circle", title: group.isCommunity ? "Community info" : "Group info") {
                dismiss(); model.open(.groupInfo(groupId: group.id))
            }
            Spacer(minLength: 0)
        }
    }
}
