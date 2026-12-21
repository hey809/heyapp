import SwiftUI
import UIKit

/*
 * Hey 5.1 chat tools (FEATURES-5.1.md), shared by one-to-one chats and groups: the slash command list (§4) and the
 * sheets the commands and the ⋮ menu open — disappearing timer (§1), voice mask (§2), scheduler (§7), location lock
 * (§8), link check (§9) — plus "What the server sees" (PROTOCOL §6) and Report.
 */

// MARK: - slash commands

/// One slash command: "/pin" + what it does.
struct SlashCommand: Identifiable, Hashable {
    let name: String
    let description: String
    var id: String { name }
}

/// The 13 commands (FEATURES-5.1 §4), in the order they're listed.
let slashCommands: [SlashCommand] = [
    SlashCommand(name: "/pin", description: "Pin the last message at the top of the chat for everyone"),
    SlashCommand(name: "/unpin", description: "Remove the pinned message"),
    SlashCommand(name: "/disappear", description: "Disappearing messages: off · 5m · 1h · 24h · 7d"),
    SlashCommand(name: "/schedule", description: "Send later (/schedule 18:30 text)"),
    SlashCommand(name: "/silent", description: "Send without a notification (/silent text)"),
    SlashCommand(name: "/mask", description: "Pick a voice style for voice notes and calls"),
    SlashCommand(name: "/viewonce", description: "Send a view-once photo"),
    SlashCommand(name: "/locate", description: "Lock this chat to where you are now"),
    SlashCommand(name: "/check", description: "Check a link before opening it (/check https://…)"),
    SlashCommand(name: "/clear", description: "Clear this chat on this phone only"),
    SlashCommand(name: "/sos", description: "Emergency wipe settings"),
    SlashCommand(name: "/hide", description: "Go to your decoy site right now"),
    SlashCommand(name: "/help", description: "List the commands"),
]

/// The palette's filter while the composer holds a command being typed ("/" … no space yet), else nil.
func slashFilter(_ text: String) -> String? {
    guard text.hasPrefix("/"), !text.contains(where: { $0 == " " || $0 == "\n" }) else { return nil }
    return text.lowercased()
}

/// "/disappear 24h" → 86 400; nil when the argument isn't understood.
func disappearArgument(_ arg: String) -> Int? {
    switch arg.lowercased().replacingOccurrences(of: " ", with: "") {
    case "off", "0", "no": return 0
    case "5m", "5min", "5mins", "5minutes": return 300
    case "1h", "1hr", "1hour", "60m": return 3600
    case "24h", "1d", "1day", "24hours": return 86_400
    case "7d", "1w", "7days", "1week": return 604_800
    default: return nil
    }
}

/// "/schedule 18:30 see you" → (18:30 today or tomorrow, "see you"); nil when there's no time at the start.
func scheduleArgument(_ arg: String, now: Date = Date()) -> (at: Date, text: String)? {
    guard let re = try? NSRegularExpression(pattern: #"^(\d{1,2})[:.](\d{2})(?:\s+([\s\S]*))?$"#) else { return nil }
    let ns = arg as NSString
    guard let m = re.firstMatch(in: arg, range: NSRange(location: 0, length: ns.length)),
          let h = Int(ns.substring(with: m.range(at: 1))), let min = Int(ns.substring(with: m.range(at: 2))),
          (0...23).contains(h), (0...59).contains(min) else { return nil }
    let text = m.range(at: 3).location != NSNotFound ? ns.substring(with: m.range(at: 3)).trimmingCharacters(in: .whitespacesAndNewlines) : ""
    let cal = Calendar.current
    guard var at = cal.date(bySettingHour: h, minute: min, second: 0, of: now) else { return nil }
    if at < now.addingTimeInterval(60), let next = cal.date(byAdding: .day, value: 1, to: at) { at = next }
    return (at, text)
}

/// The command list above the composer, filtered by what has been typed. Tap a row to run it.
struct SlashPalette: View {
    let filter: String
    let onPick: (SlashCommand) -> Void

    var body: some View {
        let shown = slashCommands.filter { $0.name.hasPrefix(filter) }
        if !shown.isEmpty {
            ScrollView {
                VStack(spacing: 0) {
                    ForEach(shown) { c in CommandRow(command: c) { onPick(c) } }
                }
                .padding(.vertical, 4)
            }
            .frame(maxHeight: min(CGFloat(shown.count) * 52 + 8, 280))
            .background(HeyColors.surface)
            .overlay(alignment: .top) { HeyDivider() }
        }
    }
}

/// "/pin   Pin the last message …".
struct CommandRow: View {
    let command: SlashCommand
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(alignment: .firstTextBaseline, spacing: 12) {
                Text(command.name)
                    .font(HeyFont.mono(15))
                    .foregroundColor(HeyColors.ink)
                    .frame(width: 100, alignment: .leading)
                Text(command.description)
                    .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
                    .foregroundColor(HeyColors.slate)
                    .lineLimit(2)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.vertical, 10)
            .frame(minHeight: 48)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel("\(command.name), \(command.description)")
        .accessibilityHint("Runs the command")
    }
}

// MARK: - what a chat can show over itself

/// Who is being reported, from where.
struct ReportTarget: Identifiable {
    let id = UUID()
    let userId: String
    let name: String
    /// The chat whose messages go with the report (nil = the 1:1 chat with them).
    let ref: ChatRef?
    /// One selected message (long-press ▸ Report…), or nil for their last 10.
    let selected: Int?
}

/// The sheets of a chat screen.
enum ChatSheet: Identifiable {
    case attach
    case disappear
    case mask
    case locate
    case help
    case schedule(text: String, at: Date?)
    case link(String)
    case serverSees(ChatItem)
    case report(ReportTarget)

    var id: String {
        switch self {
        case .attach: return "attach"
        case .disappear: return "disappear"
        case .mask: return "mask"
        case .locate: return "locate"
        case .help: return "help"
        case .schedule: return "schedule"
        case .link(let u): return "link:\(u)"
        case .serverSees(let i): return "sees:\(i.id)"
        case .report(let t): return "report:\(t.id.uuidString)"
        }
    }
}

// MARK: - disappearing (§1)

/// Off · 5 minutes · 1 hour · 24 hours · 7 days. Groups: admins only.
struct DisappearSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let ref: ChatRef

    var body: some View {
        let current = model.disappearingOf(ref)
        let canChange = ref.groupId.map { model.group($0)?.isAdmin == true } ?? true
        ScrollView {
            VStack(spacing: 0) {
                SheetHeading("Disappearing messages")
                ForEach(disappearOptions.map { $0.seconds }, id: \.self) { secs in
                    ChoiceRow(label: disappearLabel(secs), selected: current == secs) {
                        if !canChange { model.showToast("Only admins can change disappearing messages") }
                        else if current != secs { model.setDisappearing(ref, seconds: secs) }
                        dismiss()
                    }
                    .disabled(!canChange && current != secs)
                }
                SheetNote(canChange
                          ? "New messages disappear for everyone after this time. Anyone can still copy or photograph them first."
                          : "Only admins can change this.")
            }
        }
    }
}

// MARK: - voice mask (§2)

/// Voice styles for voice notes and calls (the default, stored on this phone).
struct VoiceMaskSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss

    var body: some View {
        ScrollView {
            VStack(spacing: 0) {
                SheetHeading("Voice mask")
                ForEach(VoiceStyle.allCases) { s in
                    ChoiceRow(label: s.label, detail: voiceDetail(s), selected: model.voiceStyle == s) {
                        model.setVoiceMask(s)
                        dismiss()
                    }
                }
                SheetNote("Your voice is changed on this phone before it's encrypted. The original isn't kept.")
            }
        }
    }
}

// MARK: - commands list (/help)

/// Every command; a tap runs it like the palette does.
struct CommandsSheet: View {
    @Environment(\.dismiss) var dismiss
    let onPick: (SlashCommand) -> Void

    var body: some View {
        ScrollView {
            VStack(spacing: 0) {
                SheetHeading("Commands")
                SheetNote("Type / at the start of a message. Commands run on this phone and are never sent.")
                ForEach(slashCommands) { c in
                    CommandRow(command: c) {
                        dismiss()
                        // let the sheet go before the command opens its own
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { onPick(c) }
                    }
                }
            }
        }
    }
}

// MARK: - location lock (§8)

/// Lock to here (100 m · 500 m · 2 km), or remove the lock (only inside the circle).
struct LocateSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let ref: ChatRef
    @State private var radius = 500

    var body: some View {
        let existing = model.placeLocks[ref.key]
        ScrollView {
            VStack(spacing: 0) {
                SheetHeading(existing == nil ? "Lock to this place" : "Location lock")
                if let existing {
                    SheetNote("This chat opens only within \(radiusLabel(existing.radiusM)) of the place you chose. You can remove the lock only there.")
                    HeyButton(model.placeChecking ? "Checking…" : "Remove lock", variant: .danger,
                              enabled: !model.placeChecking, fullWidth: true) {
                        model.removePlaceLock(ref)
                        dismiss()
                    }
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.vertical, 8)
                } else {
                    ForEach(placeRadii, id: \.self) { r in
                        ChoiceRow(label: "Within \(radiusLabel(r))", selected: radius == r) { radius = r }
                    }
                    SheetNote("Elsewhere this chat is hidden on this phone and stays silent. The place never leaves this phone. It isn't encryption.")
                    HeyButton(model.placeChecking ? "Finding you…" : "Lock to where I am now", icon: "location.fill",
                              enabled: !model.placeChecking, fullWidth: true) {
                        model.lockToHere(ref, radiusM: radius)
                        dismiss()
                    }
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.vertical, 8)
                }
            }
        }
    }
}

/// In place of a location-locked chat when the phone isn't at the place (§8).
struct PlaceLockedView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(spacing: 14) {
            Image(systemName: "location.slash")
                .font(.system(size: 26))
                .foregroundColor(HeyColors.slate)
                .frame(width: 64, height: 64)
                .background(Circle().fill(HeyColors.surface))
            Text("This chat opens only at the place you chose.")
                .font(HeyFont.body(HeyType.body, .semibold))
                .foregroundColor(HeyColors.ink)
                .multilineTextAlignment(.center)
            HeyButton(model.placeChecking ? "Checking…" : "Check again", variant: .outline, small: true,
                      enabled: !model.placeChecking) { model.checkPlaces() }
        }
        .padding(.horizontal, 32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(HeyColors.wallpaper)
    }
}

// MARK: - scheduler (§7)

/// Send later: the text, the day and time (1 minute … 7 days ahead). Encrypted now, for today's devices.
struct ScheduleSheet: View {
    @Environment(\.dismiss) var dismiss
    let onSchedule: (String, Date) -> Void
    @State private var text: String
    @State private var at: Date

    init(text: String, at: Date?, onSchedule: @escaping (String, Date) -> Void) {
        self.onSchedule = onSchedule
        _text = State(initialValue: text)
        _at = State(initialValue: at ?? ScheduleSheet.defaultTime())
    }

    /// An hour from now, rounded up to the next 5 minutes.
    static func defaultTime(now: Date = Date()) -> Date {
        let t = now.addingTimeInterval(3600)
        let cal = Calendar.current
        let minute = cal.component(.minute, from: t)
        let up = (5 - minute % 5) % 5
        let rounded = cal.date(byAdding: .minute, value: up, to: t) ?? t
        return cal.date(bySetting: .second, value: 0, of: rounded) ?? rounded
    }

    var body: some View {
        let now = Date()
        let problem: String? = {
            if at < now.addingTimeInterval(60) { return "Pick a time at least a minute from now" }
            if at > now.addingTimeInterval(7 * 86_400) { return "You can schedule up to 7 days ahead" }
            return nil
        }()
        ScrollView {
            VStack(spacing: 12) {
                SheetHeading("Send later")
                GroundField(placeholder: "Message", text: $text, multiline: true, limit: 8000)
                    .padding(.horizontal, HeySpace.gutter)
                DatePicker("Send at", selection: $at,
                           in: now.addingTimeInterval(60)...now.addingTimeInterval(7 * 86_400),
                           displayedComponents: [.date, .hourAndMinute])
                    .font(HeyFont.body(HeyType.body))
                    .foregroundColor(HeyColors.ink)
                    .tint(HeyColors.cobalt)
                    .padding(.horizontal, HeySpace.gutter)
                Text(problem ?? "Sends \(HeyTime.scheduleLabel(at)). It's encrypted now, for the devices they use today.")
                    .font(HeyFont.body(HeyType.secondary))
                    .foregroundColor(problem == nil ? HeyColors.slate : HeyColors.danger)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
                    .padding(.horizontal, HeySpace.gutter)
                HeyButton("Schedule", icon: "clock",
                          enabled: problem == nil && !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                          fullWidth: true) {
                    onSchedule(text, at)
                    dismiss()
                }
                .padding(.horizontal, HeySpace.gutter)
            }
        }
    }
}

/// Under my scheduled message: "Scheduled · Today 18:30   Send now   Cancel".
struct ScheduledActions: View {
    let deliverAt: Date?
    let onSendNow: () -> Void
    let onCancel: () -> Void

    var body: some View {
        HStack(spacing: 4) {
            Text("Scheduled · \(HeyTime.scheduleLabel(deliverAt))")
                .font(HeyFont.body(HeyType.caption))
                .foregroundColor(HeyColors.slate)
                .lineLimit(1)
            Button("Send now", action: onSendNow)
                .font(HeyFont.body(13, .semibold))
                .foregroundColor(HeyColors.cobalt)
                .frame(minWidth: HeySpace.touch, minHeight: HeySpace.touch)
            Button("Cancel", action: onCancel)
                .font(HeyFont.body(13, .semibold))
                .foregroundColor(HeyColors.danger)
                .frame(minWidth: HeySpace.touch, minHeight: HeySpace.touch)
        }
        .padding(.trailing, 4)
    }
}

// MARK: - link check (§9)

/// Shield colour for a verdict (brighter variants on Ink).
func verdictColor(_ v: Verdict, onDark: Bool) -> Color {
    switch v {
    case .safe: return onDark ? Color(hex: 0x8FE0B4) : HeyColors.success
    case .caution: return onDark ? Color(hex: 0xFFD27A) : HeyColors.warn
    case .danger: return onDark ? Color(hex: 0xFF9C92) : HeyColors.danger
    }
}

/// SF Symbol for a verdict.
func verdictIcon(_ v: Verdict) -> String {
    switch v {
    case .safe: return "checkmark.shield"
    case .caution: return "exclamationmark.triangle"
    case .danger: return "xmark.octagon"
    }
}

/// Checks a link on this phone before it opens: domain big (Unicode + punycode), verdict, reasons, Reveal / Copy / Open.
struct LinkCheckSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    @Environment(\.openURL) var openURL
    let url: String
    @State private var revealing = false
    @State private var revealed: String? = nil
    @State private var revealNote: String? = nil
    @State private var revealError: String? = nil

    var body: some View {
        let report = LinkAnalyser.analyse(url)
        let tint = verdictColor(report.verdict, onDark: false)
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 8) {
                    Image(systemName: verdictIcon(report.verdict)).font(.system(size: 20)).foregroundColor(tint)
                    Text(report.verdict.label).font(HeyFont.body(HeyType.headline, .semibold)).foregroundColor(tint)
                }
                .accessibilityElement(children: .combine)
                .padding(.top, 8)
                Text(report.unicodeHost.isEmpty ? report.scheme + ":" : report.unicodeHost)
                    .font(HeyFont.body(24, .semibold, relativeTo: .title2))
                    .foregroundColor(HeyColors.ink)
                    .padding(.top, 10)
                    .textSelection(.enabled)
                if !report.asciiHost.isEmpty && report.asciiHost != report.unicodeHost {
                    Text(report.asciiHost).font(HeyFont.mono(14)).foregroundColor(HeyColors.slate).padding(.top, 2)
                }
                Text(report.url)
                    .font(HeyFont.mono(13))
                    .foregroundColor(HeyColors.slate)
                    .lineLimit(4)
                    .padding(.top, 8)
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(report.reasons, id: \.self) { r in
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            Text("•").foregroundColor(tint)
                            Text(r).font(HeyFont.body(HeyType.secondary)).foregroundColor(HeyColors.ink)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                .padding(.top, 12)
                if report.canOpen { reveal(report).padding(.top, 14) }
                HStack(spacing: 8) {
                    HeyButton("Copy", variant: .outline, icon: "doc.on.doc", fullWidth: true) {
                        SecureClipboard.copy(report.url) // SEC4: this phone only, gone after 5 minutes
                        model.showToast("Link copied")
                        dismiss()
                    }
                    if report.canOpen {
                        HeyButton("Open link", variant: report.verdict == .danger ? .danger : .primary, icon: "safari", fullWidth: true) {
                            dismiss()
                            if let u = URL(string: report.openUrl) { openURL(u) } else { model.showToast("This link can't be opened") }
                        }
                    }
                }
                .padding(.top, 18)
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.bottom, 8)
        }
    }

    @ViewBuilder private func reveal(_ report: LinkReport) -> some View {
        if let shown = revealed {
            let r2 = LinkAnalyser.analyse(shown)
            VStack(alignment: .leading, spacing: 4) {
                Text("It really goes to").font(HeyFont.body(HeyType.caption, .semibold)).foregroundColor(HeyColors.slate)
                HStack(spacing: 6) {
                    Image(systemName: verdictIcon(r2.verdict)).foregroundColor(verdictColor(r2.verdict, onDark: false))
                        .accessibilityLabel(r2.verdict.label)
                    Text(r2.unicodeHost.isEmpty ? shown : r2.unicodeHost).font(HeyFont.body(HeyType.body, .semibold)).foregroundColor(HeyColors.ink)
                }
                Text(shown).font(HeyFont.mono(12)).foregroundColor(HeyColors.slate).lineLimit(4)
                if let revealNote { Text(revealNote).font(HeyFont.body(HeyType.caption)).foregroundColor(HeyColors.slate) }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground))
        } else {
            VStack(alignment: .leading, spacing: 6) {
                HeyButton(revealing ? "Checking…" : "Reveal real destination", variant: .outline, small: true, enabled: !revealing) {
                    resolve(report.openUrl)
                }
                Text(revealError ?? "Your Hey server will visit this link to see where it leads.")
                    .font(HeyFont.body(HeyType.caption))
                    .foregroundColor(revealError == nil ? HeyColors.slate : HeyColors.danger)
            }
        }
    }

    private func resolve(_ target: String) {
        revealing = true
        revealError = nil
        Task {
            defer { revealing = false }
            do {
                let out = try await model.resolveLink(target)
                revealed = out.finalUrl ?? target
                let redirects = max(0, out.hops.count - 1)
                var notes: [String] = []
                if let e = out.error { notes.append("The check stopped early: \(e)") }
                notes.append(redirects == 0 ? "No redirects" : (redirects == 1 ? "1 redirect" : "\(redirects) redirects"))
                revealNote = notes.joined(separator: " · ")
            } catch let e as ApiError {
                revealError = e.message
            } catch {
                revealError = "Couldn't check where it leads"
            }
        }
    }
}

// MARK: - what the server sees (PROTOCOL §6)

/// What this phone reads, beside the raw record the server keeps and sends for the message.
struct ServerSeesSheet: View {
    @EnvironmentObject var model: AppModel
    let item: ChatItem

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 8) {
                SheetHeading("What the server sees").padding(.horizontal, -HeySpace.gutter)
                Text("On this phone").font(HeyFont.body(HeyType.caption, .semibold)).foregroundColor(HeyColors.slate)
                Text(model.previewText(item)).font(HeyFont.body(HeyType.body)).foregroundColor(HeyColors.ink)
                    .textSelection(.enabled)
                Text("On the server").font(HeyFont.body(HeyType.caption, .semibold)).foregroundColor(HeyColors.slate)
                    .padding(.top, 8)
                // 8.1 (B1): the server's label, in words — it is the one thing in the record the server can change
                // without breaking the seal, so it is spelled out rather than left inside the JSON.
                Text("Labelled as: \(KindLabel.words(item.serverKind))")
                    .font(HeyFont.body(HeyType.secondary, relativeTo: .subheadline))
                    .foregroundColor(HeyColors.ink)
                if item.kindTampered {
                    HStack(alignment: .top, spacing: 8) {
                        Image(systemName: "exclamationmark.shield.fill")
                            .foregroundColor(HeyColors.danger)
                            .accessibilityHidden(true)
                        Text(KindLabel.tamperNotice(sealed: item.kind))
                            .font(HeyFont.body(HeyType.secondary, .medium, relativeTo: .subheadline))
                            .foregroundColor(HeyColors.danger) // 4.60:1 on dangerBg
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.dangerBg))
                    .accessibilityElement(children: .combine)
                }
                Text(model.serverView(item))
                    .font(HeyFont.mono(12, relativeTo: .caption))
                    .foregroundColor(HeyColors.ink)
                    .textSelection(.enabled)
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground))
            }
            .padding(.horizontal, HeySpace.gutter)
            .padding(.bottom, 12)
        }
    }
}

// MARK: - report

/// Report someone: reason, optional note, what gets sent; "Report" or "Report and block".
struct ReportSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss
    let target: ReportTarget
    @State private var reason: ReportReason? = nil
    @State private var note = ""
    @State private var sending = false
    /// Night 3: which of the two buttons is busy (it keeps its label and spins; the other waits, greyed).
    @State private var blocking = false
    @State private var error: String? = nil

    var body: some View {
        let ref = target.ref ?? .user(target.userId)
        let messages = model.reportMessages(from: target.userId, in: ref, selected: target.selected)
        let first = firstName(target.name)
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                SheetHeading("Report \(first)")
                ForEach(ReportReason.allCases) { r in
                    ChoiceRow(label: r.label, selected: reason == r) { reason = r }
                }
                GroundField(placeholder: "Add a note (optional)", text: $note, multiline: true, limit: 2000)
                    .padding(.horizontal, HeySpace.gutter)
                    .padding(.top, 8)
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "lock.open").font(.system(size: 13)).foregroundColor(HeyColors.slate).padding(.top, 2)
                    Text(messages.isEmpty
                         ? "Your phone will send the report to the server operator. No messages are sent."
                         : "Your phone will send the reported messages to the server operator, decrypted. Nobody else's messages are sent.")
                        .font(HeyFont.body(HeyType.secondary))
                        .foregroundColor(HeyColors.slate)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, HeySpace.gutter)
                .padding(.top, 12)
                if !messages.isEmpty {
                    Text(messages.count == 1 ? "1 message" : "\(messages.count) messages")
                        .font(HeyFont.body(HeyType.caption, .semibold))
                        .foregroundColor(HeyColors.slate)
                        .padding(.horizontal, HeySpace.gutter)
                        .padding(.top, 6)
                }
                if let error {
                    FieldError(text: error).padding(.horizontal, HeySpace.gutter).padding(.top, 8)
                }
                VStack(spacing: 8) {
                    // Night 3: a busy button keeps its label and shows a spinner (it read "Sending…" before, and the
                    // label a person tapped changed under their finger); the other one is disabled meanwhile.
                    HeyButton("Report", enabled: reason != nil && !(sending && blocking), fullWidth: true,
                              loading: sending && !blocking) {
                        send(messages, block: false)
                    }
                    HeyButton("Report and block", variant: .danger, enabled: reason != nil && !(sending && !blocking), fullWidth: true,
                              loading: sending && blocking) {
                        send(messages, block: true)
                    }
                }
                .padding(.horizontal, HeySpace.gutter)
                .padding(.top, 16)
            }
            .padding(.bottom, 8)
        }
    }

    private func send(_ messages: [ReportMessage], block: Bool) {
        guard let reason, !sending else { return }
        sending = true
        blocking = block
        error = nil
        Task {
            do {
                try await model.report(userId: target.userId, groupId: target.ref?.groupId, reason: reason, note: note, messages: messages)
                sending = false
                Haptics.success()
                dismiss()
                if block { model.block(target.userId, name: target.name) } else { model.showToast("Report sent. Thank you.") }
            } catch let e as ApiError {
                sending = false
                error = e.message
            } catch {
                sending = false
                self.error = "Couldn't send the report. Try again."
            }
        }
    }
}

// MARK: - pickers shared with Settings

/// Notification previews (5.1 §3): Hidden or Sender only. Never the text.
struct NotifyModeSheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) var dismiss

    var body: some View {
        ScrollView {
            VStack(spacing: 0) {
                SheetHeading("Notification previews")
                ChoiceRow(label: "Hidden", detail: "“New message”, nothing else", selected: model.notifyMode == .hidden) {
                    model.chooseNotifyMode(.hidden); dismiss()
                }
                ChoiceRow(label: "Sender only", detail: "Who it's from, never what it says", selected: model.notifyMode == .sender) {
                    model.chooseNotifyMode(.sender); dismiss()
                }
                SheetNote("Message text never appears in a pop-up. Messages sent with /silent don't pop up at all.")
            }
        }
    }
}
