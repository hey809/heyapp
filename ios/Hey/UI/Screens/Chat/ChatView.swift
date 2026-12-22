import SwiftUI
import UIKit
import PhotosUI
import UniformTypeIdentifiers

/**
 * One chat screen for both kinds (`ChatRef`): a one-to-one chat (also "Message yourself") and a group / community.
 * Wallpaper, grouped bubbles with day pills, an unread divider, older pages on scroll-up, typing, system pills,
 * the pin bar, the re-issued line alert, the composer with its lock line, slash palette, attachments, voice notes
 * (media builder's recorder), long-press actions (pin, copy, what the server sees, report, delete), and the 5.1 tools.
 */
struct ChatView: View {
    @EnvironmentObject var model: AppModel
    let ref: ChatRef

    @State private var text = ""
    @State private var sheet: ChatSheet? = nil
    @State private var confirm: ConfirmSpec? = nil
    @State private var recording = false
    @State private var initialUnread: Int? = nil
    @State private var atBottom = true
    /// Bookkeeping for the follow-the-bottom scrolling, kept OUT of SwiftUI state on purpose (see `ScrollKeeper`).
    @State private var keeper = ScrollKeeper()
    @State private var didInitialScroll = false
    @State private var olderAnchor: String? = nil
    @State private var loadingOlder = false
    @State private var showPhotoPicker = false
    @State private var pickViewOnce = false
    @State private var photoItem: PhotosPickerItem? = nil
    @State private var showFileImporter = false
    @State private var pendingAttach: AttachKind? = nil
    /// Night 3: texts on their way out or that didn't go (`OutgoingText`), drawn under the thread.
    @State private var outgoing: [OutgoingText] = []
    @FocusState var composerFocused: Bool

    private enum AttachKind { case media, viewOnce, file }

    /// One line of the message list.
    private enum Row: Identifiable {
        case day(String, Int)
        case notice(ChatNotice)
        case unread(Int)
        case system(ChatItem)
        case message(ChatItem, first: Bool, last: Bool, newDay: Bool)

        var id: String {
            switch self {
            case .day(_, let before): return "day-\(before)"
            case .notice(let n): return "n-\(n.id.uuidString)"
            case .unread: return "unread"
            case .system(let i): return "s-\(i.id)"
            case .message(let i, _, _, _): return "m-\(i.id)"
            }
        }
    }

    // MARK: - who and what

    private var userId: String? { ref.userId }
    private var groupId: String? { ref.groupId }
    private var isGroup: Bool { ref.isGroup }
    private var isSelf: Bool { userId.map { model.isSelf($0) } ?? false }
    private var contact: Contact? { userId.flatMap { model.contact($0) } }
    private var group: HeyGroup? { groupId.flatMap { model.group($0) } }
    private var members: [GroupMember] { groupId.flatMap { model.groupMembers[$0] } ?? [] }
    private var first: String { contact?.first ?? "them" }
    private var title: String {
        if let g = group { return g.name }
        if isGroup { return "Group" }
        return isSelf ? "You" : (contact?.name ?? "Chat")
    }
    private var theirs: Policy { contact?.theirs ?? Policy() }
    private var connected: Bool { userId.map { model.isConnected($0) } ?? false }

    private var canPhoto: Bool { isGroup || theirs.allowImages }
    private var canVideo: Bool { isGroup || theirs.allowVideo }
    private var canFiles: Bool { isGroup || theirs.allowFiles }
    private var canAudio: Bool { isGroup || theirs.allowAudio }
    private var canViewOnce: Bool { !isGroup && !isSelf && theirs.allowImages && connected }
    private var canAttach: Bool { canPhoto || canVideo || canFiles }

    private var items: [ChatItem] {
        if let gid = groupId { return model.visibleGroup(model.groupThreads[gid] ?? []).map { ChatItem($0) } }
        if let uid = userId { return model.visible(model.threads[uid] ?? []).map { ChatItem($0) } }
        return []
    }

    private var threadLoaded: Bool {
        if let gid = groupId { return model.groupThreads[gid] != nil }
        if let uid = userId { return model.threads[uid] != nil }
        return false
    }

    private var typing: Bool { !isSelf && userId.map { model.typing[$0] == true } ?? false }

    private func isMine(_ item: ChatItem) -> Bool {
        isSelf || (item.senderId != nil && item.senderId == model.me?.id)
    }

    private func rowId(_ item: ChatItem) -> String { item.isSystem ? "s-\(item.id)" : "m-\(item.id)" }

    // MARK: - body

    var body: some View {
        VStack(spacing: 0) {
            header
            if model.lockedOut(ref.key) {
                PlaceLockedView()
            } else {
                ScrollViewReader { proxy in
                    VStack(spacing: 0) {
                        // 8.1: the chat is where a dropped live connection actually costs you something, so the
                        // notice belongs here as well as in the Chats tab (ScreenKit.swift).
                        if model.loaded && !model.isLive { ConnectionNotice() }
                        reissuedBanner
                        pinBar(proxy)
                        messages(proxy)
                        composerArea(proxy)
                    }
                }
            }
        }
        .background(HeyColors.wallpaper.ignoresSafeArea(edges: .bottom))
        // 8.1: `sending` is the only sign a photo or voice note is on its way, and it was silent to VoiceOver. (Toasts
        // — every send failure — are announced by `toastHost` for the whole app; see Kit/Feedback.swift `Announce`.)
        .announcing(model.sending.map { "Sending \($0)" })
        .onAppear(perform: appeared)
        .sheet(item: $sheet, onDismiss: afterSheet) { s in
            sheetContent(s)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                .padding(.top, 12)
                .background(HeyColors.surface)
                .presentationDetents(detents(for: s))
                .presentationDragIndicator(.visible)
                .environmentObject(model)
        }
        .photosPicker(isPresented: $showPhotoPicker, selection: $photoItem,
                      matching: pickViewOnce ? PHPickerFilter.images : PHPickerFilter.any(of: [.images, .videos]))
        .onChange(of: photoItem) { item in
            guard let item else { return }
            photoItem = nil
            sendPicked(item, viewOnce: pickViewOnce)
        }
        .fileImporter(isPresented: $showFileImporter, allowedContentTypes: [.item]) { result in
            switch result {
            case .success(let url): sendFile(url)
            case .failure: model.showToast("Couldn't open that file")
            }
        }
        .confirmAlert($confirm)
    }

    private func appeared() {
        if initialUnread == nil {
            if let gid = groupId { initialUnread = model.group(gid)?.unread ?? 0 }
            else if let uid = userId { initialUnread = model.conversation(uid)?.unread ?? 0 }
        }
        if let gid = groupId, model.groupMembers[gid] == nil { model.loadGroup(gid) }
        if model.placeLocks[ref.key] != nil { model.checkPlaces() }
    }

    // MARK: - top bar

    private var header: some View {
        HStack(spacing: 0) {
            IconBtn("chevron.backward", label: "Back", tint: .white) { model.back() }
            Button(action: openInfo) {
                HStack(spacing: 10) {
                    headerAvatar
                    VStack(alignment: .leading, spacing: 1) {
                        HStack(spacing: 5) {
                            Text(title)
                                .font(HeyFont.body(HeyType.body, .semibold, relativeTo: .headline))
                                .foregroundColor(.white)
                                .lineLimit(1)
                                .minimumScaleFactor(0.7) // Dynamic Type: the name shrinks, the bar grows, nothing clips
                            if let uid = userId, model.lineVerified(uid) { SealBadge(size: 15, accessibilityText: "Line sealed") }
                        }
                        statusLine
                    }
                    Spacer(minLength: 0)
                }
                .padding(.vertical, 6)
                .contentShape(Rectangle())
            }
            .buttonStyle(PressFadeStyle())
            .disabled(isSelf)
            .accessibilityHint(isGroup ? "Opens group info" : "Opens the profile")
            if let uid = userId, !isSelf, connected {
                if theirs.allowVideoCalls {
                    IconBtn("video", label: "Video call", tint: .white) { model.startCall(uid, video: true) }
                }
                if theirs.allowVoiceCalls {
                    IconBtn("phone", label: "Voice call", tint: .white) { model.startCall(uid, video: false) }
                }
            }
            chatMenu
        }
        .padding(.horizontal, 4)
        .frame(minHeight: HeySpace.barHeight) // see Kit/TopBars.swift: the bar grows with the text size
        .background(HeyColors.ink.ignoresSafeArea(edges: .top))
    }

    @ViewBuilder private var headerAvatar: some View {
        if let g = group {
            GroupAvatarView(group: g, size: HeySpace.barAvatar)
        } else if let uid = userId {
            let me = model.me
            // Wave 3 (CI walk-24 vs walk-31): "Message yourself" showed "Y" (from "You") here but "RM" in the chat
            // list. The initials come from my name, as everywhere else.
            AvatarImage(id: uid, name: isSelf ? (me?.name ?? title) : title, hasPhoto: isSelf ? (me?.hasAvatar ?? false) : (contact?.hasAvatar ?? false),
                        size: HeySpace.barAvatar,
                        online: !isSelf && contact.map { model.isOnline(uid, fallback: $0.online) } == true,
                        ring: HeyColors.ink)
        }
    }

    private var statusLine: some View {
        let seconds = model.disappearingOf(ref)
        return HStack(spacing: 4) {
            if seconds > 0 {
                Image(systemName: "timer").font(.system(size: 10))
                    .accessibilityLabel("Disappearing messages \(disappearLabel(seconds))")
            }
            Text(status)
                .font(HeyFont.body(HeyType.caption, relativeTo: .caption))
                .lineLimit(1)
        }
        .foregroundColor(typing ? HeyColors.blue400 : HeyColors.onDarkMuted)
    }

    private var status: String {
        if let g = group {
            if members.isEmpty { return membersText(g.memberCount) }
            let myId = model.me?.id
            var names: [String] = members.contains(where: { $0.id == myId }) ? ["You"] : []
            names += members.filter { $0.id != myId }.map { firstName($0.name) }.sorted { $0.lowercased() < $1.lowercased() }
            return names.joined(separator: ", ")
        }
        if isGroup { return "" }
        if isSelf { return "Message yourself" }
        if typing { return "typing…" }
        guard let uid = userId, let c = contact else { return "tap here for info" }
        if model.isOnline(uid, fallback: c.online) { return "online" }
        return c.lastSeen == nil ? "tap here for info" : HeyTime.lastSeenText(c.lastSeen)
    }

    private func openInfo() {
        if let gid = groupId { model.open(.groupInfo(groupId: gid)) }
        else if let uid = userId, !isSelf { model.open(.profile(userId: uid)) }
    }

    private var chatMenu: some View {
        Menu {
            if let gid = groupId {
                groupMenuItems(gid)
            } else if let uid = userId {
                userMenuItems(uid)
            }
        } label: {
            BarMenuLabel()
        }
        .accessibilityLabel("More options")
    }

    @ViewBuilder private func userMenuItems(_ uid: String) -> some View {
        let pinned = model.pinnedChats.contains(uid)
        let muted = model.mutedChats.contains(uid)
        if !isSelf {
            Button { model.open(.profile(userId: uid)) } label: { Label("View profile", systemImage: "person") }
            Button { model.open(.line(userId: uid)) } label: { Label("Line & security code", systemImage: "lock.shield") }
            if connected {
                Button { model.open(.permissions(userId: uid)) } label: { Label("Permissions", systemImage: "slider.horizontal.3") }
            }
        }
        if connected {
            Button { sheet = .disappear } label: {
                Label("Disappearing messages · \(disappearLabel(model.disappearingOf(ref)))", systemImage: "timer")
            }
        }
        Button { sheet = .locate } label: {
            Label(model.placeLocks[ref.key] == nil ? "Lock to this place" : "Location lock", systemImage: "location")
        }
        Button { model.togglePinChat(uid) } label: { Label(pinned ? "Unpin chat" : "Pin chat", systemImage: pinned ? "pin.slash" : "pin") }
        Button { model.toggleMute(uid) } label: { Label(muted ? "Unmute" : "Mute", systemImage: muted ? "bell" : "bell.slash") }
        Button(role: .destructive) { confirmClear() } label: { Label("Clear chat", systemImage: "eraser") }
        if !isSelf {
            Button { sheet = .report(ReportTarget(userId: uid, name: contact?.name ?? "", ref: ref, selected: nil)) } label: {
                Label("Report…", systemImage: "exclamationmark.bubble")
            }
            if connected {
                Button(role: .destructive) { confirmDisconnect(uid) } label: { Label("Disconnect", systemImage: "person.badge.minus") }
            }
            Button(role: .destructive) { confirmBlock(uid) } label: { Label("Block", systemImage: "hand.raised") }
        }
    }

    @ViewBuilder private func groupMenuItems(_ gid: String) -> some View {
        let g = group
        let muted = model.mutedChats.contains(gid)
        Button { model.open(.groupInfo(groupId: gid)) } label: {
            Label(g?.isCommunity == true ? "Community info" : "Group info", systemImage: "info.circle")
        }
        if g?.isMember == true {
            Button { model.toggleMute(gid) } label: { Label(muted ? "Unmute" : "Mute", systemImage: muted ? "bell" : "bell.slash") }
            Button { sheet = .disappear } label: {
                Label("Disappearing messages · \(disappearLabel(g?.disappearingSeconds ?? 0))", systemImage: "timer")
            }
        }
        Button { sheet = .locate } label: {
            Label(model.placeLocks[ref.key] == nil ? "Lock to this place" : "Location lock", systemImage: "location")
        }
        Button(role: .destructive) { confirmClear() } label: { Label("Clear chat", systemImage: "eraser") }
        if let g, g.isMember {
            Button(role: .destructive) {
                confirm = ConfirmSpec(title: "Leave \(g.name)?", message: "You'll stop getting its messages. An admin can add you back.",
                                      confirmLabel: "Leave") { model.leaveGroup(gid) }
            } label: { Label(g.isCommunity ? "Leave community" : "Leave group", systemImage: "rectangle.portrait.and.arrow.right") }
        }
    }

    // MARK: - banners

    @ViewBuilder private var reissuedBanner: some View {
        if let uid = userId, model.lineHeld(uid) {
            heldBanner(uid)
        } else if let uid = userId, model.lineReissued(uid) {
            HStack(spacing: 4) {
                Button { model.open(.line(userId: uid)) } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "arrow.triangle.2.circlepath").font(.system(size: 14))
                        Text("\(first)'s line was re-issued — verify again")
                            .font(HeyFont.body(HeyType.secondary, .medium))
                            .multilineTextAlignment(.leading)
                        Spacer(minLength: 0)
                    }
                    .foregroundColor(HeyColors.danger)
                    .padding(.vertical, 10)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressFadeStyle())
                IconBtn("xmark", label: "Dismiss", tint: HeyColors.danger) { model.dismissReissued(uid) }
            }
            .padding(.leading, HeySpace.gutter)
            .padding(.trailing, 4)
            .background(HeyColors.dangerBg)
        }
    }

    /**
     * Night 3 (SEC4, S4): a line I had verified in person came back with a new key, so Hey holds my messages to it
     * until I decide. The banner says that in plain words, offers to compare the code first (the safe way) and
     * "Accept new key" after a confirm that says what accepting means.
     */
    private func heldBanner(_ uid: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "exclamationmark.shield.fill").font(.system(size: 16)).foregroundColor(HeyColors.warn)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Key changed — messages on hold")
                        .font(HeyFont.body(HeyType.secondary, .semibold))
                        .foregroundColor(HeyColors.warn)
                        .accessibilityAddTraits(.isHeader)
                    Text("\(first)'s security key changed since you verified it. Nothing is sent to them until you accept the new key.")
                        .font(HeyFont.body(HeyType.caption, relativeTo: .caption))
                        .foregroundColor(HeyColors.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            HStack(spacing: 8) {
                HeyButton("Compare code", variant: .outline, small: true) { model.open(.line(userId: uid)) }
                HeyButton("Accept new key", small: true) { confirmAcceptKey(uid) }
                Spacer(minLength: 0)
            }
        }
        .padding(.horizontal, HeySpace.gutter)
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(HeyColors.warnBg)
        .overlay(alignment: .bottom) { HeyDivider() }
    }

    private func confirmAcceptKey(_ uid: String) {
        confirm = ConfirmSpec(title: "Accept \(first)'s new key?",
                              message: "Do this if you know \(first) changed phones or reinstalled Hey. Your messages are then sealed to the new key; the line is no longer verified until you compare codes again.",
                              confirmLabel: "Accept new key") { model.acceptNewKey(uid) }
    }

    @ViewBuilder private func pinBar(_ proxy: ScrollViewProxy) -> some View {
        if let pinId = model.pinnedMessageId(ref) {
            let pinned = items.first { $0.id == pinId }
            HStack(spacing: 10) {
                Button {
                    if let p = pinned { withAnimation(HeyMotion.medium) { proxy.scrollTo(rowId(p), anchor: .center) } }
                    else { model.showToast("The pinned message isn't loaded here") }
                } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "pin.fill").font(.system(size: 15)).foregroundColor(HeyColors.cobalt)
                        VStack(alignment: .leading, spacing: 1) {
                            Text("Pinned message").font(HeyFont.body(HeyType.caption, .semibold)).foregroundColor(HeyColors.cobalt)
                            Text(pinned.map { model.previewText($0) } ?? "Pinned message")
                                .font(HeyFont.body(HeyType.secondary))
                                .foregroundColor(HeyColors.ink)
                                .lineLimit(1)
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(.vertical, 8)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressFadeStyle())
                .accessibilityHint("Goes to the pinned message")
                IconBtn("xmark", label: "Unpin", tint: HeyColors.slate) { model.unpin(ref) }
            }
            .padding(.leading, HeySpace.gutter)
            .padding(.trailing, 4)
            .background(HeyColors.surface)
            .overlay(alignment: .bottom) { HeyDivider() }
        }
    }

    // MARK: - messages

    private func messages(_ proxy: ScrollViewProxy) -> some View {
        let list = items
        let waiting = unconfirmed(list)
        let rows = buildRows(list, mineFollows: !waiting.isEmpty)
        let newer = atBottom ? 0 : newerIncoming(list)
        return ScrollView {
            LazyVStack(spacing: 0) {
                topOfList(list)
                ForEach(rows) { row in
                    rowView(row).id(row.id)
                        // Night 3: which messages are on screen, as plain bookkeeping (no re-render): "the user was
                        // within about a bubble of the bottom" = the previous last message was still visible.
                        .onAppear { if case .message(let m, _, _, _) = row { keeper.visible.insert(m.id) } }
                        .onDisappear { if case .message(let m, _, _, _) = row { keeper.visible.remove(m.id) } }
                }
                ForEach(Array(waiting.enumerated()), id: \.element.id) { i, o in
                    outgoingRow(o, last: i == waiting.count - 1,
                                afterMine: i > 0 || list.last.map { isMine($0) && !$0.isSystem } == true)
                        .id("o-\(o.id.uuidString)")
                }
                if typing {
                    HStack { TypingBubble(); Spacer(minLength: 48) }.padding(.top, 10).id("typing")
                }
                Color.clear.frame(height: 6).id("bottom")
                    .onAppear { bottomMarker(visible: true) }
                    .onDisappear { bottomMarker(visible: false) }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 8)
        }
        .scrollDismissesKeyboard(.interactively)
        .overlay(alignment: .bottomTrailing) {
            if !atBottom && didInitialScroll {
                Button {
                    keeper.sticky = true
                    withAnimation(HeyMotion.medium) { proxy.scrollTo("bottom", anchor: .bottom) }
                } label: {
                    Image(systemName: "chevron.down")
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundColor(HeyColors.ink)
                        .frame(width: 44, height: 44)
                        .background(Circle().fill(HeyColors.surface))
                        .heyShadow(.raised)
                        // Night 3: how many messages came in below while I was reading further up.
                        .overlay(alignment: .top) {
                            UnreadBadge(count: newer).offset(y: -10).accessibilityHidden(true)
                        }
                }
                .buttonStyle(PressFadeStyle())
                .accessibilityLabel("Go to the newest message")
                .accessibilityValue(newer > 0 ? (newer == 1 ? "1 new message" : "\(newer) new messages") : "")
                .padding(12)
                .transition(.opacity)
            }
        }
        .onAppear {
            keeper.lastId = list.last?.id
            keeper.follow = { followBottom(proxy) }
            if threadLoaded { initialScroll(proxy) }
        }
        // Night 3 (CI shots-ios4 walk-36/41): the keyboard shrinks the list from the bottom, which hid the newest
        // message. If the list was following the bottom when the keyboard started to rise, it follows it up.
        .onKeyboardChange { showing in
            keeper.changed(for: 0.6)
            if showing && (keeper.sticky || keeper.bottomVisible) {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { followBottom(proxy) }
            }
        }
        .onChange(of: list.last?.id) { newId in
            // Night 3: a text whose server copy has now arrived leaves the "on its way" list (it is drawn as a row).
            if !outgoing.isEmpty {
                let left = unconfirmed(list)
                if left.count != outgoing.count { outgoing = left }
            }
            // Only a NEWER last message moves the list (not a deletion, an older page or a re-sort).
            let previous = keeper.lastId
            keeper.lastId = newId
            keeper.changed()
            if !didInitialScroll {
                initialScroll(proxy)
            } else if let newId, previous.map({ newId > $0 }) ?? true,
                      // Night 3: also when the list is "stuck" to the bottom (the user hasn't scrolled up since it was
                      // last there) or the previous newest message is still on screen (within about a bubble of the
                      // bottom) — as on Android, WhatsApp and Signal. A burst of 15 used to leave the list behind.
                      atBottom || keeper.bottomVisible || keeper.sticky
                        || previous.map({ keeper.visible.contains($0) }) == true
                        || list.last.map({ isMine($0) }) == true {
                followBottom(proxy)
            }
        }
        .onChange(of: list.first?.id) { _ in
            if let anchor = olderAnchor {
                olderAnchor = nil
                DispatchQueue.main.async { proxy.scrollTo(anchor, anchor: .top) }
            }
            loadingOlder = false
        }
        .onChange(of: typing) { on in
            keeper.changed()
            if on && (atBottom || keeper.sticky) { followBottom(proxy) }
        }
        .onChange(of: outgoing.count) { count in
            // Night 3: my own new text always brings the list to the bottom (as before, when the server copy came).
            let grew = count > keeper.outgoingCount
            keeper.outgoingCount = count
            keeper.changed()
            if grew { keeper.sticky = true } // my own message: back to following the bottom
            if grew { followBottom(proxy) }
        }
    }

    /// Incoming messages newer than the last one seen at the bottom (the jump button's count). `keeper.seenId` is
    /// plain bookkeeping set when the list settles at the bottom; before that, the unread ones count.
    private func newerIncoming(_ list: [ChatItem]) -> Int {
        guard let seen = keeper.seenId ?? unreadStartId(list).map({ $0 - 1 }) else { return 0 }
        var n = 0
        for m in list.reversed() {
            if m.id <= seen { break }
            if !m.scheduled && !m.isSystem && !isMine(m) { n += 1 }
        }
        return n
    }

    // MARK: - texts on their way out (night 3)

    /// The outgoing texts not yet matched to a server copy (a newer message of mine with the same text).
    private func unconfirmed(_ list: [ChatItem]) -> [OutgoingText] {
        guard !outgoing.isEmpty else { return [] }
        var used = Set<Int>()
        let recent = list.suffix(60).filter { isMine($0) && !$0.scheduled && !$0.isSystem }
        // A failed one is matched too: if its server copy turns up after all (the reply was lost, not the message),
        // the red bubble goes instead of inviting a duplicate.
        return outgoing.filter { o in
            if let m = recent.first(where: { $0.id > o.after && !used.contains($0.id) && model.openedOf($0)?.plain?.text == o.text }) {
                used.insert(m.id)
                return false
            }
            return true
        }
    }

    /// Sends `value` and shows it under the thread at once; a failure turns it into a "Not sent · Retry" bubble.
    private func sendOut(_ value: String, silent: Bool) {
        let o = OutgoingText(text: value, silent: silent, after: items.reduce(0) { max($0, $1.id) })
        HeyMotion.animate(HeyMotion.small) { outgoing.append(o) }
        let id = o.id
        model.sendText(value, to: ref, silent: silent, onFailure: { failOutgoing(id, o) })
        // Sent but never matched (it can't stay "sending" forever): after a while it simply goes; if the send then
        // fails after all, `failOutgoing` puts it back as failed.
        DispatchQueue.main.asyncAfter(deadline: .now() + 45) {
            if let i = outgoing.firstIndex(where: { $0.id == id }), !outgoing[i].failed { outgoing.remove(at: i) }
        }
    }

    private func failOutgoing(_ id: UUID, _ o: OutgoingText) {
        Haptics.error()
        if let i = outgoing.firstIndex(where: { $0.id == id }) { outgoing[i].failed = true }
        else { var f = o; f.failed = true; outgoing.append(f) }
    }

    private func retryOutgoing(_ o: OutgoingText) {
        outgoing.removeAll { $0.id == o.id }
        sendOut(o.text, silent: o.silent)
        Haptics.tap()
    }

    private func outgoingRow(_ o: OutgoingText, last: Bool, afterMine: Bool) -> some View {
        HStack(spacing: 0) {
            Spacer(minLength: 48)
            OutgoingBubble(outgoing: o, tail: last,
                           onRetry: { retryOutgoing(o) },
                           onEdit: {
                               outgoing.removeAll { $0.id == o.id }
                               if text.isEmpty { text = o.text } else { text += (text.hasSuffix(" ") ? "" : " ") + o.text }
                               composerFocused = true
                           },
                           onDiscard: { HeyMotion.animate(HeyMotion.small) { outgoing.removeAll { $0.id == o.id } } },
                           onCopy: { SecureClipboard.copy(o.text); model.showToast("Copied") })
        }
        .padding(.top, afterMine ? 2 : 10)
        .transition(HeyMotion.transition(.move(edge: .bottom).combined(with: .opacity), reduceMotion: HeyMotion.reduceMotion))
    }

    /*
     * Night 2 (CI walk stalls, 2 runs in 5): a message arriving in the open chat with the keyboard up could keep the app
     * from ever going idle. The bottom marker's onAppear / onDisappear wrote `atBottom` straight away — during layout,
     * while an animated scroll and the keyboard's own resize were both moving the marker across the edge — and every
     * write re-ran this whole body (rows rebuilt, the jump button toggled), which moved things again. Now:
     *  - the marker's raw visibility goes into `keeper` (a plain object: writing it re-renders nothing);
     *  - `atBottom` follows it only after it has stayed the same for 250 ms, and never in the middle of a scroll;
     *  - only one animated scroll to the bottom runs at a time; a request made during it is folded into one quiet,
     *    unanimated scroll when it ends.
     * What the user sees is unchanged: the list follows new messages at the bottom, the button shows when scrolled up.
     */

    /// The bottom marker came into view or left it.
    private func bottomMarker(visible: Bool) {
        keeper.bottomVisible = visible
        keeper.generation &+= 1
        let gen = keeper.generation
        if visible {
            keeper.sticky = true
        } else if keeper.sticky {
            // Night 3: the bottom went out of view. Right after new content, the keyboard, the composer growing or one
            // of our own scrolls, that is layout, not the user: follow it again (a few times a second at most, and
            // never from inside this layout callback). Otherwise the user scrolled up: stop following.
            if keeper.recentlyChanged {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                    guard keeper.sticky, !keeper.bottomVisible, keeper.mayRefollow() else { return }
                    keeper.follow?()
                }
            } else {
                keeper.sticky = false
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { settleAtBottom(gen) }
    }

    /// Copies the marker's visibility into `atBottom` once it has held still (and no scroll is running).
    private func settleAtBottom(_ gen: Int) {
        guard gen == keeper.generation, !keeper.scrolling else { return }
        // Night 3: while the list is following the bottom back into view, the jump button doesn't flash up.
        if !keeper.bottomVisible && keeper.sticky && keeper.recentlyChanged { return }
        if keeper.bottomVisible { keeper.seenId = keeper.lastId }
        if atBottom != keeper.bottomVisible { atBottom = keeper.bottomVisible }
    }

    /// Scrolls to the newest message — one animated scroll at a time.
    private func followBottom(_ proxy: ScrollViewProxy) {
        if keeper.scrolling {
            keeper.pending = true
            return
        }
        keeper.scrolling = true
        withAnimation(HeyMotion.medium) { proxy.scrollTo("bottom", anchor: .bottom) }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) {
            if keeper.pending || (keeper.sticky && !keeper.bottomVisible) {
                // A request made during the scroll, or a LazyVStack whose row heights were only estimated when the
                // scroll started (long messages) and so stopped short: one quiet, unanimated scroll finishes it.
                keeper.pending = false
                proxy.scrollTo("bottom", anchor: .bottom)
            }
            keeper.scrolling = false
            keeper.changed(for: 0.3) // the last row settling; short, so a user's own scroll-up right after counts
            settleAtBottom(keeper.generation)
        }
    }

    private func initialScroll(_ proxy: ScrollViewProxy) {
        guard !didInitialScroll, threadLoaded else { return }
        let target = (initialUnread ?? 0) > 0 && unreadStartId(items) != nil ? "unread" : "bottom"
        keeper.sticky = target == "bottom" // opened at the unread divider: not following until the bottom is seen
        DispatchQueue.main.async {
            proxy.scrollTo(target, anchor: target == "bottom" ? .bottom : .top)
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { didInitialScroll = true }
        }
    }

    /// The top of the list: older pages, the encryption pill, "Loading…" / "Say hey".
    @ViewBuilder private func topOfList(_ list: [ChatItem]) -> some View {
        if model.hasMoreHistory[ref.key] == true && !list.isEmpty {
            ProgressView()
                .tint(HeyColors.slate)
                .frame(maxWidth: .infinity, minHeight: 44)
                .onAppear(perform: loadOlder)
        }
        encryptionPill
        if !threadLoaded {
            Text("Loading messages…").font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.slate).padding(.top, 24)
        } else if list.isEmpty && (model.chatNotices[ref.key] ?? []).isEmpty {
            Text(isGroup ? "No messages yet" : (isSelf ? "Notes to yourself appear here" : "Say hey to \(first)"))
                .font(HeyFont.body(HeyType.secondary))
                .foregroundColor(HeyColors.slate)
                .padding(.top, 24)
        }
    }

    private func loadOlder() {
        guard didInitialScroll, !loadingOlder, let firstItem = items.first else { return }
        loadingOlder = true
        olderAnchor = rowId(firstItem)
        if let gid = groupId { model.loadOlderGroup(gid) } else if let uid = userId { model.loadOlder(uid) }
        Task {
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            loadingOlder = false
        }
    }

    private var encryptionPill: some View {
        let alias = userId.flatMap { model.pairAlias($0) }
        let label: String = {
            if isGroup { return "End-to-end encrypted for \(otherMembersText)" }
            if isSelf { return "Notes, links and files only your devices can read" }
            return "End-to-end encrypted with \(first)"
        }()
        let pill = VStack(spacing: 2) {
            HStack(spacing: 6) {
                Image(systemName: "lock.fill").font(.system(size: 10))
                Text(label).font(HeyFont.body(HeyType.caption)).multilineTextAlignment(.center)
            }
            .foregroundColor(HeyColors.slate)
            if let alias {
                Text(alias).font(HeyFont.mono(HeyType.caption, relativeTo: .caption)).foregroundColor(HeyColors.ink).lineLimit(1)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 6)
        .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.surface.opacity(0.85)))
        // Night 2: in a group or "Message yourself" the pill opens nothing, and as a disabled button VoiceOver
        // announced it as "dimmed, button". There it is plain text now; only a one-to-one chat's pill is a button.
        return Group {
            if let uid = userId, !isSelf, !isGroup {
                Button { model.open(.line(userId: uid)) } label: { pill }
                    .buttonStyle(PressFadeStyle())
                    .accessibilityHint("Opens the line page")
            } else {
                pill.accessibilityElement(children: .combine)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 24)
        .padding(.bottom, 4)
    }

    private func unreadStartId(_ list: [ChatItem]) -> Int? {
        guard let n = initialUnread, n > 0 else { return nil }
        let incoming = list.filter { !$0.scheduled && !$0.isSystem && !isMine($0) }
        guard !incoming.isEmpty else { return nil }
        return incoming[max(0, incoming.count - n)].id
    }

    /// Night 3: a pause this long starts a new run of bubbles (its own tail and spacing), as in Messages — a reply an
    /// hour later no longer looks glued to the message before it.
    private static let runGap: TimeInterval = 5 * 60

    /// `mineFollows`: texts of mine still on their way are drawn after the list, so my last row is not a run's end.
    private func buildRows(_ list: [ChatItem], mineFollows: Bool = false) -> [Row] {
        var pending = (model.chatNotices[ref.key] ?? []).sorted { $0.at < $1.at }
        let unreadStart = unreadStartId(list)
        var out: [Row] = []
        for (i, m) in list.enumerated() {
            if m.scheduled {
                out += pending.map { Row.notice($0) }
                pending = []
            } else {
                while let n = pending.first, n.at < m.createdAt {
                    out.append(.notice(n))
                    pending.removeFirst()
                }
            }
            let prev: ChatItem? = i > 0 ? list[i - 1] : nil
            let next: ChatItem? = i + 1 < list.count ? list[i + 1] : nil
            let day = HeyTime.dayLabel(m.createdAt)
            let newDay = !m.scheduled && (prev.map { $0.scheduled || HeyTime.dayLabel($0.createdAt) != day } ?? true)
            if newDay { out.append(.day(day, m.id)) }
            if m.id == unreadStart, let n = initialUnread { out.append(.unread(n)) }
            if m.isSystem {
                out.append(.system(m))
                continue
            }
            let firstOfRun = newDay || prev.map {
                $0.isSystem || $0.senderId != m.senderId || $0.scheduled != m.scheduled
                    || m.createdAt.timeIntervalSince($0.createdAt) > Self.runGap
            } ?? true
            let lastOfRun = next.map {
                $0.isSystem || $0.senderId != m.senderId || $0.scheduled != m.scheduled || HeyTime.dayLabel($0.createdAt) != day
                    || $0.createdAt.timeIntervalSince(m.createdAt) > Self.runGap
            } ?? !(mineFollows && isMine(m) && !m.scheduled)
            out.append(.message(m, first: firstOfRun, last: lastOfRun, newDay: newDay))
        }
        out += pending.map { Row.notice($0) }
        return out
    }

    @ViewBuilder private func rowView(_ row: Row) -> some View {
        switch row {
        case .day(let label, _):
            DayPill(text: label)
        case .notice(let n):
            // 7.3 B: a camera / screenshot on a view-once photo is red and stays in the chat.
            NoticePill(text: n.text,
                       icon: n.danger ? "exclamationmark.triangle.fill" : "timer",
                       color: n.danger ? HeyColors.danger : HeyColors.slate,
                       background: n.danger ? HeyColors.dangerBg : HeyColors.surface.opacity(0.9))
        case .unread(let n):
            Text(n == 1 ? "1 unread message" : "\(n) unread messages")
                .font(HeyFont.body(HeyType.caption, .semibold))
                .foregroundColor(HeyColors.cobalt)
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .background(Capsule().fill(HeyColors.surface))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)
        case .system(let item):
            NoticePill(text: item.systemText ?? "", icon: nil)
        case .message(let item, let firstOfRun, let lastOfRun, let newDay):
            messageRow(item, firstOfRun: firstOfRun, lastOfRun: lastOfRun)
                .padding(.top, newDay ? 0 : (firstOfRun ? 10 : 2))
        }
    }

    private func messageRow(_ item: ChatItem, firstOfRun: Bool, lastOfRun: Bool) -> some View {
        let mine = isMine(item)
        let member = members.first { $0.id == item.senderId }
        let showSender = isGroup && !mine && firstOfRun
        return HStack(alignment: .bottom, spacing: 6) {
            if mine { Spacer(minLength: 48) }
            if isGroup && !mine {
                if lastOfRun, let sid = item.senderId {
                    Button { model.open(.profile(userId: sid)) } label: {
                        AvatarImage(id: sid, name: member?.name ?? item.senderName, hasPhoto: member?.hasAvatar ?? false, size: 28)
                    }
                    .buttonStyle(PressFadeStyle())
                    .accessibilityLabel("\(member?.name ?? item.senderName), view profile")
                } else {
                    Color.clear.frame(width: 28, height: 1)
                }
            }
            VStack(alignment: mine ? .trailing : .leading, spacing: 3) {
                if showSender {
                    Text(member?.name ?? (item.senderName.isEmpty ? "Member" : item.senderName))
                        .font(HeyFont.body(13, .semibold, relativeTo: .footnote))
                        .foregroundColor(senderColor(item.senderId))
                        .lineLimit(1)
                        .padding(.leading, 4)
                }
                MessageBubble(item: item, mine: mine, tail: lastOfRun, ticks: mine && !isSelf && !isGroup,
                              actions: actions(for: item, mine: mine),
                              onCheckLink: { sheet = .link($0) })
                if item.scheduled && mine && !item.deleted {
                    ScheduledActions(deliverAt: item.deliverAt,
                                     onSendNow: { model.sendScheduledNow(ref, messageId: item.id) },
                                     onCancel: { confirmCancelScheduled(item.id) })
                }
            }
            if !mine { Spacer(minLength: 48) }
        }
    }

    private func actions(for item: ChatItem, mine: Bool) -> BubbleActions {
        var a = BubbleActions()
        a.pinned = model.pinnedMessageId(ref) == item.id
        if !item.isSystem {
            a.onPin = { [ref] in
                if model.pinnedMessageId(ref) == item.id { model.unpin(ref) } else { model.pinMessage(ref, messageId: item.id) }
            }
            a.onServerSees = { sheet = .serverSees(item) }
        }
        if !mine, !isSelf, !item.deleted, let sid = item.senderId {
            let name = members.first { $0.id == sid }?.name ?? (isGroup ? item.senderName : (contact?.name ?? ""))
            a.onReport = { sheet = .report(ReportTarget(userId: sid, name: name, ref: ref, selected: item.id)) }
        }
        if mine && !item.deleted && !item.scheduled {
            a.onDelete = { confirmDelete(item) }
        }
        return a
    }

    /// Sender name colours in groups: dark, readable on white, steady per person (Android's palette).
    private func senderColor(_ id: String?) -> Color {
        let palette: [Color] = [
            Color(hex: 0x1B3FAE), Color(hex: 0x177A55), Color(hex: 0x9A4A10),
            Color(hex: 0x7A2E8C), Color(hex: 0xB0303F), Color(hex: 0x0F6A75),
        ]
        var h: Int32 = 0
        for unit in (id ?? "").utf16 { h = h &* 31 &+ Int32(unit) }
        return palette[Int(h & 0x7FFFFFFF) % palette.count]
    }

    // MARK: - composer

    @ViewBuilder private func composerArea(_ proxy: ScrollViewProxy) -> some View {
        if let gid = groupId {
            if let g = group {
                if !g.isMember {
                    HStack(spacing: 12) {
                        Text(g.isCommunity ? "Join this community to send messages" : "Join this group to send messages")
                            .font(HeyFont.body(HeyType.secondary))
                            .foregroundColor(HeyColors.slate)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        HeyButton("Join", small: true) { model.joinGroup(gid) }
                    }
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.vertical, 12)
                    .background(HeyColors.surface)
                } else if g.isCommunity && !g.isAdmin {
                    InlineNotice(text: "Only admins can post announcements", icon: "megaphone")
                } else {
                    composer(proxy)
                }
            }
        } else if let uid = userId {
            if !isSelf && !connected {
                InlineNotice(text: "You and \(first) are no longer connected.")
            } else if !isSelf && !theirs.allowMessages {
                InlineNotice(text: "\(first) has turned off messages from you.")
            } else if !isSelf && model.lineDevices[uid]?.isEmpty == true {
                InlineNotice(text: "\(first) hasn't opened the new Hey yet", icon: "lock")
            } else {
                composer(proxy)
            }
        }
    }

    private var lockText: String {
        if isSelf { return "Encrypted · only your devices can read this" }
        if isGroup { return "Encrypted for \(otherMembersText)" }
        return "Encrypted · only you and \(first) can read this"
    }

    /// "the 3 members" — the other members a group message is sealed for. Night 2 (security N2-M5): the member list
    /// comes from the server and isn't signed yet, so the lines say who it is encrypted FOR, not "only … can read".
    private var otherMembersText: String {
        let myId = model.me?.id
        let others = members.isEmpty ? max(0, (group?.memberCount ?? 1) - 1) : members.filter { $0.id != myId }.count
        return others == 1 ? "the 1 member" : "the \(others) members"
    }

    private func composer(_ proxy: ScrollViewProxy) -> some View {
        VStack(spacing: 0) {
            if !recording, let filter = slashFilter(text) {
                SlashPalette(filter: filter) { pickSlash($0) }
            }
            if let what = model.sending {
                LockLine(text: "Sending \(what)…", icon: "arrow.up.circle")
            } else {
                LockLine(text: lockText)
            }
            HStack(alignment: .bottom, spacing: 8) {
                if recording {
                    VoiceRecorderBar(chat: ref) { recording = false }
                } else {
                    field
                    // Night 3: the mic turns into Send (and back) with a quick cross-fade. Only the button animates:
                    // with the whole row animated, the field's "Message" prompt failed to come back after a send
                    // (CI walk shots-ios4 36/41/47: an empty composer with no prompt).
                    sendOrMic
                        .heyAnimation(HeyMotion.small, value: text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 8)
        }
        .background(HeyColors.surface.ignoresSafeArea(edges: .bottom))
        .onChange(of: composerFocused) { focused in
            if focused && (atBottom || keeper.sticky) {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { followBottom(proxy) }
            }
        }
        // Night 3: a growing composer (a second line) also pushes the bottom out of view — not the user scrolling.
        .onChange(of: text) { _ in keeper.changed() }
    }

    private var field: some View {
        HStack(alignment: .bottom, spacing: 0) {
            // 8.1: `slate`, not `slateLight` — the prompt sits on Ground, where slateLight is 4.32:1 (under AA).
            // Same change as SearchField and GroundField; this one was missed in the first pass.
            TextField("", text: $text, prompt: Text("Message").foregroundColor(HeyColors.slate), axis: .vertical)
                .font(HeyFont.body(HeyType.body))
                .foregroundColor(HeyColors.ink)
                .lineLimit(1...5)
                .focused($composerFocused)
                .textInputAutocapitalization(.sentences)
                .padding(.leading, 16)
                .padding(.trailing, canAttach ? 4 : 16)
                .padding(.vertical, 12)
                .accessibilityLabel("Message")
                .onChange(of: text) { value in
                    if value.count > 8000 { text = String(value.prefix(8000)) }
                    if let uid = userId, !isSelf, !value.isEmpty, !value.hasPrefix("/") { model.typingTo(uid) }
                }
            if canAttach {
                IconBtn("paperclip", label: "Attach", tint: HeyColors.slate) {
                    composerFocused = false
                    sheet = .attach
                }
            }
        }
        .frame(minHeight: 48)
        .background(RoundedRectangle(cornerRadius: 24).fill(HeyColors.ground))
    }

    @ViewBuilder private var sendOrMic: some View {
        if !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            IconBtn("paperplane.fill", label: "Send", tint: .white, size: 48, background: HeyColors.ink, action: send)
                .contextMenu {
                    if !text.hasPrefix("/") {
                        Button {
                            // Night 2: the draft stays in the composer until it is actually scheduled — closing the
                            // "Send later" sheet used to throw the typed message away.
                            let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
                            sheet = .schedule(text: t, at: nil)
                        } label: { Label("Send later", systemImage: "clock") }
                        Button {
                            let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
                            text = ""
                            // Night 3: shown at once; a failed send stays in the chat with Retry (`sendOut`).
                            sendOut(t, silent: true)
                            Haptics.tap()
                            model.showToast("Sent without a notification")
                        } label: { Label("Send without notification", systemImage: "bell.slash") }
                    }
                }
                .accessibilityHint("Touch and hold to send later")
        } else if canAudio {
            IconBtn("mic.fill", label: model.voiceStyle == .off ? "Record a voice note" : "Record a voice note, voice mask \(model.voiceStyle.label)",
                    tint: .white, size: 48, background: HeyColors.ink) {
                composerFocused = false
                recording = true
            }
            .overlay(alignment: .bottomTrailing) {
                if model.voiceStyle != .off {
                    Image(systemName: "theatermasks.fill")
                        .font(.system(size: 9))
                        .foregroundColor(.white)
                        .frame(width: 18, height: 18)
                        .background(Circle().fill(HeyColors.cobalt))
                        .overlay(Circle().stroke(Color.white, lineWidth: 1.5))
                        .accessibilityHidden(true)
                }
            }
            .contextMenu {
                ForEach(VoiceStyle.allCases) { s in
                    Button { model.setVoiceMask(s) } label: {
                        if model.voiceStyle == s { Label(s.label, systemImage: "checkmark") } else { Text(s.label) }
                    }
                }
            }
            .accessibilityHint("Touch and hold to choose a voice mask")
        } else {
            IconBtn("paperplane.fill", label: "Send", tint: .white, size: 48, background: HeyColors.ink.opacity(0.3)) {}
                .disabled(true)
        }
    }

    private func send() {
        let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return }
        // a slash command runs on this phone and is never sent (5.1 §4)
        if runSlash(value) { return }
        text = ""
        // Night 2: a send that fails (offline, server error) used to lose the message behind a toast. Night 3: it is
        // drawn at once with a clock, and a failure leaves it in the chat as "Not sent · Retry" (Edit puts it back
        // into the composer) — the WhatsApp / Messages pattern, instead of text silently reappearing in the field.
        sendOut(value, silent: false)
        initialUnread = 0
        Haptics.tap()
    }

    // MARK: - slash commands

    /// Runs `value` as a slash command if it is one. True = handled (nothing is sent as text).
    private func runSlash(_ value: String) -> Bool {
        guard value.hasPrefix("/") else { return false }
        let name = String(value.prefix { $0 != " " && $0 != "\n" }).lowercased()
        guard slashCommands.contains(where: { $0.name == name }) else { return false }
        let arg = String(value.dropFirst(name.count)).trimmingCharacters(in: .whitespacesAndNewlines)
        text = ""
        switch name {
        case "/pin": model.pinLast(ref)
        case "/unpin": model.unpin(ref)
        case "/disappear":
            if arg.isEmpty { sheet = .disappear }
            else if let s = disappearArgument(arg) { model.setDisappearing(ref, seconds: s) }
            else { model.showToast("Use off, 5m, 1h, 24h or 7d"); sheet = .disappear }
        case "/schedule":
            if let p = scheduleArgument(arg) { sheet = .schedule(text: p.text, at: p.at) }
            else { sheet = .schedule(text: arg, at: nil) }
        case "/silent":
            if arg.isEmpty { text = "/silent " }
            else {
                sendOut(arg, silent: true)
                Haptics.tap()
                model.showToast("Sent without a notification")
            }
        case "/mask": sheet = .mask
        case "/viewonce": startViewOnce()
        case "/locate": sheet = .locate
        case "/check":
            if arg.isEmpty { text = "/check " } else { sheet = .link(arg) }
        case "/clear": confirmClear()
        case "/sos": model.open(.sos)
        case "/hide": model.hideNow()
        case "/help": sheet = .help
        default: break
        }
        return true
    }

    /// A palette pick: commands that take text put themselves in the composer; the others run at once.
    private func pickSlash(_ c: SlashCommand) {
        switch c.name {
        case "/silent", "/check":
            text = c.name + " "
            composerFocused = true
        default:
            _ = runSlash(c.name)
        }
    }

    private func startViewOnce() {
        if canViewOnce {
            pickViewOnce = true
            showPhotoPicker = true
        } else if isGroup || isSelf {
            model.showToast("View-once photos are for one-to-one chats")
        } else {
            model.showToast("\(first) doesn't accept photos from you")
        }
    }

    // MARK: - confirms

    private func confirmClear() {
        confirm = ConfirmSpec(title: "Clear this chat?", message: "Messages disappear from this phone only. Everyone else keeps theirs.",
                              confirmLabel: "Clear") { model.clearChat(ref) }
    }

    private func confirmDelete(_ item: ChatItem) {
        let message = isSelf ? "This message will be deleted." : (isGroup ? "This message will be deleted for everyone in the group."
                                                                   : "This message will be deleted for you and \(first).")
        confirm = ConfirmSpec(title: "Delete for everyone?", message: message, confirmLabel: "Delete") {
            if let gid = groupId { model.deleteGroupMessage(gid, messageId: item.id) }
            else if let uid = userId { model.deleteMessage(userId: uid, messageId: item.id) }
        }
    }

    private func confirmCancelScheduled(_ id: Int) {
        confirm = ConfirmSpec(title: "Cancel this message?", message: "It won't be sent and is deleted from the server.",
                              confirmLabel: "Cancel message") { model.cancelScheduled(ref, messageId: id) }
    }

    private func confirmBlock(_ uid: String) {
        let name = contact?.name ?? ""
        confirm = ConfirmSpec(title: "Block \(first)?", message: "They can't message, call or find you. Your pair alias is deleted.",
                              confirmLabel: "Block") { model.block(uid, name: name) }
    }

    private func confirmDisconnect(_ uid: String) {
        confirm = ConfirmSpec(title: "Disconnect from \(first)?", message: "Neither of you can message or call the other.",
                              confirmLabel: "Disconnect") { model.removeContact(uid) }
    }

    // MARK: - sheets

    private func detents(for s: ChatSheet) -> Set<PresentationDetent> {
        switch s {
        case .attach: return [.height(220)]
        case .schedule, .link, .serverSees, .report, .help: return [.medium, .large]
        default: return [.medium]
        }
    }

    @ViewBuilder private func sheetContent(_ s: ChatSheet) -> some View {
        switch s {
        case .attach: attachSheet
        case .disappear: DisappearSheet(ref: ref)
        case .mask: VoiceMaskSheet()
        case .locate: LocateSheet(ref: ref)
        case .help: CommandsSheet { pickSlash($0) }
        case .schedule(let t, let at):
            ScheduleSheet(text: t, at: at) { value, date in
                model.scheduleText(ref, text: value, at: date)
                text = ""
            }
        case .link(let u): LinkCheckSheet(url: u)
        case .serverSees(let item): ServerSeesSheet(item: item)
        case .report(let target): ReportSheet(target: target)
        }
    }

    private var attachSheet: some View {
        HStack(spacing: 0) {
            if canPhoto || canVideo {
                SheetAction(icon: "photo.on.rectangle", label: canVideo && canPhoto ? "Photo or video" : (canPhoto ? "Photo" : "Video")) {
                    pendingAttach = .media
                    sheet = nil
                }
            }
            if canViewOnce {
                SheetAction(icon: "1.circle", label: "View once", tint: HeyColors.brass) {
                    pendingAttach = .viewOnce
                    sheet = nil
                }
            }
            if canFiles {
                SheetAction(icon: "doc", label: "Document", tint: HeyColors.success) {
                    pendingAttach = .file
                    sheet = nil
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.top, 8)
    }

    private func afterSheet() {
        guard let p = pendingAttach else { return }
        pendingAttach = nil
        switch p {
        case .media:
            pickViewOnce = false
            showPhotoPicker = true
        case .viewOnce:
            pickViewOnce = true
            showPhotoPicker = true
        case .file:
            showFileImporter = true
        }
    }

    // MARK: - sending picked media (the media builder's senders: photos re-encoded, videos made playable everywhere)

    private func sendPicked(_ item: PhotosPickerItem, viewOnce: Bool) {
        let movie = item.supportedContentTypes.contains { $0.conforms(to: .movie) || $0.conforms(to: .video) }
        if movie && !canVideo { model.showToast("\(first) doesn't accept videos from you"); return }
        if !movie && !canPhoto { model.showToast("\(first) doesn't accept photos from you"); return }
        model.sendPicked(item, to: ref, viewOnce: viewOnce)
        Haptics.tap()
    }

    private func sendFile(_ url: URL) {
        model.sendDocument(url, to: ref)
        Haptics.tap()
    }
}

/// ChatView's scroll bookkeeping. A class held in `@State` so the view keeps the same one across renders, and NOT an
/// ObservableObject: changing these must never re-render the chat (that was the loop; see `bottomMarker`).
private final class ScrollKeeper {
    /// The bottom marker is on screen right now (raw, as last reported).
    var bottomVisible = true
    /// Bumped on every marker change; a settle that finds a newer one does nothing.
    var generation = 0
    /// An animated scroll to the bottom is running.
    var scrolling = false
    /// Another scroll to the bottom was asked for while one was running.
    var pending = false
    /// The id of the last message the list has scrolled for.
    var lastId: Int?
    /// Night 3: the newest message id seen with the list at the bottom (the jump button counts what came after it).
    var seenId: Int?
    /// Night 3: how many outgoing texts there were last time (only a new one scrolls).
    var outgoingCount = 0
    /// Night 3: the list follows the bottom — true from when the bottom was last on screen (or I sent something, or
    /// tapped the jump button) until the USER scrolls it out of view.
    var sticky = true
    /// Night 3: message ids whose rows are on screen (LazyVStack onAppear / onDisappear).
    var visible = Set<Int>()
    /// Night 3: until when a bottom marker leaving the screen counts as layout (content, keyboard, our scroll).
    var layoutUntil = Date.distantPast
    /// Night 3: scrolls to the bottom started by `follow` lately (at most a few a second).
    var refollows: [Date] = []
    /// Night 3: scrolls to the bottom (set in the list's onAppear; ChatView's `followBottom` with its proxy).
    var follow: (() -> Void)?

    /// Something that moves the list's bottom just happened (or will, for `seconds`).
    func changed(for seconds: TimeInterval = 0.6) {
        layoutUntil = max(layoutUntil, Date().addingTimeInterval(seconds))
    }

    var recentlyChanged: Bool { scrolling || Date() < layoutUntil }

    /// True (and counted) if another follow-up scroll may start now: no more than 3 in 2 seconds.
    func mayRefollow() -> Bool {
        let now = Date()
        refollows.removeAll { now.timeIntervalSince($0) > 2 }
        guard refollows.count < 3 else { return false }
        refollows.append(now)
        return true
    }
}
