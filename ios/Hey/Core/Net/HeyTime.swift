import Foundation

/**
 * Server times are ISO-8601. The server may send "…Z", "+00:00", any fraction of a second (Python gives 6 digits) or
 * no zone at all (naive = UTC, as Android treats it). `parse` accepts all of them; formatting helpers mirror the
 * Android ones in net/Models.kt (shortTime, clockTime, dayLabel, …).
 */
enum HeyTime {

    /// Parses an ISO-8601 date-time; nil for anything else.
    static func parse(_ s: String?) -> Date? {
        guard let s = s?.trimmingCharacters(in: .whitespaces), !s.isEmpty else { return nil }
        let c = Array(s.utf8)
        func digits(_ from: Int, _ count: Int) -> Int? {
            guard from + count <= c.count else { return nil }
            var v = 0
            for i in from..<(from + count) {
                let d = Int(c[i]) - 48
                guard d >= 0, d <= 9 else { return nil }
                v = v * 10 + d
            }
            return v
        }
        // YYYY-MM-DD[T ]HH:MM[:SS[.fff…]][Z|±HH[:MM]]
        guard let year = digits(0, 4), c.count >= 10, c[4] == 45, let month = digits(5, 2), c[7] == 45,
              let day = digits(8, 2) else { return nil }
        var hour = 0, minute = 0, second = 0
        var nanos = 0
        var i = 10
        if i < c.count, c[i] == 84 || c[i] == 116 || c[i] == 32 { // T t space
            guard let h = digits(i + 1, 2), i + 3 < c.count, c[i + 3] == 58, let m = digits(i + 4, 2) else { return nil }
            hour = h; minute = m
            i += 6
            if i < c.count, c[i] == 58 {
                guard let sec = digits(i + 1, 2) else { return nil }
                second = sec
                i += 3
                if i < c.count, c[i] == 46 || c[i] == 44 { // . or ,
                    i += 1
                    var scale = 100_000_000
                    var any = false
                    while i < c.count, c[i] >= 48, c[i] <= 57 {
                        nanos += (Int(c[i]) - 48) * scale
                        scale /= 10
                        any = true
                        i += 1
                    }
                    if !any { return nil }
                }
            }
        }
        var offset = 0
        if i < c.count {
            if c[i] == 90 || c[i] == 122 { // Z z
                i += 1
            } else if c[i] == 43 || c[i] == 45 { // + -
                let sign = c[i] == 45 ? -1 : 1
                guard let oh = digits(i + 1, 2) else { return nil }
                var om = 0
                var j = i + 3
                if j < c.count, c[j] == 58 { j += 1 }
                if j < c.count { guard let m = digits(j, 2) else { return nil }; om = m; j += 2 }
                offset = sign * (oh * 3600 + om * 60)
                i = j
            } else {
                return nil
            }
        }
        guard i == c.count else { return nil }
        var comps = DateComponents()
        comps.calendar = utcCalendar
        comps.timeZone = TimeZone(secondsFromGMT: 0)
        comps.year = year; comps.month = month; comps.day = day
        comps.hour = hour; comps.minute = minute; comps.second = second
        guard let base = utcCalendar.date(from: comps) else { return nil }
        return base.addingTimeInterval(Double(nanos) / 1_000_000_000 - Double(offset))
    }

    private static let utcCalendar: Calendar = {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(secondsFromGMT: 0)!
        return cal
    }()

    private static let isoOut: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        f.timeZone = TimeZone(secondsFromGMT: 0)
        return f
    }()

    /// ISO-8601 UTC with milliseconds ("2026-11-17T13:00:00.000Z"), what Hey sends (e.g. `deliver_at`).
    static func iso(_ date: Date) -> String { isoOut.string(from: date) }

    // ---- display ----

    private static func formatter(_ format: String) -> DateFormatter {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_GB")
        f.dateFormat = format
        return f
    }
    /// The phone's own clock style: "14:05" or "2:05 PM", per Settings > General > Date & Time. 8.1: this was a fixed
    /// "HH:mm", so a phone on 12-hour time showed "15:52" beside a status bar reading "3:52".
    private static let hhmm: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale.autoupdatingCurrent
        f.setLocalizedDateFormatFromTemplate("jmm")
        return f
    }()
    private static let dayMonth = formatter("d MMM")
    private static let dayMonthYear = formatter("d MMM yyyy")
    private static let weekdayDay = formatter("EEE d MMM")

    /// "14:05" today, "Yest." yesterday, otherwise "3 Nov".
    static func shortTime(_ date: Date?, now: Date = Date()) -> String {
        guard let date else { return "" }
        let cal = Calendar.current
        if cal.isDate(date, inSameDayAs: now) { return hhmm.string(from: date) }
        if let y = cal.date(byAdding: .day, value: -1, to: now), cal.isDate(date, inSameDayAs: y) { return "Yest." }
        return dayMonth.string(from: date)
    }

    /// "14:05".
    static func clockTime(_ date: Date?) -> String { date.map { hhmm.string(from: $0) } ?? "" }

    /// "3 Nov 2026".
    static func longDate(_ date: Date?) -> String { date.map { dayMonthYear.string(from: $0) } ?? "" }

    /// "Today", "Yesterday" or "3 Nov" for the separators in a chat.
    static func dayLabel(_ date: Date?, now: Date = Date()) -> String {
        guard let date else { return "" }
        let cal = Calendar.current
        if cal.isDate(date, inSameDayAs: now) { return "Today" }
        if let y = cal.date(byAdding: .day, value: -1, to: now), cal.isDate(date, inSameDayAs: y) { return "Yesterday" }
        return dayMonth.string(from: date)
    }

    /// "last seen just now" / "last seen 5 min ago" / "last seen today at 14:05" / "last seen 3 Nov" (DESIGN.md rule 9).
    static func lastSeenText(_ date: Date?, now: Date = Date()) -> String {
        guard let date else { return "offline" }
        let mins = Int(now.timeIntervalSince(date) / 60)
        if mins < 1 { return "last seen just now" }
        if mins < 60 { return "last seen \(mins) min ago" }
        let s = shortTime(date, now: now)
        return "last seen " + (s.contains(":") ? "today at \(s)" : s)
    }

    /// "Today 18:30", "Tomorrow 09:00", "Fri 21 Nov 18:30" for a scheduled time.
    static func scheduleLabel(_ date: Date?, now: Date = Date()) -> String {
        guard let date else { return "" }
        let cal = Calendar.current
        let clock = hhmm.string(from: date)
        if cal.isDate(date, inSameDayAs: now) { return "Today \(clock)" }
        if let t = cal.date(byAdding: .day, value: 1, to: now), cal.isDate(date, inSameDayAs: t) { return "Tomorrow \(clock)" }
        return weekdayDay.string(from: date) + " " + clock
    }

    /// "1:05" for 65 000 ms.
    static func durationText(ms: Int) -> String {
        let total = max(0, ms / 1000)
        return String(format: "%d:%02d", total / 60, total % 60)
    }

    /// "1.2 MB", "340 KB", "12 B".
    static func sizeText(_ bytes: Int) -> String {
        if bytes >= 1_048_576 { return String(format: "%.1f MB", Double(bytes) / 1_048_576) }
        if bytes >= 1024 { return "\(bytes / 1024) KB" }
        return "\(bytes) B"
    }
}
