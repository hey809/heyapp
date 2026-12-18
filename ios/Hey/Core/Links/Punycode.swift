import Foundation

/// RFC 3492 Punycode and the IDNA label conversions LinkAnalyser needs (Foundation has no public IDN API).
/// `toASCII` / `toUnicode` mirror `java.net.IDN` for host names: per label, `xn--` ↔ Unicode, NFKC + lower case.
enum Punycode {
    private static let base = 36, tMin = 1, tMax = 26, skew = 38, damp = 700, initialBias = 72, initialN = 128
    private static let maxCodePoint = 0x10FFFF

    private static func adapt(_ delta: Int, _ numPoints: Int, _ firstTime: Bool) -> Int {
        var d = firstTime ? delta / damp : delta / 2
        d += d / numPoints
        var k = 0
        while d > ((base - tMin) * tMax) / 2 {
            d /= base - tMin
            k += base
        }
        return k + (base - tMin + 1) * d / (d + skew)
    }

    private static func digitChar(_ d: Int) -> Character {
        d < 26 ? Character(UnicodeScalar(UInt8(97 + d))) : Character(UnicodeScalar(UInt8(48 + d - 26)))
    }

    private static func digitValue(_ c: UInt32) -> Int? {
        switch c {
        case 48...57: return Int(c) - 22      // 0-9 → 26-35
        case 65...90: return Int(c) - 65      // A-Z → 0-25
        case 97...122: return Int(c) - 97     // a-z → 0-25
        default: return nil
        }
    }

    private static func threshold(_ k: Int, _ bias: Int) -> Int {
        k <= bias ? tMin : (k >= bias + tMax ? tMax : k - bias)
    }

    /// Unicode label → Punycode (without the `xn--` prefix). Nil on overflow.
    static func encode(_ input: String) -> String? {
        let cps = input.unicodeScalars.map { Int($0.value) }
        var output = ""
        for c in cps where c < 0x80 { output.append(Character(UnicodeScalar(UInt8(c)))) }
        let b = output.unicodeScalars.count
        var h = b
        if b > 0 { output.append("-") }
        var n = initialN, delta = 0, bias = initialBias
        while h < cps.count {
            guard let m = cps.filter({ $0 >= n }).min() else { return nil }
            let (inc, o1) = (m - n).multipliedReportingOverflow(by: h + 1)
            if o1 { return nil }
            delta += inc
            n = m
            for c in cps {
                if c < n { delta += 1 }
                if c == n {
                    var q = delta
                    var k = base
                    while true {
                        let t = threshold(k, bias)
                        if q < t { break }
                        output.append(digitChar(t + (q - t) % (base - t)))
                        q = (q - t) / (base - t)
                        k += base
                    }
                    output.append(digitChar(q))
                    bias = adapt(delta, h + 1, h == b)
                    delta = 0
                    h += 1
                }
            }
            delta += 1
            n += 1
        }
        return output
    }

    /// Punycode (without `xn--`) → Unicode label. Nil when it isn't valid Punycode.
    static func decode(_ input: String) -> String? {
        let chars = Array(input.unicodeScalars)
        var output: [Int] = []
        let lastDash = chars.lastIndex(where: { $0 == "-" })
        let b = lastDash ?? 0
        for i in 0..<b {
            guard chars[i].value < 0x80 else { return nil }
            output.append(Int(chars[i].value))
        }
        var pos = lastDash.map { $0 + 1 } ?? 0
        var n = initialN, i = 0, bias = initialBias
        while pos < chars.count {
            let oldI = i
            var w = 1
            var k = base
            while true {
                guard pos < chars.count, let digit = digitValue(chars[pos].value) else { return nil }
                pos += 1
                let (dw, o1) = digit.multipliedReportingOverflow(by: w)
                if o1 { return nil }
                i += dw
                let t = threshold(k, bias)
                if digit < t { break }
                let (nw, o2) = w.multipliedReportingOverflow(by: base - t)
                if o2 { return nil }
                w = nw
                k += base
            }
            let count = output.count + 1
            bias = adapt(i - oldI, count, oldI == 0)
            n += i / count
            i %= count
            if n > maxCodePoint || (0xD800...0xDFFF).contains(n) { return nil }
            output.insert(n, at: i)
            i += 1
        }
        var s = ""
        for c in output {
            guard let u = UnicodeScalar(UInt32(c)) else { return nil }
            s.unicodeScalars.append(u)
        }
        return s
    }

    /// Host → ASCII (each non-ASCII label NFKC-normalised, lower-cased, Punycode with `xn--`). Nil if a label can't be encoded.
    static func toASCII(_ host: String) -> String? {
        var labels: [String] = []
        for label in host.split(separator: ".", omittingEmptySubsequences: false).map(String.init) {
            if label.unicodeScalars.allSatisfy({ $0.value < 0x80 }) {
                labels.append(label.lowercased())
            } else {
                let mapped = label.precomposedStringWithCompatibilityMapping.lowercased()
                if mapped.unicodeScalars.allSatisfy({ $0.value < 0x80 }) { labels.append(mapped); continue }
                guard let enc = encode(mapped) else { return nil }
                labels.append("xn--" + enc)
            }
        }
        return labels.joined(separator: ".")
    }

    /// Host → Unicode (each `xn--` label decoded; labels that don't decode stay as they were, like java.net.IDN).
    static func toUnicode(_ host: String) -> String {
        host.split(separator: ".", omittingEmptySubsequences: false).map { sub -> String in
            let label = String(sub)
            guard label.lowercased().hasPrefix("xn--"), let dec = decode(String(label.dropFirst(4))) else { return label }
            return dec
        }.joined(separator: ".")
    }
}
