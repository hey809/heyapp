import SwiftUI
import UIKit

// The chat's bubbles (DESIGN.md "Chat screen"): mine = Ink with white text, theirs = white; 18 pt corners with a 4 pt
// tail corner on the last bubble of a run; time (+ ticks on mine) inside, bottom-right. Media bodies come from the
// media builder's hooks (MediaHooks.swift); the frame, caption, links and time are drawn here.

/// Read ticks on my Ink bubbles: a light blue that stays readable on dark.
private let readOnDark = Color(hex: 0x8FB4FF)
private let onInkMuted = Color.white.opacity(0.7)

/// 18 pt corners; the tail side gets a 4 pt corner on the last bubble of a run (iOS 16: no UnevenRoundedRectangle).
struct BubbleShape: Shape {
    var mine: Bool
    var tail: Bool

    func path(in r: CGRect) -> Path {
        let limit = min(r.width, r.height) / 2
        let big = min(18, limit)
        let small = min(4, limit)
        let tl = big, tr = big
        let br = (tail && mine) ? small : big
        let bl = (tail && !mine) ? small : big
        var p = Path()
        p.move(to: CGPoint(x: r.minX + tl, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX - tr, y: r.minY))
        p.addArc(tangent1End: CGPoint(x: r.maxX, y: r.minY), tangent2End: CGPoint(x: r.maxX, y: r.minY + tr), radius: tr)
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY - br))
        p.addArc(tangent1End: CGPoint(x: r.maxX, y: r.maxY), tangent2End: CGPoint(x: r.maxX - br, y: r.maxY), radius: br)
        p.addLine(to: CGPoint(x: r.minX + bl, y: r.maxY))
        p.addArc(tangent1End: CGPoint(x: r.minX, y: r.maxY), tangent2End: CGPoint(x: r.minX, y: r.maxY - bl), radius: bl)
        p.addLine(to: CGPoint(x: r.minX, y: r.minY + tl))
        p.addArc(tangent1End: CGPoint(x: r.minX, y: r.minY), tangent2End: CGPoint(x: r.minX + tl, y: r.minY), radius: tl)
        p.closeSubpath()
        return p
    }
}

/// Time (+ timer icon when disappearing, + ticks on my 1:1 messages), inside the bubble.
struct MetaRow: View {
    let item: ChatItem
    let ticks: Bool
    let onDark: Bool
    var forcedColor: Color? = nil

    var body: some View {
        let muted = forcedColor ?? (onDark ? onInkMuted : HeyColors.slateLight)
        HStack(spacing: 3) {
            if item.expiresAt != nil {
                Image(systemName: "timer").font(.system(size: 10)).foregroundColor(muted).accessibilityLabel("Disappears")
            }
            if item.scheduled {
                Image(systemName: "clock").font(.system(size: 10)).foregroundColor(muted).accessibilityLabel("Scheduled")
                Text(HeyTime.scheduleLabel(item.deliverAt))
            } else {
                Text(HeyTime.clockTime(item.createdAt))
            }
            if ticks && !item.scheduled {
                let read = item.read || item.opened
                ZStack(alignment: .leading) {
                    Image(systemName: "checkmark")
                    if read { Image(systemName: "checkmark").offset(x: 5) }
                }
                .font(.system(size: 10, weight: .bold))
                .foregroundColor(read ? (onDark ? readOnDark : HeyColors.cobalt) : muted)
                .frame(width: read ? 17 : 12, alignment: .leading)
                .accessibilityElement()
                .accessibilityLabel(read ? "Read" : "Sent")
            }
        }
        .font(HeyFont.body(11, relativeTo: .caption2))
        .foregroundColor(muted)
        .lineLimit(1)
    }
}

/// Message text with its links drawn as links; a tap on a link (or its chip) opens the link check, never the browser.
struct LinkedText: View {
    let text: String
    let mine: Bool
    var size: CGFloat = HeyType.body
    let onCheck: (String) -> Void

    var body: some View {
        let links = LinkAnalyser.findLinks(text)
        let fg = mine ? Color.white : HeyColors.ink
        VStack(alignment: .leading, spacing: 6) {
            if links.isEmpty {
                Text(text).font(HeyFont.body(size)).foregroundColor(fg)
            } else {
                Text(attributed(links))
                    .font(HeyFont.body(size))
                    .foregroundColor(fg)
                    .tint(mine ? HeyColors.blue100 : HeyColors.cobalt)
                    .environment(\.openURL, OpenURLAction { url in
                        let s = url.absoluteString
                        if s.hasPrefix("heylink://check/"), let i = Int(s.dropFirst("heylink://check/".count)), links.indices.contains(i) {
                            onCheck(links[i].url)
                        }
                        return .handled
                    })
                LinkChips(links: links, onDark: mine, onCheck: onCheck)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    /// The text with each link pointing at "heylink://check/<index>" (handled above).
    private func attributed(_ links: [LinkSpan]) -> AttributedString {
        var out = AttributedString(text)
        for (i, l) in links.enumerated() {
            guard let r = l.range(in: text), let ar = Range<AttributedString.Index>(r, in: out),
                  let u = URL(string: "heylink://check/\(i)") else { continue }
            out[ar].link = u
            out[ar].underlineStyle = .single
        }
        return out
    }
}

/// One chip per link found in a message: shield (green / amber / red) + the website. Tap → the check sheet.
struct LinkChips: View {
    let links: [LinkSpan]
    let onDark: Bool
    let onCheck: (String) -> Void

    var body: some View {
        // Night 2: each chip was a ~25 pt target; the tappable row is now 44 pt (the visible chip keeps its size, and
        // the extra height stands in for the old 4 pt spacing).
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(links.prefix(5).enumerated()), id: \.offset) { _, l in
                let r = LinkAnalyser.analyse(l.url)
                let host = r.unicodeHost.isEmpty ? r.scheme + ":" : r.unicodeHost
                Button { onCheck(l.url) } label: {
                    HStack(spacing: 6) {
                        Image(systemName: verdictIcon(r.verdict)).font(.system(size: 12)).foregroundColor(verdictColor(r.verdict, onDark: onDark))
                        Text(host).font(HeyFont.body(13, .medium)).foregroundColor(onDark ? .white : HeyColors.ink).lineLimit(1)
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 5)
                    .background(RoundedRectangle(cornerRadius: 10).fill(onDark ? Color.white.opacity(0.10) : HeyColors.ground))
                    .frame(minHeight: HeySpace.touch)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressFadeStyle())
                .accessibilityLabel("\(r.verdict.label): \(host). Check this link before opening it.")
            }
        }
    }
}

/// What to do from a bubble's long-press menu. nil = not offered.
struct BubbleActions {
    var pinned = false
    var onPin: (() -> Void)?
    var onServerSees: (() -> Void)?
    var onReport: (() -> Void)?
    var onDelete: (() -> Void)?
}

/// One message bubble (any kind), with its long-press menu.
struct MessageBubble: View {
    @EnvironmentObject var model: AppModel
    let item: ChatItem
    let mine: Bool
    let tail: Bool
    let ticks: Bool
    let actions: BubbleActions
    let onCheckLink: (String) -> Void

    /// Night 3: my scheduled messages are InkSoft with a dashed edge — "not sent yet" at a glance, not only in the
    /// small print under them.
    private var pendingSchedule: Bool { mine && item.scheduled && !item.deleted }
    private var bg: Color { pendingSchedule ? HeyColors.inkSoft : (mine ? HeyColors.ink : HeyColors.surface) }
    private var fg: Color { mine ? .white : HeyColors.ink }
    private var shape: BubbleShape { BubbleShape(mine: mine, tail: tail) }

    var body: some View {
        content
            .overlay {
                if pendingSchedule {
                    shape.stroke(onInkMuted, style: StrokeStyle(lineWidth: 1, dash: [4, 3])).accessibilityHidden(true)
                }
            }
            .contentShape(.contextMenuPreview, shape)
            .contextMenu { menu }
    }

    @ViewBuilder private var content: some View {
        if item.deleted {
            VStack(alignment: .trailing, spacing: 2) {
                HStack(spacing: 6) {
                    Image(systemName: "nosign").font(.system(size: 13))
                    Text(mine ? "You deleted this message" : "This message was deleted").font(HeyFont.body(15))
                }
                .foregroundColor(mine ? onInkMuted : HeyColors.slate)
                MetaRow(item: item, ticks: false, onDark: mine)
            }
            .padding(.leading, 12).padding(.trailing, 10).padding(.top, 8).padding(.bottom, 5)
            .background(shape.fill(bg))
        } else {
            switch item.kind {
            case "viewonce":
                if let m = item.message {
                    // 7.3 B: destroyed while open (camera or screenshot) → Hey's danger red, and no read ticks.
                    let camera = m.viewOnceDestroyed
                    VStack(alignment: .trailing, spacing: 2) {
                        ViewOnceBubble(message: m)
                        MetaRow(item: item, ticks: ticks && !camera, onDark: mine && !camera)
                    }
                    .padding(.leading, 12).padding(.trailing, 10).padding(.top, 12).padding(.bottom, 6)
                    .background(shape.fill(camera ? HeyColors.dangerBg : bg))
                }
            case "image":
                imageBubble
            case "video", "file":
                VStack(alignment: .leading, spacing: 4) {
                    mediaBody
                    caption.padding(.horizontal, 6)
                    MetaRow(item: item, ticks: ticks, onDark: mine).frame(maxWidth: .infinity, alignment: .trailing).padding(.trailing, 6)
                }
                .padding(4)
                .frame(maxWidth: 260)
                .background(shape.fill(bg))
            case "audio":
                HStack(alignment: .bottom, spacing: 8) {
                    voiceBody
                    MetaRow(item: item, ticks: ticks, onDark: mine)
                }
                .padding(.leading, 8).padding(.trailing, 10).padding(.vertical, 8)
                .background(shape.fill(bg))
            default:
                TextMetaLayout {
                    textBody
                    MetaRow(item: item, ticks: ticks, onDark: mine)
                }
                .padding(.leading, 12).padding(.trailing, 10).padding(.top, 7).padding(.bottom, 5)
                .background(shape.fill(bg))
                // Night 2: one VoiceOver stop per text message ("Hello, 4:43 PM, Read") instead of three; links in
                // it stay reachable as the element's actions.
                .accessibilityElement(children: .combine)
            }
        }
    }

    /// The media builder's photo / video / file body for either kind of message.
    @ViewBuilder private var mediaBody: some View {
        switch item.source {
        case .direct(let m): MediaBubbleContent(message: m)
        case .group(let m): MediaBubbleContent(message: m)
        }
    }

    /// The media builder's voice note player for either kind of message.
    @ViewBuilder private var voiceBody: some View {
        switch item.source {
        case .direct(let m): VoiceNoteBubble(message: m)
        case .group(let m): VoiceNoteBubble(message: m)
        }
    }

    /// A text message: the decrypted text with links, or why it can't be shown.
    @ViewBuilder private var textBody: some View {
        switch model.openedOf(item) {
        case .ok(let p)?:
            LinkedText(text: p.text ?? "", mine: mine, onCheck: onCheckLink)
        case .noEnvelope?:
            unopened("Sent before this phone was set up", lock: true)
        case .failed?:
            unopened("Couldn't open this message", lock: true)
        case nil:
            unopened("…", lock: false)
        }
    }

    private func unopened(_ text: String, lock: Bool) -> some View {
        HStack(spacing: 6) {
            if lock { Image(systemName: "lock").font(.system(size: 13)) }
            Text(text).font(HeyFont.body(15))
        }
        .foregroundColor(mine ? onInkMuted : HeyColors.slate)
        .accessibilityElement(children: .combine)
    }

    /// The caption a photo / video / file carries inside the sealed message.
    @ViewBuilder private var caption: some View {
        if let text = model.openedOf(item)?.plain?.text, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            LinkedText(text: text, mine: mine, size: 15, onCheck: onCheckLink)
        }
    }

    @ViewBuilder private var imageBubble: some View {
        let hasCaption = !(model.openedOf(item)?.plain?.text ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        if hasCaption {
            VStack(alignment: .leading, spacing: 4) {
                mediaBody
                caption.padding(.horizontal, 7).frame(maxWidth: 240, alignment: .leading)
                MetaRow(item: item, ticks: ticks, onDark: mine).frame(maxWidth: .infinity, alignment: .trailing).padding(.trailing, 6)
            }
            .padding(3)
            .frame(width: 246)
            .background(shape.fill(bg))
        } else {
            mediaBody
                .overlay(alignment: .bottomTrailing) {
                    MetaRow(item: item, ticks: ticks, onDark: true, forcedColor: .white)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(Color.black.opacity(0.45)))
                        .padding(6)
                }
        }
    }

    /// Night 3: the menu's first line says exactly when it was sent and, on my 1:1 messages, whether it was read —
    /// the bubble only shows the clock time, and "Yesterday" or "3 Nov" is a scroll away.
    private var menuHeading: String {
        if item.scheduled { return "Scheduled for \(HeyTime.scheduleLabel(item.deliverAt))" }
        let when = "\(HeyTime.dayLabel(item.createdAt)), \(HeyTime.clockTime(item.createdAt))"
        let verb = mine ? "Sent" : "Received"
        guard ticks, !item.deleted else { return "\(verb) \(when)" }
        return "\(verb) \(when) · \((item.read || item.opened) ? "Read" : "Not read yet")"
    }

    @ViewBuilder private var menu: some View {
        let copyText = model.openedOf(item)?.plain?.text ?? ""
        Section { Text(menuHeading) }
        // Night 3: Copy first — it is what a long-press is for most of the time (as in Messages and WhatsApp).
        if !item.deleted && !copyText.isEmpty {
            Button {
                SecureClipboard.copy(copyText) // SEC4: this phone only, gone after 5 minutes
                Haptics.tap()
                model.showToast("Copied")
            } label: { Label("Copy", systemImage: "doc.on.doc") }
        }
        if !item.deleted && !item.scheduled, let pin = actions.onPin {
            Button(action: pin) { Label(actions.pinned ? "Unpin" : "Pin", systemImage: actions.pinned ? "pin.slash" : "pin") }
        }
        if let sees = actions.onServerSees {
            Button(action: sees) { Label("What the server sees", systemImage: "lock.doc") }
        }
        if let report = actions.onReport {
            Button(action: report) { Label("Report…", systemImage: "exclamationmark.bubble") }
        }
        if let delete = actions.onDelete {
            Button(role: .destructive, action: delete) { Label("Delete for everyone", systemImage: "trash") }
        }
    }
}

/// Text on top (hugging, wrapping at the offered width), the time row under it on the right. Width = the wider of the two.
struct TextMetaLayout: Layout {
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        guard subviews.count == 2 else { return .zero }
        let t = subviews[0].sizeThatFits(ProposedViewSize(width: proposal.width, height: nil))
        let m = subviews[1].sizeThatFits(.unspecified)
        return CGSize(width: max(t.width, m.width), height: t.height + 2 + m.height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        guard subviews.count == 2 else { return }
        let t = subviews[0].sizeThatFits(ProposedViewSize(width: bounds.width, height: nil))
        subviews[0].place(at: bounds.origin, anchor: .topLeading, proposal: ProposedViewSize(width: bounds.width, height: t.height))
        subviews[1].place(at: CGPoint(x: bounds.maxX, y: bounds.maxY), anchor: .bottomTrailing, proposal: .unspecified)
    }
}

/// "typing…" as three dots in a white bubble. Night 3: the dots breathe one after another (a still row of dots read as
/// a stuck placeholder); under Reduce Motion they stay still. TimelineView redraws only this bubble — no state is written.
struct TypingBubble: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Group {
            if reduceMotion {
                dots(lit: nil)
            } else {
                TimelineView(.periodic(from: .now, by: 0.35)) { context in
                    dots(lit: Int(context.date.timeIntervalSinceReferenceDate / 0.35) % 3)
                }
            }
        }
        .padding(14)
        .background(BubbleShape(mine: false, tail: true).fill(HeyColors.surface))
        .accessibilityElement()
        .accessibilityLabel("Typing")
    }

    private func dots(lit: Int?) -> some View {
        HStack(spacing: 4) {
            ForEach(0..<3, id: \.self) { i in
                Circle()
                    .fill(lit == i ? HeyColors.slate : HeyColors.slateLight)
                    .frame(width: 7, height: 7)
                    .offset(y: lit == i ? -2 : 0)
                    .animation(.easeInOut(duration: 0.3), value: lit)
            }
        }
    }
}

// MARK: - texts on their way out (night 3)

/// A text I sent that the server hasn't confirmed yet, or that didn't go. ChatView draws these under the thread at
/// once (the send feels instant) and drops each one when its server copy shows up; a failed one stays, with Retry.
struct OutgoingText: Identifiable, Equatable {
    let id = UUID()
    let text: String
    let silent: Bool
    /// The newest message id in the chat when it was sent: its server copy is newer than this.
    let after: Int
    var failed = false
}

/// The bubble of an `OutgoingText`: Ink like any message of mine, a clock while it is on its way; once failed, a red
/// "Not sent" line with Retry under it, and Retry / Edit / Copy / Delete on a long-press.
struct OutgoingBubble: View {
    let outgoing: OutgoingText
    let tail: Bool
    let onRetry: () -> Void
    let onEdit: () -> Void
    let onDiscard: () -> Void
    let onCopy: () -> Void

    var body: some View {
        VStack(alignment: .trailing, spacing: 2) {
            TextMetaLayout {
                Text(outgoing.text)
                    .font(HeyFont.body(HeyType.body))
                    .foregroundColor(.white)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 3) {
                    if outgoing.silent { Image(systemName: "bell.slash").accessibilityLabel("Without a notification") }
                    if outgoing.failed {
                        Image(systemName: "exclamationmark.circle").accessibilityHidden(true)
                    } else {
                        Image(systemName: "clock").accessibilityHidden(true)
                    }
                }
                .font(.system(size: 10, weight: .semibold))
                .foregroundColor(onInkMuted)
            }
            .padding(.leading, 12).padding(.trailing, 10).padding(.top, 7).padding(.bottom, 5)
            .background(BubbleShape(mine: true, tail: tail).fill(HeyColors.ink))
            .contentShape(.contextMenuPreview, BubbleShape(mine: true, tail: tail))
            .contextMenu {
                if outgoing.failed {
                    Button(action: onRetry) { Label("Retry", systemImage: "arrow.clockwise") }
                    Button(action: onEdit) { Label("Edit", systemImage: "pencil") }
                }
                Button(action: onCopy) { Label("Copy", systemImage: "doc.on.doc") }
                if outgoing.failed {
                    Button(role: .destructive, action: onDiscard) { Label("Delete", systemImage: "trash") }
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityLabel(outgoing.text)
            .accessibilityValue(outgoing.failed ? "Not sent" : "Sending")
            if outgoing.failed {
                // The whole line is the Retry button (44 pt tall): the red words say what happened, the action is one tap.
                Button(action: onRetry) {
                    HStack(spacing: 4) {
                        Image(systemName: "exclamationmark.circle.fill").font(.system(size: 13)).accessibilityHidden(true)
                        Text("Not sent").font(HeyFont.body(HeyType.caption, .medium, relativeTo: .caption))
                        Text("· Retry").font(HeyFont.body(HeyType.caption, .semibold, relativeTo: .caption))
                    }
                    .foregroundColor(HeyColors.danger)
                    .padding(.horizontal, 4)
                    .frame(minHeight: HeySpace.touch)
                    .contentShape(Rectangle())
                }
                .buttonStyle(PressFadeStyle())
                .accessibilityLabel("Retry")
                .accessibilityHint("Sends \"\(outgoing.text.prefix(40))\" again")
            }
        }
    }
}
