import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// freefall 3442: a task that ended on a question played the success look.
@Suite(.serialized) struct TaskQuestionTests {
    @MainActor private func look(after outcome: String?) -> BuddyState {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.captureEnabled = false
        let overlay = OverlayController()
        let s = ClientSession(config: cfg, overlay: overlay)
        overlay.model.set(state: .thinking)
        var data: [String: JSONValue] = ["task_id": .number(1), "state": .string("done"), "title": .string("Prepare a draft"),
                                         "notes": .array([.string("Which folder?")])]
        if let outcome { data["outcome"] = .string(outcome) }
        s.handle(Envelope(type: EventType.taskUpdated, ts: 0, data: .object(data)))
        return overlay.model.state
    }

    @MainActor @Test func aQuestionDoesNotLookLikeSuccess() {
        #expect(look(after: "needs_input") != .done)
        #expect(look(after: "completed") == .done)
        #expect(look(after: nil) == .done)  // an older brain
    }

    @MainActor @Test func theAppAsksForTheOutcome() {
        #expect(ClientSession(config: SessionConfig(), overlay: nil).capabilities.contains("task.outcome"))
    }
}
