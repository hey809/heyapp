import SwiftUI

/// One-line preview of a chat's last message, from the text this phone decrypted (never from the server).
@MainActor  // reads AppModel, which is main-actor isolated
func chatPreview(_ model: AppModel, _ m: Message?, selfChat: Bool) -> String {
    guard let m else { return selfChat ? "Message yourself" : "Connected. Say hey!" }
    let myId = model.me?.id
    let other = m.senderId == myId ? m.recipientId : m.senderId
    if model.clearedBefore("u:\(other)", m.createdAt) { return "" } // cleared on this phone (/clear)
    let who = (m.senderId == myId && !selfChat) ? "You: " : ""
    if m.deleted { return who + "Message deleted" }
    if m.kind == "viewonce" {
        // 7.3 B: destroyed while open — say which it was (`ViewOnceFlag`, tested in HeyTests/CoreTests).
        if let line = ViewOnceFlag.chatPreview(reason: m.flag) { return who + line }
        return who + (m.opened ? "Photo · opened" : "Photo · view once")
    }
    return who + model.previewText(model.openedOf(m), kind: m.kind)
}

/**
 * Chats tab: search, All / Unread, pinned first, muted marked, decrypted previews, "typing…", swipe to pin / mute /
 * mark read, long-press actions, and the New chat sheet (Message yourself, New group, New community, connections).
 */
struct ChatsTab: View {
    @EnvironmentObject var model: AppModel
    @State private var searching = false
    @State private var query = ""
    @State private var unreadOnly = false
    @State private var actionsFor: Contact? = nil
    @State private var newChat = false

    private var shown: [Conversation] {
        let q = query.trimmingCharacters(in: .whitespaces)
        // Night 3: search also finds a word in the last message (decrypted on this phone), not only the name.
        return model.orderedConversations.filter { c in
            (!unreadOnly || c.unread > 0) && (q.isEmpty || displayName(c.contact).localizedCaseInsensitiveContains(q)
                || chatPreview(model, c.lastMessage, selfChat: model.isSelf(c.contact.id)).localizedCaseInsensitiveContains(q))
        }
    }

    private func displayName(_ c: Contact) -> String { model.isSelf(c.id) ? "You" : c.name }

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            VStack(spacing: 0) {
                TabTopBar("Hey") {
                    IconBtn(searching ? "xmark" : "magnifyingglass", label: searching ? "Close search" : "Search chats", tint: .white) {
                        withAnimation(HeyMotion.small) {
                            if searching { query = "" }
                            searching.toggle()
                        }
                    }
                    TabMenu()
                }
                if searching {
                    SearchField(text: $query, placeholder: "Search chats", autoFocus: true)
                        .padding(.horizontal, HeySpace.gutter)
                        .padding(.vertical, 8)
                        .background(HeyColors.surface)
                }
                if model.loaded && !model.isLive {
                    ConnectionNotice() // 8.1: says what being disconnected means, not just the word "Connecting…"
                }
                if !model.orderedConversations.isEmpty {
                    HStack(spacing: 8) {
                        FilterPill(label: "All", selected: !unreadOnly) { unreadOnly = false }
                        FilterPill(label: "Unread", selected: unreadOnly) { unreadOnly = true }
                        Spacer()
                    }
                    .padding(.horizontal, HeySpace.gutter)
                }
                list
            }
            Fab("square.and.pencil", label: "New chat") { newChat = true }
        }
        .background(HeyColors.surface)
        .heySheet(item: $actionsFor) { c in ChatActionsSheet(contact: c).environmentObject(model) }
        .heySheet(isPresented: $newChat) { NewChatSheet().environmentObject(model) }
    }

    @ViewBuilder private var list: some View {
        let all = model.orderedConversations
        let rows = shown
        if all.isEmpty {
            if model.loaded {
                ScrollView {
                    EmptyState(icon: "bubble.left.and.bubble.right", title: "No chats yet",
                               message: "Chats appear here once someone accepts your request.",
                               actionLabel: "Find people") { model.tab = .people }
                }
                .refreshable { model.refreshAll() }
            } else {
                LoadingState(skeleton: .circle) // night 3: rows in the list's shape instead of a spinner
            }
        } else if rows.isEmpty {
            ScrollView {
                if !query.trimmingCharacters(in: .whitespaces).isEmpty {
                    EmptyState(icon: "magnifyingglass", title: "No results", message: "No chats match “\(query)”.")
                } else {
                    EmptyState(icon: "checkmark.circle", title: "No unread chats", message: "You're all caught up.")
                }
            }
        } else {
            List {
                ForEach(rows) { c in
                    row(c)
                        .listRowInsets(EdgeInsets())
                        .listRowSeparator(.hidden)
                        .listRowBackground(HeyColors.surface)
                        .swipeActions(edge: .leading, allowsFullSwipe: true) {
                            if c.unread > 0 {
                                Button { model.loadThread(c.contact.id) } label: { Label("Read", systemImage: "envelope.open") }
                                    .tint(HeyColors.cobalt)
                            }
                            Button { model.togglePinChat(c.contact.id) } label: {
                                let pinned = model.pinnedChats.contains(c.contact.id)
                                Label(pinned ? "Unpin" : "Pin", systemImage: pinned ? "pin.slash" : "pin")
                            }
                            .tint(HeyColors.slate)
                        }
                        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                            // Night 3: "More" opens the same actions as a long-press (view profile, mark read…).
                            Button { actionsFor = c.contact } label: { Label("More", systemImage: "ellipsis") }
                                .tint(HeyColors.slate)
                            Button { model.toggleMute(c.contact.id) } label: {
                                let muted = model.mutedChats.contains(c.contact.id)
                                Label(muted ? "Unmute" : "Mute", systemImage: muted ? "bell" : "bell.slash")
                            }
                            .tint(HeyColors.inkSoft)
                        }
                }
                Color.clear.frame(height: HeySpace.listBottomPadding)
                    .listRowInsets(EdgeInsets())
                    .listRowSeparator(.hidden)
                    .listRowBackground(HeyColors.surface)
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .background(HeyColors.surface)
            .refreshable { model.refreshAll() }
        }
    }

    private func row(_ c: Conversation) -> some View {
        let contact = c.contact
        let selfChat = model.isSelf(contact.id)
        let last = c.lastMessage
        let typing = !selfChat && model.typing[contact.id] == true
        let camera = last.map { !$0.deleted && $0.kind == "viewonce" && $0.viewOnceDestroyed } ?? false
        let pinned = model.pinnedChats.contains(contact.id)
        let muted = model.mutedChats.contains(contact.id)
        let me = model.me
        return ListRow {
            AvatarImage(id: contact.id, name: contact.name,
                        hasPhoto: selfChat ? (me?.hasAvatar ?? false) : contact.hasAvatar,
                        size: HeySpace.listAvatar,
                        online: !selfChat && model.isOnline(contact.id, fallback: contact.online))
        } content: {
            // In chats the seal means the LINE is verified on this phone (codes compared) — so that, and not
            // "Verified", is what VoiceOver says here.
            RowTitle(displayName(contact), verified: model.lineVerified(contact.id), sealText: "Line sealed")
            if typing {
                RowSubtitle("typing…", color: HeyColors.cobalt, weight: .medium)
            } else if camera {
                RowSubtitle("Camera detected", color: HeyColors.danger, weight: .medium)
            } else if model.lineReissued(contact.id) {
                RowSubtitle("\(contact.first)'s line was re-issued", color: HeyColors.danger, weight: .medium)
            } else {
                // Night 3: my last message carries its ticks here too (sent ✓ / read ✓✓, as in the chat), and an
                // unread chat's preview is Ink, so the chats waiting for me stand out from the rest.
                HStack(spacing: 4) {
                    if let last, !selfChat, !last.deleted, last.senderId == me?.id, last.kind != "viewonce" {
                        let read = last.read || last.opened
                        ZStack(alignment: .leading) {
                            Image(systemName: "checkmark")
                            if read { Image(systemName: "checkmark").offset(x: 5) }
                        }
                        .font(.system(size: 11, weight: .bold))
                        .foregroundColor(read ? HeyColors.cobalt : HeyColors.slateLight)
                        .frame(width: read ? 18 : 13, alignment: .leading)
                        .accessibilityElement()
                        .accessibilityLabel(read ? "Read" : "Sent")
                    }
                    RowSubtitle(chatPreview(model, last, selfChat: selfChat),
                                color: c.unread > 0 && !muted ? HeyColors.ink : HeyColors.slate)
                }
            }
        } trailing: {
            // A muted chat's time and count stay Slate: there, but not asking for attention.
            let loud = c.unread > 0 && !muted
            Text(HeyTime.shortTime(last?.createdAt ?? contact.connectedAt))
                .font(HeyFont.body(HeyType.caption, loud ? .semibold : .regular, relativeTo: .caption))
                .foregroundColor(loud ? HeyColors.cobalt : HeyColors.slateLight)
            HStack(spacing: 4) {
                if pinned { Image(systemName: "pin.fill").font(.system(size: 12)).foregroundColor(HeyColors.slate).accessibilityLabel("Pinned") }
                if muted { Image(systemName: "bell.slash.fill").font(.system(size: 12)).foregroundColor(HeyColors.slate).accessibilityLabel("Muted") }
                UnreadBadge(count: c.unread, muted: muted)
            }
            .frame(minHeight: 20)
        }
        .onTap { model.open(.chat(userId: contact.id)) }
        .onLongPress {
            Haptics.press()
            actionsFor = contact
        }
        .overlay(alignment: .bottom) { InsetDivider() }
    }
}

/// Long-press on a chat: pin, mute, mark read, view profile, open.
private struct ChatActionsSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let contact: Contact

    var body: some View {
        let selfChat = model.isSelf(contact.id)
        let pinned = model.pinnedChats.contains(contact.id)
        let muted = model.mutedChats.contains(contact.id)
        let unread = model.conversation(contact.id)?.unread ?? 0
        ScrollView {
            VStack(spacing: 0) {
                SheetTitleRow(selfChat ? "You" : contact.name) {
                    AvatarImage(id: contact.id, name: contact.name, hasPhoto: contact.hasAvatar, size: 40)
                }
                SettingsRow(icon: pinned ? "pin.slash" : "pin", title: pinned ? "Unpin chat" : "Pin chat") {
                    dismiss(); model.togglePinChat(contact.id)
                }
                SettingsRow(icon: muted ? "bell" : "bell.slash", title: muted ? "Unmute" : "Mute") {
                    dismiss(); model.toggleMute(contact.id)
                }
                if unread > 0 {
                    SettingsRow(icon: "envelope.open", title: "Mark as read") { dismiss(); model.loadThread(contact.id) }
                }
                if !selfChat {
                    SettingsRow(icon: "person", title: "View profile") { dismiss(); model.open(.profile(userId: contact.id)) }
                }
                SettingsRow(icon: "bubble.left", title: "Open chat") { dismiss(); model.open(.chat(userId: contact.id)) }
            }
        }
    }
}

/// The FAB sheet: start something new, or pick a connection.
private struct NewChatSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss

    var body: some View {
        let contacts = model.conversations.map { $0.contact }
            .filter { !model.isSelf($0.id) }
            .sorted { $0.name.lowercased() < $1.name.lowercased() }
        ScrollView {
            LazyVStack(spacing: 0) {
                SheetHeading("New chat")
                action("person.2", "New group") { model.open(.createGroup(parentId: nil, community: false)) }
                action("megaphone", "New community") { model.open(.createGroup(parentId: nil, community: true)) }
                if let me = model.me {
                    action("person.crop.circle", "Message yourself") { model.open(.chat(userId: me.id)) }
                }
                action("person.badge.plus", "Find people") { model.tab = .people }
                if !contacts.isEmpty {
                    SectionHeader("Your connections")
                    ForEach(contacts) { c in
                        ListRow {
                            AvatarImage(id: c.id, name: c.name, hasPhoto: c.hasAvatar, size: HeySpace.listAvatar,
                                        online: model.isOnline(c.id, fallback: c.online))
                        } content: {
                            RowTitle(c.name, verified: c.verified)
                            if !c.roleLine.isEmpty { RowSubtitle(c.roleLine) }
                        }
                        .onTap {
                            dismiss()
                            model.open(.chat(userId: c.id))
                        }
                    }
                }
            }
        }
    }

    private func action(_ icon: String, _ label: String, _ run: @escaping () -> Void) -> some View {
        Button {
            dismiss()
            run()
        } label: {
            HStack(spacing: 14) {
                Image(systemName: icon)
                    .font(.system(size: 20))
                    .foregroundColor(HeyColors.cobalt)
                    .frame(width: HeySpace.listAvatar, height: HeySpace.listAvatar)
                    .background(Circle().fill(HeyColors.cobaltSoft))
                    .accessibilityHidden(true)
                Text(label).font(HeyFont.body(HeyType.body, .semibold)).foregroundColor(HeyColors.ink)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, 7)
            .frame(minHeight: 64)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
    }
}
