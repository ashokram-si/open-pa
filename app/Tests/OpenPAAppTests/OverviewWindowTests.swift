import AppKit
import Combine
import Foundation
import Testing
import WebKit
@testable import OpenPAApp

@MainActor @Suite(.serialized) struct OverviewWindowTests {
    static let page = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("../../Resources/overview.html")
    static func numbers(made: Int, line: String = "Typed 4 characters") -> String {
        let days = (0..<30).map { #"{"start": \#(1_800_000_000 - (29 - $0) * 86400), "made": \#($0 == 29 ? made : 0), "undone": 0}"# }.joined(separator: ",")
        return #"{"now": 1800000000, "keep_days": 30, "days": [\#(days)], "hours": [\#(Array(repeating: "0", count: 24).joined(separator: ","))], "#
            + #""made": \#(made), "undone": 0, "can_undo": 0, "approved": 0, "tasks": 1, "local_tasks": 1, "sent": {}, "uncounted": 0, "cost": {"usd": 0, "reported": 0, "plan": 0, "unknown": 0}, "#
            + #""apps": [], "tape": [{"at": 1800000000, "text": "\#(line)", "state": "done", "can_undo": true}]}"#
    }

    func text(_ o: OverviewWindow, has words: String) async throws -> Bool {
        for _ in 0..<100 {
            let seen = try? await o.web?.evaluateJavaScript("[...document.querySelectorAll('.big .sr, ol, [role=alert]')].map((e) => '|' + e.textContent).join('')") as? String
            if seen?.contains(words) == true { return true }
            try await Task.sleep(for: .milliseconds(100))
        }
        return false
    }

    @Test func thePageShowsTheNumbersAndCountsAgainAfterAChange() async throws {
        let change = PassthroughSubject<Void, Never>()
        var made = 7, asked = 0
        let o = OverviewWindow(changes: change.eraseToAnyPublisher()) { asked += 1; $0(Self.numbers(made: made)) }
        o.make(Self.page)
        #expect(try await text(o, has: "Typed 4 characters"))
        #expect(try await text(o, has: "|7|"))
        // Words for a screen reader are not drawn next to the drawn ones.
        let hidden = try await o.web?.evaluateJavaScript("[...document.querySelectorAll('.sr')].every((e) => e.getBoundingClientRect().width <= 1)") as? Bool
        #expect(hidden == true)
        made = 8
        for _ in 0..<5 { change.send() }
        #expect(try await text(o, has: "|8|"))
        #expect(asked == 2)
        // Nothing can be fetched from it.
        let got = try await o.web?.callAsyncJavaScript(
            "try { await fetch('https://example.com'); return 'sent' } catch { return 'refused' }", contentWorld: .page) as? String
        #expect(got == "refused")
        o.window?.close()
        #expect(o.window == nil && o.web == nil)
    }

    @Test func aHistoryThatCanNotBeReadIsSaid() async throws {
        let o = OverviewWindow(changes: Empty().eraseToAnyPublisher()) { $0(#"{"error": "x"}"#) }
        o.make(Self.page)
        #expect(try await text(o, has: "could not be read"))
        o.window?.close()
    }

    @Test func onlyTheNumbersReachThePage() {
        #expect(OverviewWindow.call(nil) == "window.openpa.show(null)")
        #expect(OverviewWindow.call("alert(1)") == "window.openpa.show(null)")
        #expect(OverviewWindow.call(#"{"days": []}); alert(1); ({"#) == "window.openpa.show(null)")
        #expect(OverviewWindow.call(#"{"days": []}"#) == #"window.openpa.show({"days": []})"#)
    }
}
