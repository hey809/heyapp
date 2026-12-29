import Foundation

// Codable mirrors of the server's JSON (hey-server/app/schemas.py), the same set Android has in net/Models.kt.
// Keys are camelCase here and snake_case on the wire: `Api.decoder` / `Api.encoder` convert (never add raw-value
// CodingKeys with underscores, they would break the conversion). Dates decode from any ISO-8601 form (HeyTime.parse).
// Fields marked @Default… tolerate an older server that doesn't send them yet, or a null.

// MARK: - health / sign-in

/// `GET /api/health`.
struct Health: Codable, Hashable {
    @DefaultFalse var ok: Bool = false
    @DefaultEmpty var app: String = ""
    @DefaultEmpty var version: String = ""
    @DefaultFalse var e2ee: Bool = false
    @DefaultFalse var demoOtp: Bool = false
}

/// `GET /api/geo` answer: the country this phone appears to be in.
struct GeoOut: Codable, Hashable {
    @DefaultEmpty var countryCode: String = ""
}

/// One entry from `GET /api/countries`.
struct CountryEntry: Codable, Hashable, Identifiable {
    var name: String
    var code: String
    var dialCode: String

    var id: String { code }

    /// Flag emoji from an ISO 3166-1 alpha-2 code using regional indicator symbols.
    var flag: String {
        let base: UInt32 = 0x1F1E6 - 65 // 'A' = 65
        return code.uppercased().unicodeScalars.compactMap {
            UnicodeScalar(base + $0.value)
        }.map { String($0) }.joined()
    }
}

/// `POST /api/auth/start` body. 7.3 F: `intent` says which of the two buttons was pressed; nil leaves it out and the
/// server behaves as it always did.
struct StartIn: Codable {
    var phone: String
    var intent: String? = nil
}

/// `POST /api/auth/start` answer. `demoCode` only in demo mode (shown as "Test code").
struct StartOut: Codable, Hashable {
    var phone: String
    var isNew: Bool
    var demoCode: String?
}

/**
 * 7.3 F: which of the first screen's two buttons the person pressed. It is sent with the number so the server can say
 * the one thing it otherwise never says — whether this number has an account — but only for the intent that was
 * stated, so the answer still leaks nothing to someone who didn't ask (SEC-011):
 *  - `login` and the number is NOT registered → 404 "No Hey account on this number. Create one instead."
 *  - `signup` and the number IS registered  → 409 "This number already has a Hey account. Log in instead."
 */
enum AuthIntent: String, Equatable, CaseIterable, Identifiable {
    case login
    case signup

    var id: String { rawValue }

    /// The button's words.
    var title: String { self == .login ? "Log in" : "Create account" }

    /// SF Symbol.
    var icon: String { self == .login ? "arrow.right.circle" : "person.badge.plus" }

    /// The other intent, to offer after one of the two refusals below. nil for anything else — including the same
    /// refusal under the wrong intent, which the server never sends and which must therefore never be acted on.
    func offer(for error: ApiError) -> AuthIntent? {
        switch self {
        case .login where error.noAccountForLogin: return .signup
        case .signup where error.accountAlreadyExists: return .login
        default: return nil
        }
    }

    /// An older server's `StartIn` forbids fields it doesn't know (422 "Extra inputs are not permitted"): ask again
    /// without the intent rather than leaving the person stuck on the number step.
    static func shouldRetryWithoutIntent(_ error: ApiError) -> Bool {
        guard error.code == 422 else { return false }
        let t = error.message.lowercased()
        return t.contains("extra inputs are not permitted") || t.contains("extra fields not permitted")
    }
}

/// `POST /api/auth/verify` body. 8.0 A: `termsVersion` is the Terms version the person ticked the checkbox for; the
/// server stores it as `User.terms_accepted_version` + `terms_accepted_at`. nil leaves the field out, for a server
/// from before 8.0 (`Legal.shouldRetryWithoutTermsVersion`).
struct VerifyIn: Codable {
    var phone: String
    var code: String
    var termsVersion: String? = nil
}

/// `GET /api/legal/version` → `{"terms":"2026-12-16","privacy":"2026-12-16"}` (8.0 A). Empty on an older server.
struct LegalVersions: Codable, Hashable {
    @DefaultEmpty var terms: String = ""
    @DefaultEmpty var privacy: String = ""
}

/// `POST /api/legal/accept` body (8.0 A): re-accepting a changed version while already signed in. The first
/// acceptance rides with the code (`VerifyIn.termsVersion`).
struct TermsAcceptIn: Codable { var termsVersion: String }

/// `POST /api/legal/accept` answer. `termsCurrent` is false when the server is already serving a newer version than
/// the one the app showed — the re-consent screen must then stay up for the newer one.
struct TermsAcceptOut: Codable, Hashable {
    @DefaultFalse var ok: Bool = false
    @DefaultFalse var termsCurrent: Bool = false
    @DefaultEmpty var terms: String = ""
}

/// The signed-in account (`GET /api/me`, sign-in, link status).
struct Me: Codable, Hashable, Identifiable {
    var id: String
    var phone: String
    @DefaultEmpty var name: String = ""
    var username: String?
    @DefaultEmpty var headline: String = ""
    @DefaultEmpty var bio: String = ""
    @DefaultEmpty var company: String = ""
    @DefaultEmpty var title: String = ""
    @DefaultEmpty var location: String = ""
    @DefaultEmpty var website: String = ""
    @DefaultFalse var hasAvatar: Bool = false
    @DefaultFalse var faceVerified: Bool = false
    @DefaultFalse var idVerified: Bool = false
    @DefaultFalse var verified: Bool = false
    @DefaultFalse var profileComplete: Bool = false
    @DefaultTrue var readReceipts: Bool = true
    @DefaultTrue var discoverable: Bool = true
    var alias: String?
    @DefaultTrue var aliasEnabled: Bool = true
    /// 5.1 §5: when an emergency wipe last ran for this account, or nil.
    var sosWipedAt: Date?
    // 6.1: privacy visibility settings — "everyone", "connections", "nobody".
    @DefaultEmpty var profilePhotoVisibility: String = "everyone"
    @DefaultEmpty var lastSeenVisibility: String = "everyone"
    @DefaultEmpty var aboutVisibility: String = "everyone"
    /// 7.1: my date of birth, "yyyy-MM-dd" (private: the server only ever sends it to me). nil until it is set.
    var dob: String?
    /// 8.0 A: the Terms version this account accepted is the current one. A server from before 8.0 doesn't send it,
    /// and a missing value must never ask for consent again — so it defaults to true (`Legal.needsReconsent`).
    @DefaultTrue var termsCurrent: Bool = true

    var hasDob: Bool { !(dob ?? "").isEmpty }
}

/// `POST /api/auth/verify` answer.
struct AuthOut: Codable, Hashable { var token: String; var user: Me }

/// `PATCH /api/me` body: only the non-nil fields are sent.
struct MePatch: Codable, Hashable {
    var name: String? = nil
    var username: String? = nil
    var headline: String? = nil
    var bio: String? = nil
    var company: String? = nil
    var title: String? = nil
    var location: String? = nil
    var website: String? = nil
    // 6.0: no face_verified / id_verified here — only the server's checks set them (the server ignores them anyway).
    var readReceipts: Bool? = nil
    var discoverable: Bool? = nil
    // 6.1: privacy visibility settings — "everyone", "connections", "nobody".
    var profilePhotoVisibility: String? = nil
    var lastSeenVisibility: String? = nil
    var aboutVisibility: String? = nil
    /// 7.1: "yyyy-MM-dd" (`Dob.format`). The server answers 422 under 13; changing it after the ID check needs a new one.
    var dob: String? = nil
}

/// `GET /api/username/check?u=`.
struct UsernameCheck: Codable, Hashable {
    var username: String
    var available: Bool
    var reason: String?
}

/// My invite alias + its QR text (`GET /api/alias`).
struct Alias: Codable, Hashable {
    var alias: String
    var enabled: Bool
    var qrText: String
    var rotatedAt: Date?
}

/// `PATCH /api/alias`.
struct AliasPatch: Codable { var enabled: Bool }

// MARK: - people

/// Someone in search results / requests. `relation`: none | outgoing | incoming | connected | blocked.
struct Person: Codable, Hashable, Identifiable {
    var id: String
    var name: String
    var username: String?
    @DefaultEmpty var headline: String = ""
    @DefaultEmpty var company: String = ""
    @DefaultEmpty var title: String = ""
    @DefaultFalse var verified: Bool = false
    @DefaultFalse var hasAvatar: Bool = false
    @DefaultFalse var online: Bool = false
    @Default<RelationNone> var relation: String = "none"
    var requestId: String?

    /// First name ("them" when blank).
    var first: String { firstName(name) }
    /// "Title · Company", or the headline.
    var roleLine: String { let r = [title, company].filter { !$0.isEmpty }.joined(separator: " · "); return r.isEmpty ? headline : r }
}

/// Default `relation`.
enum RelationNone: DefaultValueProvider { static var defaultValue: String { "none" } }

/// `GET /api/people/{id}`.
struct Profile: Codable, Hashable, Identifiable {
    var id: String
    var name: String
    var username: String?
    @DefaultEmpty var headline: String = ""
    @DefaultEmpty var company: String = ""
    @DefaultEmpty var title: String = ""
    @DefaultFalse var verified: Bool = false
    @DefaultFalse var hasAvatar: Bool = false
    @DefaultFalse var online: Bool = false
    @Default<RelationNone> var relation: String = "none"
    var requestId: String?
    @DefaultEmpty var bio: String = ""
    @DefaultEmpty var location: String = ""
    @DefaultEmpty var website: String = ""
    /// The server's opaque pair id (PROTOCOL §1.3: never shown; the app computes the alias itself).
    var pairAlias: String?
    var connectedAt: Date?
    var memberSince: Date?

    /// First name ("them" when blank).
    var first: String { firstName(name) }
    /// "Title · Company".
    var roleLine: String { [title, company].filter { !$0.isEmpty }.joined(separator: " · ") }
    /// The same person as a `Person`.
    var asPerson: Person {
        Person(id: id, name: name, username: username, headline: headline, company: company, title: title,
               verified: verified, hasAvatar: hasAvatar, online: online, relation: relation, requestId: requestId)
    }
}

/// A connection request.
struct ConnRequest: Codable, Hashable, Identifiable {
    var id: String
    var person: Person
    @Default<ViaSearch> var via: String = "search"
    var createdAt: Date
}

/// Default `via`.
enum ViaSearch: DefaultValueProvider { static var defaultValue: String { "search" } }

/// `GET /api/requests`.
struct Requests: Codable, Hashable {
    @Default<DefaultProviders.EmptyList<ConnRequest>> var incoming: [ConnRequest] = []
    @Default<DefaultProviders.EmptyList<ConnRequest>> var outgoing: [ConnRequest] = []
}

/// `POST /api/requests`: by user id or by invite alias.
struct RequestIn: Codable { var to: String? = nil; var alias: String? = nil }

/// What one person allows the other (per contact).
struct Policy: Codable, Hashable {
    @DefaultTrue var allowMessages: Bool = true
    @DefaultTrue var allowImages: Bool = true
    @DefaultTrue var allowFiles: Bool = true
    @DefaultTrue var allowAudio: Bool = true
    @DefaultTrue var allowVideo: Bool = true
    @DefaultTrue var allowVoiceCalls: Bool = true
    @DefaultTrue var allowVideoCalls: Bool = true
    @DefaultFalse var requireFace: Bool = false
}

/// `PATCH /api/contacts/{id}/permissions`: only non-nil fields are sent.
struct PolicyPatch: Codable, Hashable {
    var allowMessages: Bool? = nil
    var allowImages: Bool? = nil
    var allowFiles: Bool? = nil
    var allowAudio: Bool? = nil
    var allowVideo: Bool? = nil
    var allowVoiceCalls: Bool? = nil
    var allowVideoCalls: Bool? = nil
    var requireFace: Bool? = nil
}

/// `mine` = what I allow them; `theirs` = what they allow me.
struct Permissions: Codable, Hashable {
    var mine: Policy = Policy()
    var theirs: Policy = Policy()
}

/// A connection (inside `Conversation`).
struct Contact: Codable, Hashable, Identifiable {
    var id: String
    var name: String
    var username: String?
    @DefaultEmpty var headline: String = ""
    @DefaultEmpty var company: String = ""
    @DefaultEmpty var title: String = ""
    @DefaultFalse var verified: Bool = false
    @DefaultFalse var hasAvatar: Bool = false
    @DefaultFalse var online: Bool = false
    var lastSeen: Date?
    var connectedAt: Date?
    @Default<ViaSearch> var via: String = "search"
    /// Opaque server pair id: never displayed (the app computes the PAIR alias, PROTOCOL §1.3).
    var pairAlias: String?
    var mine: Policy = Policy()
    var theirs: Policy = Policy()
    // 6.1: privacy visibility settings from the other person.
    @DefaultEmpty var profilePhotoVisibility: String = "everyone"
    @DefaultEmpty var lastSeenVisibility: String = "everyone"
    @DefaultEmpty var aboutVisibility: String = "everyone"

    /// First name ("them" when blank).
    var first: String { firstName(name) }
    /// "Title · Company", or the headline.
    var roleLine: String { let r = [title, company].filter { !$0.isEmpty }.joined(separator: " · "); return r.isEmpty ? headline : r }
}

// MARK: - messages

/**
 * A 1:1 message. kind: text | image | viewonce | file | audio | video. Since v5 there is no text: the content is in
 * `envelope`, the encrypted copy for THIS device (nil if none was made for it). AppModel opens it (PROTOCOL.md §2).
 */
struct Message: Codable, Hashable, Identifiable {
    var id: Int
    var senderId: String
    var recipientId: String
    /// The server's plaintext `kind` column. Untrusted: read `kind`. Only "what the server sees" should show this.
    var serverKind: String
    var envelope: Envelope?
    var attachmentId: String?
    var filename: String?
    @DefaultZero var size: Int = 0
    @DefaultZero var durationMs: Int = 0
    var createdAt: Date
    @DefaultFalse var read: Bool = false
    @DefaultFalse var opened: Bool = false
    @DefaultFalse var deleted: Bool = false
    /// "camera": a phone was pointed at this view-once photo.
    var flag: String?
    /// 5.1 §1 disappearing: the server deletes it at this time; the app hides it to the second.
    var expiresAt: Date?
    /// 5.1 §7: only my own devices see it until `deliverAt`.
    @DefaultFalse var scheduled: Bool = false
    var deliverAt: Date?

    enum CodingKeys: String, CodingKey {
        case id, senderId, recipientId, serverKind = "kind", envelope, attachmentId, filename, size, durationMs
        case createdAt, read, opened, deleted, flag, expiresAt, scheduled, deliverAt
    }

    /// The memberwise initializer, unchanged: `kind:` is the server's label.
    init(id: Int, senderId: String, recipientId: String, kind: String, envelope: Envelope? = nil,
         attachmentId: String? = nil, filename: String? = nil, size: Int = 0, durationMs: Int = 0, createdAt: Date,
         read: Bool = false, opened: Bool = false, deleted: Bool = false, flag: String? = nil, expiresAt: Date? = nil,
         scheduled: Bool = false, deliverAt: Date? = nil) {
        self.id = id; self.senderId = senderId; self.recipientId = recipientId; self.serverKind = kind
        self.envelope = envelope; self.attachmentId = attachmentId; self.filename = filename; self.size = size
        self.durationMs = durationMs; self.createdAt = createdAt; self.read = read; self.opened = opened
        self.deleted = deleted; self.flag = flag; self.expiresAt = expiresAt; self.scheduled = scheduled
        self.deliverAt = deliverAt
    }

    /// What this message is: the sealed kind once opened, the server's `serverKind` until then (B1, `SealedKind`).
    var kind: String { SealedKind.kind(of: "message", id: id, serverKind: serverKind, envelope: envelope) }
    /// The opened message says it is something other than what the server labelled it: tampering.
    var kindTampered: Bool { SealedKind.tampered(serverKind: serverKind, fact: SealedKind.fact(of: envelope)) }
}

/// `POST /api/messages/{id}/flag`. 7.3 B: `reason` says which it was; "camera" is what it always meant.
struct FlagIn: Codable { var reason: String = ViewOnceFlag.camera.rawValue }

/**
 * 7.3 B: why a view-once photo was destroyed while it was open — the `flag` a message carries and the `reason` the
 * flag endpoint is given. The sender is told in a **red system row in the chat**, never a toast that can be missed.
 */
enum ViewOnceFlag: String, Equatable, CaseIterable {
    /// A phone or camera was pointed at the screen (the room check).
    case camera
    /// The viewer took a screenshot (iOS can't block them; the photo is destroyed and the sender told).
    case screenshot
    /// 7.3 A: the viewer's camera permission is off, so no room rule could run. The photo was shown once anyway —
    /// the only door left — and the sender is told, because the protection is theirs, not the viewer's.
    case unchecked

    /// The red row in the sender's chat.
    var senderRow: String {
        switch self {
        case .camera: return "Camera detected, your photo was closed"
        case .screenshot: return "Screenshot taken, your photo was closed"
        case .unchecked: return "Your photo was opened without the room check"
        }
    }

    /**
     * 7.3 B's contract names only `camera | screenshot`. `unchecked` is newer than the contract, so a server that
     * validates the enum strictly answers 422 — and the sender must not lose the warning over a word. Then it is
     * sent again as the nearest reason the contract DOES name: the photo was shown to a room nothing could check,
     * which is the same exposure a camera detection reports.
     */
    var fallback: ViewOnceFlag? { self == .unchecked ? .camera : nil }

    /// A 422 from the flag endpoint: this server doesn't know the reason that was sent.
    static func reasonRefused(_ error: ApiError) -> Bool {
        guard error.code == 422 else { return false }
        let t = error.message.lowercased()
        return t.contains("input should be") || t.contains("not a valid enumeration member")
            || t.contains("unexpected value") || t.contains("not permitted")
    }

    /// The red row for whatever a server sent: no reason at all means a camera (the only thing older servers
    /// flagged); a reason this version of Hey doesn't know still says the photo was closed.
    static func senderRow(reason: String?) -> String {
        guard let reason, !reason.isEmpty else { return ViewOnceFlag.camera.senderRow }
        return ViewOnceFlag(rawValue: reason)?.senderRow ?? "Your view-once photo was closed"
    }

    /// The chat list's one line for a view-once message.
    var chatPreview: String {
        switch self {
        case .camera: return "Camera detected on view-once photo"
        case .screenshot: return "Screenshot taken on view-once photo"
        case .unchecked: return "View-once photo opened without the room check"
        }
    }

    /// The chat list's line for a message's `flag`, or nil when the photo wasn't destroyed (the usual preview then).
    static func chatPreview(reason: String?) -> String? {
        guard let reason, !reason.isEmpty else { return nil }
        return ViewOnceFlag(rawValue: reason)?.chatPreview ?? "View-once photo closed"
    }
}

extension Message {
    /// 7.3 B: the view-once photo was destroyed while open, and why. nil = it wasn't.
    var viewOnceFlag: ViewOnceFlag? { ViewOnceFlag(rawValue: flag ?? "") }
    /// The photo is gone for good (destroyed in the viewer), whatever reason a later server sends.
    var viewOnceDestroyed: Bool { !(flag ?? "").isEmpty }
}

/// `POST /api/messages` body (no text since v5: one envelope per device).
struct MessageIn: Codable {
    var to: String
    var kind: String
    var attachmentId: String?
    var envelopes: [Envelope]
    /// Scheduled send (5.1 §7); nil = now.
    var deliverAt: Date?
    /// Night 2, wave 3: this message's own id, the same on every retry (`SendAttempt`); nil fields are left out.
    var clientId: String? = nil
}

/// `POST /api/messages/read`.
struct ReadIn: Codable { var withUser: String; var upTo: Int }

/// One chat in the Chats list.
struct Conversation: Codable, Hashable, Identifiable {
    var contact: Contact
    var lastMessage: Message?
    @DefaultZero var unread: Int = 0
    @DefaultZero var disappearingSeconds: Int = 0
    var pinnedMessageId: Int?
    /// The contact's user id.
    var id: String { contact.id }
}

/// `POST /api/attachments` answer.
struct UploadOut: Codable, Hashable {
    var id: String
    @DefaultZero var size: Int = 0
    @DefaultEmpty var kind: String = ""
}

// MARK: - devices & keys

/// A signed-in device. `active` = certified by the account identity key; `signPk` = its own Ed25519 key (base64url).
struct Device: Codable, Hashable, Identifiable {
    var id: String
    var name: String
    @Default<KindWeb> var kind: String = "web"
    var createdAt: Date?
    var lastSeen: Date?
    @DefaultFalse var current: Bool = false
    @DefaultFalse var active: Bool = false
    var fingerprint: String?
    var signPk: String?
}

/// Default device kind.
enum KindWeb: DefaultValueProvider { static var defaultValue: String { "web" } }

/// `POST /api/devices/link/approve` body: the scanned QR text.
struct LinkApproveIn: Codable { var code: String }

/// What the phone needs to certify a newly linked browser (§4.2).
struct LinkKeys: Codable, Hashable { var deviceId: String; var signPk: String }

/// `POST /api/devices/link/approve` answer (a DeviceOut + keys).
struct LinkApproveOut: Codable, Hashable {
    var id: String
    var name: String
    @Default<KindWeb> var kind: String = "web"
    var keys: LinkKeys?
}

/// `POST /api/keys/device` body (§4.1).
struct DeviceKeysIn: Codable {
    var kind: String = "phone"
    var name: String?
    var signPk: String
    var spkId: Int
    var spkPk: String
    var spkSig: String
    var cert: String?
}

/// `POST /api/keys/device` answer: the device + a new token carrying `dev`.
struct DeviceRegisterOut: Codable, Hashable { var device: Device; var token: String }

/// `POST /api/keys/certify`.
struct CertifyIn: Codable { var deviceId: String; var cert: String }

/// `POST /api/keys/prekey`.
struct PrekeyIn: Codable { var spkId: Int; var spkPk: String; var spkSig: String }

/// One device in a key bundle (unchecked, as the server sent it).
struct BundleDevice: Codable, Hashable {
    var deviceId: String
    @Default<KindWeb> var kind: String = "web"
    var signPk: String
    @DefaultEmpty var cert: String = ""
    var spkId: Int
    var spkPk: String
    var spkSig: String
}

/// `GET /api/keys/{user}`: the account identity (nil until their phone registers) and its active devices.
struct KeyBundle: Codable, Hashable {
    var userId: String
    var identityPk: String?
    @Default<DefaultProviders.EmptyList<BundleDevice>> var devices: [BundleDevice] = []
}

// MARK: - groups & communities

/// `POST /api/groups` body.
struct GroupIn: Codable {
    var name: String
    var description: String = ""
    var kind: String = "group"
    var parentId: String?
    var members: [String] = []
}

/// `PATCH /api/groups/{id}` body (only non-nil fields are sent).
struct GroupPatch: Codable {
    var name: String? = nil
    var description: String? = nil
    var disappearingSeconds: Int? = nil
}

/// A member of a group. role: admin | member.
struct GroupMember: Codable, Hashable, Identifiable {
    var id: String
    var name: String
    var username: String?
    @DefaultFalse var verified: Bool = false
    @DefaultFalse var hasAvatar: Bool = false
    @Default<RoleMember> var role: String = "member"
    @DefaultFalse var online: Bool = false
}

/// Default member role.
enum RoleMember: DefaultValueProvider { static var defaultValue: String { "member" } }

/// A group message. Only server-made `system` messages carry `text`; user messages are in `envelope`.
struct GroupMessage: Codable, Hashable, Identifiable {
    var id: Int
    var groupId: String
    var senderId: String?
    @DefaultEmpty var senderName: String = ""
    /// The server's plaintext `kind` column. Untrusted: read `kind` (B1, `SealedKind`).
    var serverKind: String
    var text: String?
    var envelope: Envelope?
    var attachmentId: String?
    var filename: String?
    @DefaultZero var size: Int = 0
    @DefaultZero var durationMs: Int = 0
    var createdAt: Date
    @DefaultFalse var deleted: Bool = false
    var expiresAt: Date?
    @DefaultFalse var scheduled: Bool = false
    var deliverAt: Date?

    enum CodingKeys: String, CodingKey {
        case id, groupId, senderId, senderName, serverKind = "kind", text, envelope, attachmentId, filename, size
        case durationMs, createdAt, deleted, expiresAt, scheduled, deliverAt
    }

    /// What this message is: the sealed kind once opened, the server's `serverKind` until then (B1, `SealedKind`).
    var kind: String { SealedKind.kind(of: "group message", id: id, serverKind: serverKind, envelope: envelope) }
    /// The opened message says it is something other than what the server labelled it: tampering.
    var kindTampered: Bool { SealedKind.tampered(serverKind: serverKind, fact: SealedKind.fact(of: envelope)) }
}

/// A group or a community (`kind: "community"` lists its groups in `groups`).
struct HeyGroup: Codable, Hashable, Identifiable {
    var id: String
    var name: String
    @DefaultEmpty var description: String = ""
    @Default<KindGroup> var kind: String = "group"
    var parentId: String?
    @DefaultFalse var hasAvatar: Bool = false
    @DefaultEmpty var createdBy: String = ""
    var createdAt: Date?
    @DefaultZero var memberCount: Int = 0
    /// nil = not a member (a community group you could join).
    var myRole: String?
    @DefaultZero var unread: Int = 0
    var lastMessage: GroupMessage?
    @Default<DefaultProviders.EmptyList<HeyGroup>> var groups: [HeyGroup] = []
    @DefaultZero var disappearingSeconds: Int = 0
    var pinnedMessageId: Int?

    /// A community (holds groups).
    var isCommunity: Bool { kind == "community" }
    /// I'm in it.
    var isMember: Bool { myRole != nil }
    /// I'm an admin.
    var isAdmin: Bool { myRole == "admin" }
}

/// Default group kind.
enum KindGroup: DefaultValueProvider { static var defaultValue: String { "group" } }

/// `POST /api/groups/{id}/messages` body.
struct GroupMessageIn: Codable {
    var kind: String
    var attachmentId: String?
    var envelopes: [Envelope]
    var deliverAt: Date?
    /// Night 2, wave 3: as `MessageIn.clientId`.
    var clientId: String? = nil
}

/// `POST /api/groups/{id}/members`.
struct MembersIn: Codable { var members: [String] }

/// Someone standing in a group's Fun Room (ephemeral, WEB-API.md "Fun Room").
struct WorldUser: Codable, Hashable, Identifiable {
    var id: String
    var name: String
    @DefaultFalse var verified: Bool = false
    @DefaultFalse var hasAvatar: Bool = false
    var x: Double
    var y: Double
    @Default<EmoteIdle> var emote: String = "idle"
}

/// Default emote.
enum EmoteIdle: DefaultValueProvider { static var defaultValue: String { "idle" } }

// MARK: - calls

/// `POST /api/calls`.
struct CallIn: Codable { var to: String; var kind: String }

/// A call. status: ringing | connected | ended | missed | declined.
struct Call: Codable, Hashable, Identifiable {
    var id: String
    var callerId: String
    var calleeId: String
    var kind: String
    var status: String
    var createdAt: Date
    var answeredAt: Date?
    var endedAt: Date?
    var person: Person?
    @DefaultFalse var incoming: Bool = false

    /// Ringing or connected.
    var active: Bool { status == "ringing" || status == "connected" }
    /// A video call.
    var isVideo: Bool { kind == "video" }
    /// The other party's user id.
    var otherId: String { incoming ? callerId : calleeId }
}

/// A STUN/TURN server from `GET /api/calls/ice`.
struct IceServer: Codable, Hashable {
    var urls: [String]
    var username: String?
    var credential: String?
}

// MARK: - 5.1 (FEATURES-5.1.md)

/// `PUT /api/conversations/{id}/disappearing`.
struct DisappearIn: Codable { var seconds: Int }

/// `GET/PUT /api/me/sos`. `afterSeconds` 0 = off.
struct Sos: Codable, Hashable {
    @DefaultZero var afterSeconds: Int = 0
    var lastSentAt: Date?
    var wipeAt: Date?
    @DefaultFalse var warned: Bool = false
}

/// `PUT /api/me/sos`.
struct SosIn: Codable { var afterSeconds: Int }

/// `POST /api/me/sos/wipe-now`.
struct WipeNowIn: Codable { var confirm: String = "WIPE" }

/// `POST /api/links/resolve`.
struct LinkResolveIn: Codable { var url: String }

/// What the server found following a link (§9). `hops` is every URL in the chain, ending with `finalUrl`.
struct LinkResolveOut: Codable, Hashable {
    var finalUrl: String?
    @Default<DefaultProviders.EmptyList<String>> var hops: [String] = []
    var status: Int?
    /// Set when the chain stopped early (redirect into a private address, too many redirects, no answer).
    var error: String?
}

/// `GET /api/messages/scheduled`: one of my pending messages. `chat` "direct" (`to` set) or "group" (`groupId` set).
struct ScheduledOut: Codable, Hashable, Identifiable {
    var id: Int
    @Default<ChatDirect> var chat: String = "direct"
    var to: String?
    var groupId: String?
    @Default<KindText> var kind: String = "text"
    var envelope: Envelope?
    var attachmentId: String?
    var createdAt: Date?
    var deliverAt: Date?
}

/// Default scheduled chat type.
enum ChatDirect: DefaultValueProvider { static var defaultValue: String { "direct" } }
/// Default message kind.
enum KindText: DefaultValueProvider { static var defaultValue: String { "text" } }

/// `POST|DELETE …/pin` answer.
struct PinOut: Codable, Hashable {
    @DefaultTrue var ok: Bool = true
    var pinnedMessageId: Int?
}

/// `POST /api/me/sos/wipe-now` answer.
struct WipeOut: Codable, Hashable {
    @DefaultTrue var ok: Bool = true
    var wipedAt: Date?
}

// MARK: - identity verification (6.0, prod/VERIFY-CONTRACT.md)
// The checks run on the server. face_verified / id_verified in `Me` change only through these endpoints (or the
// operator tool); the app never sets them.

/// Version of the biometric consent text the person agreed to (`POST /api/verify/consent`).
let verifyConsentVersion = "2026-11"

/// `POST /api/verify/consent` body.
struct VerifyConsentIn: Codable, Hashable { var version: String }

/// `{"ok": true}`.
struct OkOut: Codable, Hashable { @DefaultTrue var ok: Bool = true }

/// `POST /api/verify/face/start` answer: the challenge steps in the order the server wants them.
struct FaceStartOut: Codable, Hashable {
    var sessionId: String
    @Default<DefaultProviders.EmptyList<String>> var challenges: [String] = []
    /// Seconds the session stays open.
    @DefaultZero var expiresIn: Int = 0
}

/// `meta` part of `POST /api/verify/face` and `/face/check`: one entry per uploaded frame, same order as `frame_N`.
/// `mirrored` is false: frames are sent as the front camera sees them (not the selfie mirror the preview shows), so
/// "turn_left" (the person's left) moves the face toward the image's right edge. The server reads the field
/// (default false); it's sent explicitly so the orientation is never a guess.
struct FaceMeta: Codable, Hashable {
    struct Frame: Codable, Hashable { var step: String }
    var frames: [Frame]
    var mirrored: Bool = false
}

/// One captured camera frame for the face check (JPEG, longest side ≤ 720 px, ≤ 600 KB).
struct FaceFrame: Hashable {
    /// The challenge step it belongs to ("front", "turn_left", …).
    var step: String
    var jpeg: Data
}

/// `POST /api/verify/face/pose` answer (6.0.1): the server's live verdict on one small frame of the current step.
struct PoseOut: Codable, Hashable {
    /// A face was found.
    @DefaultFalse var face: Bool = false
    /// THIS frame satisfies the current step: keep its full-size version for the final upload.
    @DefaultFalse var ok: Bool = false
    /// 0…1 through the current step — the only thing the progress bar shows.
    var progress: Double?
    /// Short guidance ("Turn a little more"), or nil.
    var hint: String?
    var yaw: Double?
    var pitch: Double?
    /// The step the server is on now (it moved on when this differs from the one sent), or nil.
    var next: String?
    /// The last step is complete: send the kept frames.
    @DefaultFalse var done: Bool = false
}

/// `POST /api/verify/face` answer. `status`: passed | failed | retry.
struct FaceResult: Codable, Hashable {
    var status: String
    /// Short, user-facing ("Move closer", "More light needed", …), or nil.
    var reason: String?
    var liveness: Double?
    var quality: Double?

    var passed: Bool { status == "passed" }
    var canRetry: Bool { status == "retry" }
}

/// `POST /api/verify/face/check` answer (re-check against the stored template).
struct FaceCheckOut: Codable, Hashable {
    @DefaultFalse var match: Bool = false
    var score: Double?
    var reason: String?
}

/// The ID types the server reads. `auto` = let the server work it out ("Other / not sure").
enum IdDocType: String, CaseIterable, Identifiable, Hashable {
    case aadhaar
    case passport
    case nationalId = "national_id"
    case drivingLicence = "driving_licence"
    case auto

    var id: String { rawValue }

    /// Picker label.
    var label: String {
        switch self {
        case .aadhaar: return "Aadhaar"
        case .passport: return "Passport"
        case .nationalId: return "National ID card"
        case .drivingLicence: return "Driving licence"
        case .auto: return "Other / not sure"
        }
    }

    /// One line under the label.
    var hint: String {
        switch self {
        case .aadhaar: return "Card or letter: the secure QR code is read first"
        case .passport: return "Any country: the photo page with the two lines of code"
        case .nationalId: return "A government identity card"
        case .drivingLicence: return "A photocard driving licence"
        case .auto: return "We'll work out what it is"
        }
    }

    /// SF Symbol.
    var icon: String {
        switch self {
        case .passport: return "book.closed"
        case .aadhaar: return "qrcode"
        case .drivingLicence: return "car"
        case .nationalId: return "person.text.rectangle"
        case .auto: return "questionmark.square.dashed"
        }
    }

    /// The back side is asked for (it can still be skipped). Passports: the photo page only.
    var wantsBack: Bool { self != .passport }

    /// Width / height of the on-screen frame: ID-1 cards 85.6 × 54 mm; a passport photo page (ID-3) 125 × 88 mm.
    var aspect: CGFloat { self == .passport ? 125.0 / 88.0 : 85.6 / 54.0 }

    /// Name the server uses in `doc_type` answers → label ("passport" → "Passport").
    static func label(for raw: String?) -> String? {
        guard let raw, !raw.isEmpty else { return nil }
        return IdDocType(rawValue: raw).map { $0 == .auto ? "ID" : $0.label } ?? raw.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

/**
 * 7.3 D: `POST /api/verify/id` answered `"recover"` — this document is already on another live account, and the face,
 * the name and the date of birth all say it is the same person on a new number. `token` is short-lived (15 minutes),
 * single-use and bound to both accounts; `POST /api/verify/recover` spends it, deletes the OLD account completely and
 * verifies this one.
 */
struct IdRecover: Codable, Hashable {
    /// The old account's number, masked by the server ("+91••••1234"). Never the whole number.
    var maskedPhone: String
    /// When the old account was created.
    var createdAt: Date?
    var token: String
}

/// `POST /api/verify/recover` body: the token, and the word the person typed out in full.
struct RecoverIn: Codable {
    var token: String
    var confirm: String = AccountRecovery.confirmWord
}

/// 7.3 D: the typed confirmation in front of deleting the old account.
enum AccountRecovery {
    /// What has to be typed, and what is always sent on the wire.
    static let confirmWord = "DELETE"

    /// Does what was typed confirm the deletion? Spaces around it don't matter, and neither does the case the phone's
    /// keyboard chose — but nothing else counts, so the word has to be typed out.
    static func confirms(_ typed: String) -> Bool {
        typed.trimmingCharacters(in: .whitespacesAndNewlines).uppercased() == confirmWord
    }
}

/// `POST /api/verify/id` answer. `status`: verified | review | failed | retry | recover.
struct IdResult: Codable, Hashable {
    struct NameMatch: Codable, Hashable {
        /// match | partial | mismatch
        var result: String
        var score: Double?
        var profileName: String?
    }
    struct FaceMatch: Codable, Hashable {
        /// match | mismatch | no_face
        var result: String
        var score: Double?
    }
    struct Checks: Codable, Hashable {
        var mrzChecksums: Bool?
        var aadhaarSignature: Bool?
        /// valid | expired | unknown
        var expiry: String?
    }
    /// 7.1: the ID's date of birth against the profile's.
    struct DobMatch: Codable, Hashable {
        /// match | mismatch | unknown
        var result: String
    }

    var status: String
    var reason: String?
    var docType: String?
    var country: String?
    var nameOnId: String?
    var nameMatch: NameMatch?
    var dobMatch: DobMatch?
    var faceMatch: FaceMatch?
    var checks: Checks?
    /// 7.3 D: present with `status: "recover"` only.
    var recover: IdRecover?

    var verified: Bool { status == "verified" }
    var inReview: Bool { status == "review" }
    /// 7.3 D: the same person on a new number — the recovery screen can be offered. A `recover` status without the
    /// payload (an unfinished server) is nothing we can act on.
    var canRecover: Bool { status == "recover" && recover != nil }
    // What went wrong and which buttons it gets: `problem` / `actions` (7.1, below).
}

/// `GET /api/verify/status`. `face`: none | passed | failed; `id`: none | verified | review | failed.
struct VerifyStatus: Codable, Hashable {
    @DefaultFalse var consented: Bool = false
    @Default<VerifyNone> var face: String = "none"
    @Default<VerifyNone> var id: String = "none"
    var docType: String?
    var nameOnId: String?
    @DefaultZero var attemptsLeft: Int = 0
    /// 7.1: the account has a date of birth (`POST /api/verify/id` answers 409 without one).
    @DefaultFalse var dobSet: Bool = false
    /// Kept as text: shown only, and a format change must not break decoding the rest.
    var updatedAt: String?

    var facePassed: Bool { face == "passed" }
    var idVerified: Bool { id == "verified" }
    var idInReview: Bool { id == "review" }
}

// MARK: - 7.1 date of birth + what an ID answer offers (pure; HeyTests/CoreTests)

extension IdResult {
    /// What went wrong, as far as the buttons under the answer care.
    enum Problem: Equatable { case dobMismatch, alreadyLinked, nameMismatch, expired, other }

    /// A button under a failed / retry answer.
    enum Action: Equatable {
        case editDob, editName, retake, differentId

        var title: String {
            switch self {
            case .editDob: return "Edit date of birth"
            case .editName: return "Edit name"
            case .retake: return "Retake"
            case .differentId: return "Use a different ID"
            }
        }
    }

    /// The server read a different name than the profile's.
    var nameMismatch: Bool { problem == .nameMismatch }
    /// The ID's date of birth is not the profile's.
    var dobMismatch: Bool { problem == .dobMismatch }

    /// The server's `reason` decides (its strings are fixed and shown verbatim; case and the apostrophe's shape are
    /// ignored). Only an answer without a reason is read from the structured fields.
    var problem: Problem {
        let text = (reason ?? "").lowercased().replacingOccurrences(of: "\u{2019}", with: "'")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.isEmpty {
            if text.contains("already linked") { return .alreadyLinked }
            if text.contains("date of birth doesn't match") { return .dobMismatch }
            if text.contains("expired") { return .expired }
            if text.contains("name doesn't match") { return .nameMismatch }
            return .other
        }
        if checks?.expiry == "expired" { return .expired }
        if dobMatch?.result == "mismatch" { return .dobMismatch }
        if nameMatch?.result == "mismatch" { return .nameMismatch }
        return .other
    }

    /// The buttons for this answer, the main one first. Verified / under review / recoverable: none (the recovery
    /// screen has its own Delete and Cancel).
    var actions: [Action] {
        if verified || inReview || canRecover { return [] }
        switch problem {
        case .dobMismatch: return [.editDob, .retake]
        case .alreadyLinked: return [.differentId] // the same card again can't help
        case .nameMismatch: return [.editName, .retake]
        case .expired, .other: return [.retake, .differentId] // an expired ID needs another document, not another name
        }
    }
}

/// Date of birth (7.1). On the wire it is a plain day, "yyyy-MM-dd", always in the Gregorian calendar with Western
/// digits — whatever calendar and language the phone uses. The day is the one the person picked on their phone, so
/// every function takes the time zone the picker ran in (the phone's).
enum Dob {
    /// Under this age Hey can't be used (the server answers 422 with the same words).
    static let minimumAge = 13
    /// The picker opens this many years back.
    static let defaultAge = 18

    enum Problem: Equatable {
        case future, tooYoung

        var message: String {
            switch self {
            case .future: return "Date of birth can't be in the future"
            case .tooYoung: return "You must be at least \(Dob.minimumAge) to use Hey"
            }
        }
    }

    /// Gregorian, never the phone's own calendar (Buddhist, Japanese, Islamic… years would be wrong on the wire).
    static func calendar(_ timeZone: TimeZone = .current) -> Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = timeZone
        c.locale = Locale(identifier: "en_US_POSIX")
        return c
    }

    private static func formatter(_ timeZone: TimeZone) -> DateFormatter {
        let f = DateFormatter()
        f.calendar = calendar(timeZone)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = timeZone
        f.dateFormat = "yyyy-MM-dd"
        return f
    }

    /// "2006-03-22" for the day `date` falls on in `timeZone`.
    static func format(_ date: Date, timeZone: TimeZone = .current) -> String { formatter(timeZone).string(from: date) }

    /// Noon of a strict "yyyy-MM-dd" day in `timeZone`; nil for anything else (other shapes, days that don't exist).
    static func parse(_ text: String?, timeZone: TimeZone = .current) -> Date? {
        guard let text else { return nil }
        let c = Array(text.utf8)
        guard c.count == 10, c[4] == 45, c[7] == 45 else { return nil }
        func number(_ range: Range<Int>) -> Int? {
            var v = 0
            for i in range {
                guard c[i] >= 48, c[i] <= 57 else { return nil }
                v = v * 10 + Int(c[i]) - 48
            }
            return v
        }
        guard let y = number(0..<4), let m = number(5..<7), let d = number(8..<10),
              let date = calendar(timeZone).date(from: DateComponents(year: y, month: m, day: d, hour: 12)),
              format(date, timeZone: timeZone) == text else { return nil } // 2006-02-30 would roll over to March
        return date
    }

    private static func day(_ date: Date, _ timeZone: TimeZone) -> (y: Int, m: Int, d: Int) {
        let p = calendar(timeZone).dateComponents([.year, .month, .day], from: date)
        return (p.year ?? 0, p.month ?? 0, p.day ?? 0)
    }

    /// Whole years from the day of `dob` to the day of `today` (negative when `dob` is a later day).
    static func age(_ dob: Date, today: Date = Date(), timeZone: TimeZone = .current) -> Int {
        let b = day(dob, timeZone), t = day(today, timeZone)
        let hadBirthday = (t.m, t.d) >= (b.m, b.d)
        return t.y - b.y - (hadBirthday ? 0 : 1)
    }

    /// nil when `dob` can be used: not a later day than today, and at least 13 years old today.
    static func problem(_ dob: Date, today: Date = Date(), timeZone: TimeZone = .current) -> Problem? {
        if day(dob, timeZone) > day(today, timeZone) { return .future }
        return age(dob, today: today, timeZone: timeZone) < minimumAge ? .tooYoung : nil
    }

    /// A date was picked (the field is required) and it has no problem.
    static func isValid(_ dob: Date?, today: Date = Date(), timeZone: TimeZone = .current) -> Bool {
        guard let dob else { return false }
        return problem(dob, today: today, timeZone: timeZone) == nil
    }

    /// What the date picker offers: 1 January 1900 … today.
    static func pickerRange(today: Date = Date(), timeZone: TimeZone = .current) -> ClosedRange<Date> {
        let first = calendar(timeZone).date(from: DateComponents(year: 1900, month: 1, day: 1)) ?? .distantPast
        return min(first, today)...today
    }

    /// Where the date picker opens: 18 years ago.
    static func defaultDate(today: Date = Date(), timeZone: TimeZone = .current) -> Date {
        calendar(timeZone).date(byAdding: .year, value: -defaultAge, to: today) ?? today
    }

    /// The `dob` to send with `PATCH /api/me`: the picked day, or nil when nothing was picked or it is the day the
    /// account already has (changing it un-verifies the ID, so it is never sent needlessly).
    static func patchValue(current: String?, picked: Date?, timeZone: TimeZone = .current) -> String? {
        guard let picked else { return nil }
        let text = format(picked, timeZone: timeZone)
        return text == current ? nil : text
    }

    /// The ID check needs a date of birth on the account first: ask when neither my account nor the verification
    /// status says there is one.
    static func askBeforeId(me: Me?, status: VerifyStatus?) -> Bool {
        guard let me else { return false }
        return !me.hasDob && status?.dobSet != true
    }
}

/// Missing / null → "none".
enum VerifyNone: DefaultValueProvider { static var defaultValue: String { "none" } }

// MARK: - helpers

/// "Aarav" from "Aarav Mehta" ("them" when blank).
func firstName(_ name: String) -> String {
    let t = name.trimmingCharacters(in: .whitespaces)
    let f = t.split(separator: " ").first.map(String.init) ?? ""
    return f.isEmpty ? "them" : f
}

/// "AM" from "Aarav Mehta" ("?" when blank).
func initialsOf(_ name: String) -> String {
    let parts = name.split(whereSeparator: { $0.isWhitespace }).prefix(2)
    let s = parts.compactMap { $0.first.map { String($0).uppercased() } }.joined()
    return s.isEmpty ? "?" : s
}

// MARK: - B1: what a message IS comes from inside the envelope

/**
 * SECURITY-AUDIT.md B1. The server stores `kind` in a plaintext column it controls, and the envelope's associated data
 * does not bind it (PROTOCOL.md §2). One `UPDATE messages SET kind='image'` used to turn a view-once photo into an
 * ordinary one. The sender seals `t` and `kind` inside the plaintext (§2.1), which the AEAD does authenticate, so once
 * a message is opened that sealed value is the only one that counts:
 *
 *  - sealed `t:"text"` → "text"; sealed `t:"file"` → its sealed `kind`, whatever the server says.
 *  - a sealed file kind this version doesn't know → "file", but never weaker than "viewonce" if the server said so.
 *  - not opened yet (or no envelope, or it didn't open) → the server's kind, the only thing there is. Such a message
 *    has no content to show; every path that shows content opens it first, which records the sealed kind.
 *  - an opened message whose server kind differs is tampering: logged once (message id and the two kinds — no
 *    content), and `Message.kindTampered` says so.
 *
 * `E2ee.open` records each opened envelope's sealed `t`/`kind` here; `Message.kind` / `GroupMessage.kind` read it,
 * keyed by the message's own envelope (copies of a message keep their envelope, so they keep the verdict). Views
 * redraw because AppModel publishes `opened` right after `E2ee.open` returns, i.e. after the fact is recorded.
 */
enum SealedKind {
    /// What one envelope's sealed plaintext said: `t` ("text" | "file") and, for a file, `kind`.
    struct Fact: Hashable { var t: String; var kind: String? }

    /// The file kinds this version knows (§2.1).
    static let fileKinds: Set<String> = ["image", "video", "audio", "file", "viewonce"]

    /// The kind to act on. `fact` nil = not opened: only the server's word exists.
    static func effective(serverKind: String, fact: Fact?) -> String {
        guard let fact else { return serverKind }
        switch fact.t {
        case "text": return "text"
        case "file":
            if let k = fact.kind, fileKinds.contains(k) { return k }
            return serverKind == "viewonce" ? "viewonce" : "file"
        default: return serverKind // E2ee never records any other `t` (Plain.decode rejects it)
        }
    }

    /// The opened message disagrees with the server's label.
    static func tampered(serverKind: String, fact: Fact?) -> Bool {
        fact != nil && effective(serverKind: serverKind, fact: fact) != serverKind
    }

    /**
     * 8.1 — the gate in front of every download that ends up ON THIS PHONE (the image cache, `MediaStore`). On
     * Android a relabelled view-once photo could be fetched and saved as an ordinary picture before its bubble switched;
     * on iOS `AppModel.image(for:)` and `download(_:)` checked no kind at all. Both now pass the OPENED plaintext here:
     * `plain` is authenticated by the envelope, so this is the sealed kind and nothing the server can change.
     */
    static func sealed(_ plain: Plain, serverKind: String) -> String {
        effective(serverKind: serverKind, fact: Fact(t: plain.t, kind: plain.kind))
    }

    /// May this attachment be fetched, decrypted and kept as an ordinary picture? Only if it was sealed as one.
    static func mayShowAsImage(_ plain: Plain, serverKind: String) -> Bool {
        plain.isFile && sealed(plain, serverKind: serverKind) == "image"
    }

    /// May this attachment be written to the phone as a file (video, voice note, document, picture)? Never a view-once
    /// — whatever either label says, a view-once photo lives in memory only (`AppModel.viewOncePhoto`).
    static func mayKeepFile(_ plain: Plain, serverKind: String) -> Bool {
        plain.isFile && sealed(plain, serverKind: serverKind) != "viewonce"
    }

    private final class Store: @unchecked Sendable {
        let lock = NSLock()
        var facts: [Envelope: Fact] = [:]
        var reported: Set<String> = []
        // Night 5 (N5-B6-3): the system log is readable from a Mac the phone trusts and is copied into sysdiagnose
        // files, so a release build writes nothing there. `reported` above still keeps what was seen.
        var onTamper: (String) -> Void = { message in
            #if DEBUG
            NSLog("%@", message)
            #endif
        }
    }
    private static let store = Store()

    /// Where tampering is reported. No message content ever reaches it.
    static var onTamper: (String) -> Void {
        get { store.lock.lock(); defer { store.lock.unlock() }; return store.onTamper }
        set { store.lock.lock(); store.onTamper = newValue; store.lock.unlock() }
    }

    /// Called by E2ee for every envelope that opened.
    static func record(_ env: Envelope, t: String, kind: String?) {
        store.lock.lock(); store.facts[env] = Fact(t: t, kind: kind); store.lock.unlock()
    }

    static func fact(of env: Envelope?) -> Fact? {
        guard let env else { return nil }
        store.lock.lock(); defer { store.lock.unlock() }
        return store.facts[env]
    }

    /// `effective` for one message, logging the first time a mismatch is seen for it.
    static func kind(of what: String, id: Int, serverKind: String, envelope: Envelope?) -> String {
        let sealed = SealedKind.fact(of: envelope)
        let kind = effective(serverKind: serverKind, fact: sealed)
        guard sealed != nil, kind != serverKind else { return kind }
        store.lock.lock()
        let first = store.reported.insert("\(what):\(id)").inserted
        let log = store.onTamper
        store.lock.unlock()
        if first {
            log("Hey: \(what) \(id) was relabelled by the server (server kind \"\(serverKind)\", sealed kind \"\(kind)\"); using the sealed kind")
        }
        return kind
    }
}
