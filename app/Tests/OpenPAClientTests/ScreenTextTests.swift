import AppKit
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// freefall 123: the words are read from a picture drawn here, on this Mac.
@Suite struct ScreenTextTests {
    static func picture(_ words: [(String, CGPoint)], hidden: CGRect? = nil) -> Data {
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 800, pixelsHigh: 400, bitsPerSample: 8, samplesPerPixel: 4,
                                   hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
        NSColor.white.setFill()
        NSRect(x: 0, y: 0, width: 800, height: 400).fill()
        for (text, at) in words {
            (text as NSString).draw(at: at, withAttributes: [.font: NSFont.systemFont(ofSize: 28), .foregroundColor: NSColor.black])
        }
        if let hidden { NSColor.gray.setFill(); hidden.fill() }
        NSGraphicsContext.restoreGraphicsState()
        return rep.representation(using: .jpeg, properties: [.compressionFactor: 0.7])!
    }

    @Test func wordsAndTheirPlaces() throws {
        // Drawn from the bottom left: the first is near the top of the picture.
        let lines = ScreenTextReader.read(jpeg: Self.picture([("Invoice 4217", CGPoint(x: 40, y: 330)), ("Send now", CGPoint(x: 500, y: 40))]))
        #expect(lines.map(\.text) == ["Invoice 4217", "Send now"])
        let first = try #require(lines.first), last = try #require(lines.last)
        #expect(abs(first.x - 40) < 12 && first.y < 70 && first.y + first.h < 90)
        #expect(abs(last.x - 500) < 12 && last.y > 310 && last.y + last.h <= 400)
    }

    @Test func whatIsHiddenInThePictureIsNotRead() {
        let hidden = ScreenTextReader.read(jpeg: Self.picture([("hunter2", CGPoint(x: 40, y: 330))], hidden: CGRect(x: 0, y: 300, width: 400, height: 100)))
        #expect(hidden.isEmpty)
        #expect(ScreenTextReader.read(jpeg: Data()).isEmpty)
    }

    @Test func aFrameThatIsGoneGivesNoWords() throws {
        var cfg = SessionConfig()
        cfg.captureEnabled = false
        cfg.inputTap = false
        let s = ClientSession(config: cfg, overlay: nil)
        var sent: [Envelope] = []
        s.connection.sentTap = { sent.append($0) }
        s.handle(Envelope(type: EventType.screenTextGet, ts: 0, data: try JSONValue.from(ScreenTextGet(id: "x", frameSeq: 9))))
        #expect(try sent.last?.payload(ScreenText.self) == ScreenText(id: "x", lines: []))
    }
}
