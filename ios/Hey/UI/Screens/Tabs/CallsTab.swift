import SwiftUI

/**
 * Calls tab: history grouped by day (Today / Yesterday / 3 Nov), each row saying in words what happened (Missed /
 * Incoming / Outgoing, and No answer / Declined when it never connected) next to its own arrow, and a call-back button
 * of the same kind. "All / Missed" filter; FAB → New call (pick a connection, voice or video). Long-press for voice /
 * video / message / profile. The call screen itself is Calls/CallScreen.swift.
 *
 * Night 3 (IU4): day headers (the day was repeated in every row), the direction is a word on every row (it was a word
 * only for missed calls — incoming vs outgoing was an arrow alone), unanswered outgoing calls say "No answer", a
 * Missed filter, and a way to start a call from this tab (it had none: "Start a call from any chat" was the only hint).
 */
struct CallsTab: View {
    @EnvironmentObject var model: AppModel
    @State private var actionsFor: Call? = nil
    @State private var missedOnly = false
    @State private var newCall = false
    @Environment(\.dynamicTypeSize) private var typeSize

    private var callable: [Contact] {
        model.conversations.map { $0.contact }.filter { !model.isSelf($0.id) }
    }

    var body: some View {
        let all = model.callHistory
        let shown = missedOnly ? all.filter(isMissed) : all
        ZStack(alignment: .bottomTrailing) {
            VStack(spacing: 0) {
                TabTopBar("Calls") { TabMenu() }
                if all.isEmpty && !model.callsLoaded {
                    LoadingState(skeleton: .circle) // night 3 (pass 2): the list's shape, not "No calls yet", while it loads
                } else if all.isEmpty {
                    ScrollView {
                        if callable.isEmpty {
                            EmptyState(icon: "phone", title: "No calls yet",
                                       message: "Connect with someone first, then call them from here or from your chat.",
                                       actionLabel: "Find people") { model.tab = .people }
                        } else {
                            EmptyState(icon: "phone", title: "No calls yet",
                                       message: "Voice and video calls are encrypted. Start one here or from any chat.",
                                       actionLabel: "New call") { newCall = true }
                        }
                    }
                    .refreshable { model.refreshAll() }
                } else {
                    HStack(spacing: 8) {
                        FilterPill(label: "All", selected: !missedOnly) { missedOnly = false }
                        FilterPill(label: "Missed", selected: missedOnly) { missedOnly = true }
                        Spacer()
                    }
                    .padding(.horizontal, HeySpace.gutter)
                    if shown.isEmpty {
                        ScrollView {
                            EmptyState(icon: "phone.badge.checkmark", title: "No missed calls",
                                       message: "Calls you didn't answer show here.",
                                       actionLabel: "Show all calls") { missedOnly = false }
                        }
                        .refreshable { model.refreshAll() }
                    } else {
                        list(shown)
                    }
                }
            }
            if !callable.isEmpty {
                Fab("phone.badge.plus", label: "New call") { newCall = true }
            }
        }
        .background(HeyColors.surface)
        .onAppear { model.markCallsSeen() }
        .onChange(of: model.callHistory.count) { _ in model.markCallsSeen() }
        .heySheet(isPresented: $newCall) { NewCallSheet().environmentObject(model) }
        .confirmationDialog(actionsFor.map { name(of: $0) } ?? "",
                            isPresented: Binding(get: { actionsFor != nil }, set: { if !$0 { actionsFor = nil } }),
                            titleVisibility: .visible, presenting: actionsFor) { c in
            let otherId = c.otherId
            if canCall(otherId) {
                Button("Voice call") { model.startCall(otherId, video: false) }
                Button("Video call") { model.startCall(otherId, video: true) }
                Button("Message") { model.open(.chat(userId: otherId)) }
            }
            Button("View profile") { model.open(.profile(userId: otherId)) }
            Button("Cancel", role: .cancel) {}
        }
    }

    /// The history, one section per day (the list is newest first, so days come out in order).
    private func list(_ calls: [Call]) -> some View {
        var days: [(label: String, calls: [Call])] = []
        for c in calls {
            let d = HeyTime.dayLabel(c.createdAt)
            if days.last?.label == d { days[days.count - 1].calls.append(c) } else { days.append((d, [c])) }
        }
        return List {
            ForEach(days, id: \.label) { day in
                Section {
                    ForEach(day.calls) { c in
                        callRow(c)
                            .listRowInsets(EdgeInsets())
                            .listRowSeparator(.hidden)
                            .listRowBackground(HeyColors.surface)
                    }
                } header: {
                    SectionHeader(day.label)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(HeyColors.surface) // a plain List's sticky header is grey by default
                        .listRowInsets(EdgeInsets())
                        .accessibilityAddTraits(.isHeader)
                }
            }
            Color.clear.frame(height: HeySpace.listBottomPadding)
                .listRowInsets(EdgeInsets())
                .listRowSeparator(.hidden)
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .background(HeyColors.surface)
        .refreshable { model.refreshAll() }
    }

    private func name(of c: Call) -> String { c.person?.name ?? model.contact(c.otherId)?.name ?? "Unknown" }

    private func canCall(_ userId: String) -> Bool { model.isConnected(userId) && !model.isSelf(userId) }

    private func isMissed(_ c: Call) -> Bool { c.incoming && c.status == "missed" }

    private func callRow(_ c: Call) -> some View {
        let otherId = c.otherId
        let who = name(of: c)
        let missed = isMissed(c)
        let words = summary(c)
        let kind = c.isVideo ? "video" : "voice"
        // a missed call has its own symbol; the arrow says in or out for the rest
        let icon = missed ? "phone.down" : (c.incoming ? "phone.arrow.down.left" : "phone.arrow.up.right")
        let callable = canCall(otherId)
        return ListRow {
            AvatarImage(id: otherId, name: who, hasPhoto: c.person?.hasAvatar ?? model.contact(otherId)?.hasAvatar ?? false,
                        size: HeySpace.listAvatar)
        } content: {
            RowTitle(who, verified: c.person?.verified ?? false, color: missed ? HeyColors.danger : HeyColors.ink)
            HStack(spacing: 5) {
                Image(systemName: icon)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundColor(missed ? HeyColors.danger : HeyColors.slate)
                if c.isVideo {
                    Image(systemName: "video").font(.system(size: 11)).foregroundColor(HeyColors.slate)
                }
                Text(words.joined(separator: " · "))
                    .font(HeyFont.body(HeyType.secondary, missed ? .medium : .regular, relativeTo: .subheadline))
                    .foregroundColor(missed ? HeyColors.danger : HeyColors.slate)
                    .monospacedDigit()
                    .lineLimit(typeSize.isAccessibilitySize ? 3 : 1)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("\(words[0]) \(kind) call, \(HeyTime.dayLabel(c.createdAt)), \(words.dropFirst().joined(separator: ", "))")
        } trailing: {
            if callable {
                IconBtn(c.isVideo ? "video" : "phone", label: c.isVideo ? "Video call \(who)" : "Voice call \(who)",
                        tint: HeyColors.cobalt) {
                    Haptics.tap()
                    model.startCall(otherId, video: c.isVideo)
                }
            }
        }
        .onTap { if callable { model.open(.chat(userId: otherId)) } else { model.open(.profile(userId: otherId)) } }
        .onLongPress {
            Haptics.press()
            actionsFor = c
        }
        .accessibilityHint(callable ? "Opens the chat. Touch and hold for more." : "Opens the profile.")
        .overlay(alignment: .bottom) { InsetDivider() }
    }

    /// ["Outgoing", "No answer", "14:05"] / ["Incoming", "14:05", "3:12"] / ["Missed", "14:05"] — the day is the header.
    private func summary(_ c: Call) -> [String] {
        var out: [String] = []
        if isMissed(c) { out.append("Missed") } else { out.append(c.incoming ? "Incoming" : "Outgoing") }
        if !c.incoming && c.status == "missed" { out.append("No answer") }
        if c.status == "declined" { out.append("Declined") }
        if c.status == "ringing" || c.status == "connected" { out.append("Now") }
        out.append(HeyTime.clockTime(c.createdAt))
        if let a = c.answeredAt, let e = c.endedAt, c.status == "ended" || c.status == "connected" {
            out.append(HeyTime.durationText(ms: max(0, Int(e.timeIntervalSince(a) * 1000))))
        }
        return out
    }
}

/// FAB on Calls: pick a connection and call them, voice or video, in one tap.
private struct NewCallSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    @State private var query = ""

    var body: some View {
        let contacts = model.conversations.map { $0.contact }
            .filter { !model.isSelf($0.id) }
            .sorted { $0.name.lowercased() < $1.name.lowercased() }
        let q = query.trimmingCharacters(in: .whitespaces)
        let shown = q.isEmpty ? contacts : contacts.filter {
            $0.name.localizedCaseInsensitiveContains(q) || ($0.username ?? "").localizedCaseInsensitiveContains(q)
        }
        VStack(spacing: 0) {
            SheetHeading("New call")
            if contacts.count > 6 {
                SearchField(text: $query, placeholder: "Search connections")
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.vertical, 6)
            }
            ScrollView {
                LazyVStack(spacing: 0) {
                    ForEach(shown) { c in
                        ListRow {
                            AvatarImage(id: c.id, name: c.name, hasPhoto: c.hasAvatar, size: HeySpace.listAvatar,
                                        online: model.isOnline(c.id, fallback: c.online))
                        } content: {
                            RowTitle(c.name, verified: c.verified)
                            if !c.roleLine.isEmpty { RowSubtitle(c.roleLine) }
                        } trailing: {
                            HStack(spacing: 0) {
                                IconBtn("phone", label: "Voice call \(c.name)", tint: HeyColors.cobalt) { call(c, video: false) }
                                IconBtn("video", label: "Video call \(c.name)", tint: HeyColors.cobalt) { call(c, video: true) }
                            }
                        }
                        .onTap { call(c, video: false) }
                        .accessibilityHint("Starts a voice call")
                    }
                    if shown.isEmpty && !q.isEmpty {
                        EmptyState(icon: "magnifyingglass", title: "No results", message: "No one matches “\(q)”.")
                    }
                }
            }
        }
    }

    private func call(_ c: Contact, video: Bool) {
        Haptics.tap()
        dismiss()
        // let the sheet go before the call screen covers everything
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { model.startCall(c.id, video: video) }
    }
}
