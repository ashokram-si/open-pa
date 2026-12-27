import Foundation
import Testing
@testable import OpenPAApp
@testable import OpenPAClient
@testable import OpenPACore

/// X, 16 Dec: OpenDive "works out of the box". Open PA asked for an agent, a
/// consent, three permissions and a voice model before a new user saw it do
/// anything. The agent page now offers "scroll down" as a dry run first: an
/// instant command (no model call) on a brain the app starts with no
/// keys, in a session that captures nothing. It is the one
/// session allowed before the disclosure, because nothing can leave the Mac.

@MainActor
private func firstRunState() -> (AppState, () -> [[String]]) {
    let s = onboardingState()
    s.consent = Disclosure.Consent()  // a first run: nothing accepted yet
    s.autoStartBrain = true
    s.brainURL = "ws://127.0.0.1:8765/v1/session"
    var keys: [[String]] = []  // the Keychain accounts of each start
    s.ensureBrain = { [unowned s] _, _ in keys.append(s.brainAccounts) }  // never answers: no real brain
    return (s, { keys })
}

@Test func firstLookIsOfferedOnlyWhenTheAppStartsItsOwnLocalBrainAndNothingIsOpen() {
    #expect(OnboardingFlow.firstLookAllowed(autoStartBrain: true, brainURL: "ws://127.0.0.1:8765/v1/session", sessionOpen: false))
    #expect(OnboardingFlow.firstLookAllowed(autoStartBrain: true, brainURL: "ws://localhost:8765/v1/session", sessionOpen: false))
    #expect(!OnboardingFlow.firstLookAllowed(autoStartBrain: false, brainURL: "ws://127.0.0.1:8765/v1/session", sessionOpen: false),
            "a brain the user runs could have any model")
    #expect(!OnboardingFlow.firstLookAllowed(autoStartBrain: true, brainURL: "wss://brain.example.com/v1/session", sessionOpen: false),
            "never a remote brain")
    #expect(!OnboardingFlow.firstLookAllowed(autoStartBrain: true, brainURL: "ws://127.0.0.1:8765/v1/session", sessionOpen: true))
}

@MainActor @Test func firstLookStartsTheBrainWithNoKeyBeforeTheDisclosure() {
    let (s, starts) = firstRunState()
    var disclosures = 0
    s.showDisclosure = { disclosures += 1 }
    #expect(!s.disclosureAccepted)
    #expect(s.firstLookAvailable)
    s.runFirstLook()
    #expect(disclosures == 0, "the first look does not ask for consent: it sends nothing")
    #expect(!s.needsDisclosure)
    #expect(starts() == [[]], "one brain, with no key")
    #expect(s.brainAccounts.isEmpty, "no Keychain key is read for it")
    #expect(s.effectiveMode == .dryRun)
    #expect(s.pendingText.map(\.text) == ["scroll down"])
    #expect(s.firstLookState == .running)
}

@MainActor @Test func everyOtherConnectBeforeTheDisclosureStillWaitsForIt() {
    let (s, starts) = firstRunState()
    var disclosures = 0
    s.showDisclosure = { disclosures += 1 }
    s.connect()
    #expect(disclosures == 1)
    #expect(s.needsDisclosure)
    #expect(starts().isEmpty)
}

@MainActor @Test func theFirstLookSessionCapturesNothing() {
    var base = SessionConfig()
    base.captureEnabled = true
    base.inputTap = true
    base.flyToTargets = true
    base.speakLive = true
    base.speechKey = { "not-a-key" }
    let look = AppState.withoutCapture(base, drawOnScreen: true)
    #expect(!look.captureEnabled)
    #expect(look.blankFrames, "plain gray frames: no screen and no Screen Recording permission")
    #expect(!look.inputTap, "no Input Monitoring")
    #expect(!look.speakLive)
    #expect(look.speech == nil)
    #expect(look.speechKey() == nil)
    #expect(look.flyToTargets, "the companion may show where it would scroll")
    #expect(!AppState.withoutCapture(base, drawOnScreen: false).flyToTargets, "the self-test draws nothing")
}

@MainActor @Test func aFinishedFirstLookSaysHowLongItTookAndLeavesNoSession() {
    let (s, _) = firstRunState()
    var now: TimeInterval = 100
    s.audioClock = { now }
    s.runFirstLook()
    s.session = ClientSession(config: SessionConfig())  // as if the brain answered
    now = 100.084
    s.demoProgress(TaskUpdated(taskID: "1", state: "active", title: "scroll down"))
    #expect(s.firstLookState == .running)
    s.demoProgress(TaskUpdated(taskID: "1", state: "done", title: "scroll down"))
    #expect(s.firstLookState == .done(planned: 0, said: ""))
    #expect(s.firstLookMS == 84)
    #expect(!s.firstLook)
    #expect(s.session == nil)
    #expect(s.forcedMode == nil)
    #expect(s.demo == .idle, "the practice page's own dry run is untouched")
    #expect(s.brainAccounts == ["OPENAI_API_KEY"], "the next start gives the brain the allowed AI's key")
}

@MainActor @Test func aFailedFirstLookSaysWhyAndEnds() {
    let s = onboardingState()
    s.consent = Disclosure.Consent()
    s.autoStartBrain = true
    s.brainURL = "ws://127.0.0.1:8765/v1/session"
    s.ensureBrain = { _, done in done(.failed(BrainLaunch.notInstalledMessage)) }
    s.runFirstLook()
    #expect(s.firstLookState == .failed(BrainLaunch.notInstalledMessage))
    #expect(!s.firstLook)
    #expect(s.pendingText.isEmpty)
    #expect(s.forcedMode == nil)
}

@MainActor @Test func theAgentPageOffersItAndSaysNothingLeavesTheMac() async {
    let (s, _) = firstRunState()
    let entries = await spoken(.agent, s)
    let look = entries.first { $0.control && $0.label == "See it work first: try scroll down" }
    #expect(look?.hint?.contains("no AI, no key and no permission") == true)
    #expect(look?.hint?.contains("nothing leaves this Mac") == true)
    s.autoStartBrain = false
    let without = await spoken(.agent, s)
    #expect(!without.contains { $0.label.hasPrefix("See it work first") }, "not offered when it cannot start its own brain")
}

/// Review of e425cd6c: allowing an AI after the first look, before the
/// consent page, must neither connect nor ask for the disclosure: "I
/// understand" would then start a capturing session before the permissions page.
@MainActor @Test func allowingAnAIAfterTheFirstLookNeitherConnectsNorAsksForTheDisclosure() {
    let (s, starts) = firstRunState()
    s.keyIsSaved = { _ in true }
    var stops = 0, disclosures = 0
    s.brainIsRunning = { true }
    s.stopOwnBrain = { done in stops += 1; done() }
    s.showDisclosure = { disclosures += 1 }
    s.runFirstLook()
    s.session = ClientSession(config: SessionConfig())
    s.demoProgress(TaskUpdated(taskID: "1", state: "done", title: "scroll down"))
    #expect(stops >= 1, "the brain without keys stops when the first look ends before the consent")
    s.ai.received(Shots.aiList())
    #expect(!s.needsDisclosure && disclosures == 0 && s.session == nil)
    #expect(starts() == [[]], "no brain start before the consent, or the AI settings page asks")
}

@MainActor @Test func stopAndAModeChangeEndTheFirstLook() {
    let (s, _) = firstRunState()
    s.stopOwnBrain = { $0() }
    s.runFirstLook()
    s.stop()
    #expect(!s.firstLook)
    #expect(s.forcedMode == nil)
    #expect(s.firstLookState == .failed("Stopped before it finished."))

    s.runFirstLook()
    #expect(s.firstLook)
    s.session = ClientSession(config: SessionConfig())
    s.mode = s.mode == .guide ? .background : .guide
    #expect(!s.firstLook)
    #expect(s.session == nil)
    #expect(s.firstLookState == .failed("Stopped: the mode changed."))
}

@MainActor @Test func noFirstLookWithAUserRunBrain() {
    let (s, starts) = firstRunState()
    s.autoStartBrain = false
    #expect(!s.firstLookAvailable)
    s.runFirstLook()
    #expect(!s.firstLook)
    #expect(starts().isEmpty)
    #expect(s.firstLookState == .idle)
}
