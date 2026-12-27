import SwiftUI

/// Open PA's mark: a receipt with a torn bottom edge and an undo arrow on it.
/// Original artwork, drawn on a 28 pt grid with the origin at the top left.
/// The app icon (app/scripts/make_icon.swift) and assets/logo.svg draw the same mark.
public enum Mark {
    /// The receipt: straight sides, four torn teeth at the bottom.
    public static let receipt = torn(from: [CGPoint(x: 6, y: 2.5), CGPoint(x: 22, y: 2.5)], right: 22, left: 6, low: 25.5)
    /// The undo arrow's line, without its head.
    public static let arrow: Path = {
        var p = Path()
        p.move(to: CGPoint(x: 12, y: 11))
        p.addLine(to: CGPoint(x: 15.25, y: 11))
        p.addArc(center: CGPoint(x: 15.25, y: 14), radius: 3, startAngle: .degrees(-90), endAngle: .degrees(90), clockwise: false)
        p.addLine(to: CGPoint(x: 10.5, y: 17))
        return p
    }()
    public static let arrowHead: Path = {
        var p = Path()
        p.move(to: CGPoint(x: 8.6, y: 11))
        p.addLine(to: CGPoint(x: 12.4, y: 7.9))
        p.addLine(to: CGPoint(x: 12.4, y: 14.1))
        p.closeSubpath()
        return p
    }()
    /// The companion on screen: a small receipt whose top left corner reaches
    /// to (3, 3), the hotspot. Its middle stays at (16, 16), where glyphs go.
    public static let pointer = torn(
        from: [CGPoint(x: 7.5, y: 13.5), CGPoint(x: 3, y: 3), CGPoint(x: 13.5, y: 7.5), CGPoint(x: 24.5, y: 7.5)],
        right: 24.5, left: 7.5, low: 25)

    /// `points`, then down the right side and back along the teeth to the left.
    private static func torn(from points: [CGPoint], right: CGFloat, left: CGFloat, low: CGFloat) -> Path {
        let teeth = 4, tooth: CGFloat = 2.2
        var p = Path()
        p.move(to: points[0])
        for q in points.dropFirst() { p.addLine(to: q) }
        let step = (right - left) / CGFloat(teeth * 2)
        for i in 0...(teeth * 2) {
            p.addLine(to: CGPoint(x: right - CGFloat(i) * step, y: i % 2 == 0 ? low : low - tooth))
        }
        p.closeSubpath()
        return p
    }
}

/// The companion's body, scaled from the 28 pt grid.
public struct PointerShape: Shape {
    public init() {}
    public func path(in rect: CGRect) -> Path {
        Mark.pointer.applying(CGAffineTransform(translationX: rect.minX, y: rect.minY).scaledBy(x: rect.width / 28, y: rect.width / 28))
    }
}

/// The mark in the brand's colours, on any background.
public struct MarkView: View {
    let size: CGFloat
    public init(size: CGFloat) { self.size = size }

    static let ink = Color(.sRGB, red: 0x17 / 255, green: 0x15 / 255, blue: 0x0F / 255)
    static let yellow = Color(.sRGB, red: 0xFF / 255, green: 0xD0 / 255, blue: 0x2E / 255)
    static let red = Color(.sRGB, red: 0xD3 / 255, green: 0x12 / 255, blue: 0x2A / 255)

    public var body: some View {
        Canvas { ctx, box in
            ctx.scaleBy(x: box.width / 28, y: box.width / 28)
            ctx.fill(Mark.receipt, with: .color(Self.yellow))
            ctx.stroke(Mark.receipt, with: .color(Self.ink), style: StrokeStyle(lineWidth: 1.8, lineJoin: .round))
            ctx.stroke(Mark.arrow, with: .color(Self.red), lineWidth: 2.4)
            ctx.fill(Mark.arrowHead, with: .color(Self.red))
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}
