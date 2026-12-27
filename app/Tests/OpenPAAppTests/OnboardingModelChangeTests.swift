import Foundation
import OpenPAClient
import OpenPACore
import Testing
@testable import OpenPAApp

/// What a changed key or voice setting does to the running brain.

@Test func aChangeRestartsTheAppsBrainReconnectsAnOtherOneAndOnFirstRunDoesNothing() {
    #expect(BrainLaunch.settingsChange(brainRunning: true, sessionOpen: true) == .restart)
    #expect(BrainLaunch.settingsChange(brainRunning: true, sessionOpen: false) == .restart)
    #expect(BrainLaunch.settingsChange(brainRunning: false, sessionOpen: true) == .reconnect)
    #expect(BrainLaunch.settingsChange(brainRunning: false, sessionOpen: false) == .nothing)
}

@MainActor
@Test func spokenRepliesStayOffEvenForSomeoneWhoTurnedThemOn() {
    let suite = "io.github.ashokram-si.openpa.voice-default-tests"
    guard let store = UserDefaults(suiteName: suite) else { return }
    store.removePersistentDomain(forName: suite)
    defer { store.removePersistentDomain(forName: suite) }
    store.set("OpenAI", forKey: "provider")  // an install from before, never touched voice
    #expect(!AppState(store: store).voiceOn)
    store.set(true, forKey: "voiceOn")  // turned on in an earlier version: this one does not speak back
    let state = AppState(store: store)
    #expect(!OpenPA.voiceOutput && !state.voiceOn)
    #expect(state.sessionConfig(at: URL(string: "ws://127.0.0.1:8765/v1/session")!).speech == nil, "no speech settings reach the session")
}

/// Live replies in text: its model's voice is never asked for, whatever was saved.
@MainActor
@Test func liveNeverAsksForItsVoice() {
    let suite = "io.github.ashokram-si.openpa.live-voice-default-tests"
    guard let store = UserDefaults(suiteName: suite) else { return }
    store.removePersistentDomain(forName: suite)
    defer { store.removePersistentDomain(forName: suite) }
    #expect(!AppState(store: store).liveVoice)
    store.set(true, forKey: "voiceOn")
    let on = AppState(store: store)
    #expect(!on.liveVoice)
    on.voiceOn = true  // set directly, as an old Settings binding would
    #expect(!on.liveVoice)
    #expect(!on.sessionConfig(at: URL(string: "ws://127.0.0.1:8765/v1/session")!).speakLive)
}

/// Tests run in parallel: each passes its own store, and the global
/// `AppState.store` is neither read nor written by that state.
@MainActor
@Test func anInjectedStoreIsTheOnlyOneTheStateReadsAndWrites() {
    let suite = "io.github.ashokram-si.openpa.injected-store-tests"
    guard let store = UserDefaults(suiteName: suite) else { return }
    store.removePersistentDomain(forName: suite)
    defer { store.removePersistentDomain(forName: suite) }
    let marker = "injected-\(UUID().uuidString)"
    store.set(marker, forKey: "brainURL")
    let state = AppState(store: store)
    #expect(state.brainURL == marker)
    state.liveProvider = marker
    #expect(store.string(forKey: "liveProvider") == marker)
    #expect(AppState.store.string(forKey: "liveProvider") != marker)
}
