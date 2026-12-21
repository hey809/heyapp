import SwiftUI

/// The scalloped edge of the brass wax seal: `bumps` bumps, `depth` = how deep they go (fraction of the radius).
struct SealShape: Shape {
    var bumps: Int = 12
    var depth: CGFloat = 0.1

    func path(in rect: CGRect) -> Path {
        let r = min(rect.width, rect.height) / 2
        let c = CGPoint(x: rect.midX, y: rect.midY)
        var p = Path()
        let steps = bumps * 4
        for i in 0...steps {
            let a = CGFloat(i) / CGFloat(steps) * 2 * .pi
            let wobble = (1 - depth) + depth * cos(a * CGFloat(bumps))
            let pt = CGPoint(x: c.x + cos(a) * r * wobble, y: c.y + sin(a) * r * wobble)
            if i == 0 { p.move(to: pt) } else { p.addLine(to: pt) }
        }
        p.closeSubpath()
        return p
    }
}

/// The check inside the seal (same proportions as Android's SealBadge).
private struct SealCheck: Shape {
    func path(in rect: CGRect) -> Path {
        let r = min(rect.width, rect.height) / 2
        let c = CGPoint(x: rect.midX, y: rect.midY)
        var p = Path()
        p.move(to: CGPoint(x: c.x - r * 0.38, y: c.y + r * 0.02))
        p.addLine(to: CGPoint(x: c.x - r * 0.08, y: c.y + r * 0.32))
        p.addLine(to: CGPoint(x: c.x + r * 0.42, y: c.y - r * 0.30))
        return p
    }
}

/**
 * The signature: a small brass wax seal with a check. ONLY for "verified" (a verified person: face + ID; in chat headers
 * and the chat list: a sealed line, PROTOCOL §1.3). Never decoration (DESIGN.md "The one signature").
 */
struct SealBadge: View {
    var size: CGFloat = 16
    var color: Color = HeyColors.brass
    var accessibilityText: String = "Verified"

    var body: some View {
        ZStack {
            SealShape(bumps: 12, depth: 0.1).fill(color)
            SealCheck().stroke(Color.white, style: StrokeStyle(lineWidth: size / 2 * 0.22, lineCap: .round, lineJoin: .round))
        }
        .frame(width: size, height: size)
        .accessibilityElement()
        .accessibilityLabel(accessibilityText)
    }
}

/// A larger seal with a label inside (e.g. "1×" for view-once). `dim` = used / gone; `onDark` = on Ink surfaces.
struct SealMark: View {
    let text: String
    var size: CGFloat = 44
    var dim: Bool = false
    var onDark: Bool = false

    var body: some View {
        let fill = dim ? HeyColors.lineStrong : (onDark ? HeyColors.brassBright : HeyColors.brass)
        ZStack {
            SealShape(bumps: 14, depth: 0.07).fill(fill)
            Circle()
                .stroke(Color.white.opacity(0.45), lineWidth: size / 2 * 0.06)
                .frame(width: size * 0.68, height: size * 0.68)
            Text(text)
                .font(.custom(HeyFont.figtreeName(.semibold), fixedSize: size * 0.3)) // night 3: inside the seal; can't grow
                .foregroundColor(dim ? HeyColors.slate : (onDark ? HeyColors.ink : .white))
        }
        .frame(width: size, height: size)
        .accessibilityElement()
        .accessibilityLabel(text)
    }
}

/// The Hey mark: "hey" in Display on a rounded square with a small seal (white on Ink when `light`).
struct HeyLogo: View {
    var size: CGFloat = 56
    var light: Bool = false

    var body: some View {
        ZStack(alignment: .topTrailing) {
            RoundedRectangle(cornerRadius: size * 0.3)
                .fill(light ? Color.white : HeyColors.ink)
                .frame(width: size, height: size)
                .overlay(
                    // A logo, not text to read: fixed size, so Dynamic Type can't grow it past its square and
                    // truncate it to "…" (8.1, first simulator screenshot at the largest text size).
                    Text("hey")
                        .font(.custom("BricolageGrotesque-Bold", fixedSize: size * 0.38))
                        .foregroundColor(light ? HeyColors.ink : .white)
                )
            SealBadge(size: size * 0.2, accessibilityText: "")
                .padding(size * 0.14)
                .accessibilityHidden(true)
        }
        .frame(width: size, height: size)
        .accessibilityElement()
        .accessibilityLabel("Hey")
    }
}
