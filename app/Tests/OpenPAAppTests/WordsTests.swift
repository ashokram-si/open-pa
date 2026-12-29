import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp
@testable import OpenPAClient

enum WordsFiles {
    static let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    static func table(_ code: String) -> Words.Table { Words.load(code, from: [root.appendingPathComponent("clients/app/locales")]) }
}

/// The question box, the receipt and undo in the picked language (OPA-mac-15).
@Suite struct WordsTests {
    private func line(_ state: String, undo: Bool = false) -> ReceiptLine { ReceiptLine(text: "Typed Hi", state: state, canUndo: undo, approved: false) }

    /// Every key the app asks for is in every language, with the same blanks.
    @Test func everyKeyIsInEveryLanguage() throws {
        let sources = WordsFiles.root.appendingPathComponent("app/Sources")
        var keys = Set<String>()
        for case let f as URL in try #require(FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil)) where f.pathExtension == "swift" {
            for m in try String(contentsOf: f, encoding: .utf8).matches(of: #/Words\.say\("([a-z_.]+)"/#) { keys.insert(String(m.1)) }
        }
        #expect(keys.count > 70)
        for l in Words.languages.dropFirst() {
            let t = WordsFiles.table(l.code)
            #expect(t.code == l.code)
            #expect(keys.filter { t.texts[$0] == nil } == [], "\(l.code)")
        }
    }

    @Test func englishIsTheFallback() {
        let broken = Words.Table(code: "hi", texts: ["a": "", "b": "x {gone}", "c": "{n} of {n}"])
        Words.$testing.withValue(broken) {
            #expect(Words.say("approve.final", "This can't be undone") == "This can't be undone")  // no key
            #expect(Words.say("a", "A") == "A")
            #expect(Words.say("b", "B") == "B")  // a blank nobody filled
            #expect(Words.say("c", "C", ["n": "2"]) == "2 of 2")
        }
        #expect(Words.load("fr", from: []) == .english)
        #expect(Words.load("hi", from: [URL(fileURLWithPath: "/nonexistent")]) == .english)
        #expect(Words.load("../../../etc/x", from: [WordsFiles.root]) == .english)
    }

    @Test func aBlankInTheUsersOwnWordsStays() {
        Words.$testing.withValue(WordsFiles.table("hi")) {
            #expect(Words.say("undo.again.maybe.more", "", ["what": "Typed {n}", "n": "3"]).contains("Typed {n}"))
        }
    }

    /// The demo and the question about a spoken undo (OPA-oth-2).
    @Test(arguments: ["en", "nl", "hi", "ta"]) func theDemoAndTheUndoQuestionFollowTheLanguage(_ code: String) throws {
        let said = try JSONDecoder().decode(SayEvent.self, from: Data(#"{"text":"Undid 19 changes.","say":{"key":"demo.undone","with":{"n":"19"}}}"#.utf8))
        let asked = try JSONDecoder().decode(ConfirmRequest.self, from: Data(#"""
        {"confirm_id":"1","cmd_id":null,"summary":"Undo this? Created the folder Music","countdown_s":60,"action_class":"undoable",
         "parts":[{"text":"Undo this","say":{"key":"ask.undo.one","with":{}}},{"text":"Created the folder Music","say":{"key":"step.mkdir","with":{"name":"Music"}}}]}
        """#.utf8))
        let t = WordsFiles.table(code)
        try Words.$testing.withValue(t) {
            let line = Words.said(said.text, said.say), ask = try #require(BuddyModel.ConfirmAsk(asked)).action
            if code == "en" {
                #expect(line == "Undid 19 changes." && ask == asked.summary)
            } else {
                #expect(line == t.texts["demo.undone"]!.replacingOccurrences(of: "{n}", with: "19"))
                #expect(ask.contains(t.texts["ask.undo.one"]!) && ask.contains("Music") && !ask.contains("Created"))
            }
        }
    }

    @Test(arguments: ["nl", "hi", "ta"]) func whatCannotBeUndoneIsSaidSo(_ code: String) throws {
        let t = WordsFiles.table(code)
        try Words.$testing.withValue(t) {
            let final = BuddyModel.ConfirmAsk(action: "Press Send", cantBeUndone: true, acceptsVoice: false)
            let other = BuddyModel.ConfirmAsk(action: "Press Send", cantBeUndone: false, acceptsVoice: false)
            #expect(ConfirmCard.title(final) == t.texts["approve.final"])
            #expect(ConfirmCard.title(other) == t.texts["approve.ok"])
            #expect(BuddyModel.voiceNote == t.texts["approve.no_voice"])  // not kept from an earlier language
            #expect(ConfirmCard.spoken(final, seconds: 9).contains("Press Send"))
            let marks = [line("done", undo: true), line("done"), line("undone"), line("not done"), line("unclear")].map { ReceiptModel.words(ReceiptModel.mark($0)) }
            #expect(marks == ["done", "fixed", "undone", "not_done", "unclear"].map { t.texts["receipt.mark." + $0] })
            #expect(Set(marks).count == 5)
            #expect(!marks.joined().contains("undone"))
            let hint = ReceiptModel.hint(keys: "⌃⇧⌘Z")
            #expect(hint.contains(ReceiptModel.clearPhrase) && hint.contains("⌃⇧⌘Z"))
            for m in [0.0, 1, 5, 60, 180, 6000] { #expect(!ReceiptModel.age(0, now: m * 60).contains("ago")) }
            let keys = try #require(t.texts["undo.ask.keys"])
            #expect(keys.contains("Return") && !keys.contains("Enter"))
        }
    }

    /// OPA-oth-19: what the brain says, in the picked language.
    @Test func stepsReasonsAndQuestionsAreTranslated() throws {
        let json = #"""
        {"confirm_id": "1", "cmd_id": null, "summary": "s", "countdown_s": 60, "action_class": "not_undoable",
         "action": "press #12 (button \"Send\"). this can't be undone. New words", "target": "Send in Mail", "content": "",
         "parts": [{"text": "press #12 (button \"Send\")"}, {"text": "this can't be undone", "say": {"key": "ask.cant", "with": {}}},
                   {"text": "New words", "say": {"key": "ask.from_a_newer_brain", "with": {}}}]}
        """#
        let ask = try JSONDecoder().decode(ConfirmRequest.self, from: Data(json.utf8))
        #expect(ask.shownAction == ask.action)  // English: exactly what the brain wrote
        var typed = ReceiptLine(text: "Typed 6 characters into {app} in Notes", state: "done", canUndo: true)
        typed.say = Said(key: "step.type.many.in", with: ["n": "6", "where": "{app}", "app": "Notes"])
        for code in ["nl", "hi", "ta"] {
            let t = WordsFiles.table(code)
            try Words.$testing.withValue(t) {
                let shown = try #require(ask.shownAction)
                #expect(shown == #"press #12 (button "Send"). \#(t.texts["ask.cant"]!). New words"#)
                #expect(BuddyModel.ConfirmAsk(ask)?.action == shown)
                #expect(typed.shown.contains("{app}") && typed.shown.contains("Notes") && !typed.shown.contains("Typed"))
                var broken = typed
                broken.say?.with["n"] = nil
                #expect(broken.shown == broken.text)
                let row = UndoReportRow(action: "a", kind: "ui.type", outcome: "conflict", reason: "Title changed since.")
                var known = row
                known.say = Said(key: "why.changed", with: ["name": "Title"])
                let why = ReceiptModel.kept(UndoReport(task: "t", undone: 0, stopped: true, rows: [row, known])).map(\.why)
                #expect(why[0] == "Title changed since." && why[1] != why[0] && why[1].contains("Title"))
            }
        }
    }

    /// The overview page gets the picked language, and only a code of ours.
    @Test func theOverviewSpeaksItToo() {
        Words.$testing.withValue(WordsFiles.table("ta")) {
            #expect(OverviewWindow.call(#"{"days": []}"#) == #"window.openpa.show({"days": []}, 'ta')"#)
        }
    }
}
