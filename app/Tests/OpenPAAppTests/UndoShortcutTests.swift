import AppKit
import OpenPACore
import SwiftUI
import Testing
@testable import OpenPAApp

/// The undo shortcut: it shows, a second and different key undoes.
@MainActor @Suite struct UndoShortcutTests {
    final class World {
        let m = ReceiptModel()
        var previews = 0, focused = 0, shown = 0, hidden = 0
        var undone: [String] = [], said: [String] = []
        var late: [() -> Void] = []
        var clock = 100.0
        init(undo: Bool = true) {
            m.sendPreview = { self.previews += 1 }
            m.sendAskedUndo = { self.undone.append($0) }
            m.sendUndo = { self.undone.append("plain \($0 ?? "last")") }
            m.focus = { self.focused += 1 }
            m.show = { self.shown += 1 }
            m.hide = { self.hidden += 1 }
            m.announce = { self.said.append($0) }
            m.after = { _, run in self.late.append(run) }
            m.now = { self.clock }
            m.connected(undo: undo)
        }
    }

    func receipt(_ task: String = "t1", undo: Int = 2, final: Int = 0, started: Double = 1_790_000_000) -> Receipt {
        let lines = (0..<undo).map { _ in ReceiptLine(text: "Typed 6 characters into Title in Notes", state: "done", canUndo: true, approved: false) }
            + (0..<final).map { _ in ReceiptLine(text: "Pressed Send in Mail", state: "done", canUndo: false, approved: true) }
        return Receipt(task: task, request: "Put the invoice in the right folder", outcome: "finished", provider: "Gemini", local: false,
                       sent: [:], started: started, lines: lines)
    }

    @Test func itShowsWhatWouldBeUndoneAndWaits() {
        let w = World()
        w.m.askUndo()
        #expect(w.previews == 1 && w.focused == 0, "nothing takes the keyboard before there is something to show")
        w.m.received(receipt())
        #expect(w.focused == 1 && w.undone.isEmpty && w.said.last!.contains("Undo this?"))
        w.clock += 1
        w.m.confirmAsked()
        w.m.confirmAsked()
        #expect(w.undone == ["t1"] && w.m.working == .everything(task: "t1"))
        #expect(w.hidden == 1 && w.shown == 1, "the keyboard goes back to the app in front")
    }

    @Test func pressingItAgainNeverUndoes() {
        let w = World()
        for _ in 0..<5 { w.m.askUndo() }
        w.m.received(receipt())
        for _ in 0..<20 { w.clock += 0.2; w.m.askUndo() }
        #expect(w.previews == 1 && w.undone.isEmpty && w.m.asking != nil)
    }

    @Test func aYesTooSoonDoesNotCount() {
        let w = World()
        w.m.askUndo()
        w.m.confirmAsked()  // before anything is shown
        w.m.received(receipt())
        w.clock += 0.5
        w.m.confirmAsked()
        #expect(w.undone.isEmpty && w.m.asking != nil)
        w.clock += 0.3
        w.m.confirmAsked()
        #expect(w.undone == ["t1"])
    }

    @Test func aYesIsOnlyForTheTaskThatWasShown() {
        let w = World()
        w.m.askUndo()
        w.m.received(receipt("t1"))
        w.clock += 1
        w.m.received(receipt("t2"))  // another task ended meanwhile
        w.m.confirmAsked()
        #expect(w.undone.isEmpty && w.m.asking == nil)
        w.m.askUndo()
        w.m.received(receipt("t2"))
        w.m.taskStarted()
        w.clock += 1
        w.m.confirmAsked()
        #expect(w.undone.isEmpty)
    }

    @Test func keysThatWereMeantForAnotherAppNeverUndo() {
        func key(_ c: UInt16, _ m: Set<Shortcut.Modifier> = [], again: Bool = false, tabbed: Bool = false) -> ReceiptModel.Key {
            ReceiptModel.key(c, modifiers: m, isRepeat: again, tabbed: tabbed)
        }
        #expect(key(36) == .undo && key(76) == .undo && key(53) == .close)
        #expect(key(36, again: true) == .nothing && key(36, [.cmd]) == .nothing && key(36, [.shift]) == .nothing)
        #expect(key(49) == .close, "a space is typing until Tab was used")
        #expect(key(48) == .pass && key(49, tabbed: true) == .pass && key(49, again: true, tabbed: true) == .nothing)
        #expect(key(0) == .close && key(6, [.shift]) == .close)
        #expect(key(6, [.control, .shift, .cmd]) == .nothing && key(6, [.cmd]) == .nothing)
        for c in UInt16(0)...127 where c != 36 && c != 76 { #expect(key(c) != .undo) }
    }

    @Test func theWindowReadsTheKeysAndLeavingItEndsTheQuestion() throws {
        let w = World()
        let panel = ReceiptPanel.make(w.m) {}
        func press(_ code: UInt16, repeated: Bool = false) throws {
            panel.sendEvent(try #require(NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [], timestamp: 0, windowNumber: 0,
                                                          context: nil, characters: "\r", charactersIgnoringModifiers: "\r", isARepeat: repeated, keyCode: code)))
        }
        w.m.askUndo()
        w.m.received(receipt())
        w.clock += 1
        try press(36, repeated: true)
        #expect(w.undone.isEmpty)
        try press(36)
        #expect(w.undone == ["t1"])
        w.m.received(UndoReport(task: "t1", undone: 2, stopped: false, rows: []))
        w.m.askUndo()
        w.m.received(receipt("t3"))
        w.clock += 1
        try press(0)  // a letter
        #expect(w.m.asking == nil)
        try press(36)
        #expect(w.undone == ["t1"])
        w.m.askUndo()
        w.m.received(receipt("t3"))
        panel.resignKey()
        #expect(w.m.asking == nil)
    }

    @Test func itSaysWhyThereIsNothingToShow() {
        let off = World(undo: false)
        off.m.askUndo()
        #expect(off.previews == 0 && off.focused == 1 && off.m.problem!.contains("not connected"))
        let none = World()
        none.m.askUndo()
        none.m.failed("There is nothing to undo.")
        #expect(none.m.problem == "There is nothing to undo." && none.m.asking == nil && none.focused == 1)
        let slow = World()
        slow.m.askUndo()
        slow.late.forEach { $0() }
        #expect(slow.m.asking == nil && slow.m.problem!.contains("Nothing was undone"))
        let final = World()
        final.m.askUndo()
        final.m.received(receipt(undo: 0, final: 1))
        final.clock += 1
        final.m.confirmAsked()
        #expect(final.undone.isEmpty && ReceiptModel.askTitle(final.m.receipt!) == "This can't be undone.")
    }

    @Test func aNoToTheOldChangeEndsTheWait() {
        let w = World()
        w.m.askUndo()
        w.m.received(receipt())
        w.clock += 1
        w.m.confirmAsked()
        w.m.failed("Nothing was undone.")
        #expect(w.m.working == nil && w.m.problem == "Nothing was undone.")
    }

    @Test func theCardSaysHowMuchHowOldAndWhatStays() {
        let r = receipt(undo: 2, final: 1)
        #expect(ReceiptModel.askButton(r) == "Undo 2 changes" && ReceiptModel.staying(r) == "1 change can't be undone and stays.")
        #expect(ReceiptModel.staying(receipt()) == nil)
        #expect([0, 59, 60, 7200, 200_000].map { ReceiptModel.age(1000, now: 1000 + $0) }
            == ["Just now", "Just now", "1 minute ago", "2 hours ago", "2 days ago"])
        #expect(ReceiptModel.hint(keys: "⌃⇧⌘Z") == "Later: say \u{201C}roll back the last task\u{201D} or press ⌃⇧⌘Z.")
        #expect(ReceiptModel.hint(keys: nil).hasSuffix("task\u{201D}."))
    }

    @Test func theQuestionFitsTheCard() {
        let w = World()
        w.m.keys = "⌃⇧⌘Z"
        let plain = NSHostingController(rootView: ReceiptStack(model: w.m)).sizeThatFits(in: CGSize(width: 400, height: 2000))
        w.m.askUndo()
        w.m.received(receipt(undo: 3, final: 2))
        let asked = NSHostingController(rootView: ReceiptStack(model: w.m)).sizeThatFits(in: CGSize(width: 400, height: 2000))
        #expect(asked.width == 332 && asked.height > plain.height && asked.height < 700, "\(asked)")
    }
}
