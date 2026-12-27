import AppKit
import SwiftUI
import Testing
@testable import OpenPAApp
@testable import OpenPAClient
@testable import OpenPACore

/// What the app says about work that did not happen, is over, or changed
/// outside it. Nothing here opens a brain, a microphone or a screen.
@MainActor
@Suite(.serialized) struct StatusWordsTests {
    func state() throws -> AppState {
        let suite = "io.github.ashokram-si.openpa.status-words.\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        store.removePersistentDomain(forName: suite)
        let s = AppState(store: store)
        s.autoStartBrain = false
        s.keyIsSaved = { _ in false }
        s.readPermissions = { .init(screenRecording: false, accessibility: false, microphone: .denied) }
        s.recordReadiness = { _ in }
        return s
    }

    /// freefall 1889 (adapted from Freefall PR 1894).
    @Test func aDryRunStepIsNeverToldAsDone() {
        #expect(Step.words(for: "click 1 2", dryRun: true) == "Would click")
        #expect(Step.words(for: "type \"hi\"", dryRun: true) == "Would type \"hi\"")
        #expect(Step.words(for: "open \"Notes\"", dryRun: true) == "Would open Notes")
        #expect(Step.words(for: "done \"I clicked it\"", dryRun: true) == "Dry run, nothing was done. I clicked it")
        #expect(Step.words(for: "wait 500", dryRun: true) == "Waited 500 ms")  // this did happen
        #expect(Step.words(for: "click 1 2") == "Clicked")
        let kept = Step(id: "c", line: "type \"hi\"", text: Step.words(for: "type \"hi\"", dryRun: true), status: .done,
                        via: "dry-run").persisted
        #expect(kept.text == "Would type 2 chars")
    }

    /// freefall 3308: the mode of the session that did it, not today's choice.
    @Test func historyKeepsTheModeTheTaskRanIn() throws {
        let s = try state()
        var config = SessionConfig()
        config.mode = .dryRun
        s.session = ClientSession(config: config)
        s.brainSession = "one"
        s.forcedMode = .background
        s.taskUpdated(TaskUpdated(taskID: "1", state: "active", title: "x"))
        #expect(s.tasks.first?.mode == InputMode.dryRun.rawValue)
        s.session = nil
    }

    /// freefall 3279: one installer for the window, not one for each visit.
    @Test func theVoicePageUsesTheWindowsDownloads() throws {
        let s = try state(), models = SpeechModels()
        #expect(SpeechRecognitionSection(state: s, models: models).models === models)
    }

    /// freefall 3441.
    @Test func thePrivacyPageReadsThePermissionsAgainWhenYouComeBack() async throws {
        _ = NSApplication.shared
        let s = try state()
        var reads = 0
        s.readPermissions = { reads += 1; return .init(screenRecording: false, accessibility: false, microphone: .denied) }
        let host = NSHostingView(rootView: Form { PermissionsSection(state: s) }.frame(width: 480, height: 400))
        host.frame = CGRect(x: 0, y: 0, width: 480, height: 400)
        host.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(50))
        let before = reads
        #expect(before > 0)
        NotificationCenter.default.post(name: NSApplication.didBecomeActiveNotification, object: NSApp)
        for _ in 0..<50 where reads == before {
            host.layoutSubtreeIfNeeded()
            try await Task.sleep(for: .milliseconds(20))
        }
        #expect(reads > before)
    }

    /// freefall 3117.
    @Test func stopEndsAPracticeRunThatStillWaits() throws {
        let s = try state()
        s.demo = .running
        s.forcedMode = .dryRun
        s.pendingText = ["scroll down"]
        s.stop()
        #expect(s.demo == .failed("Stopped before it started.") && s.forcedMode == nil && s.pendingText.isEmpty)
    }

    /// freefall 3381.
    @Test func aReportTakesOnlyTheEndOfALog() throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("tail-\(UUID().uuidString).log")
        defer { try? FileManager.default.removeItem(at: url) }
        try Data("old old end".utf8).write(to: url)
        #expect(AppState.tail(of: url, maxBytes: 3) == Data("end".utf8))
        #expect(AppState.tail(of: url, maxBytes: 100) == Data("old old end".utf8))
        #expect(AppState.tail(of: url.appendingPathExtension("none"), maxBytes: 3) == nil)
    }
}
