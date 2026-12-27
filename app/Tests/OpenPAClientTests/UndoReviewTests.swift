import AppKit
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// Attacks on undo from the second review: another window with the same text,
/// and a selection the user makes between the look and the typing.
@Suite(.serialized) @MainActor struct UndoReviewTests {
    /// Two windows with one title and the same field, as two new mails have.
    func twins() -> (FakeMac, [FakeControl], UndoDesk<FakeControl>, (Int) -> Void) {
        let fields = [FakeControl("AXTextField", "Subject", value: ""), FakeControl("AXTextField", "Subject", value: "")]
        let mac = FakeMac([fields[0]], window: "New Message")
        let second = FakeControl("AXWindow", "New Message", [fields[1]])
        second.parent = mac.app
        mac.app.windows.append(second)
        mac.app.children.append(second)
        nonisolated(unsafe) var aim = 0
        let desk = UndoDesk(reader: mac.reader, prepareOn: .main, queue: .main) { _, _, _ in .field({ fields[aim] }) }
        desk.deadline = 5
        return (mac, fields, desk, { aim = $0 })
    }

    func type(_ desk: UndoDesk<FakeControl>, _ id: String, _ field: FakeControl, _ text: String) async -> (UndoPrepared, UndoOutcome) {
        let p: UndoPrepared = await withCheckedContinuation { c in
            desk.prepare(id: id, command: .type(text: text), element: nil, point: nil) { c.resume(returning: $0) }
        }
        field.value = .string((field.value?.string ?? "") + text)
        let o: UndoOutcome = await withCheckedContinuation { c in
            desk.after(id: id, command: .type(text: text), outcome: ExecOutcome(ok: true, via: "ax-insert", postedAt: 1), stopped: { false }) { c.resume(returning: $0) }
        }
        return (p, o)
    }

    func undo(_ desk: UndoDesk<FakeControl>, _ p: UndoPrepared, _ o: UndoOutcome) async -> UndoRestored {
        let r = UndoRestore(id: "r", target: p.target!, kind: "text", expect: o.after!, value: p.before!)
        return await withCheckedContinuation { c in desk.restore(r) { c.resume(returning: $0) } }
    }

    @Test func aTwinWindowIsNeverUndoneInstead() async throws {
        let (_, f, desk, aim) = twins()
        let one = await type(desk, "1", f[0], "Lunch")
        aim(1)
        let two = await type(desk, "2", f[1], "Lunch")
        try #require(one.0.target == two.0.target)
        // Nobody can tell which of the two is meant: neither is touched.
        let r = await undo(desk, one.0, one.1)
        #expect(r.outcome == "failed" && r.now == "Lunch")
        #expect(f[0].value == "Lunch" && f[1].value == "Lunch")
        // The user went on in one of them: still nobody knows which was meant.
        f[0].value = "Lunch on Friday"
        #expect(await undo(desk, one.0, one.1).outcome == "failed")
        #expect(f[1].value == "Lunch")
    }

    @Test func twinWindowsWithDifferentTextsAreEachUndone() async throws {
        let (_, f, desk, aim) = twins()
        let one = await type(desk, "1", f[0], "Lunch")
        aim(1)
        let two = await type(desk, "2", f[1], "Dinner")
        #expect(await undo(desk, one.0, one.1).outcome == "undone")
        #expect(f[0].value == "" && f[1].value == "Dinner")
        #expect(await undo(desk, two.0, two.1).outcome == "undone")
        #expect(f[1].value == "")
    }

    /// A mail window takes its subject as its title: the only window that still
    /// fits what was saved is then the other one.
    @Test func aRenamedWindowIsNotSwappedForItsTwin() async throws {
        let (mac, f, desk, _) = twins()
        let one = await type(desk, "1", f[0], "Lunch")
        mac.app.windows[0].info.title = "Lunch"
        f[1].value = "Lunch"  // the user's own
        #expect(await undo(desk, one.0, one.1).outcome == "gone")
        #expect(f[0].value == "Lunch" && f[1].value == "Lunch")
    }

    @Test func theSameStepDoneAgainIsUndoneAgain() async throws {
        let (_, f, desk, _) = twins()
        for id in ["1", "2"] {
            let step = await type(desk, id, f[0], "Lunch")
            #expect(await undo(desk, step.0, step.1).outcome == "undone")
            #expect(f[0].value == "")
        }
    }

    @Test func aSelectionMadeMeanwhileIsNotTypedOver() async throws {
        let d = try await UndoFormattedTextTests.Desk(UndoFormattedTextTests.letter(), caret: 6)
        defer { d.window.close() }
        let typing = Command.type(text: "new ")
        #expect(await d.prepare("1", typing).restorable)
        #expect(d.undo.changed(id: "1", command: typing, element: nil, point: nil) == nil)
        d.view.setSelectedRange(NSRange(location: 0, length: 10))  // bold words that could not come back
        #expect(d.undo.changed(id: "1", command: typing, element: nil, point: nil) != nil)
        d.view.setSelectedRange(NSRange(location: 2, length: 0))
        #expect(d.undo.changed(id: "1", command: typing, element: nil, point: nil) != nil)
    }
}
