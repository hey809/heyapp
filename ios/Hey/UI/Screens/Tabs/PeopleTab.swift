import SwiftUI

/**
 * People tab: search (name, @username, company), requests with Accept / Decline, sent requests (Pending → cancel),
 * results with one trailing button (Connect / Pending / Accept / Message), scan a QR, and "Have an invite code?".
 */
struct PeopleTab: View {
    @EnvironmentObject var model: AppModel
    @State private var query = ""
    @State private var confirm: ConfirmSpec? = nil
    @State private var codeSheet = false

    var body: some View {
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
                        SettingsRow(icon: "number", title: "Have an invite code?", subtitle: "Send a request with someone's code") {
                            codeSheet = true
                        }
                        if !incoming.isEmpty {
                            SectionHeader("Requests · \(incoming.count)")
                            ForEach(incoming) { r in incomingRow(r) }
                        }
                        if !outgoing.isEmpty {
                            SectionHeader("Sent")
                            ForEach(outgoing) { r in
                                personRow(r.person, subtitle: personLine(r.person)) {
                                    HeyButton("Pending", variant: .outline, small: true) { confirmCancel(r) }
                                        .accessibilityHint("Cancels the request")
                                }
                            }
                        }
                    }
                    SectionHeader(searching ? "Results" : "On Hey")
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
        .onAppear {
            if query != model.peopleQuery { query = model.peopleQuery }
            model.refreshRequests()
            if model.people.isEmpty { model.searchPeople(model.peopleQuery, debounce: false) }
        }
        .confirmAlert($confirm)
        .heySheet(isPresented: $codeSheet) { InviteCodeEntry().environmentObject(model) }
    }

    @ViewBuilder private func results(searching: Bool) -> some View {
        // Wave 3 (CI walk-18): someone with a pending request showed twice — under "Requests" with Decline / Accept
        // and again under "On Hey" with Accept. Outside a search, the people already in Requests or Sent are left out
        // of "On Hey" (as on Android); a search still finds everyone.
        let listed = searching ? Set<String>()
            : Set(model.requests.incoming.map { $0.person.id } + model.requests.outgoing.map { $0.person.id })
        let people = model.people.filter { !model.isSelf($0.id) && !listed.contains($0.id) }
        if people.isEmpty {
            if model.peopleLoading {
                ProgressView().tint(HeyColors.slate).frame(maxWidth: .infinity, minHeight: 120)
            } else if searching {
                EmptyState(icon: "person.crop.circle.badge.questionmark", title: "No one found", message: "Try a name, @username or company.")
            } else if !listed.isEmpty {
                // Everyone listed is already in Requests or Sent above — "Nobody else is here yet" would be untrue.
                EmptyView()
            } else {
                EmptyState(icon: "person.2", title: "Nobody else is here yet", message: "Invite someone with your code or QR.",
                           actionLabel: "Share your invite code") { model.open(.myCode) }
            }
        } else {
            ForEach(people) { p in
                let blocked = p.relation == "blocked"
                personRow(p, subtitle: blocked ? "Blocked" : personLine(p),
                          online: p.relation == "connected" && model.isOnline(p.id, fallback: p.online)) {
                    switch p.relation {
                    case "connected":
                        HeyButton("Message", variant: .outline, small: true) { model.open(.chat(userId: p.id)) }
                    case "outgoing":
                        HeyButton("Pending", variant: .outline, small: true) {
                            if let rid = p.requestId { confirmCancel(id: rid, name: p.name) }
                        }
                    case "incoming":
                        HeyButton("Accept", small: true) { if let rid = p.requestId { model.accept(requestId: rid, name: p.name) } }
                    case "blocked":
                        EmptyView()
                    default:
                        HeyButton("Connect", small: true) { model.connect(p) }
                    }
                }
            }
        }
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
        return ListRow {
            AvatarImage(id: p.id, name: p.name, hasPhoto: p.hasAvatar, size: HeySpace.listAvatar)
        } content: {
            RowTitle(p.name, verified: p.verified)
            RowSubtitle(p.roleLine.isEmpty ? (r.via == "alias" ? "Used your invite code" : "Wants to connect") : p.roleLine)
            HStack(spacing: 8) {
                HeyButton("Decline", variant: .outline, small: true) { model.decline(requestId: r.id) }
                HeyButton("Accept", small: true) { model.accept(requestId: r.id, name: p.name) }
            }
            .padding(.top, 6)
        }
        .onTap { model.open(.profile(userId: p.id)) }
    }

    private func confirmCancel(_ r: ConnRequest) { confirmCancel(id: r.id, name: r.person.name) }

    private func confirmCancel(id: String, name: String) {
        confirm = ConfirmSpec(title: "Cancel request?",
                              message: "\(firstName(name)) won't see your request any more. You can send a new one later.",
                              confirmLabel: "Cancel request") { model.cancelRequest(requestId: id, name: name) }
    }
}

/// "Have someone's code?": type HEY-XXXX-… and send a request.
struct InviteCodeEntry: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    @State private var code = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            SheetHeading("Have someone's code?").padding(.horizontal, -HeySpace.gutter)
            GroundField(placeholder: "HEY-XXXX-XXXX-XXXX", text: $code, mono: true, capitalization: .characters,
                        keyboard: .asciiCapable, limit: 64)
            HeyButton("Send request", enabled: code.trimmingCharacters(in: .whitespaces).count >= 8, fullWidth: true) {
                model.joinWithAlias(code.trimmingCharacters(in: .whitespacesAndNewlines)) {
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
    }
}
