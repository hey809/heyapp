@_exported import CoreGraphics
public typealias OSStatus = Int32
public let errSecSuccess: OSStatus = 0
public let errSecItemNotFound: OSStatus = -25300
public let kSecClass: CFString = "class", kSecClassGenericPassword: CFString = "genp", kSecAttrService: CFString = "svce"
public let kSecAttrAccount: CFString = "acct", kSecReturnData: CFString = "r_Data", kSecMatchLimit: CFString = "m_Limit"
public let kSecMatchLimitOne: CFString = "m_LimitOne", kSecMatchLimitAll: CFString = "m_LimitAll", kSecValueData: CFString = "v_Data"
public let kSecAttrAccessible: CFString = "pdmn", kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly: CFString = "cku"
public let kSecReturnAttributes: CFString = "r_Attributes"
@discardableResult public func SecItemCopyMatching(_ query: CFDictionary, _ result: UnsafeMutablePointer<CFTypeRef?>?) -> OSStatus { 0 }
@discardableResult public func SecItemAdd(_ attributes: CFDictionary, _ result: UnsafeMutablePointer<CFTypeRef?>?) -> OSStatus { 0 }
@discardableResult public func SecItemUpdate(_ query: CFDictionary, _ attributesToUpdate: CFDictionary) -> OSStatus { 0 }
@discardableResult public func SecItemDelete(_ query: CFDictionary) -> OSStatus { 0 }
// Night 2 (iOS core): the Keychain refuses while the phone hasn't been unlocked since it started.
public let errSecInteractionNotAllowed: OSStatus = -25308
