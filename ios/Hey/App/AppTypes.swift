import Foundation

/// Where sign-in stands. `.app` = signed in and set up.
enum Stage: Equatable {
    /// No server address yet.
    case server
    /// 7.3 F: the first screen after the address — "Log in" or "Create account".
    case welcome
    /// Phone number.
    case phone
    /// The 6-digit code.
    case verify
    /// Name + username (+ headline). 6.0: right after the code, so the ID check can compare the name.
    case profile
    /// Face check: consent, then the server's live challenge (optional: "Verify later").
    case face
    /// ID document check: type, front/back capture, server check (optional; only after a passed face check).
    case idPhoto
    /// The ID check's answer: verified / under review.
    case verifyResult
    /// Signed in.
    case app
}

/**
 * 8.1 — "Step 2 of 3" above the heading of a sign-up step (`StepLabel`, UI/Onboarding/OnboardingView.swift).
 *
 * Signing up gave no sense of its length: screens went by (address, Log in / Create account, number, code, profile)
 * with nothing saying how many were left, and the first thing that DID count was the face check's "STEP 1 OF 2",
 * which reads as step 1 of the whole thing. The three counted here are the steps everyone goes through. The server
 * address and the Log in / Create account choice come before them — they are not part of making the account — and the
 * two verification steps are optional and carry their own label, so neither is counted. Pure, so it is testable
 * (HeyTests/UITests.swift); it lives here rather than in the view for that reason.
 */
/**
 * Night 2 (SECURITY-AUDIT N2-H2): what a `hey://` link opened from another app (a web page, a message, the Camera app)
 * may do. Anyone can make such a link, so:
 * - `hey://link/…` does nothing: a device is linked only from Hey's own camera (Linked devices → Link a device). An
 *   opened one used to put "Link this device?" up, and one tap gave an attacker's browser every future message;
 * - `hey://invite/…` only ASKS first (`.invite`), naming the code — nothing is sent until the person confirms. Hey
 *   can't name the person before the request is sent (the server has no look-up by code, on purpose);
 * - `hey://verify/…` can only compare (`.verify`): an opened link never seals a line (N2-H3).
 */
enum DeepLink: Equatable {
    case invite(alias: String)
    case verify(userId: String)
    case ignored

    static func action(for text: String) -> DeepLink {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if let u = HeyCrypto.parseHeyUrl(t) {
            if u.type == "invite", let a = u.alias, !a.isEmpty { return .invite(alias: a) }
            if u.type == "verify", let id = u.userId, !id.isEmpty { return .verify(userId: id) }
        }
        return .ignored
    }
}

/**
 * Night 2: what a failed profile / group photo download means. Only the server's "No photo." (404 — also its answer
 * for a photo that is hidden from me) is final and remembered; anything else (offline, a 502 from the tunnel, a
 * cancelled request) is asked again the next time the avatar is drawn. Every failure used to be remembered as "no
 * photo" for the rest of the process, so a start without a connection left every avatar blank until Hey was closed.
 */
enum AvatarMiss {
    static func isFinal(_ error: Error) -> Bool { (error as? ApiError)?.code == 404 }
}

/**
 * Night 2 (parity with Android `net/Visibility.kt`): whether the person is looking at a chat right now — what decides
 * that its new messages are READ (a receipt to the sender, the unread count cleared) and need no notification. It used
 * to be "the chat is open somewhere", which stays true under the PIN screen, under another screen, behind the
 * app-switcher cover and in the background. `onTop`: the chat is the top screen; `inForeground`: the scene is active;
 * `appOpen`: signed in, unlocked, no PIN to choose, no Terms screen.
 */
enum ChatVisibility {
    static func showing(onTop: Bool, inForeground: Bool, appOpen: Bool) -> Bool { onTop && inForeground && appOpen }
}

/// Night 2: the live socket in the background — open only while a call rings, runs or is being answered. The server
/// sends pushes only to devices without an open socket, so one left open after a call meant no message notifications.
enum LiveRule {
    static func keepOpenInBackground(callActive: Bool, callPending: Bool) -> Bool { callActive || callPending }
}

/**
 * Night 2 (Android `notify/IncomingToast.kt`): the in-app pop-up for new messages while Hey is open. It says who it is
 * from — "New message from Meera", "New message in Family", "3 new messages from Meera" — only when the notification
 * setting allows names (`NotifyMode.sender`); with the default it stays "New message", a promise not to put names on
 * the screen. Not shown while the list holding that chat is on screen (the chat list for a person, the groups list
 * for a group): its row has already changed in front of the person.
 */
enum IncomingToast {
    /// `count` messages in this burst; `name`: the one person's first name or the one group's name, nil when mixed.
    static func text(count: Int, name: String?, isGroup: Bool, showNames: Bool) -> String {
        let what = count <= 1 ? "New message" : "\(count) new messages"
        guard showNames, let name, !name.trimmingCharacters(in: .whitespaces).isEmpty else { return what }
        return isGroup ? "\(what) in \(name)" : "\(what) from \(name)"
    }

    static func shown(listShowing: Bool) -> Bool { !listShowing }
}

/// Night 2 (CI stall investigation): a read receipt goes to the server only when the newest message read in that chat
/// moves FORWARD — never again for the same or an older id, whatever triggers it (a new frame, an echo, a refresh).
enum ReadMark {
    static func shouldSend(newest: Int, lastSent: Int?) -> Bool { newest > (lastSent ?? 0) }
}

enum SignUpStep {
    /// How many steps a new account takes.
    static let total = 3

    /// "Step 2 of 3" for a stage that is one of those steps, nil for every other stage.
    static func label(for stage: Stage) -> String? {
        guard let n = number(of: stage) else { return nil }
        return "Step \(n) of \(total)"
    }

    /// 1, 2 or 3 for the phone, code and profile steps; nil for the rest.
    static func number(of stage: Stage) -> Int? {
        switch stage {
        case .phone: return 1
        case .verify: return 2
        case .profile: return 3
        case .server, .welcome, .face, .idPhoto, .verifyResult, .app: return nil
        }
    }
}

/**
 * 8.1 — a message's kind in words, for "What the server sees" (ChatTools `ServerSeesSheet`). The sheet shows the
 * server's own label next to Hey's verdict, and when the two disagree (SECURITY-AUDIT.md B1: the server relabelled
 * the message) it says so in one plain sentence. Showing people that the server tried, and that it didn't work, is
 * the point of Hey; hiding it would be the opposite. Pure, tested in HeyTests/UITests.swift.
 */
enum KindLabel {
    /// "Photo" for "image". The server's label may be anything, so one this version doesn't know is shown verbatim.
    static func words(_ kind: String) -> String {
        switch kind {
        case "text": return "Text message"
        case "image": return "Photo"
        case "viewonce": return "View-once photo"
        case "video": return "Video"
        case "audio": return "Voice note"
        case "file": return "Document"
        case "": return "(none)"
        default: return "“\(kind)”"
        }
    }

    /// The line shown when the server's label differs from the one sealed in the message.
    static func tamperNotice(sealed: String) -> String {
        "The server changed how this message was labelled. Hey used the label sealed inside the message: \(words(sealed))."
    }
}

/**
 * 8.1 — when to explain notifications before iOS asks (`NotificationPrimer`, shown by RootView; the asking is done by
 * `PushCenter`, Hey/Calls). On a messenger a refused notification permission is close to unrecoverable — iOS shows its
 * dialog once, and after that the only way is the Settings app — so it is never asked cold.
 *
 * Whether iOS has had its answer is NOT kept here: it is the system's `authorizationStatus`, which only changes once
 * the person has answered the dialog. (Until 8.1 a "hey.pushAsked" flag was set BEFORE the dialog, so a dialog that
 * never appeared was never asked again.) What is kept is the person's "Not now" on Hey's own screen: it is offered
 * again after three days, and after the third "Not now" it is left alone.
 */
enum PushPrimer {
    /// How many times "Not now" was chosen (UserDefaults, Int).
    static let laterCountKey = "hey.pushPrimer.laterCount"
    /// When "Not now" was last chosen (UserDefaults, Date).
    static let laterAtKey = "hey.pushPrimer.laterAt"
    /// After this many "Not now"s it is not offered again.
    static let maxLater = 3
    /// How long a "Not now" holds before it is offered again.
    static let waitAfterLater: TimeInterval = 3 * 86_400

    /// Whether to show the explanation now. `undetermined`: iOS has never had an answer to its dialog.
    static func shouldOffer(undetermined: Bool, laterCount: Int, lastLaterAt: Date?, now: Date) -> Bool {
        guard undetermined, laterCount < maxLater else { return false }
        guard let lastLaterAt else { return true }
        return now.timeIntervalSince(lastLaterAt) >= waitAfterLater
    }
}

extension Notification.Name {
    /// 8.1, PushCenter → RootView: the notification explanation is due (`PushPrimer.shouldOffer` said so).
    static let heyPushPrimerDue = Notification.Name("hey.pushPrimer.due")
    /// 8.1, RootView → PushCenter: "Turn on notifications" — ask iOS now.
    static let heyPushPrimerAllow = Notification.Name("hey.pushPrimer.allow")
    /// 8.1, RootView → PushCenter: "Not now" — remember it (`PushPrimer.laterCountKey` / `laterAtKey`).
    static let heyPushPrimerLater = Notification.Name("hey.pushPrimer.later")
}

/// The four tabs (DESIGN.md: Chats · Groups · People · Calls).
enum AppTab: Hashable, CaseIterable {
    case chats, groups, people, calls
}

/// What the scanner is for.
enum ScanMode: String, Hashable {
    /// Someone's invite QR (`hey://invite/…`) → connection request.
    case alias
    /// Link a web device (`hey://link/…`).
    case link
    /// Someone's verify QR (`hey://verify/…`) → seal the line.
    case verify
}

/// A pushed screen. `AppModel.path` drives the root `NavigationStack`; push with `model.open(_:)`.
enum Route: Hashable {
    case chat(userId: String)
    /// Shown instead of `.chat` when that person asked for a face check before each chat.
    case faceGate(userId: String)
    case profile(userId: String)
    case permissions(userId: String)
    case viewOnce(messageId: Int, userId: String)
    case groupChat(groupId: String)
    case groupInfo(groupId: String)
    case createGroup(parentId: String?, community: Bool)
    case me
    case settings
    case editProfile
    case myCode
    case scan(mode: ScanMode, target: String?)
    /// The sealed line with one person: pair alias, verify QR, devices, what the server holds (PROTOCOL §6).
    case line(userId: String)
    /// Settings → Privacy & encryption.
    case privacy
    case blocked
    case linkedDevices
    case lockSettings
    /// Settings → Privacy & encryption → Emergency wipe (5.1 §5).
    case sos
    /// Settings → Privacy → Flip to hide (5.1 §6).
    case flipHide
    /// Settings → Scheduled messages (5.1 §7).
    case scheduled
    /// Settings → Verification (6.0): face + ID status, retry, what is stored.
    case verification
    /// Day 4 (D4): My connections, everyone I'm connected to A to Z (People tab, My profile, the tab ⋯ menu).
    case connections
}

/// One conversation: a one-to-one chat (`userId`) or a group (`groupId`). `key` names it in local stores ("u:…" / "g:…").
struct ChatRef: Hashable {
    var userId: String? = nil
    var groupId: String? = nil

    /// A 1:1 chat.
    static func user(_ id: String) -> ChatRef { ChatRef(userId: id) }
    /// A group chat.
    static func group(_ id: String) -> ChatRef { ChatRef(groupId: id) }

    /// "g:<id>" or "u:<id>".
    var key: String { groupId.map { "g:\($0)" } ?? "u:\(userId ?? "")" }
    /// A group chat.
    var isGroup: Bool { groupId != nil }
}

/// A system pill inside a chat that the server doesn't store (e.g. "Aarav turned on disappearing messages").
struct ChatNotice: Hashable, Identifiable {
    let id = UUID()
    let at: Date
    let text: String
    /// 7.3 B: drawn in Hey's danger red, with a warning mark ("Camera detected — your photo was closed").
    var danger: Bool = false
}

/// A pending scheduled message for Settings → Scheduled (5.1 §7).
struct ScheduledItem: Hashable, Identifiable {
    let ref: ChatRef
    let id: Int
    let deliverAt: Date?
    let chatName: String
    let preview: String
}

/// The server warned that the emergency wipe is near (blocking banner until "I'm here"). `wipeAt` nil = unknown.
struct SosWarning: Equatable {
    let wipeAt: Date?
}

/// On-device voice changer styles (5.1 §2). Same ids and parameters on web and Android.
enum VoiceStyle: String, CaseIterable, Identifiable {
    case off, deep, bright, robot, radio
    var id: String { rawValue }
    /// "Off", "Deep", "Bright", "Robot", "Radio".
    var label: String { rawValue == "off" ? "Off" : rawValue.prefix(1).uppercased() + rawValue.dropFirst() }
}

/// Private notifications (5.1 §3): never the text. Hidden = "New message"; sender = the sender / group name too.
enum NotifyMode: String, CaseIterable {
    case hidden, sender
}

/// The disappearing-message timer values (5.1 §1), seconds → label.
let disappearOptions: [(seconds: Int, label: String)] = [
    (0, "Off"), (300, "5 minutes"), (3600, "1 hour"), (86_400, "24 hours"), (604_800, "7 days"),
]

/// "24 hours" for 86 400.
func disappearLabel(_ seconds: Int) -> String {
    if let o = disappearOptions.first(where: { $0.seconds == seconds }) { return o.label }
    if seconds <= 0 { return "Off" }
    if seconds % 86_400 == 0 { return "\(seconds / 86_400) days" }
    if seconds % 3600 == 0 { return "\(seconds / 3600) hours" }
    return "\(seconds / 60) minutes"
}

/// SOS periods (5.1 §5), seconds → label.
let sosOptions: [(seconds: Int, label: String)] = [
    (0, "Off"), (86_400, "1 day"), (259_200, "3 days"), (604_800, "7 days"), (1_209_600, "14 days"), (2_592_000, "30 days"),
]

/// Place-lock radii (5.1 §8).
let placeRadii: [Int] = [100, 500, 2000]

/// 100 → "100 m", 2000 → "2 km".
func radiusLabel(_ m: Int) -> String { (m >= 1000 && m % 1000 == 0) ? "\(m / 1000) km" : "\(m) m" }

/**
 * Wave 3 (CI walk-36: "+919000000002"): my number with its country code set apart — "+91 90000 00002". The code is
 * the longest of the country list's dial codes (1–3 digits) that starts the number; ITU country codes never start
 * one another, so at most one fits. An Indian 10-digit number is grouped 5 + 5 as on the code step; any other number
 * keeps its digits together after the code. No list yet, no match, or not "+digits": shown as it is.
 */
func displayPhone(_ phone: String, dialCodes: [String]) -> String {
    guard phone.hasPrefix("+") else { return phone }
    let digits = String(phone.dropFirst())
    guard !digits.isEmpty, digits.allSatisfy({ $0.isASCII && $0.isNumber }) else { return phone }
    let codes = Set(dialCodes.map { String($0.filter { $0.isASCII && $0.isNumber }) }.filter { (1...3).contains($0.count) })
    guard let code = (1...3).reversed().map({ String(digits.prefix($0)) }).first(where: { codes.contains($0) && $0.count < digits.count })
    else { return phone }
    let rest = digits.dropFirst(code.count)
    if code == "91" && rest.count == 10 { return "+91 \(rest.prefix(5)) \(rest.dropFirst(5))" }
    return "+\(code) \(rest)"
}

/// Night 3 (IU2): the sign-in errors, worded once — the screens compare against these (`AppModel.wrongCodeText` …),
/// never retype them.
enum SignInText {
    static let wrongCode = "Wrong code. Check the SMS and try again."
    static let offline = "Can't reach the Hey server. Check your connection and try again."
    static let rateLimited = "Too many attempts."

    /// "Too many attempts. Try again in 2 minutes." — or "… Try again later." when the server gave no time.
    static func rateLimited(retryAfter: TimeInterval?) -> String { "\(rateLimited) \(retryWait(retryAfter))" }

    /// "Try again in 30 seconds." / "in 1 minute." / "in 5 minutes." / "in 2 hours.", or "Try again later." (nil / 0).
    static func retryWait(_ seconds: TimeInterval?) -> String {
        guard let s = seconds, s.isFinite, s > 0 else { return "Try again later." }
        let secs = Int(s.rounded(.up))
        if secs < 60 { return "Try again in \(secs) second\(secs == 1 ? "" : "s")." }
        let mins = Int((s / 60).rounded(.up))
        if mins < 60 { return "Try again in \(mins) minute\(mins == 1 ? "" : "s")." }
        let hours = Int((s / 3600).rounded(.up))
        return "Try again in \(hours) hour\(hours == 1 ? "" : "s")."
    }
}
