import AppKit
import Foundation
@testable import OpenPAClient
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
            lines: lines ?? [line("Typed 6 characters into Title in Notes"), line("Pressed Send in Mail", undo: false, yes: true),
                             line("Set Wrap lines in TextEdit")])
}

private final class Calls {
    var undo: [String?] = []
    var keep: [String] = []
    var again: [String] = []
    var demo = 0, stop = 0, shown = 0, hidden = 0
    var said: [String] = []
    var late: [() -> Void] = []
}

private func model(undo: Bool = true) -> (ReceiptModel, Calls) {
    let m = ReceiptModel(), c = Calls()
    m.sendUndo = { c.undo.append($0) }
    m.sendKeep = { c.keep.append($0) }
    m.sendAgain = { c.again.append($0) }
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

private let mixed = UndoReport(task: "t1", undone: 1, stopped: true, rows: [
    UndoReportRow(action: "e", kind: "ui.press", outcome: "undone"),
    UndoReportRow(action: "d", kind: "ui.type", outcome: "conflict", reason: "Title changed since.", ours: "Invoice March", now: "Invoice April, final"),
    UndoReportRow(action: "c", kind: "ui.type", outcome: "conflict", reason: "A newer change to the same thing was kept, so this was kept too."),
    UndoReportRow(action: "b", kind: "ui.type", outcome: "conflict", reason: "A newer change to the same thing was kept, so this was kept too."),
    UndoReportRow(action: "a", kind: "ui.press", outcome: "unknown", reason: "We can't tell if this happened."),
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
        #expect(ReceiptModel.ai(here) == "Ollama, on this computer" && ReceiptModel.sent(here) == "Nothing was sent to an AI service")
        #expect(ReceiptModel.ai(receipt(provider: "no AI", local: true)) == "No AI used")
        #expect(ReceiptModel.ai(receipt(provider: "none, fixed rules", local: true)) == "No AI used")
        #expect(ReceiptModel.sent(receipt(sent: nil)) == "Not counted, the task was cut off")
        #expect(ReceiptModel.sent(receipt(sent: [:])) == "Nothing")
    }

    @Test func theCostIsWhatTheServiceSaidOrThatItSaidNothing() {
        func say(_ usd: Double, _ reported: Int, _ plan: Int, _ unknown: Int) -> String? {
            ReceiptModel.cost(Receipt(task: "t", request: "r", outcome: "finished", provider: "x", local: false, sent: ["requests": 1], started: 1,
                                      lines: [], cost: ReceiptCost(usd: usd, reported: reported, plan: plan, unknown: unknown)))
        }
        #expect(say(0.0012, 2, 0, 0) == "$0.0012, reported by the AI service")
        #expect(say(0, 2, 0, 0) == "Free, reported by the AI service")
        #expect(say(0, 0, 0, 3) == "Not reported by the AI service")
        #expect(say(0.5, 1, 0, 2) == "$0.50, reported by the AI service; not reported for 2 requests")
        #expect(say(0, 0, 1, 0) == "1 request counted toward your plan")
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
        #expect(ReceiptModel.headline(conflict) == "1 change undone. 1 left as it is.")
        #expect(ReceiptModel.kept(conflict) == [.init(why: "Title changed since.", ours: "Invoice March", now: "Invoice April, final")])
        let box = UndoReport(task: "t", undone: 0, stopped: true, rows: [UndoReportRow(action: "a", kind: "ui.press", outcome: "conflict", ours: true, now: false)])
        #expect(ReceiptModel.kept(box) == [.init(why: "It changed since.", ours: "On", now: "Off")])
        let app = UndoReport(task: "t", undone: 0, stopped: true, rows: [UndoReportRow(action: "a", kind: "ui.open", outcome: "conflict", ours: true, now: "")])
        #expect(ReceiptModel.kept(app)[0].ours == "Open" && ReceiptModel.kept(app)[0].now == "(empty)")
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
        #expect(say(0, stopped: true, ["conflict"]) == "Nothing was undone. 1 left as it is.")
        #expect(say(3, ["undone", "undone", "undone"]) == "3 changes undone.")
        // "Undo everything" goes on past what it must leave.
        #expect(say(2, stopped: true, ["undone", "conflict", "conflict", "undone"]) == "2 changes undone. 2 left as they are.")
        #expect(say(1, stopped: true, ["not_possible", "unknown", "conflict", "undone"])
            == "1 change undone. 1 left as it is. 1 not sure. 1 can't be undone.")
        #expect(say(0, ["not_possible", "not_possible"]) == "None of this can be undone.")
        #expect(say(0, stopped: true, ["not_possible"]) == "The last change can't be undone.")  // "Undo last"
        #expect(say(9, stopped: true, []) == "9 changes undone. Not everything went back.")  // the demo lists no rows
    }

    @Test func everythingThatWasKeptSaysWhy() {
        let too = "A newer change to the same thing was kept, so this was kept too."
        #expect(ReceiptModel.kept(mixed) == [
            .init(why: "Title changed since.", ours: "Invoice March", now: "Invoice April, final"),
            .init(why: too, times: 2),
            .init(why: "We can't tell if this happened."),
        ])
    }

    @Test func undoLastIsOffWhenTheNewestChangeIsFinal() {
        let (m, c) = model()
        m.received(receipt("t", [line("a"), line("Pressed Send in Mail", undo: false), line("b", "not done"), line("c", "undone")]))
        #expect(ReceiptModel.lastBlocked(m.receipt!) == "The last change can't be undone.")
        #expect(m.canUndo && !m.canUndoLast)
        m.undoLast()
        #expect(c.undo.isEmpty)
        m.undoEverything()
        #expect(c.undo == ["t"])
        #expect(ReceiptModel.lastBlocked(receipt("t", [line("a"), line("b", "unclear")])) == "We can't tell if the last change happened.")
        #expect(ReceiptModel.lastBlocked(receipt("t", [line("a", undo: false), line("b")])) == nil)
        #expect(ReceiptModel.lastBlocked(receipt("t", [line("a", undo: false)])) == nil)  // no buttons at all
    }

    @Test func aPartlyUndoneCutOffTaskShowsWhatIsLeft() {
        let (m, _) = model()
        m.received(interrupted: [receipt("a", [line("x"), line("y")])])
        m.undoInterrupted()
        m.received(UndoReport(task: "a", undone: 1, stopped: true, rows: conflict.rows))
        m.received(receipt("a", [line("x"), line("y", "undone")]))
        #expect(m.interrupted.first?.lines.last?.state == "undone")
    }

    @Test func theStampComesWhenNothingIsLeftToUndo() {
        #expect(!ReceiptModel.isStamped(receipt()))
        #expect(!ReceiptModel.isStamped(receipt("t", [line("a"), line("b", "undone")])))
        #expect(ReceiptModel.isStamped(receipt("t", [line("a", "not done"), line("b", "undone")])))
        #expect(!ReceiptModel.isStamped(receipt("t", [line("a", undo: false), line("b", "undone")])))
        #expect(!ReceiptModel.isStamped(receipt("t", [line("a", "unclear"), line("b", "undone")])))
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

    @Test func aCutOffTaskStartsAgainOnlyByAClickAndOnce() {
        let (m, c) = model()
        var a = receipt("a", [line("x"), line("Typed 3 characters into Title in Notes", "unclear")])
        m.received(interrupted: [a])
        m.startAgain()  // the brain didn't offer it
        #expect(!m.canStartAgain && c.again.isEmpty && ReceiptModel.mayHaveHappened(a) == nil)
        a.again = true
        m.received(interrupted: [a, receipt("b")])
        #expect(m.canStartAgain && c.again.isEmpty)  // never by itself
        #expect(ReceiptModel.mayHaveHappened(a) == "Please check first: we can't tell if this happened: Typed 3 characters into Title in Notes. If you start again, Open PA asks before every change.")
        m.startAgain()
        m.startAgain()
        m.undoInterrupted()
        m.keepInterrupted()
        #expect(c.again == ["a"] && c.undo.isEmpty && c.keep.isEmpty && c.hidden == 1)
        m.received(interrupted: [receipt("b")])
        #expect(m.interrupted.map(\.task) == ["b"] && !m.canStartAgain)
        m.received(interrupted: [])
        #expect(m.interrupted.isEmpty && c.hidden == 2)
    }

    @Test func aStartThatIsRefusedOrNeverAnsweredKeepsTheQuestion() {
        let (m, c) = model()
        var a = receipt("a")
        a.again = true
        m.received(interrupted: [a])
        m.startAgain()
        m.failed("This task ran in Notes. Bring Notes to the front, then choose Start again.")
        #expect(m.canStartAgain && m.problem?.contains("Notes") == true)
        m.startAgain()
        c.late[0]()  // the first one's clock is over
        #expect(!m.canStartAgain && m.problem == nil)
        c.late[1]()
        #expect(m.canStartAgain && m.problem?.hasPrefix("No answer came back.") == true)
        m.startAgain()
        m.disconnected()
        #expect(m.interrupted.isEmpty && !m.canStartAgain)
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

    @Test func theCommandBoxOffersTheDemoUnlessAReceiptIsStillNeeded() {
        let (m, _) = model()
        #expect(m.offersDemo)
        m.received(receipt("a", [line("Moved a.pdf to Documents", "undone")]))
        #expect(m.offersDemo, "also below a receipt that is done with")
        m.received(receipt())
        #expect(m.receipt!.can_undo > 0 && !m.offersDemo)
        m.received(interrupted: [receipt("b")])
        #expect(!m.offersDemo)
        m.disconnected()
        #expect(!m.offersDemo)
    }

    @Test func somethingThatIsGoneShowsOnlyWhatOpenPAWrote() {
        let r = UndoReport(task: "t", undone: 0, stopped: true, rows: [
            UndoReportRow(action: "a", kind: "ui.type", outcome: "conflict", reason: "Title isn't there any more.", ours: "Hi")])
        #expect(ReceiptModel.kept(r) == [.init(why: "Title isn't there any more.", ours: "Hi", now: nil)])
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
        #expect(menu(m).prefix(2).map(\.isEnabled) == [false, true])  // nothing to undo: no undo items
        m.received(receipt("t0", [line("a"), line("Pressed Send in Mail", undo: false)]))
        #expect(menu(m).prefix(2).map(\.isEnabled) == [false, true] && menu(m)[0].title == "Undo last (The last change can't be undone.)")
        m.received(receipt("t2", [line("a")]))
        #expect(menu(m)[0].title == "Undo last")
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
    @MainActor @Test(arguments: Words.languages.map(\.code)) func everyCardDraws(_ language: String) throws {
        try Words.$testing.withValue(WordsFiles.table(language)) { try drawCards(language) }
    }

    @MainActor private func drawCards(_ language: String) throws {
        var cards: [(String, AnyView)] = []
        func add(_ name: String, _ prepare: (ReceiptModel) -> Void) {
            let (m, _) = model()
            prepare(m)
            cards.append((name, AnyView(ReceiptStack(model: m, close: {}))))
        }
        add("receipt") { $0.received(receipt()) }
        add("receipt-last-final") { $0.received(receipt("t", [line("Typed 6 characters into Title in Notes"), line("Pressed Send in Mail", undo: false, yes: true)])) }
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
        add("receipt-kept") { m in
            m.received(receipt("t1", (1...5).map { line("Typed \($0) characters into Title in Notes", $0 == 5 ? "undone" : "done") }))
            m.undoEverything()
            m.received(mixed)
        }
        add("receipt-final") {
            $0.received(receipt("t", [line("Set Wrap lines in TextEdit", undo: false), line("Pressed Send in Mail", undo: false)]))
        }
        cards.append(("receipt-long-open", AnyView(ReceiptLines(lines: (1...15).map { line("Renamed Photo \($0).jpg to Porto \($0).jpg") }, open: true)
            .padding(16).frame(width: 332).paperSheet())))
        add("receipt-problem") { $0.received(receipt()); $0.undoLast(); $0.stop() }
        add("interrupted") { $0.received(interrupted: [receipt(outcome: "interrupted"), receipt("b")]) }
        add("interrupted-again") { m in
            var r = receipt("a", [line("Set Wrap lines in TextEdit"), line("Typed 3 characters into Title in Notes", "unclear")], outcome: "interrupted")
            r.again = true
            m.received(interrupted: [r, receipt("b")])
        }
        add("demo-running") { $0.startDemo() }
        let asks: [(String, BuddyModel.ConfirmAsk, String?)] = [
            ("confirm-final", .init(action: "Press \"Send\"", target: "Send in Mail", content: "Hi Ana, the invoice is attached. See you on Monday.",
                                    cantBeUndone: true, acceptsVoice: false), nil),
            ("confirm-voice", .init(action: "Press \"Send\"", target: "Send in Mail", cantBeUndone: true, acceptsVoice: false),
             BuddyModel.voiceNote),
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
                #expect(host.frame.width < 460 && host.frame.height > 80 && host.frame.height < 700, "\(language) \(name) \(host.frame.size)")
                let rep = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
                host.cacheDisplay(in: host.bounds, to: rep)
                let png = try #require(rep.representation(using: .png, properties: [:]))
                if let out { try png.write(to: out.appendingPathComponent("\(name)-\(language.isEmpty ? "" : language + "-")\(dark ? "dark" : "light").png")) }
            }
        }
    }
}

/// OPA-oth-12: the save panel says what the file holds, and gets a plain name.
@MainActor
@Test func aReceiptIsSavedWithAWarningAboutWhatItHolds() {
    let m = ReceiptModel()
    var asked: [String] = []
    m.save = { _, warning in asked.append(warning) }
    var r = receipt()
    m.received(r)
    m.saveAsFile()
    #expect(!m.canSave && asked.isEmpty)  // an older brain sends no text
    r.file = ReceiptFile(name: "Open PA receipt 2026-12-27 18.30.txt", text: "x", holds: ["text", "files"])
    m.received(r)
    m.saveAsFile()
    #expect(asked == ["The file will hold your own words and names of your files. Anyone who gets it can read them."])
    #expect(ReceiptModel.holds(ReceiptFile(name: "", text: "", holds: [])).contains("nothing you wrote"))
    #expect(ReceiptModel.fileName(r.file!) == "Open PA receipt 2026-12-27 18.30.txt")
    for bad in ["../../x.txt", "Open PA receipt /x.txt", "a.command", ""] {
        #expect(ReceiptModel.fileName(ReceiptFile(name: bad, text: "", holds: [])) == "Open PA receipt.txt")
    }
}
