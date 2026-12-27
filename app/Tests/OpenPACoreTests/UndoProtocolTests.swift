import Foundation
import Testing
@testable import OpenPACore

/// The undo messages: what goes out reads back the same, and nothing that
/// does not fit docs/architecture.md is accepted.
@Suite struct UndoProtocolTests {
    func json<T: Encodable>(_ v: T) throws -> [String: Any] {
        try #require(JSONSerialization.jsonObject(with: JSONEncoder().encode(v)) as? [String: Any])
    }
    func read<T: Decodable>(_ t: T.Type, _ s: String) throws -> T { try JSONDecoder().decode(t, from: Data(s.utf8)) }
    func roundTrip<T: Codable & Equatable>(_ v: T) throws { #expect(try JSONDecoder().decode(T.self, from: JSONEncoder().encode(v)) == v) }

    static let target = UndoTarget(app: "TextEdit", bundle: "com.apple.TextEdit", pid: 41, started: 1_700_000_000.25, window: "Note",
                                   role: "AXTextArea", label: "Body", identifier: "text", path: "0.1")
    static let targetJSON = """
    {"app":"TextEdit","bundle":"com.apple.TextEdit","pid":41,"started":1700000000.25,"window":"Note","role":"AXTextArea","label":"Body","identifier":"text","path":"0.1"}
    """

    @Test func theAppSaysItCanUndo() { #expect(OpenPA.capabilities.contains("undo")) }

    @Test func everyMessageReadsBackTheSame() throws {
        let cmd = try read(WireCommand.self, #"{"cmd_id":"c1","line":"type \"hi\"","journal_id":"j1"}"#)
        #expect(cmd.journal_id == "j1")
        try roundTrip(UndoPrepare(id: "j1", cmd: cmd))
        try roundTrip(UndoPrepared(id: "j1", restorable: true, before: "old", target: Self.target, facts: UndoFacts(role: "AXTextArea")))
        try roundTrip(UndoPrepared(id: "j1", restorable: false, reason: "password"))
        try roundTrip(UndoOutcome(id: "j1", after: true, outcome: "done"))
        try roundTrip(CommandResult(cmdID: "c1", ok: true, at: 1, undo: UndoOutcome(id: "j1", after: "new", outcome: "done")))
        try roundTrip(UndoRestore(id: "j1", target: Self.target, kind: "text", expect: "new", value: "old"))
        try roundTrip(UndoRestored(id: "j1", outcome: "conflict", now: "mine"))
        try roundTrip(UndoRequest(scope: "last"))
        try roundTrip(UndoRequest(scope: "task", task: "t1"))
        let lines = [ReceiptLine(text: "Typed in Body", state: "done", canUndo: true), ReceiptLine(text: "Sent mail", state: "done", canUndo: false, approved: true)]
        let receipt = Receipt(task: "t1", request: "write", outcome: "done", provider: "gemini", local: false, sent: ["screenshots": 2],
                              started: 1, lines: lines)
        try roundTrip(ReceiptShow(receipt))
        #expect(receipt.can_undo == 1)
        try roundTrip(UndoReport(task: "t1", undone: 1, stopped: false, rows: [
            UndoReportRow(action: "a", kind: "text", outcome: "conflict", ours: "new", now: "mine")]))
        try roundTrip(UndoRecover([receipt]))
        try roundTrip(UndoTaskRef("t1"))
        try roundTrip(ConfirmReply(confirmID: "k", approved: true, by: "key"))
    }

    @Test func nothingIsSentAsNull() throws {
        let p = try json(UndoPrepared(id: "j", restorable: false, reason: "password"))
        #expect(Set(p.keys) == ["id", "restorable", "reason", "before", "target", "facts"])
        #expect(p["before"] is NSNull && p["target"] is NSNull)
        #expect(try json(UndoOutcome(id: "j", outcome: "unknown"))["after"] is NSNull)
        #expect(try json(UndoRequest(scope: "last"))["task"] is NSNull)
    }

    @Test func aNumberedCheckboxStaysTrueOrFalse() throws {
        #expect(try read(UndoOutcome.self, #"{"id":"j","after":true,"outcome":"done"}"#).after == .bool(true))
    }

    @Test(arguments: [
        #"{"id":"j","target":T,"kind":"text","expect":"a","value":"b","extra":1}"#,
        #"{"id":"j","target":T,"kind":"file","expect":"a","value":"b"}"#,
        #"{"id":"","target":T,"kind":"text","expect":"a","value":"b"}"#,
        #"{"id":"j","target":T,"kind":"text","expect":"a"}"#,
        #"{"id":"j","target":T,"kind":"text","expect":"a","value":null}"#,
        #"{"id":"j","target":T,"kind":"text","expect":true,"value":"b"}"#,
        #"{"id":"j","target":T,"kind":"toggle","expect":1,"value":0}"#,
        #"{"id":"j","target":T,"kind":"app","expect":"on","value":false}"#,
        #"{"id":"j","target":{"app":"TextEdit"},"kind":"text","expect":"a","value":"b"}"#,
        #"{"id":7,"target":T,"kind":"text","expect":"a","value":"b"}"#,
    ])
    func aRestoreThatDoesNotFitIsRefused(_ text: String) {
        #expect(throws: DecodingError.self) { try read(UndoRestore.self, text.replacingOccurrences(of: "T,", with: Self.targetJSON + ",")) }
    }

    @Test func theSameRestoreInOrderIsRead() throws {
        let r = try read(UndoRestore.self, #"{"id":"j","target":T,"kind":"text","expect":"a","value":"b"}"#.replacingOccurrences(of: "T,", with: Self.targetJSON + ","))
        #expect(r.target == Self.target && r.value == "b")
    }

    @Test func otherMessagesAreStrictToo() {
        #expect(throws: DecodingError.self) { try read(UndoPrepare.self, #"{"id":"j"}"#) }
        #expect(throws: DecodingError.self) { try read(UndoReport.self, #"{"task":"t","undone":"1","stopped":false,"rows":[]}"#) }
        #expect(throws: DecodingError.self) { try read(UndoReport.self, #"{"task":"t","undone":1,"stopped":false,"rows":[{"action":"a","kind":"text","outcome":"maybe"}]}"#) }
        #expect(throws: DecodingError.self) { try read(ReceiptShow.self, #"{"receipt":{"task":"t"}}"#) }
        #expect(throws: DecodingError.self) { try read(UndoRequest.self, #"{"scope":"all"}"#) }
        #expect(throws: DecodingError.self) { try read(UndoRecover.self, #"{"tasks":[{"name":"t"}]}"#) }
    }

    @Test func aSpokenYesNeedsAnActionTheBrainCalledUndoable() throws {
        func ask(_ c: String?) throws -> ConfirmRequest {
            try read(ConfirmRequest.self, #"{"confirm_id":"k","summary":"s","countdown_s":10\#(c.map { ",\"action_class\":\"\($0)\"" } ?? "")}"#)
        }
        #expect(try ask("undoable").acceptsVoice && ask("unknown").acceptsVoice)
        #expect(try !ask("not_undoable").acceptsVoice && ask("not_undoable").cantBeUndone)
        #expect(try !ask("later_word").acceptsVoice && ask("later_word").cantBeUndone)
        #expect(try !ask(nil).acceptsVoice && !ask(nil).cantBeUndone)
    }
}
