import SwiftUI

/**
 * People tab: search (name, @username, company), requests with Accept / Decline, sent requests (Pending → cancel),
 * results with one trailing button (Connect / Pending / Accept / Message), scan a QR, and "Have an invite code?".
 *
 * Night 3 (IU5): requests come first (they are the only thing here waiting on you) and say how and when they came;
 * every Connect / Accept / Decline shows it is working and can't be sent twice; "Pending" carries a clock so it reads
 * as a state; a search that finds nobody says why that can happen (private accounts) and offers the invite code.
 */
struct PeopleTab: View {
    @EnvironmentObject var model: AppModel
    @State private var query = ""
    /// The request I may cancel ("Cancel request?" with "Keep it", as on Android).
    @State private var cancelTarget: (id: String, personId: String, name: String)? = nil
    @State private var codeSheet = false
    /// People with a request action in flight (their button spins and ignores taps until the answer arrives).
    @State private var busy: Set<String> = []

    var body: some View {
        peopleList
        .onAppear {
            if query != model.peopleQuery { query = model.peopleQuery }
            model.refreshRequests()
            if model.people.isEmpty { model.searchPeople(model.peopleQuery, debounce: false) }
        }
        // After a request went through, the spinner stays until the lists show the new state (so the old Accept
        // can't be tapped a second time in between); `done` below handles failures and the rare unchanged list.
        .onChange(of: model.requests) { _ in busy.removeAll() }
        .onChange(of: model.people) { _ in busy.removeAll() }
        .alert("Cancel request?",
               isPresented: Binding(get: { cancelTarget != nil }, set: { if !$0 { cancelTarget = nil } })) {
            Button("Cancel request") {
                if let t = cancelTarget { act(t.personId) { done in model.cancelRequest(requestId: t.id, name: t.name, done: done) } }
            }
            Button("Keep it", role: .cancel) {}
        } message: {
            Text("\(firstName(cancelTarget?.name ?? "")) won't see your request any more. You can send a new one later.")
        }
        .heySheet(isPresented: $codeSheet) { InviteCodeEntry().environmentObject(model) }
    }

    /// The People list: search, requests, My connections, invite code, results.
    private var peopleList: some View {
        VStack(spacing: 0) {
            TabTopBar("People") {
                IconBtn("qrcode.viewfinder", label: "Scan a QR code", tint: .white) { model.open(.scan(mode: .alias, target: nil)) }
                TabMenu()
            }
            SearchField(text: $query, placeholder: "Search name, @username, company")
                .padding(.horizontal, HeySpace.gutter)
                .padding(.vertical, 10)
                .onChange(of: query) { v in
                    let q = String(v.prefix(60))
                    model.searchPeople(q, debounce: !q.isEmpty)
                }
            ScrollView {
                LazyVStack(spacing: 0) {
                    let incoming = model.requests.incoming
                    let outgoing = model.requests.outgoing
                    let searching = !query.trimmingCharacters(in: .whitespaces).isEmpty
                    if !searching {
                        if !incoming.isEmpty {
                            SectionHeader("Requests · \(incoming.count)")
                            ForEach(incoming) { r in incomingRow(r) }
                        }
                        if !outgoing.isEmpty {
                            SectionHeader("Sent · \(outgoing.count)")
                            ForEach(outgoing) { r in
                                personRow(r.person, subtitle: "Waiting for \(r.person.first) · \(HeyTime.shortTime(r.createdAt))") {
                                    pendingButton(working: busy.contains(r.person.id)) { confirmCancel(r) }
                                }
                            }
                        }
                        if !incoming.isEmpty || !outgoing.isEmpty { HeyDivider().padding(.top, HeySpace.sm) }
                        // Day 4 (D4): everyone you're connected to, A to Z (like WhatsApp's contacts).
                        SettingsRow(icon: "person.2", title: "My connections",
                                    subtitle: connectionsLine, chevron: true) {
                            model.openConnections()
                        }
                        SettingsRow(icon: "number", title: "Have an invite code?",
                                    subtitle: "Type it or scan their QR to send a request", chevron: true) {
                            codeSheet = true
                        }
                    }
                    resultsHeader(searching: searching)
                    results(searching: searching)
                }
                .padding(.bottom, HeySpace.listBottomPadding)
            }
            .scrollDismissesKeyboard(.interactively)
            .refreshable {
                model.refreshRequests()
                model.searchPeople(model.peopleQuery, debounce: false)
            }
        }
        .background(HeyColors.surface)
    }

    /// "Results" / "On Hey", with a small spinner while a search is running over results already shown.
    private func resultsHeader(searching: Bool) -> some View {
        let n = shownPeople(searching: searching).count
        return SectionHeader(searching && !model.peopleLoading ? "Results · \(n)" : (searching ? "Results" : "On Hey"))
            .overlay(alignment: .bottomTrailing) {
                if model.peopleLoading && !model.people.isEmpty {
                    ProgressView()
                        .tint(HeyColors.slate)
                        .scaleEffect(0.8)
                        .padding(.trailing, HeySpace.gutter)
                        .padding(.bottom, 4)
                        .accessibilityLabel("Searching")
                }
            }
    }

    @ViewBuilder private func results(searching: Bool) -> some View {
        // Wave 3 (CI walk-18): someone with a pending request showed twice — under "Requests" with Decline / Accept
        // and again under "On Hey" with Accept. Outside a search, the people already in Requests or Sent are left out
        // of "On Hey" (as on Android); a search still finds everyone.
        let listed = searching ? Set<String>()
            : Set(model.requests.incoming.map { $0.person.id } + model.requests.outgoing.map { $0.person.id })
        let people = shownPeople(searching: searching)
        if people.isEmpty {
            if model.peopleLoading {
                // Say it in words too (as on Android): a skeleton alone doesn't tell you a search is running.
                Text(searching ? "Searching…" : "Loading…")
                    .heyFont(.subheadline)
                    .foregroundColor(HeyColors.slate)
                    .frame(maxWidth: .infinity)
                    .padding(.top, HeySpace.lg)
                    .accessibilityHidden(true) // the skeleton below is the one "Searching" element
                SkeletonList(rows: 3, avatar: .circle, label: searching ? "Searching" : "Loading people")
                    .frame(height: 3 * HeySpace.rowHeight)
            } else if searching {
                EmptyState(icon: "person.crop.circle.badge.questionmark", title: "No one found",
                           message: "Check the spelling. People with a private account don't show up in search; ask for their invite code instead.",
                           actionLabel: "Enter an invite code") { codeSheet = true }
            } else if !listed.isEmpty {
                // Everyone listed is already in Requests or Sent above — "Nobody else is here yet" would be untrue.
                EmptyView()
            } else {
                EmptyState(icon: "person.2", title: "Nobody else is here yet", message: "Invite someone with your code or QR.",
                           actionLabel: "Share your invite code", action: { model.open(.myCode) },
                           secondaryLabel: "Enter someone's code", secondaryAction: { codeSheet = true })
            }
        } else {
            ForEach(people) { p in
                let blocked = p.relation == "blocked"
                let working = busy.contains(p.id)
                personRow(p, subtitle: blocked ? "Blocked" : personLine(p),
                          online: p.relation == "connected" && model.isOnline(p.id, fallback: p.online)) {
                    switch p.relation {
                    case "connected":
                        HeyButton("Message", variant: .outline, small: true) { model.open(.chat(userId: p.id)) }
                    case "outgoing":
                        pendingButton(working: working) { if let rid = p.requestId { confirmCancel(id: rid, personId: p.id, name: p.name) } }
                    case "incoming":
                        HeyButton("Accept", small: true, loading: working, haptic: .success) {
                            guard let rid = p.requestId else { return }
                            act(p.id) { done in model.accept(requestId: rid, name: p.name, done: done) }
                        }
                    case "blocked":
                        HeyButton("Unblock", variant: .outline, small: true) { model.unblock(p.id, name: p.name) }
                    default:
                        HeyButton("Connect", small: true, loading: working, haptic: .tap) { act(p.id) { done in model.connect(p, done: done) } }
                    }
                }
            }
        }
    }

    /// "12 connections · see them all", or how to get the first one.
    private var connectionsLine: String {
        let n = model.myConnections.count
        return n == 0 ? "People you connect with show up here" : "\(ConnectionIndex.countText(n)) · see them all"
    }

    /// The people under "Results" / "On Hey": not me, and (outside a search) not those already in Requests or Sent.
    private func shownPeople(searching: Bool) -> [Person] {
        let listed = searching ? Set<String>()
            : Set(model.requests.incoming.map { $0.person.id } + model.requests.outgoing.map { $0.person.id })
        return model.people.filter { !model.isSelf($0.id) && !listed.contains($0.id) }
    }

    /// The state of a request I sent: a clock says "waiting"; a tap offers to cancel it.
    private func pendingButton(working: Bool = false, _ action: @escaping () -> Void) -> some View {
        HeyButton("Pending", variant: .outline, small: true, icon: "clock", loading: working, action: action)
            .accessibilityHint("Cancels the request")
    }

    private func personLine(_ p: Person) -> String {
        if !p.roleLine.isEmpty { return p.roleLine }
        return p.username.map { "@\($0)" } ?? "On Hey"
    }

    private func personRow<T: View>(_ p: Person, subtitle: String, online: Bool = false, @ViewBuilder trailing: () -> T) -> some View {
        ListRow {
            AvatarImage(id: p.id, name: p.name, hasPhoto: p.hasAvatar, size: HeySpace.listAvatar, online: online)
        } content: {
            RowTitle(p.name, verified: p.verified)
            RowSubtitle(subtitle)
        } trailing: {
            trailing()
        }
        .onTap { model.open(.profile(userId: p.id)) }
    }

    private func incomingRow(_ r: ConnRequest) -> some View {
        let p = r.person
        let working = busy.contains(p.id)
        let how = r.via == "alias" ? "Used your invite code" : "Wants to connect"
        return ListRow {
            AvatarImage(id: p.id, name: p.name, hasPhoto: p.hasAvatar, size: HeySpace.listAvatar)
        } content: {
            RowTitle(p.name, verified: p.verified)
            if !p.roleLine.isEmpty { RowSubtitle(p.roleLine) }
            Text("\(how) · \(HeyTime.shortTime(r.createdAt))")
                .heyFont(.caption)
                .foregroundColor(HeyColors.slate)
                .lineLimit(1)
            HStack(spacing: 8) {
                HeyButton("Decline", variant: .outline, small: true, enabled: !working) {
                    act(p.id) { done in model.decline(requestId: r.id, done: done) }
                }
                HeyButton("Accept", small: true, loading: working, haptic: .success) {
                    act(p.id) { done in model.accept(requestId: r.id, name: p.name, done: done) }
                }
            }
            .padding(.top, 6)
        }
        .onTap { model.open(.profile(userId: p.id)) }
    }

    /**
     * Runs a request action once per person. Pass 3: the spinner follows the request itself (`done`, SEC4) — a
     * refusal frees the button the moment it comes back (its toast says why); a success leaves it spinning until the
     * refreshed lists replace the row, or at most 2 s if they come back unchanged.
     */
    private func act(_ personId: String, _ run: (@escaping (Bool) -> Void) -> Void) {
        guard !busy.contains(personId) else { return }
        busy.insert(personId)
        run { ok in
            if !ok { busy.remove(personId); return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { busy.remove(personId) }
        }
    }

    private func confirmCancel(_ r: ConnRequest) { confirmCancel(id: r.id, personId: r.person.id, name: r.person.name) }

    private func confirmCancel(id: String, personId: String, name: String) { cancelTarget = (id, personId, name) }
}

/// "Have someone's code?": type HEY-XXXX-… and send a request.
struct InviteCodeEntry: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    @State private var code = ""
    @State private var sending = false

    private var trimmed: String { code.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            SheetHeading("Have someone's code?").padding(.horizontal, -HeySpace.gutter)
            Text("Their code is on their Invite code & QR page. Sending it asks them to connect; nothing is shared until they accept.")
                .heyFont(.subheadline)
                .foregroundColor(HeyColors.slate)
                .fixedSize(horizontal: false, vertical: true)
            GroundField(placeholder: "HEY-XXXX-XXXX-XXXX", text: $code, mono: true, capitalization: .characters,
                        keyboard: .asciiCapable, limit: 64)
            HeyButton("Send request", enabled: trimmed.count >= 8, fullWidth: true, loading: sending, haptic: .tap) {
                sending = true
                model.joinWithAlias(trimmed) {
                    sending = false
                    code = ""
                    dismiss()
                }
            }
            HeyButton("Scan a QR code instead", variant: .ghost, icon: "qrcode.viewfinder", fullWidth: true) {
                dismiss()
                model.open(.scan(mode: .alias, target: nil))
            }
        }
        .padding(.horizontal, HeySpace.gutter)
        // A refused code ends in a toast (and no `done`): the button is live again so it can be corrected.
        .onChange(of: model.toast) { t in if t != nil { sending = false } }
    }
}
