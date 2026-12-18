import Foundation

/**
 * One message of either chat kind, as the chat screen and the media hooks see it. A thin read-only view over
 * `Message` (1:1) or `GroupMessage`; the original is in `source`, so the media builder can call
 * `model.image(for:)`, `model.download(_:)`, `model.openedOf(_:)` with the right type.
 *
 * Stable contract (kept by the UI builder): the media hooks in MediaHooks.swift take a `ChatItem`.
 */
struct ChatItem: Identifiable, Hashable {
    /// The message as the server sent it.
    enum Source: Hashable {
        case direct(Message)
        case group(GroupMessage)
    }

    let source: Source

    init(_ m: Message) { source = .direct(m) }
    init(_ m: GroupMessage) { source = .group(m) }

    /// The 1:1 message, if it is one.
    var message: Message? { if case .direct(let m) = source { return m }; return nil }
    /// The group message, if it is one.
    var groupMessage: GroupMessage? { if case .group(let m) = source { return m }; return nil }

    var id: Int {
        switch source {
        case .direct(let m): return m.id
        case .group(let m): return m.id
        }
    }

    /// nil only for server-made group system lines.
    var senderId: String? {
        switch source {
        case .direct(let m): return m.senderId
        case .group(let m): return m.senderId
        }
    }

    /// text | image | viewonce | file | audio | video | system.
    var kind: String {
        switch source {
        case .direct(let m): return m.kind
        case .group(let m): return m.kind
        }
    }

    /// 8.1 (B1): the server's own label — untrusted; `kind` is what Hey acts on (the sealed one, once opened).
    var serverKind: String {
        switch source {
        case .direct(let m): return m.serverKind
        case .group(let m): return m.serverKind
        }
    }

    /// 8.1 (B1): the opened message says it is something other than the server's label.
    var kindTampered: Bool {
        switch source {
        case .direct(let m): return m.kindTampered
        case .group(let m): return m.kindTampered
        }
    }

    var createdAt: Date {
        switch source {
        case .direct(let m): return m.createdAt
        case .group(let m): return m.createdAt
        }
    }

    var deleted: Bool {
        switch source {
        case .direct(let m): return m.deleted
        case .group(let m): return m.deleted
        }
    }

    var scheduled: Bool {
        switch source {
        case .direct(let m): return m.scheduled
        case .group(let m): return m.scheduled
        }
    }

    var deliverAt: Date? {
        switch source {
        case .direct(let m): return m.deliverAt
        case .group(let m): return m.deliverAt
        }
    }

    var expiresAt: Date? {
        switch source {
        case .direct(let m): return m.expiresAt
        case .group(let m): return m.expiresAt
        }
    }

    var attachmentId: String? {
        switch source {
        case .direct(let m): return m.attachmentId
        case .group(let m): return m.attachmentId
        }
    }

    /// Bytes of the attachment as the server counts them (0 = none / unknown).
    var size: Int {
        switch source {
        case .direct(let m): return m.size
        case .group(let m): return m.size
        }
    }

    /// Read by the recipient (1:1 only).
    var read: Bool { message?.read ?? false }
    /// View-once opened (1:1 only).
    var opened: Bool { message?.opened ?? false }
    /// "camera" when a phone was pointed at a view-once photo (1:1 only).
    var flag: String? { message?.flag }
    /// The sender's name as the server knows it (groups only; "" for 1:1).
    var senderName: String { groupMessage?.senderName ?? "" }
    /// The server-made text of a group system line.
    var systemText: String? { groupMessage?.text }
    /// A server-made group line ("Aarav added Meera").
    var isSystem: Bool { kind == "system" }
}

extension AppModel {
    /// What this phone made of `item` so far (nil = still opening).
    func openedOf(_ item: ChatItem) -> Opened? {
        switch item.source {
        case .direct(let m): return openedOf(m)
        case .group(let m): return openedOf(m)
        }
    }

    /// One line for `item` (pin bar, reports): the decrypted text, or what the message is.
    func previewText(_ item: ChatItem) -> String {
        if item.deleted { return "Deleted message" }
        if item.isSystem { return item.systemText ?? "" }
        return previewText(openedOf(item), kind: item.kind)
    }

    /// "What the server sees" for `item`.
    func serverView(_ item: ChatItem) -> String {
        switch item.source {
        case .direct(let m): return serverView(m)
        case .group(let m): return serverView(m)
        }
    }
}
