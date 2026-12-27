import Foundation
import OpenPAClient
import OpenPACore
import Testing
@testable import OpenPAApp

/// freefall 3436: the talk shortcut while connecting opened a second
/// connection and the microphone. The words are kept until the brain is there.
@MainActor @Suite(.serialized) struct TalkSessionTests {
    private final class Mic: MicrophoneStreaming {
        var onChunk: ((Data) -> Void)?
        var onLevel: ((Double) -> Void)?
        var deviceID: UInt32?
        var starts = 0, stops = 0
        func start() throws { starts += 1 }
        func stop() { stops += 1 }
    }

    private func state(_ mic: Mic) -> AppState {
        let suite = "io.github.ashokram-si.openpa.talk-session-tests"
        KeychainStore.service = suite
        let store = UserDefaults(suiteName: suite)!
        store.removePersistentDomain(forName: suite)
        let s = AppState(store: store, mic: mic)
        s.keyIsSaved = { _ in false }
        s.chatgptSignIn = .chatgpt
        s.agentAccounts = [.codex: .signedIn, .claude: .missing, .antigravity: .missing]
        s.speechModel = ""
        s.provider = "OpenAI"
        s.model = "gpt-6-luna"
        s.captureMode = .screen
        s.voiceOn = true
        s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: true)))
        s.startAudioWatch = { _ in { } }
        s.readPermissions = { .init(screenRecording: true, accessibility: true, microphone: .allowed) }
        s.recordReadiness = { _ in }
        s.ensureBrain = { _, _ in }  // never starts a brain here
        return s
    }

    @Test func talkWhileConnectingRecordsAndConnectsOnce() {
        let mic = Mic()
        let s = state(mic)
        let opening = ClientSession(config: SessionConfig())
        s.session = opening
        s.status = .connecting
        s.startListening()
        s.startListening()  // a repeated key event
        #expect(mic.starts == 1 && s.listening)  // kept until the brain is there
        #expect(s.session === opening && s.status == .connecting)  // not connected twice
    }

    @Test func aRecordingGoesOnWhenItsSessionDrops() {
        let mic = Mic()
        let s = state(mic)
        s.session = ClientSession(config: SessionConfig())
        s.status = .connected
        s.startListening()
        #expect(s.listening && mic.starts == 1)
        s.session = nil
        #expect(s.listening && mic.starts == 1 && mic.stops == 0)
        s.stopListening()
        s.stopListening()
        #expect(!s.listening && mic.stops == 1)
    }

    /// 1297: a refused step said "Clicked" in the history, and nothing of why.
    @Test func aStepThatDidNotWorkKeepsItsReason() throws {
        let s = state(Mic())
        s.persistsHistory = false
        s.brainSession = "s"
        TaskBook.update(TaskUpdated(taskID: "1", state: "active", title: "open Display"), session: "s", mode: "background", in: &s.tasks)
        let click = WireCommand(cmdID: "c1", line: "click 10 10", mode: "background")
        s.commandDone(click, ExecOutcome(ok: false, error: Executor.clickNoEffect, via: "pid-events"))
        s.commandDone(WireCommand(cmdID: "c2", line: "click 20 20", mode: "background"), ExecOutcome(ok: true, via: "ax-press"))
        let steps = try #require(s.tasks.first?.steps)
        #expect(steps.map(\.error) == [Executor.clickNoEffect, nil])
        let read = try JSONDecoder().decode([Step].self, from: JSONEncoder().encode(steps))
        #expect(read == steps)
    }

    /// 3116: an open Settings pane kept saying that nothing was remembered.
    @Test func rememberingATaskTellsTheOpenSettings() {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("fftalk-\(UUID().uuidString)")
        let s = AppState(store: UserDefaults(suiteName: "io.github.ashokram-si.openpa.talk-session-tests")!,
                         memory: MemoryStore(directory: dir), mic: Mic())
        var told = 0
        let watch = s.objectWillChange.sink { told += 1 }
        s.remember(task: "open notes")
        #expect(told > 0 && s.memory.contents.tasks.count == 1)
        watch.cancel()
    }
}
