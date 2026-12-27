import Foundation
import OpenPAClient
import SwiftUI
import Testing
@testable import OpenPAApp

/// OPA-ai-24: every shared colour that words are drawn in reads at 4.5:1 or
/// better (WCAG 2.1 AA) on every background it is used on, light and dark.
@MainActor struct ContrastTests {
    typealias H = Theme.Hex

    @Test func everySharedTextColourIsReadableOnEveryBackground() {
        let words: [(String, Theme.Pair)] = [("ink", H.ink), ("ink2", H.ink2), ("ink3", H.ink3), ("accent", H.accent),
                                             ("hold", H.hold), ("cutaway", H.cutaway), ("landed", H.landed)]
        let grounds: [(String, Theme.Pair)] = [("surface", H.surface), ("sunken", H.surfaceSunken), ("form", H.form),
                                               ("first run", OB.surfaceHex), ("first run card", OB.cardHex), ("open card", OB.cardOnHex)]
        for (w, word) in words {
            for (g, ground) in grounds {
                #expect(Theme.contrast(word.light, ground.light) >= 4.5, "\(w) on \(g), light")
                #expect(Theme.contrast(word.dark, ground.dark) >= 4.5, "\(w) on \(g), dark")
            }
        }
        for (a, b) in [(H.onAccent, H.accentFill), (H.paperInk, H.paper), (H.paperInk, H.paperMark), (H.paperStamp, H.paper)] {
            #expect(Theme.contrast(a.light, b.light) >= 4.5 && Theme.contrast(a.dark, b.dark) >= 4.5)
        }
    }

    /// The values above are the ones drawn.
    @Test func thePaletteDrawsThoseValues() throws {
        for (color, pair) in [(P.canopy, H.accent), (P.canopyFill, H.accentFill), (P.onCanopy, H.onAccent), (P.ink3, H.ink3),
                              (OB.action, H.accentFill), (OB.accentText, H.accent)] {
            for (name, hex) in [(NSAppearance.Name.aqua, pair.light), (.darkAqua, pair.dark)] {
                var c: NSColor?
                NSAppearance(named: name)!.performAsCurrentDrawingAppearance { c = NSColor(color).usingColorSpace(.sRGB) }
                let got = try #require(c)
                let v = [got.redComponent, got.greenComponent, got.blueComponent].reduce(UInt32(0)) { $0 << 8 | UInt32(($1 * 255).rounded()) }
                #expect(v == hex)
            }
        }
    }

    @Test func wordsOnAnyDrawingColourAreReadable() {
        for hex in stride(from: UInt32(0), through: 0xFFFFFF, by: 0x0F1F3B) {
            #expect(Theme.contrast(Theme.words(on: hex), hex) >= 4.5, "\(String(hex, radix: 16))")
        }
    }

    /// No view goes around the palette with a system colour or white words.
    @Test func viewsUseThePaletteForWords() throws {
        let dir = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("../../Sources/OpenPAApp").standardized
        let bad = try Regex(#"foreground(Style|Color)\(\.?(Color\.)?(red|orange|yellow|green|blue|pink|accentColor|white|tertiary|quaternary)"#)
        for f in try FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil) where f.pathExtension == "swift" {
            for (i, line) in try String(contentsOf: f, encoding: .utf8).components(separatedBy: "\n").enumerated() where line.contains(bad) {
                // White on the coloured tile of the Settings sidebar: a picture, not words.
                if f.lastPathComponent == "SettingsView.swift", line.contains("p.icon.0") { continue }
                Issue.record("\(f.lastPathComponent):\(i + 1) \(line.trimmingCharacters(in: .whitespaces))")
            }
        }
    }
}
