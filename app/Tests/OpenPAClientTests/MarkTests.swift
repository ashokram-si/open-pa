import SwiftUI
import Testing
@testable import OpenPAClient

/// The companion's tip is where it points: the overlay places it by (3, 3) of
/// a 28 pt box and draws state glyphs at (16, 16).
@Suite struct MarkTests {
    @Test func theTipIsTheHotspotAndTheGlyphSitsInside() {
        let box = CGRect(x: 0, y: 0, width: 28, height: 28)
        let p = PointerShape().path(in: box)
        #expect(p.boundingRect.origin == CGPoint(x: 3, y: 3))
        #expect(box.contains(p.boundingRect))
        for (x, y) in [(16.0, 16.0), (12, 12), (20, 20), (12, 20), (20, 12)] { #expect(p.contains(CGPoint(x: x, y: y))) }
    }

    @Test func theMarkStaysInItsBox() {
        let box = CGRect(x: 0, y: 0, width: 28, height: 28)
        #expect(box.contains(Mark.receipt.boundingRect.insetBy(dx: -0.9, dy: -0.9)))
        #expect(Mark.receipt.boundingRect.contains(Mark.arrow.boundingRect.union(Mark.arrowHead.boundingRect)))
    }
}
