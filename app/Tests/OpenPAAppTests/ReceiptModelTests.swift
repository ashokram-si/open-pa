import AppKit
import Foundation
import OpenPAClient
import OpenPACore
import SwiftUI
import Testing
@testable import OpenPAApp

private func line(_ text: String, _ state: String = "done", undo: Bool = true, yes: Bool = false) -> ReceiptLine {
    ReceiptLine(text: text, state: state, canUndo: undo && state == "done", approved: yes)
}

private func receipt(_ task: String = "t1", _ lines: [ReceiptLine]? = nil, provider: String = "Gemini", local: Bool = false,
                     sent: [String: Int]? = ["screenshots": 2, "requests": 1], outcome: String = "finished", ask: String = "Put the invoice in the right folder") -> Receipt {
    Receipt(task: task, request: ask, outcome: outcome, provider: provider, local: local, sent: sent, started: 1_790_000_000,
            lines: lines ?? [line("Typed 6 characters into Title in Notes"), line("Set Wrap lines in TextEdit"),
                             line("Pressed Send in Mail", undo: false, yes: true)])
}

private final class Calls {
    var undo: [String?] = []
    var keep: [String] = []
    var demo = 0, stop = 0, shown = 0, hidden = 0
    var said: [String] = []
    var late: [() -> Void] = []
}

private func model(undo: Bool = true) -> (ReceiptModel, Calls) {
    let m = ReceiptModel(), c = Calls()
    m.sendUndo = { c.undo.append($0) }
    m.sendKeep = { c.keep.append($0) }
    m.sendDemo = { c.demo += 1 }
    m.sendStop = { c.stop += 1 }
    m.show = { c.shown += 1 }
    m.hide = { c.hidden += 1 }
    m.announce = { c.said.append($0) }
    m.after = { _, run in c.late.append(run) }
    m.connected(undo: undo)
    return (m, c)
}

private let conflict = UndoReport(task: "t1", undone: 1, stopped: true, rows: [
    UndoReportRow(action: "b", kind: "ui.press", outcome: "undone"),
    UndoReportRow(action: "a", kind: "ui.type", outcome: "conflict", reason: "Title changed since.", ours: "Invoice March", now: "Invoice April, final"),
])

@Suite struct ReceiptModelTests {
    @Test func theLinesSayWhatHappenedInPlainWords() {
        let states = [line("a"), line("a", "undone"), line("a", undo: false), line("a", "not done"), line("a", "unclear")]
        #expect(states.map { ReceiptModel.words(ReceiptModel.mark($0)) } == ["Done", "Undone", "Can't be undone", "Not done", "Not sure. Please check."])
        #expect(ReceiptModel.spoken(line("Pressed Send in Mail", undo: false, yes: true)) == "Pressed Send in Mail. Can't be undone. You said yes to this")
    }

    @Test func theReceiptNamesTheAIAndWhatWasSent() {
        let r = receipt()
        #expect(ReceiptModel.ai(r) == "Gemini" && ReceiptModel.sent(r) == "1 request, 2 screenshots")
        let here = receipt(provider: "Ollama", local: true, sent: ["screenshots": 4])
        #expect(ReceiptModel.ai(here) == "Ollama, on this computer" && ReceiptModel.sent(here) == "Nothing left this computer")
        #expect(ReceiptModel.ai(receipt(provider: "no AI", local: true)) == "No AI used")
        #expect(ReceiptModel.sent(receipt(sent: nil)) == "Not counted, the task was cut off")
        #expect(ReceiptModel.sent(receipt(sent: [:])) == "Nothing")
    }

    @Test func undoLastAndUndoEverythingAskOnce() {
        let (m, c) = model()
        m.undoLast()
        #expect(c.undo.isEmpty)  // no receipt yet
        m.received(receipt())
        #expect(c.shown == 1 && m.canUndo && c.said[0].hasPrefix("Receipt. 3 changes. 2 can be undone."))
        m.undoLast()
        m.undoLast()
        m.undoEverything()
        #expect(c.undo == [nil] && m.working == .last && !m.canUndo)
        m.received(UndoReport(task: "t1", undone: 1, stopped: false, rows: [UndoReportRow(action: "a", kind: "ui.press", outcome: "undone")]))
        #expect(m.working == nil && ReceiptModel.headline(m.report!) == "1 change undone.")
        // The new receipt for the same task keeps the result on the card.
        m.received(receipt("t1", [line("a"), line("b", "undone")]))
        #expect(m.report != nil && m.canUndo)
        m.undoEverything()
        #expect(c.undo == [nil, "t1"] && m.report == nil)
    }

    @Test func aConflictShowsBothVersions() {
        #expect(ReceiptModel.headline(conflict) == "1 change undone, one was not.")
        #expect(ReceiptModel.conflicts(conflict) == [.init(why: "Title changed since.", ours: "Invoice March", now: "Invoice April, final")])
        let box = UndoReport(task: "t", undone: 0, stopped: true, rows: [UndoReportRow(action: "a", kind: "ui.press", outcome: "conflict", ours: true, now: false)])
        #expect(ReceiptModel.conflicts(box) == [.init(why: "It changed since.", ours: "On", now: "Off")])
        let app = UndoReport(task: "t", undone: 0, stopped: true, rows: [UndoReportRow(action: "a", kind: "ui.open", outcome: "conflict", ours: true, now: "")])
        #expect(ReceiptModel.conflicts(app)[0].ours == "Open" && ReceiptModel.conflicts(app)[0].now == "(empty)")
    }

    @Test func everyEndOfAnUndoIsSaidPlainly() {
        func say(_ undone: Int, stopped: Bool = false, _ outcomes: [String]) -> String {
            ReceiptModel.headline(UndoReport(task: "t", undone: undone, stopped: stopped,
                                             rows: outcomes.map { UndoReportRow(action: "a", kind: "ui.press", outcome: $0) }))
        }
        #expect(say(0, []) == "There was nothing to undo.")
        #expect(say(2, ["undone", "undone", "not_possible"]) == "2 changes undone. 1 can't be undone.")
        #expect(say(0, ["not_possible"]) == "This can't be undone.")
        #expect(say(0, stopped: true, ["unknown"]) == "We can't tell if this was undone.")
        #expect(say(0, stopped: true, ["conflict"]) == "Not undone. It changed since.")
    }

    @Test func theStampComesWhenNothingIsLeftToUndo() {
        #expect(!ReceiptModel.isStamped(receipt()))
        #expect(!ReceiptModel.isStamped(receipt("t", [line("a"), line("b", "undone")])))
        #expect(ReceiptModel.isStamped(receipt("t", [line("a", undo: false), line("b", "undone")])))
        #expect(!ReceiptModel.isStamped(receipt("t", [line("a", undo: false)])))
    }

    @Test func aCutOffTaskIsUndoneOrKept() {
        let (m, c) = model()
        m.received(interrupted: [receipt("a"), receipt("b")])
        #expect(c.shown == 1 && c.said.last == "This task was cut off. Put the invoice in the right folder")
        m.taskStarted()
        #expect(c.hidden == 0)  // the question stays until it is answered
        m.keepInterrupted()
        #expect(c.keep == ["a"] && m.interrupted.map(\.task) == ["b"])
        m.undoInterrupted()
        #expect(c.undo == ["b"] && m.working == .everything(task: "b"))
        // A conflict keeps the question open; a clean undo closes it.
        m.received(UndoReport(task: "b", undone: 0, stopped: true, rows: conflict.rows))
        #expect(m.interrupted.count == 1)
        m.undoInterrupted()
        m.received(UndoReport(task: "b", undone: 2, stopped: false, rows: []))
        #expect(m.interrupted.isEmpty)
    }

    @Test func anUndoThatNeverAnswersEnds() {
        let (m, c) = model()
        m.received(receipt())
        m.undoLast()
        m.received(UndoReport(task: "t1", undone: 1, stopped: false, rows: []))
        m.undoLast()
        c.late[0]()  // the first one's clock is over
        #expect(m.working != nil)
        c.late[1]()
        #expect(m.working == nil && m.problem == "No answer came back. Check your apps to see what was undone.")
        m.undoLast()
        #expect(m.problem == nil)
        m.disconnected()
        #expect(m.working == nil && m.problem != nil && !m.canUndo && !m.canStartDemo)
    }

    @Test func anUndoTheBrainCantFinishSaysWhy() {
        let (m, _) = model()
        m.failed("Undo stopped: disk full")
        #expect(m.problem == nil)  // nothing was being undone from here
        m.received(receipt())
        m.undoLast()
        m.failed("Undo stopped: disk full")
        #expect(m.working == nil && m.problem == "Undo stopped: disk full")
    }

    @Test func stopStopsTheUndo() {
        let (m, c) = model()
        m.stop()
        m.received(receipt())
        m.undoEverything()
        m.stop()
        #expect(c.stop == 1 && m.working == nil && m.problem?.hasPrefix("Stopped.") == true)
    }

    @Test func theDemoRunsAndShowsItsReceipt() {
        let (m, c) = model()
        m.startDemo()
        m.startDemo()
        #expect(c.demo == 1 && m.working == .demo)
        // As the brain sends it: the report (its files are not listed), then the receipt.
        m.received(UndoReport(task: "demo", undone: 12, stopped: false, rows: []))
        m.received(receipt("demo", [line("Moved a.pdf to Documents", "undone")], provider: "none", local: true))
        #expect(m.working == nil && m.report.map(ReceiptModel.headline) == "12 changes undone.")
        #expect(m.receipt.map(ReceiptModel.ai) == "No AI used" && m.receipt.map(ReceiptModel.isStamped) == true)
    }

    @Test func somethingThatIsGoneShowsOnlyWhatOpenPAWrote() {
        let r = UndoReport(task: "t", undone: 0, stopped: true, rows: [
            UndoReportRow(action: "a", kind: "ui.type", outcome: "conflict", reason: "Title isn't there any more.", ours: "Hi")])
        #expect(ReceiptModel.conflicts(r) == [.init(why: "Title isn't there any more.", ours: "Hi", now: nil)])
    }

    @Test func aTaskThatChangedNothingShowsNoCard() {
        let (m, c) = model()
        m.received(receipt("t", []))
        #expect(m.receipt == nil && c.shown == 0)
        m.received(receipt())
        m.taskStarted()
        #expect(c.hidden == 1)
    }

    @Test func theMenuHasUndoOnlyWithABrainThatCan() {
        let sel = #selector(NSObject.description)
        func menu(_ m: ReceiptModel) -> [NSMenuItem] { UndoMenu.items(m, target: nil, showReceipt: sel, undoLast: sel, undoEverything: sel, demo: sel) }
        #expect(menu(model(undo: false).0).isEmpty)
        let (m, _) = model()
        #expect(menu(m).prefix(4).map(\.isEnabled) == [false, false, false, true])
        m.received(receipt())
        #expect(menu(m).prefix(4).map(\.title) == ["Undo last", "Undo everything", "Show receipt", "Try undo with sample files"])
        #expect(menu(m).prefix(4).map(\.isEnabled) == [true, true, true, true])
        m.undoLast()
        #expect(menu(m)[0].title == "Undoing the last change" && !menu(m)[1].isEnabled)
    }

    @Test func theCardStaysOnScreenAndHangsFromItsTop() {
        let v = CGRect(x: 0, y: 50, width: 1440, height: 820)
        #expect(ReceiptPanel.origin(size: CGSize(width: 364, height: 400), visible: v) == CGPoint(x: 1076, y: 470))
        #expect(ReceiptPanel.hung(CGRect(x: 1076, y: 470, width: 364, height: 500), top: 870, visible: v) == CGPoint(x: 1076, y: 370))
        #expect(ReceiptPanel.hung(CGRect(x: 1300, y: 470, width: 364, height: 900), top: 950, visible: v) == CGPoint(x: 1076, y: 50))
    }

    /// Every card, light and dark, drawn without a window or the screen. Set
    /// OPENPA_RENDER_DIR to keep the pictures.
    @MainActor @Test func everyCardDraws() throws {
        var cards: [(String, AnyView)] = []
        func add(_ name: String, _ prepare: (ReceiptModel) -> Void) {
            let (m, _) = model()
            prepare(m)
            cards.append((name, AnyView(ReceiptStack(model: m, close: {}))))
        }
        add("receipt") { $0.received(receipt()) }
        add("receipt-undoing") { $0.received(receipt()); $0.undoEverything() }
        add("receipt-undone") {
            $0.received(receipt("t", [line("Typed 6 characters into Title in Notes", "undone"), line("Set Wrap lines in TextEdit", "undone")]))
        }
        add("receipt-conflict") { m in
            m.received(receipt("t1", [line("Typed 13 characters into Title in Notes"), line("Set Wrap lines in TextEdit", "undone")]))
            m.undoEverything()
            m.received(conflict)
        }
        add("receipt-mixed") {
            $0.received(receipt("t", [line("Opened Notes"), line("Typed into Body in Notes", "unclear"), line("Pressed Save in Notes", "not done"),
                                      line("Moved Holiday photos from Portugal and Spain, summer.zip to Pictures of last year")],
                                provider: "Ollama", local: true, outcome: "stopped"))
        }
        add("receipt-long") { $0.received(receipt("t", (1...15).map { line("Renamed Photo \($0).jpg to Porto \($0).jpg") })) }
        add("receipt-problem") { $0.received(receipt()); $0.undoLast(); $0.stop() }
        add("interrupted") { $0.received(interrupted: [receipt(outcome: "interrupted"), receipt("b")]) }
        add("demo-running") { $0.startDemo() }
        let asks: [(String, BuddyModel.ConfirmAsk, String?)] = [
            ("confirm-final", .init(action: "Press \"Send\"", target: "Send in Mail", content: "Hi Ana, the invoice is attached. See you on Monday.",
                                    cantBeUndone: true, acceptsVoice: false), nil),
            ("confirm-voice", .init(action: "Press \"Send\"", target: "Send in Mail", cantBeUndone: true, acceptsVoice: false),
             "A spoken yes doesn't count here. Use the buttons."),
            ("confirm-long", .init(action: "Type into Message", target: "Message in Slack", content: String(repeating: "All of this is sent. ", count: 30),
                                   cantBeUndone: false, acceptsVoice: true), nil),
        ]
        for (name, ask, note) in asks {
            cards.append((name, AnyView(ConfirmCard(ask: ask, remaining: 9, note: note, onApprove: { _ in }, onCancel: { _ in }))))
        }
        let out = ProcessInfo.processInfo.environment["OPENPA_RENDER_DIR"].map { URL(fileURLWithPath: $0) }
        if let out { try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true) }
        for (name, card) in cards {
            for dark in [false, true] {
                let host = NSHostingView(rootView: card.padding(24).background(Color(nsColor: .windowBackgroundColor)))
                host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
                host.frame.size = host.fittingSize
                host.layoutSubtreeIfNeeded()
                if out != nil, name == "receipt-undone" { RunLoop.main.run(until: Date() + 0.8) }  // the stamp lands
                #expect(host.frame.width < 460 && host.frame.height > 80 && host.frame.height < 700, "\(name) \(host.frame.size)")
                let rep = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
                host.cacheDisplay(in: host.bounds, to: rep)
                let png = try #require(rep.representation(using: .png, properties: [:]))
                if let out { try png.write(to: out.appendingPathComponent("\(name)-\(dark ? "dark" : "light").png")) }
            }
        }
    }
}
