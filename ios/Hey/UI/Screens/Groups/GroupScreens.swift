import SwiftUI
import PhotosUI

// MARK: - create a group / community

/// Someone who can be picked as a member.
private struct Pick: Identifiable, Hashable {
    let id: String
    let name: String
    let hasAvatar: Bool
    let verified: Bool
    let detail: String
}

/// New group (optionally inside a community) or new community: name, description, members.
struct CreateGroupView: View {
    @EnvironmentObject var model: AppModel
    let parentId: String?
    let community: Bool
    @State private var name = ""
    @State private var description = ""
    @State private var query = ""
    @State private var chosen: [String] = []
    @State private var saving = false
    // Night 3 (IU4): a photo can be picked while creating (it was only possible afterwards, from Group info, as admin).
    @State private var photoItem: PhotosPickerItem? = nil
    @State private var photoData: Data? = nil
    @State private var photoPreview: UIImage? = nil

    private var people: [Pick] {
        let myId = model.me?.id
        var seen = Set<String>()
        var out: [Pick] = []
        let fromParent = parentId.flatMap { model.groupMembers[$0] } ?? []
        for m in fromParent where m.id != myId && seen.insert(m.id).inserted {
            out.append(Pick(id: m.id, name: m.name, hasAvatar: m.hasAvatar, verified: m.verified, detail: m.username.map { "@\($0)" } ?? ""))
        }
        for c in model.conversations.map({ $0.contact }) where c.id != myId && seen.insert(c.id).inserted {
            out.append(Pick(id: c.id, name: c.name, hasAvatar: c.hasAvatar, verified: c.verified,
                            detail: c.headline.isEmpty ? (c.username.map { "@\($0)" } ?? "") : c.headline))
        }
        return out.sorted { $0.name.lowercased() < $1.name.lowercased() }
    }

    private var title: String {
        if community { return "New community" }
        if let pid = parentId, let p = model.group(pid) { return "New group in \(p.name)" }
        return "New group"
    }

    var body: some View {
        let all = people
        let q = query.trimmingCharacters(in: .whitespaces)
        let shown = q.isEmpty ? all : all.filter { $0.name.localizedCaseInsensitiveContains(q) || $0.detail.localizedCaseInsensitiveContains(q) }
        let selected = chosen.compactMap { id in all.first { $0.id == id } }
        VStack(spacing: 0) {
            ScreenTopBar(title, onBack: { model.back() })
            ScrollView {
                LazyVStack(spacing: 0) {
                    VStack(spacing: HeySpace.md) {
                        HStack(spacing: HeySpace.md) {
                            photoButton
                            GroundField(placeholder: community ? "Community name" : "Group name", text: $name,
                                        capitalization: .words, limit: 100)
                        }
                        GroundField(placeholder: "Description (optional)", text: $description, multiline: true, limit: 1000)
                    }
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.vertical, 8)
                    SectionHeader(chosen.isEmpty ? "Add members" : "Add members · \(chosen.count) selected")
                        .accessibilityAddTraits(.isHeader)
                    if !selected.isEmpty {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 12) {
                                ForEach(selected) { p in
                                    Button { HeyMotion.animate(HeyMotion.small) { chosen.removeAll { $0 == p.id } } } label: {
                                        VStack(spacing: 4) {
                                            AvatarImage(id: p.id, name: p.name, hasPhoto: p.hasAvatar, size: 48)
                                                .overlay(alignment: .bottomTrailing) {
                                                    Image(systemName: "xmark")
                                                        .font(.system(size: 9, weight: .bold))
                                                        .foregroundColor(.white)
                                                        .frame(width: 18, height: 18)
                                                        .background(Circle().fill(HeyColors.slate))
                                                        .overlay(Circle().stroke(Color.white, lineWidth: 2))
                                                }
                                            Text(firstName(p.name)).font(HeyFont.body(12)).foregroundColor(HeyColors.ink).lineLimit(1)
                                        }
                                        .frame(width: 60)
                                    }
                                    .buttonStyle(PressFadeStyle())
                                    .accessibilityLabel("Remove \(p.name)")
                                }
                            }
                            .padding(.horizontal, HeySpace.gutter)
                            .padding(.vertical, 6)
                        }
                    }
                    if !all.isEmpty {
                        SearchField(text: $query, placeholder: "Search people")
                            .padding(.horizontal, HeySpace.gutter)
                            .padding(.vertical, 6)
                    }
                    ForEach(shown) { p in
                        let on = chosen.contains(p.id)
                        ListRow {
                            AvatarImage(id: p.id, name: p.name, hasPhoto: p.hasAvatar, size: HeySpace.listAvatar)
                        } content: {
                            RowTitle(p.name, verified: p.verified)
                            if !p.detail.isEmpty { RowSubtitle(p.detail) }
                        } trailing: {
                            SelectCheck(selected: on)
                        }
                        .onTap {
                            Haptics.selection()
                            HeyMotion.animate(HeyMotion.small) {
                                if on { chosen.removeAll { $0 == p.id } } else { chosen.append(p.id) }
                            }
                        }
                        .accessibilityAddTraits(on ? .isSelected : [])
                        .accessibilityHint(on ? "Selected. Double tap to take them out." : "Double tap to add them.")
                    }
                    if all.isEmpty {
                        EmptyState(icon: "person.2", title: "No connections yet",
                                   message: community ? "You can add members later." : "Connect with people first, then add them here.")
                    } else if shown.isEmpty {
                        EmptyState(icon: "magnifyingglass", title: "No results", message: "No one matches “\(q)”.")
                    }
                }
                .padding(.bottom, 16)
            }
            .scrollDismissesKeyboard(.interactively)
            VStack(spacing: HeySpace.sm) {
                // Night 3 (IU4): the button was simply grey with no name typed — now it says what's missing, and
                // what happens to the people picked (or that nobody has to be picked yet).
                Text(footnote(named: !name.trimmingCharacters(in: .whitespaces).isEmpty))
                    .heyFont(.subheadline)
                    .foregroundColor(HeyColors.slate)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                HeyButton(community ? "Create community" : "Create group",
                          enabled: !name.trimmingCharacters(in: .whitespaces).isEmpty, fullWidth: true,
                          loading: saving) { // busy: label stays, spinner beside it, taps ignored (not dimmed)
                    saving = true
                    let photo = photoData
                    model.createGroup(name: name, description: description, community: community, parentId: parentId, members: chosen) { g in
                        saving = false
                        Haptics.success()
                        if let photo { model.setGroupPhoto(g.id, imageData: photo) }
                        model.back()
                        model.open(.groupChat(groupId: g.id))
                    }
                }
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, HeySpace.md)
            .background(HeyColors.surface)
            .overlay(alignment: .top) { HeyDivider() }
        }
        .background(HeyColors.surface)
        .onAppear { if let pid = parentId, model.groupMembers[pid] == nil { model.loadGroup(pid) } }
        .onChange(of: model.toast) { t in if saving && t != nil { saving = false } }
        .onChange(of: photoItem) { item in
            guard let item else { return }
            Task {
                if let data = try? await item.loadTransferable(type: Data.self), let img = UIImage(data: data) {
                    photoData = data
                    photoPreview = img
                } else {
                    model.showToast("Couldn't read that photo")
                }
                photoItem = nil
            }
        }
    }

    private func footnote(named: Bool) -> String {
        let what = community ? "community" : "group"
        if !named { return "Give your \(what) a name to continue." }
        if chosen.isEmpty { return "You can add people now or later." }
        return "\(peopleText(chosen.count)) will be added with you."
    }

    /// 52 pt round photo slot beside the name: camera icon until a photo is picked, then the photo.
    private var photoButton: some View {
        PhotosPicker(selection: $photoItem, matching: .images) {
            ZStack {
                if let photoPreview {
                    Image(uiImage: photoPreview).resizable().scaledToFill()
                } else {
                    Image(systemName: "camera.fill")
                        .font(.system(size: 20))
                        .foregroundColor(HeyColors.cobalt)
                }
            }
            .frame(width: 52, height: 52)
            .background(Circle().fill(HeyColors.cobaltSoft))
            .clipShape(Circle())
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel(photoPreview == nil ? "Add a photo" : "Change photo")
    }
}

// MARK: - group info

/// Group / community info: photo, name, members (admin actions), community groups, disappearing, mute, leave.
struct GroupInfoView: View {
    @EnvironmentObject var model: AppModel
    let groupId: String
    @State private var editing = false
    @State private var adding = false
    @State private var memberSheet: GroupMember? = nil
    @State private var disappearSheet = false
    @State private var confirm: ConfirmSpec? = nil
    @State private var photoItem: PhotosPickerItem? = nil

    var body: some View {
        let g = model.group(groupId)
        VStack(spacing: 0) {
            ScreenTopBar(g?.isCommunity == true ? "Community info" : "Group info", onBack: { model.back() }) {
                if g?.isAdmin == true {
                    IconBtn("pencil", label: "Edit name and description", tint: .white) { editing = true }
                }
            }
            if let g {
                content(g)
            } else {
                LoadingState()
            }
        }
        .background(HeyColors.surface)
        .confirmAlert($confirm)
        .heySheet(isPresented: $editing) {
            if let g { EditGroupSheet(group: g).environmentObject(model) }
        }
        .heySheet(isPresented: $adding) { AddMembersSheet(groupId: groupId).environmentObject(model) }
        .heySheet(isPresented: $disappearSheet) { DisappearSheet(ref: .group(groupId)).environmentObject(model) }
        .heySheet(item: $memberSheet) { m in memberActions(m, g) }
        .onChange(of: photoItem) { item in
            guard let item else { return }
            photoItem = nil
            Task {
                if let data = try? await item.loadTransferable(type: Data.self) { model.setGroupPhoto(groupId, imageData: data) }
                else { model.showToast("Couldn't read that photo") }
            }
        }
    }

    private func content(_ g: HeyGroup) -> some View {
        let myId = model.me?.id
        let members = (model.groupMembers[groupId] ?? []).sorted { a, b in
            if (a.id == myId) != (b.id == myId) { return a.id == myId }
            if (a.role == "admin") != (b.role == "admin") { return a.role == "admin" }
            return a.name.lowercased() < b.name.lowercased()
        }
        let count = members.isEmpty ? g.memberCount : members.count
        let muted = model.mutedChats.contains(groupId)
        return ScrollView {
            LazyVStack(spacing: 0) {
                headerBlock(g, count: count)
                actionsBlock(g, muted: muted)
                if g.isMember && !g.isCommunity {
                    SettingsRow(icon: "timer", title: "Disappearing messages", subtitle: disappearLabel(g.disappearingSeconds)) {
                        disappearSheet = true
                    }
                }
                if g.isCommunity && (!g.groups.isEmpty || g.isAdmin) {
                    SectionHeader("Groups in this community")
                    if g.isAdmin {
                        AddRow(label: "Add group") { model.open(.createGroup(parentId: groupId, community: false)) }
                    }
                    ForEach(g.groups) { child in
                        ListRow {
                            GroupAvatarView(group: child)
                        } content: {
                            RowTitle(child.name)
                            RowSubtitle(membersText(child.memberCount))
                        } trailing: {
                            if !child.isMember { Chip(label: "Join", bg: HeyColors.cobaltSoft, fg: HeyColors.cobaltDeep) }
                        }
                        .onTap {
                            if child.isMember { model.open(.groupChat(groupId: child.id)) } else { model.open(.groupInfo(groupId: child.id)) }
                        }
                    }
                }
                SectionHeader(membersText(count))
                if g.isAdmin {
                    AddRow(label: "Add members", icon: "person.badge.plus") { adding = true }
                }
                ForEach(members) { m in
                    let isMe = m.id == myId
                    ListRow {
                        AvatarImage(id: m.id, name: m.name, hasPhoto: m.hasAvatar, size: HeySpace.listAvatar,
                                    online: !isMe && model.isOnline(m.id, fallback: m.online))
                    } content: {
                        RowTitle(isMe ? "You" : m.name, verified: m.verified)
                        if let u = m.username, !u.isEmpty { RowSubtitle("@\(u)") }
                    } trailing: {
                        if m.role == "admin" { Chip(label: "Admin", bg: HeyColors.cobaltSoft, fg: HeyColors.cobaltDeep) }
                    }
                    .onTap { if !isMe { memberSheet = m } }
                    .accessibilityHint(isMe ? "" : "Shows what you can do")
                }
                if g.isMember {
                    HeyDivider().padding(.top, 12)
                    SettingsRow(icon: "rectangle.portrait.and.arrow.right", title: g.isCommunity ? "Leave community" : "Leave group",
                                danger: true) {
                        confirm = ConfirmSpec(title: "Leave \(g.name)?", message: "You'll stop getting its messages. An admin can add you back.",
                                              confirmLabel: "Leave") { model.leaveGroup(groupId) }
                    }
                }
            }
            .padding(.bottom, 32)
        }
        .refreshable { model.loadGroup(groupId) }
    }

    private func headerBlock(_ g: HeyGroup, count: Int) -> some View {
        VStack(spacing: 6) {
            ZStack(alignment: .bottomTrailing) {
                GroupAvatarView(group: g, size: 96)
                if g.isAdmin {
                    PhotosPicker(selection: $photoItem, matching: .images) {
                        Image(systemName: "camera.fill")
                            .font(.system(size: 12))
                            .foregroundColor(.white)
                            .frame(width: 30, height: 30)
                            .background(Circle().fill(HeyColors.ink))
                            .overlay(Circle().stroke(Color.white, lineWidth: 2))
                            .frame(width: 44, height: 44, alignment: .bottomTrailing)
                    }
                    .accessibilityLabel("Change group photo")
                    .offset(x: 8, y: 8)
                }
            }
            .padding(.top, 20)
            Text(g.name)
                .font(HeyFont.display(HeyType.hero, relativeTo: .title))
                .foregroundColor(HeyColors.ink)
                .multilineTextAlignment(.center)
                .lineLimit(2)
                .padding(.top, 8)
            Text("\(g.isCommunity ? "Community" : "Group") · \(membersText(count))")
                .font(HeyFont.body(HeyType.secondary))
                .foregroundColor(HeyColors.slate)
            if !g.description.isEmpty {
                Text(g.description)
                    .font(HeyFont.body(15))
                    .foregroundColor(HeyColors.ink)
                    .multilineTextAlignment(.center)
                    .padding(.top, 4)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 24)
        .padding(.bottom, 12)
    }

    @ViewBuilder private func actionsBlock(_ g: HeyGroup, muted: Bool) -> some View {
        if !g.isMember {
            HeyButton(g.isCommunity ? "Join community" : "Join group", fullWidth: true) { model.joinGroup(groupId) }
                .padding(.horizontal, HeySpace.gutter)
                .padding(.vertical, 8)
        } else {
            HStack(spacing: 8) {
                SheetAction(icon: g.isCommunity ? "megaphone" : "bubble.left", label: g.isCommunity ? "Announcements" : "Message") { openChat() }
                if g.isAdmin {
                    SheetAction(icon: "person.badge.plus", label: "Add members") { adding = true }
                }
                SheetAction(icon: muted ? "bell" : "bell.slash", label: muted ? "Unmute" : "Mute") { model.toggleMute(groupId) }
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.bottom, 8)
        }
    }

    /// Came here from the chat? Go back to it instead of stacking a second copy.
    private func openChat() {
        let below = model.path.dropLast().last
        if below == .groupChat(groupId: groupId) { model.back() } else { model.open(.groupChat(groupId: groupId)) }
    }

    private func memberActions(_ m: GroupMember, _ g: HeyGroup?) -> some View {
        MemberActionsSheet(member: m, group: g) { action in
            switch action {
            case .remove:
                confirm = ConfirmSpec(title: "Remove \(firstName(m.name))?",
                                      message: "They'll stop getting messages from \(g?.name ?? "this group").",
                                      confirmLabel: "Remove") { model.removeGroupMember(groupId, userId: m.id) }
            case .makeAdmin:
                model.makeGroupAdmin(groupId, userId: m.id)
            case .profile:
                model.open(.profile(userId: m.id))
            case .message:
                model.open(.chat(userId: m.id))
            }
        }
        .environmentObject(model)
    }
}

/// What can be done to one member.
private enum MemberAction { case message, profile, makeAdmin, remove }

private struct MemberActionsSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let member: GroupMember
    let group: HeyGroup?
    let onAction: (MemberAction) -> Void

    var body: some View {
        VStack(spacing: 0) {
            SheetTitleRow(member.name) { AvatarImage(id: member.id, name: member.name, hasPhoto: member.hasAvatar, size: 40) }
            // Night 3 (IU4): message a member straight from the group (it took profile → Message).
            if model.isConnected(member.id) && !model.isSelf(member.id) {
                SettingsRow(icon: "bubble.left", title: "Message \(firstName(member.name))") { run(.message) }
            }
            SettingsRow(icon: "person", title: "View profile") { run(.profile) }
            if group?.isAdmin == true && member.role != "admin" {
                SettingsRow(icon: "person.badge.shield.checkmark", title: "Make admin") { run(.makeAdmin) }
            }
            if group?.isAdmin == true {
                SettingsRow(icon: "person.badge.minus", title: group?.isCommunity == true ? "Remove from community" : "Remove from group",
                            danger: true) { run(.remove) }
            }
            Spacer(minLength: 0)
        }
    }

    private func run(_ a: MemberAction) {
        dismiss()
        // let the sheet go before a confirm or a push
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { onAction(a) }
    }
}

/// Admins: rename / re-describe.
private struct EditGroupSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let group: HeyGroup
    @State private var name = ""
    @State private var description = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            SheetHeading(group.isCommunity ? "Edit community" : "Edit group").padding(.horizontal, -HeySpace.gutter)
            GroundField(placeholder: "Name", text: $name, capitalization: .words, limit: 100)
            GroundField(placeholder: "Description (optional)", text: $description, multiline: true, limit: 1000)
            HeyButton("Save", enabled: !name.trimmingCharacters(in: .whitespaces).isEmpty, fullWidth: true) {
                model.editGroup(group.id, name: name, description: description)
                dismiss()
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, HeySpace.gutter)
        .onAppear {
            name = group.name
            description = group.description
        }
    }
}

/// Admins: pick connections to add.
private struct AddMembersSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let groupId: String
    @State private var picked: [String] = []
    @State private var query = ""

    var body: some View {
        let members = Set((model.groupMembers[groupId] ?? []).map { $0.id })
        let candidates = model.conversations.map { $0.contact }
            .filter { !model.isSelf($0.id) && !members.contains($0.id) }
            .sorted { $0.name.lowercased() < $1.name.lowercased() }
        let q = query.trimmingCharacters(in: .whitespaces)
        // Night 3 (IU4): searchable like the create flow (a long connection list had no search here).
        let shown = q.isEmpty ? candidates : candidates.filter {
            $0.name.localizedCaseInsensitiveContains(q) || ($0.username ?? "").localizedCaseInsensitiveContains(q)
        }
        VStack(spacing: 0) {
            SheetHeading("Add members")
            if candidates.isEmpty {
                // Night 2: with no connections at all, "already here" was simply untrue.
                let anyConnections = model.conversations.contains { !model.isSelf($0.contact.id) }
                EmptyState(icon: "person.2", title: "No one to add",
                           message: anyConnections ? "All your connections are already here."
                                                   : "Connect with people first, then add them here.")
                Spacer(minLength: 0)
            } else {
                if candidates.count > 6 {
                    SearchField(text: $query, placeholder: "Search people")
                        .padding(.horizontal, HeySpace.gutter)
                        .padding(.vertical, HeySpace.xs)
                }
                ScrollView {
                    LazyVStack(spacing: 0) {
                        if shown.isEmpty {
                            EmptyState(icon: "magnifyingglass", title: "No results", message: "No one matches “\(q)”.")
                        }
                        ForEach(shown) { c in
                            let on = picked.contains(c.id)
                            ListRow {
                                AvatarImage(id: c.id, name: c.name, hasPhoto: c.hasAvatar, size: HeySpace.listAvatar)
                            } content: {
                                RowTitle(c.name, verified: c.verified)
                                if !c.headline.isEmpty { RowSubtitle(c.headline) }
                            } trailing: {
                                SelectCheck(selected: on)
                            }
                            .onTap {
                                Haptics.selection()
                                if on { picked.removeAll { $0 == c.id } } else { picked.append(c.id) }
                            }
                            .accessibilityAddTraits(on ? .isSelected : [])
                        }
                    }
                }
                HeyButton(picked.isEmpty ? "Add" : "Add \(picked.count)", enabled: !picked.isEmpty, fullWidth: true) {
                    model.addGroupMembers(groupId, ids: picked)
                    dismiss()
                }
                .padding(.horizontal, HeySpace.gutter)
                .padding(.top, 8)
            }
        }
    }
}
