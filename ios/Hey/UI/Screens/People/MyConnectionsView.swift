import SwiftUI

/**
 * Day 4 (D4): My connections, like WhatsApp's contact list. Everyone you are connected to: photo (or initials), name
 * with the verified seal, @username, online dot; a search; A to Z sections with a letter index down the side (tap or
 * slide a finger along it); the count. A row opens their profile; Message and Call are one tap on the row. With nobody
 * yet, it points to your invite code and to entering someone's code.
 *
 * A pushed screen (`Route.connections`, `model.openConnections()`). The sorting, search and sections are ConnectionIndex
 * (tested in HeyTests/MyConnectionsTests).
 */
struct MyConnectionsView: View {
    @EnvironmentObject var model: AppModel
    @State private var query = ""
    /// "Enter someone's code" (the People tab's invite code sheet).
    @State private var codeSheet = false
    /// The letter under the finger while it slides down the index (shown big in the middle, as in Contacts).
    @State private var scrubbing: String? = nil
    /// The letter VoiceOver's Next letter / Previous letter last jumped to.
    @State private var axLetter: String? = nil

    /// One letter of the index at most: easy to hit, and 27 of them fit a phone held upright.
    private let indexRowHeight: CGFloat = 17

    var body: some View {
        let all = model.myConnections
        let sections = ConnectionIndex.sections(all, query: query)
        let shown = sections.reduce(0) { $0 + $1.people.count }
        let searching = !query.trimmingCharacters(in: .whitespaces).isEmpty
        VStack(spacing: 0) {
            ScreenTopBar("My connections", subtitle: all.isEmpty ? nil : ConnectionIndex.countText(all.count), onBack: { model.back() }) {
                IconBtn("qrcode", label: "Invite code & QR", tint: .white) { model.open(.myCode) }
            }
            if !all.isEmpty {
                SearchField(text: $query, placeholder: "Search your connections")
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.vertical, 10)
            }
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 0) {
                        if all.isEmpty {
                            if model.loaded {
                                EmptyState(icon: "person.2", title: "No connections yet",
                                           message: "When someone accepts your request, or you accept theirs, they show up here. Share your invite code so people can find you.",
                                           actionLabel: "Share your invite code", action: { model.open(.myCode) },
                                           secondaryLabel: "Enter someone's code", secondaryAction: { codeSheet = true })
                                    .padding(.top, HeySpace.xl)
                            } else {
                                SkeletonList(rows: 5, avatar: .circle, label: "Loading your connections")
                            }
                        } else if sections.isEmpty {
                            EmptyState(icon: "magnifyingglass", title: "No one found",
                                       message: "None of your connections matches \"\(query.trimmingCharacters(in: .whitespaces))\". To find someone new, search in People.",
                                       actionLabel: "Clear search", action: { query = "" })
                                .padding(.top, HeySpace.xl)
                        } else {
                            if searching { SectionHeader("Results · \(shown)") }
                            ForEach(sections) { section in
                                SectionHeader(section.letter)
                                    .id(section.letter)
                                ForEach(section.people) { c in row(c) }
                            }
                        }
                    }
                    .padding(.trailing, sections.count > 1 ? 18 : 0) // room for the index
                    .padding(.bottom, HeySpace.listBottomPadding)
                }
                .scrollDismissesKeyboard(.interactively)
                .refreshable { model.refreshConversations() }
                .overlay(alignment: .trailing) {
                    if sections.count > 1 {
                        // The rows shrink to fit a short screen (landscape) so the whole index stays reachable.
                        GeometryReader { geo in
                            let letters = sections.map(\.letter)
                            let fit = (geo.size.height - 16) / CGFloat(max(1, letters.count))
                            index(letters, rowHeight: max(8, min(indexRowHeight, fit)), proxy: proxy)
                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .trailing)
                        }
                    }
                }
                .overlay {
                    if let scrubbing {
                        Text(scrubbing)
                            .font(HeyFont.display(40, relativeTo: .largeTitle))
                            .foregroundColor(.white)
                            .frame(width: 80, height: 80)
                            .background(RoundedRectangle(cornerRadius: HeyRadius.lg, style: .continuous).fill(HeyColors.ink.opacity(0.85)))
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                    }
                }
            }
        }
        .background(HeyColors.surface)
        .heySheet(isPresented: $codeSheet) { InviteCodeEntry().environmentObject(model) }
    }

    private func row(_ c: Contact) -> some View {
        let online = model.isOnline(c.id, fallback: c.online)
        return ListRow {
            AvatarImage(id: c.id, name: c.name, hasPhoto: c.hasAvatar, size: HeySpace.listAvatar, online: online)
        } content: {
            RowTitle(c.name.isEmpty ? "Hey user" : c.name, verified: c.verified)
            RowSubtitle(ConnectionIndex.subtitle(c))
        } trailing: {
            HStack(spacing: 0) {
                IconBtn("bubble.left", label: "Message \(c.first)", tint: HeyColors.cobalt) { model.open(.chat(userId: c.id)) }
                if c.theirs.allowVoiceCalls {
                    IconBtn("phone", label: "Call \(c.first)", tint: HeyColors.cobalt) { model.startCall(c.id, video: false) }
                }
            }
        }
        .onTap { model.open(.profile(userId: c.id)) }
    }

    /// The letters down the right edge: a tap jumps to one; a finger sliding along it scrolls as it goes.
    private func index(_ letters: [String], rowHeight: CGFloat, proxy: ScrollViewProxy) -> some View {
        VStack(spacing: 0) {
            ForEach(letters, id: \.self) { l in
                Text(l)
                    .font(HeyFont.body(min(11, rowHeight * 0.7), .semibold))
                    .foregroundColor(HeyColors.cobalt)
                    .frame(width: 18, height: rowHeight)
            }
        }
        .padding(.vertical, 4)
        .contentShape(Rectangle())
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { v in
                    guard let i = ConnectionIndex.indexRow(atY: Double(v.location.y - 4), rowHeight: Double(rowHeight),
                                                           count: letters.count) else { return }
                    let l = letters[i]
                    if scrubbing != l {
                        scrubbing = l
                        Haptics.selection()
                        proxy.scrollTo(l, anchor: .top)
                    }
                }
                .onEnded { _ in scrubbing = nil }
        )
        .padding(.trailing, 2)
        // VoiceOver: one element ("Section index, A") with Next letter / Previous letter actions. The letters' section
        // headers are headings too, so the headings rotor walks them as well.
        .accessibilityElement()
        .accessibilityLabel("Section index")
        .accessibilityValue(axLetter ?? letters.first ?? "")
        .accessibilityAction(named: "Next letter") { stepLetter(letters, by: 1, proxy: proxy) }
        .accessibilityAction(named: "Previous letter") { stepLetter(letters, by: -1, proxy: proxy) }
    }

    private func stepLetter(_ letters: [String], by step: Int, proxy: ScrollViewProxy) {
        guard !letters.isEmpty else { return }
        let current = letters.firstIndex(of: axLetter ?? "") ?? 0
        let next = min(letters.count - 1, max(0, current + step))
        axLetter = letters[next]
        proxy.scrollTo(letters[next], anchor: .top)
    }
}
