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

    /// The stored bytes for `account`, or nil.
    func data(_ account: String) -> Data? {
        var q = base(account)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        let status = SecItemCopyMatching(q as CFDictionary, &out)
        guard status == errSecSuccess else { return nil }
        return out as? Data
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
