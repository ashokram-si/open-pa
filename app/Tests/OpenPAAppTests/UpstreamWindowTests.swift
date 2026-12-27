import AppKit
import SwiftUI
import Testing
@testable import OpenPAApp

/// Freefall issues about the command box, Settings, History and setup. Laid
/// out off screen; no window is shown.
@MainActor @Suite struct UpstreamWindowTests {
    func state() throws -> AppState {
        _ = NSApplication.shared
        let suite = "io.github.ashokram-si.openpa.upstream-window-tests"
        let store = try #require(UserDefaults(suiteName: suite))
        store.removePersistentDomain(forName: suite)
        return AppState(store: store)
    }

    /// freefall 3270: only six lines of an answer could be read.
    @Test func theWholeAnswerCanBeRead() throws {
        let box = PopoverView(state: try state())
        func height(_ lines: Int) -> CGFloat {
            let text = (1...lines).map { "Line \($0)" }.joined(separator: "\n")
            return NSHostingController(rootView: box.answerCard(text).frame(width: 332))
                .sizeThatFits(in: CGSize(width: 332, height: 10_000)).height
        }
        #expect(height(20) > height(6) + 100)
    }

    /// freefall 3322: See all opened History with the search of last time.
    @Test func historyOpensWithoutTheOldSearch() throws {
        let s = try state()
        s.tasks = [TaskRecord(id: "1", title: "Read notes", state: "done", started: Date(), mode: "background")]
        s.historyQuery = "no such task"
        #expect(HistoryView(state: s).filtered.isEmpty)
        s.clearHistorySearch()
        #expect(HistoryView(state: s).filtered.count == 1)
        #expect(try source("main.swift").contains("openHistory: { [weak self] in self?.showHistory() }"))
    }

    /// freefall 3252: on a low screen the buttons at the bottom of setup were out of view.
    @Test func setupFitsALowScreen() {
        #expect(OnboardingView.height(visible: nil) == 700)
        #expect(OnboardingView.height(visible: 1000) == 700)
        #expect(OnboardingView.height(visible: 560) == 560)
    }

    /// freefall 3413: macOS tells an app about Screen Recording only after a restart.
    @Test func setupSaysScreenRecordingNeedsARestart() {
        #expect(OnboardingView.permissionsNote.contains("Screen Recording"))
        #expect(OnboardingView.permissionsNote.contains("opens again"))
    }

    /// freefall 3288 and 2100, read from the source: SwiftUI does not let a test press these.
    @Test func settingsOpensOnTheRightPageWithAReadableTitle() throws {
        #expect(try source("PopoverView.swift").contains(#"Button("Change") { openShortcuts() }"#))
        #expect(try source("main.swift").contains("state.settingsPane = .shortcuts"))
        #expect(try source("SettingsView.swift").contains(".padding(.horizontal, 20).padding(.top, 14).padding(.bottom, 8).background(.bar)"))
    }

    func source(_ file: String) throws -> String {
        let app = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        return try String(contentsOf: app.appendingPathComponent("Sources/OpenPAApp/" + file), encoding: .utf8)
    }
}
