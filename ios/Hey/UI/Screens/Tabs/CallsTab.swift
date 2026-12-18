import SwiftUI

/**
 * Calls tab: history rows (direction icon, missed in red, day + time + length), call back with the same kind,
 * long-press for voice / video / message / profile. The call screen itself is the media builder's.
 */
struct CallsTab: View {
    @EnvironmentObject var model: AppModel
    @State private var actionsFor: Call? = nil

    var body: some View {
        VStack(spacing: 0) {
            TabTopBar("Calls") { TabMenu() }
            if model.callHistory.isEmpty {
                ScrollView {
                    EmptyState(icon: "phone", title: "No calls yet", message: "Start a voice or video call from any chat.")
                }
                .refreshable { model.refreshAll() }
            } else {
                List {
                    ForEach(model.callHistory) { c in
                        callRow(c)
                            .listRowInsets(EdgeInsets())
                            .listRowSeparator(.hidden)
                            .listRowBackground(HeyColors.surface)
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
        }
        .background(HeyColors.surface)
        .onAppear { model.markCallsSeen() }
        .onChange(of: model.callHistory.count) { _ in model.markCallsSeen() }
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

    private func name(of c: Call) -> String { c.person?.name ?? model.contact(c.otherId)?.name ?? "Unknown" }

    private func canCall(_ userId: String) -> Bool { model.isConnected(userId) && !model.isSelf(userId) }

    private func callRow(_ c: Call) -> some View {
        let otherId = c.otherId
        let who = name(of: c)
        let missed = c.incoming && c.status == "missed"
        let direction = missed ? "Missed" : (c.incoming ? "Incoming" : "Outgoing")
        // 8.1: a missed call gets its own symbol too (it was the incoming arrow in red).
        let icon = missed ? "phone.down" : (c.incoming ? "phone.arrow.down.left" : "phone.arrow.up.right")
        let callable = canCall(otherId)
        return ListRow {
            AvatarImage(id: otherId, name: who, hasPhoto: c.person?.hasAvatar ?? model.contact(otherId)?.hasAvatar ?? false,
                        size: HeySpace.listAvatar)
        } content: {
            RowTitle(who, verified: c.person?.verified ?? false, color: missed ? HeyColors.danger : HeyColors.ink)
            HStack(spacing: 5) {
                Image(systemName: icon)
                    .font(.system(size: 12))
                    .foregroundColor(missed ? HeyColors.danger : HeyColors.slate)
                // 8.1: a missed call used to differ from an answered incoming one by red text and nothing else —
                // same words, same icon. The word is there now, so colour is not carrying it alone.
                Text(missed ? "Missed · \(detail(c))" : detail(c))
                    .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
                    .foregroundColor(missed ? HeyColors.danger : HeyColors.slate)
                    .lineLimit(1)
            }
            .accessibilityElement(children: .combine)
            .accessibilityLabel("\(direction) \(c.isVideo ? "video" : "voice") call, \(detail(c))")
        } trailing: {
            if callable {
                IconBtn(c.isVideo ? "video" : "phone", label: c.isVideo ? "Video call \(who)" : "Voice call \(who)",
                        tint: HeyColors.cobalt) {
                    model.startCall(otherId, video: c.isVideo)
                }
            }
        }
        .onTap { if callable { model.open(.chat(userId: otherId)) } else { model.open(.profile(userId: otherId)) } }
        .onLongPress {
            Haptics.press()
            actionsFor = c
        }
        .overlay(alignment: .bottom) { InsetDivider() }
    }

    /// "Today, 14:05 · 3:12" (length only for calls that connected).
    private func detail(_ c: Call) -> String {
        var s = HeyTime.dayLabel(c.createdAt) + ", " + HeyTime.clockTime(c.createdAt)
        if let a = c.answeredAt, let e = c.endedAt, c.status == "ended" || c.status == "connected" {
            s += " · " + HeyTime.durationText(ms: max(0, Int(e.timeIntervalSince(a) * 1000)))
        }
        return s
    }
}
