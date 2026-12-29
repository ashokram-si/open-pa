import OpenPACore
import AppKit
import SwiftUI

/// Open PA design tokens. Every colour, font,
/// radius, spring and timing used by the overlay and the app comes from here.
public enum Theme {
    /// Light/dark colour from two hex values (alpha optional).
    static func dynamic(_ light: UInt32, _ dark: UInt32, la: CGFloat = 1, da: CGFloat = 1) -> Color {
        Color(nsColor: NSColor(name: nil) { app in
            let isDark = app.bestMatch(from: [.darkAqua, .vibrantDark, .accessibilityHighContrastDarkAqua]) != nil
            return isDark ? NSColor(hex: dark, alpha: da) : NSColor(hex: light, alpha: la)
        })
    }

    /// One colour, as hex, so the contrast test checks the exact values drawn.
    public struct Pair: Equatable, Sendable {
        public let light: UInt32, dark: UInt32
        public init(_ light: UInt32, _ dark: UInt32) { self.light = light; self.dark = dark }
        public var color: Color { Theme.dynamic(light, dark) }
    }

    /// Every colour that text is drawn in or on. The one accent is orange: a
    /// readable tone for words, icons and lines (`accent`) and a deep one
    /// behind white words (`accentFill`).
    public enum Hex {
        public static let accent = Pair(0xB33A10, 0xFF8A63)
        public static let accentFill = Pair(0xC93C12, 0xC93C12)
        public static let onAccent = Pair(0xFFFFFF, 0xFFFFFF)
        public static let hold = Pair(0x855600, 0xFFBB2E)
        public static let cutaway = Pair(0xC2213F, 0xFF7A93)
        public static let landed = Pair(0x137A50, 0x4FD39A)
        public static let ink = Pair(0x15171C, 0xF3F4F7)
        public static let ink2 = Pair(0x50555F, 0xB4B9C4)
        public static let ink3 = Pair(0x646A76, 0x969CA9)
        public static let surface = Pair(0xFFFFFF, 0x1D1F26)
        public static let surfaceSunken = Pair(0xF2F3F5, 0x15171C)
        /// The system's grouped form behind the Settings pages.
        public static let form = Pair(0xECECEE, 0x2C2C2E)
        public static let paper = Pair(0xFFFCF3, 0xF3ECDB)
        public static let paperInk = Pair(0x17150F, 0x17150F)
        public static let paperMark = Pair(0xFFD02E, 0xFFD02E)
        public static let paperStamp = Pair(0xD3122A, 0xD3122A)
    }

    /// WCAG 2.1 contrast of two sRGB colours, 1 to 21.
    public static func contrast(_ a: UInt32, _ b: UInt32) -> Double {
        let la = luminance(a), lb = luminance(b)
        return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
    }

    public static func luminance(_ hex: UInt32) -> Double {
        func ch(_ v: UInt32) -> Double {
            let c = Double(v) / 255
            return c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4)
        }
        return 0.2126 * ch((hex >> 16) & 0xFF) + 0.7152 * ch((hex >> 8) & 0xFF) + 0.0722 * ch(hex & 0xFF)
    }

    /// Black or white, whichever is easier to read on `fill`; white when it is good enough.
    public static func words(on fill: UInt32) -> UInt32 { contrast(0xFFFFFF, fill) >= 4.5 ? 0xFFFFFF : 0x000000 }

    public enum Palette {
        /// Orange words, icons and lines. Never behind white words: that is `canopyFill`.
        public static let canopy = Hex.accent.color
        public static let canopyFill = Hex.accentFill.color
        public static let onCanopy = Hex.onAccent.color
        public static let canopySoft = dynamic(0xC93C12, 0xFF8A63, la: 0.12, da: 0.16)
        public static let sky = dynamic(0x2F6BD8, 0x7EAFFF)
        public static let hold = Hex.hold.color
        public static let cutaway = Hex.cutaway.color
        public static let landed = Hex.landed.color
        public static let ink = Hex.ink.color
        public static let ink2 = Hex.ink2.color
        public static let ink3 = Hex.ink3.color
        public static let hairline = dynamic(0x15171C, 0xFFFFFF, la: 0.10, da: 0.09)
        public static let hairlineStrong = dynamic(0x15171C, 0xFFFFFF, la: 0.16, da: 0.16)
        public static let surface = Hex.surface.color
        public static let surfaceSunken = Hex.surfaceSunken.color
        public static let materialTint = dynamic(0xFFFFFF, 0x1E2028, la: 0.72, da: 0.78)
        public static let stratos = Color(nsColor: NSColor(hex: 0x0E1222))
    }

    /// The receipt: ink on warm paper, in light and dark alike. In dark mode
    /// the paper is a little dimmer.
    public enum Paper {
        public static let sheet = Hex.paper.color
        public static let ink = Hex.paperInk.color
        public static let ink2 = Color(nsColor: NSColor(hex: 0x17150F, alpha: 0.72))
        public static let rule = Color(nsColor: NSColor(hex: 0x17150F, alpha: 0.35))
        public static let mark = Hex.paperMark.color
        public static let stamp = Hex.paperStamp.color
    }

    public enum Gradient {
        public static func colors(for s: BuddyState) -> [Color] {
            switch s {
            // Deep enough for the white glyph on it.
            case .waiting, .paused: return [0xB07300, 0x946200, 0x855600].map { Color(nsColor: NSColor(hex: $0)) }
            case .error: return [0xE3365A, 0xC2213F, 0xC2213F].map { Color(nsColor: NSColor(hex: $0)) }
            case .done: return [0xE65A2C, 0xC93C12, 0xB33A10].map { Color(nsColor: NSColor(hex: $0)) }
            default: return [0xFF8F61, 0xFF6233, 0xE34A1C].map { Color(nsColor: NSColor(hex: $0)) }
            }
        }
        public static func body(for s: BuddyState) -> LinearGradient {
            LinearGradient(colors: colors(for: s), startPoint: .topLeading, endPoint: .bottomTrailing)
        }
        /// Altitude: high (cool) to horizon (warm), for onboarding art.
        public static let altitude = LinearGradient(
            colors: [Color(nsColor: NSColor(hex: 0x8DB3EC)), Color(nsColor: NSColor(hex: 0xC9D3EA)), Color(nsColor: NSColor(hex: 0xF6C9A8)), Color(nsColor: NSColor(hex: 0xF4A27C))],
            startPoint: .top, endPoint: .bottom)
    }

    public enum Typography {
        public static let display = Font.system(size: 26, weight: .semibold)
        public static let title = Font.system(size: 15, weight: .semibold)
        public static let headline = Font.system(size: 13, weight: .semibold)
        public static let body = Font.system(size: 13)
        public static let bubble = Font.system(size: 13.5, weight: .medium)
        public static let label = Font.system(size: 12, weight: .semibold)
        public static let callout = Font.system(size: 12)
        public static let caption = Font.system(size: 11, weight: .medium)
        public static let mono = Font.system(size: 11, design: .monospaced)
        public static let monoStrong = Font.system(size: 11, weight: .semibold, design: .monospaced)
    }

    public enum Radius {
        public static let bubble: CGFloat = 14, popover: CGFloat = 14, window: CGFloat = 12, card: CGFloat = 10
        public static let field: CGFloat = 8, button: CGFloat = 7, segment: CGFloat = 7, keycap: CGFloat = 8
    }

    public enum Space {
        public static let s4: CGFloat = 4, s6: CGFloat = 6, s8: CGFloat = 8, s12: CGFloat = 12
        public static let s16: CGFloat = 16, s20: CGFloat = 20, s24: CGFloat = 24, s32: CGFloat = 32
        public static let popoverPadding: CGFloat = 14
    }

    public enum Motion {
        public static var reduce: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }
        static func spring(_ r: Double, _ d: Double) -> Animation {
            reduce ? .easeOut(duration: 0.2) : .spring(response: r, dampingFraction: d)
        }
        public static var snappy: Animation { spring(0.28, 0.82) }
        public static var buddy: Animation { spring(0.42, 0.72) }
        public static var soft: Animation { spring(0.55, 0.90) }
        public static var pop: Animation { spring(0.32, 0.60) }
    }

    public enum Duration {
        public static let micro = 0.12, fast = 0.18, base = 0.24, slow = 0.40
    }

    public enum Buddy {
        public static let size: CGFloat = 28
        public static let tip = CGPoint(x: 3, y: 3)
        public static let tipToCenter = CGSize(width: 13, height: 13)
        public static let restOffset = CGSize(width: 24, height: 20)
        public static let breathPeriod: Double = 3.6
        public static func flightDuration(_ d: CGFloat) -> Double { min(max(Double(d) / 900, 0.55), 1.2) / speed.factor }

        /// How fast the companion glides to a target (Settings > Drawings).
        public enum Speed: String, CaseIterable, Sendable {
            case slow, normal, fast
            public var factor: Double { self == .slow ? 0.65 : self == .fast ? 1.6 : 1 }
        }
        nonisolated(unsafe) public static var speed: Speed = .normal
        public static func arcLift(_ d: CGFloat) -> CGFloat { min(d * 0.22, 110) }
        public static let trailSamples = 12
        public static let trailStep: Double = 0.022
        public static let maxTilt: Double = 40
        public static let pillGap: CGFloat = 22
    }

    public enum Accessibility {
        public static var increaseContrast: Bool { NSWorkspace.shared.accessibilityDisplayShouldIncreaseContrast }
        public static var reduceTransparency: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceTransparency }
    }
}

/// What the pointer shows. One mapping from protocol labels, in one place.
public enum BuddyState: String, CaseIterable, Sendable {
    case idle, listening, thinking, working, waiting, paused, error, done

    public init(label: String) {
        switch label {
        case "Listening": self = .listening
        case "Thinking": self = .thinking
        case "Working": self = .working
        case "Paused": self = .paused
        case "Waiting for you": self = .waiting
        default: self = .idle
        }
    }

    public var word: String {
        switch self {
        case .idle: return ""
        case .listening: return L("Listening")
        case .thinking: return L("Thinking")
        case .working: return L("Working")
        case .waiting: return L("Waiting for you")
        case .paused: return L("Paused")
        case .error: return L("Error")
        case .done: return L("Done")
        }
    }

    public var dot: Color {
        switch self {
        case .waiting, .paused: return Theme.Palette.hold
        case .error: return Theme.Palette.cutaway
        case .done: return Theme.Palette.landed
        default: return Theme.Palette.canopy
        }
    }
}

extension NSColor {
    convenience init(hex: UInt32, alpha: CGFloat = 1) {
        self.init(srgbRed: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
    }
}

/// Material that honours Reduce Transparency and Increase Contrast.
public struct FloatingSurface<S: Shape>: ViewModifier {
    let shape: S
    let material: Material
    public func body(content: Content) -> some View {
        let solid = Theme.Accessibility.reduceTransparency || Theme.Accessibility.increaseContrast
            || ProcessInfo.processInfo.environment["OPENPA_SOLID"] == "1"
        content
            .background {
                if solid {
                    shape.fill(Theme.Palette.surface)
                } else {
                    shape.fill(material).overlay(shape.fill(Theme.Palette.materialTint))
                }
            }
            .overlay(shape.stroke(Theme.Accessibility.increaseContrast ? Theme.Palette.ink.opacity(0.35) : Theme.Palette.hairline,
                                  lineWidth: Theme.Accessibility.increaseContrast ? 1 : 0.5))
            .shadow(color: .black.opacity(0.16), radius: 9, y: 6)
            .shadow(color: .black.opacity(0.10), radius: 1, y: 1)
    }
}

extension View {
    public func floatingSurface<S: Shape>(_ shape: S, material: Material = .ultraThinMaterial) -> some View {
        modifier(FloatingSurface(shape: shape, material: material))
    }
}
