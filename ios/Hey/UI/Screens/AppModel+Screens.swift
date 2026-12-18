import Foundation

// AppModel behaviour added by the UI builder (INTERFACES.md: extensions only, state through existing methods).
// - Delete account (App Store 5.1.1(v)): `DELETE /api/me {"confirm":"DELETE"}` → 200 {"ok": true}.
// - Report (App Store 1.2): `POST /api/reports {"user_id","group_id"?,"reason","note","messages":[{"id","kind","text","sent_at"}]}`
//   → 201 {"ok":true,"id":…}. Limits: ≤ 20 messages, text ≤ 4000, note ≤ 2000; 429 = too many reports.
//   The reported messages are sent decrypted, by this phone, on purpose: only the reported person's messages.
// - Legal links (`<server>/legal/terms|privacy|support`).

/// Why someone is reported.
enum ReportReason: String, CaseIterable, Identifiable {
    case spam, harassment, illegal, other

    var id: String { rawValue }

    /// "Spam", "Harassment or bullying", …
    var label: String {
        switch self {
        case .spam: return "Spam or scam"
        case .harassment: return "Harassment or bullying"
        case .illegal: return "Illegal content"
        case .other: return "Something else"
        }
    }
}

/// One reported message, decrypted on this phone. Encodes as `{"id","kind","text","sent_at"}` (Api.encoder:
/// snake_case keys, ISO-8601 dates).
struct ReportMessage: Encodable, Hashable {
    let id: Int
    let kind: String
    let text: String
    let sentAt: Date
}

/// `POST /api/reports` body (`group_id` left out for a 1:1 report).
private struct ReportIn: Encodable {
    let userId: String
    let groupId: String?
    let reason: String
    let note: String
    let messages: [ReportMessage]

    private enum CodingKeys: String, CodingKey { case userId, groupId, reason, note, messages }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(userId, forKey: .userId)
        try c.encodeIfPresent(groupId, forKey: .groupId)
        try c.encode(reason, forKey: .reason)
        try c.encode(note, forKey: .note)
        try c.encode(messages, forKey: .messages)
    }
}

/// `DELETE /api/me` body.
private struct DeleteAccountIn: Encodable { let confirm = "DELETE" }

extension AppModel {

    // MARK: delete account

    /**
     * Deletes the account on the server (`DELETE /api/me`), then erases everything Hey kept on this phone and goes back
     * to sign-in. Throws `ApiError` (shown inline by the caller) if the server refused; nothing changes then.
     */
    func deleteAccount() async throws {
        do {
            try await api.callIgnore("DELETE", "/api/me", DeleteAccountIn())
        } catch let e as ApiError where e.isUnauthorized {
            signOut("Your session ended. Sign in again to delete your account.")
            return
        }
        wipeLocalData()
        signOut("Your account was deleted. Everything Hey kept on this phone was erased.")
    }

    // MARK: report

    /// Sends a report to the server operator (`groupId` when it comes from a group chat). Throws `ApiError` with
    /// readable text on failure (the sheet shows it); 429 → "You've sent a lot of reports. Try again later."
    func report(userId: String, groupId: String? = nil, reason: ReportReason, note: String, messages: [ReportMessage]) async throws {
        let trimmed = messages.suffix(20).map {
            ReportMessage(id: $0.id, kind: $0.kind, text: String($0.text.prefix(4000)), sentAt: $0.sentAt)
        }
        let body = ReportIn(userId: userId, groupId: groupId, reason: reason.rawValue,
                            note: String(note.trimmingCharacters(in: .whitespacesAndNewlines).prefix(2000)),
                            messages: Array(trimmed))
        do {
            try await api.callIgnore("POST", "/api/reports", body)
        } catch let e as ApiError where e.code == 429 {
            throw ApiError("You've sent a lot of reports. Try again later.", code: 429)
        }
    }

    /// `<server>/legal/terms` etc., or nil without a server address (8.0: one implementation, `Legal.url`).
    func legalURL(_ page: Legal.Page) -> URL? { Legal.url(page, server: serverAddress) }

    /**
     * The messages that go with a report about `userId`: just `selected` when given, otherwise the last 10 messages
     * from that person in `ref` (deleted and scheduled ones left out). Texts are what this phone decrypted.
     */
    func reportMessages(from userId: String, in ref: ChatRef, selected: Int? = nil) -> [ReportMessage] {
        var items: [ChatItem] = []
        if let gid = ref.groupId {
            items = (groupThreads[gid] ?? []).map { ChatItem($0) }
        } else if let uid = ref.userId {
            items = (threads[uid] ?? []).map { ChatItem($0) }
        }
        let theirs = items.filter { $0.senderId == userId && !$0.deleted && !$0.scheduled && !$0.isSystem }
        let chosen: [ChatItem]
        if let selected {
            chosen = theirs.filter { $0.id == selected }
        } else {
            chosen = Array(theirs.suffix(10))
        }
        return chosen.map { item in
            let plain = openedOf(item)?.plain
            let text: String
            if item.kind == "text" {
                text = plain?.text ?? previewText(openedOf(item), kind: item.kind)
            } else {
                text = previewText(openedOf(item), kind: item.kind)
            }
            return ReportMessage(id: item.id, kind: item.kind, text: text, sentAt: item.createdAt)
        }
    }
}
