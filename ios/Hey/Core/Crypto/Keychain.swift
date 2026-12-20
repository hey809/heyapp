import Foundation
import Security

/// A tiny generic-password Keychain wrapper. Every item is `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`:
/// readable after the first unlock since boot (so the live connection can decrypt while the screen is locked during a
/// call), never synced to iCloud Keychain, never restored to another device from a backup.
struct Keychain {
    /// The `kSecAttrService` all of this keychain's items share.
    let service: String

    private func base(_ account: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
    }

    /// The stored bytes for `account`, or nil (missing, or the Keychain can't be read yet — see `read`).
    func data(_ account: String) -> Data? {
        if case .value(let d) = read(account) { return d }
        return nil
    }

    /// Night 2: what is stored for `account`, telling "nothing stored" apart from "can't read it yet" (the phone hasn't
    /// been unlocked since it started: `errSecInteractionNotAllowed`).
    func read(_ account: String) -> SecretRead {
        var q = base(account)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        let status = SecItemCopyMatching(q as CFDictionary, &out)
        return SecretRead.from(status: status, data: out as? Data)
    }

    /// Stores `data` for `account` (replacing any old value). Returns false if the Keychain refused.
    @discardableResult
    func set(_ data: Data, for account: String) -> Bool {
        let attrs: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        let status = SecItemUpdate(base(account) as CFDictionary, attrs as CFDictionary)
        if status == errSecSuccess { return true }
        if status != errSecItemNotFound {
            // e.g. an item with other access attributes: replace it.
            SecItemDelete(base(account) as CFDictionary)
        }
        var add = base(account)
        add.merge(attrs) { _, new in new }
        return SecItemAdd(add as CFDictionary, nil) == errSecSuccess
    }

    /// Deletes one item.
    func remove(_ account: String) {
        SecItemDelete(base(account) as CFDictionary)
    }

    /// Deletes every item of this service.
    func removeAll() {
        let q: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
        ]
        SecItemDelete(q as CFDictionary)
    }
}

/**
 * Night 2: one Keychain read. `unavailable` = the item may well exist but can't be read now — before the first unlock
 * after a restart (a VoIP push can start Hey then), every item, being "after first unlock", answers
 * `errSecInteractionNotAllowed`. Treating that as "nothing stored" made Hey look signed out with no PIN and no keys,
 * and could make it create new identity keys over the real ones.
 */
enum SecretRead: Equatable {
    case value(Data)
    case missing
    case unavailable

    static func from(status: OSStatus, data: Data?) -> SecretRead {
        if status == errSecInteractionNotAllowed { return .unavailable }
        if status == errSecSuccess, let data { return .value(data) }
        return .missing // not found, or any other refusal: as before
    }

    var data: Data? { if case .value(let d) = self { return d }; return nil }
}
