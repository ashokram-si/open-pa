import Foundation
import Testing
@testable import OpenPAApp

/// Replay changes the mode, and a new mode closes the session with the tasks
/// that run in it (freefall 3244, adapted from Freefall PR 3246).
@MainActor
@Test func replayNeverStopsATaskThatRunsOrWaits() throws {
    let suite = "ai.openpa.history-replay-guard.\(UUID().uuidString)"
    let store = try #require(UserDefaults(suiteName: suite))
    defer { store.removePersistentDomain(forName: suite) }
    let state = AppState(store: store)
    state.mode = .background
    state.brainSession = "current"
    state.readPermissions = { .init(screenRecording: true, accessibility: true, microphone: .denied) }
    state.recordReadiness = { _ in }
    state.ensureBrain = { _, _ in Issue.record("Unexpected launch") }
    let history = HistoryView(state: state)
    let previous = TaskRecord(id: "old", title: "Read notes", state: "done", started: Date(), mode: "background")
    let stale = TaskRecord(id: "s", run: "current-old/1", title: "Other session", state: "active",
                           started: Date(), mode: "background")
    state.tasks = [previous, stale]
    #expect(history.replayNotice(for: previous) == nil)

    // A task starts just after the button was drawn as usable.
    for running in ["active", "queued"] {
        state.tasks.insert(TaskRecord(id: "n", run: "current/2", title: "New request", state: running,
                                      started: Date(), mode: "background"), at: 0)
        history.replay(previous)
        #expect(state.mode == .background && state.pendingText.isEmpty)
        state.mode = .background
        state.pendingText = []
        state.tasks.removeFirst()
    }

    state.status = .connecting
    history.replay(previous)
    #expect(state.mode == .background && state.pendingText.isEmpty)
    state.status = .off
    state.pendingText = [PendingText(text: "Already waiting")]
    history.replay(previous)
    #expect(state.mode == .background && state.pendingText == [PendingText(text: "Already waiting")])
    state.pendingText = []

    // The row was cleared or saved again under the button.
    state.tasks = []
    history.replay(previous)
    #expect(state.mode == .background && state.pendingText.isEmpty)
}
