import Foundation

/// One letter of My connections: "A" … "Z", or "#" for names that don't start with a Latin letter.
struct ConnectionSection: Hashable, Identifiable {
    let letter: String
    let people: [Contact]
    var id: String { letter }
}

/**
 * Day 4 (D4): the pure rules behind My connections (MyConnectionsView), kept free of SwiftUI so HeyTests can run them
 * on Linux. Android's My connections (D3) should sort, group and search the same way.
 */
enum ConnectionIndex {
    /// The index down the side, in order. "#" comes last, as in Contacts and WhatsApp.
    static let letters: [String] = (65...90).map { String(UnicodeScalar(UInt8($0))) } + ["#"]

    /// The section a name goes under: its first letter without accents ("Émile" → "E"), or "#".
    static func letter(for name: String) -> String {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let first = trimmed.first else { return "#" }
        let folded = String(first).folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "en_US_POSIX")).uppercased()
        guard let scalar = folded.unicodeScalars.first, folded.unicodeScalars.count == 1,
              scalar.value >= 65, scalar.value <= 90 else { return "#" }
        return String(scalar)
    }

    /// True when `query` (trimmed, any case, accents ignored, a leading "@" allowed) is in the name, the @username,
    /// the title, the company or the headline. An empty query matches everyone.
    static func matches(_ c: Contact, query: String) -> Bool {
        var q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        if q.hasPrefix("@") { q.removeFirst() }
        guard !q.isEmpty else { return true }
        let fields = [c.name, c.username ?? "", c.title, c.company, c.headline]
        return fields.contains { $0.range(of: q, options: [.caseInsensitive, .diacriticInsensitive]) != nil }
    }

    /// The people to list: no duplicates (the first copy of an id wins) and never me.
    static func unique(_ contacts: [Contact], excluding selfId: String?) -> [Contact] {
        var seen = Set<String>()
        return contacts.filter { c in
            guard c.id != selfId, !seen.contains(c.id) else { return false }
            seen.insert(c.id)
            return true
        }
    }

    /// The sections for `contacts` matching `query`: A to Z then "#", each sorted by name the way Finder sorts
    /// ("Ana" before "anil" before "Bo"; "Item 2" before "Item 10"), ties broken by id so the order never jumps.
    static func sections(_ contacts: [Contact], query: String = "") -> [ConnectionSection] {
        let shown = contacts.filter { matches($0, query: query) }
        let grouped = Dictionary(grouping: shown) { letter(for: $0.name) }
        return letters.compactMap { l in
            guard let people = grouped[l], !people.isEmpty else { return nil }
            let sorted = people.sorted { a, b in
                let r = a.name.localizedStandardCompare(b.name)
                return r == .orderedSame ? a.id < b.id : r == .orderedAscending
            }
            return ConnectionSection(letter: l, people: sorted)
        }
    }

    /// "1 connection" / "12 connections".
    static func countText(_ n: Int) -> String { n == 1 ? "1 connection" : "\(n) connections" }

    /// The line under a name: "@username", else "Title · Company" / headline, else "On Hey".
    static func subtitle(_ c: Contact) -> String {
        if let u = c.username, !u.isEmpty { return "@\(u)" }
        return c.roleLine.isEmpty ? "On Hey" : c.roleLine
    }

    /// The letter for a finger at `y` points down an index of `count` rows, each `rowHeight` tall (clamped to the ends).
    static func indexRow(atY y: Double, rowHeight: Double, count: Int) -> Int? {
        guard count > 0, rowHeight > 0 else { return nil }
        return min(count - 1, max(0, Int(y / rowHeight)))
    }
}
