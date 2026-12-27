import Foundation
import Testing
@testable import OpenPACore

/// "Dark mode, but only when presenting at night" must not reach the planner
/// as "dark mode" (freefall 3329, adapted from Freefall PR 3331).
@Suite struct MemoryContextTests {
    private func entry(_ text: String) -> MemoryStore.Entry {
        MemoryStore.Entry(text: text, at: Date(timeIntervalSince1970: 0))
    }

    @Test func aSavedPreferenceIsSentWholeOrNotAtAll() {
        var c = MemoryStore.Contents()
        c.preferences = (1...7).map { entry("\($0) " + String(repeating: "a", count: 198)) }
        c.preferences.append(entry("I prefer using dark mode on the planning pages only when presenting at night."))
        c.tasks = [entry("Open Notes")]
        let sent = MemoryStore.context(c)
        #expect(sent.unicodeScalars.count <= MemoryStore.maxContextChars)
        #expect(!sent.contains("dark mode"))
        #expect(sent.hasSuffix("7 " + String(repeating: "a", count: 198)))
        #expect(MemoryStore.omittedFromContext(c) == 2)
    }

    @Test func whatFitsIsSentAsBefore() {
        var c = MemoryStore.Contents()
        c.preferences = [entry("I use Arc"), entry("I prefer French")]
        c.tasks = [entry("Open Notes"), entry("Read mail")]
        #expect(MemoryStore.context(c) == "Stated preferences: I use Arc | I prefer French\nRecent tasks (newest first): Open Notes | Read mail")
        #expect(MemoryStore.omittedFromContext(c) == 0)
    }

    /// An empty text would tell the brain that Memory was turned off.
    @Test func anEntryTooLongToSendDoesNotLookLikeMemoryTurnedOff() {
        var c = MemoryStore.Contents()
        c.tasks = [entry(String(repeating: "e\u{301}\u{302}\u{303}\u{304}\u{305}\u{306}\u{307}\u{308}", count: 200))]
        #expect(!MemoryStore.context(c).isEmpty)
        #expect(!MemoryStore.context(c).contains("e\u{301}"))
    }
}
