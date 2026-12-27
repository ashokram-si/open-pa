import Foundation
import Testing
@testable import OpenPAApp
@testable import OpenPAClient
@testable import OpenPACore

/// The first page: Open PA tidies a sample folder of its own and undoes it
/// (`demo.start`), before an AI, a consent, a key or a permission. It is the
/// one session allowed before the disclosure, because nothing can leave the
/// Mac: a brain the app starts with no keys, in a session that captures
/// nothing.

@MainActor
private func firstRunState() -> (AppState, () -> [[String]]) {
    let s = onboardingState()
    s.consent = Disclosure.Consent()  // a first run: nothing accepted yet
    s.autoStartBrain = true
    s.brainURL = "ws://127.0.0.1:8765/v1/session"
    var keys: [[String]] = []  // the Keychain accounts of each start
    s.ensureBrain = { [unowned s] _, _ in keys.append(s.brainAccounts) }  // never answers: no real brain
    s.stopOwnBrain = { $0() }
    s.later = { _, _ in }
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
    #expect(s.pendingText.isEmpty, "no request: the demo is not a task for an AI")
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
    #expect(look.flyToTargets, "the companion may show where it would act")
    #expect(!AppState.withoutCapture(base, drawOnScreen: false).flyToTargets, "the self-test draws nothing")
}

/// What the brain sends, in its order (server/undoing.py demo()).
@MainActor private func brainDemo(_ s: AppState, stopped: Bool = false) {
    let task = "demo-1"
    s.firstLookSaid("Here is a sample folder with 12 mixed files.")
    s.firstLookSaid("Moved 12 files. Now I undo everything.")
    s.receipts.received(UndoReport(task: task, undone: stopped ? 11 : 12, stopped: stopped, rows: []))
    s.receipts.received(OnboardingRender.sampleReceipt(task))
    s.firstLookSaid(stopped ? "Not everything went back." : "Undid 12 changes. Every file is back exactly as it was.")
}

@MainActor @Test func aFinishedDemoShowsEveryStepAtAReadablePaceAndLeavesNoSession() {
    let (s, _) = firstRunState()
    var waits: [(Double, () -> Void)] = []
    s.later = { waits.append(($0, $1)) }
    s.runFirstLook()
    #expect(waits.map(\.0) == [AppState.firstLookPatience])
    s.session = ClientSession(config: SessionConfig())  // as if the brain answered
    s.receipts.connected(undo: true)
    s.receipts.startDemo()
    brainDemo(s)
    // The work is over: no session is left, while the page still reads it out.
    #expect(!s.firstLook && s.session == nil && s.forcedMode == nil)
    #expect(s.firstLookState == .running && s.firstLookLines.count == 1)
    for n in 1...3 {
        #expect(s.firstLookLines.count == n)
        #expect(waits.last?.0 == AppState.firstLookPace)
        waits.removeLast().1()
    }
    #expect(s.firstLookLines.count == 3)
    #expect(s.firstLookState == .done(planned: 12, said: "Undid 12 changes. Every file is back exactly as it was."))
    waits[0].1()  // the time limit comes later: nothing to end
    #expect(s.firstLookState == .done(planned: 12, said: "Undid 12 changes. Every file is back exactly as it was."))
    #expect(s.demo == .idle, "the practice page's own dry run is untouched")
    #expect(s.brainAccounts == ["OPENAI_API_KEY"], "the next start gives the brain the allowed AI's key")
}

@MainActor @Test func aDemoThatDidNotPutEverythingBackSaysSo() {
    let (s, _) = firstRunState()
    var waits: [() -> Void] = []
    s.later = { wait, run in if wait == AppState.firstLookPace { waits.append(run) } }
    s.runFirstLook()
    brainDemo(s, stopped: true)
    while !waits.isEmpty { waits.removeFirst()() }
    #expect(s.firstLookState == .failed("Not everything went back."))
}

@MainActor @Test func aDemoWithNoAnswerEndsInPlainWords() {
    let (s, _) = firstRunState()
    var end: (() -> Void)?
    s.later = { end = $1 }
    s.runFirstLook()
    end?()
    #expect(!s.firstLook && s.firstLookState == .failed("The demo took too long. You can go on without it."))
    #expect(s.firstLookAvailable, "it can be tried again")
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

@MainActor @Test func theFirstPageOffersTheDemoWithOneButton() async {
    let (s, _) = firstRunState()
    let entries = await spoken(.demo, s)
    let go = entries.first { $0.control && $0.label == "Tidy and undo" }
    #expect(go?.hint?.contains("No AI, no key, no permission") == true)
    #expect(entries.contains { $0.control && $0.label == "Skip" })
    #expect(!entries.contains { $0.label.lowercased().contains("scroll down") })
    s.autoStartBrain = false
    let without = await spoken(.demo, s)
    #expect(!without.contains { $0.label == "Tidy and undo" } && without.contains { $0.control && $0.label == "Continue" })
    let agent = await spoken(.agent, s)
    #expect(!agent.contains { $0.label.lowercased().contains("scroll down") })
}

/// Review of e425cd6c: allowing an AI after the first look, before the
/// consent page, must neither connect nor ask for the disclosure: "I
/// understand" would then start a capturing session before the permissions page.
@MainActor @Test func allowingAnAIAfterTheFirstLookNeitherConnectsNorAsksForTheDisclosure() {
    let (s, starts) = firstRunState()
    s.keyIsSaved = { _ in true }
    s.ai.received(Shots.aiList(accepted: [], keys: []))
    var stops = 0, disclosures = 0
    s.brainIsRunning = { true }
    s.stopOwnBrain = { done in stops += 1; done() }
    s.showDisclosure = { disclosures += 1 }
    s.runFirstLook()
    s.session = ClientSession(config: SessionConfig())
    brainDemo(s)
    #expect(stops == 0 && s.ai.wanted, "the AI page is next: the brain stays, with no key")
    s.ai.received(Shots.aiList())
    #expect(!s.needsDisclosure && disclosures == 0 && s.session == nil)
    #expect(starts() == [[]], "no brain start before the consent, or the AI settings page asks")
}

@MainActor @Test func stopAndAModeChangeEndTheFirstLook() {
    let (s, _) = firstRunState()
    var stops = 0
    s.brainIsRunning = { true }
    s.stopOwnBrain = { stops += 1; $0() }
    s.runFirstLook()
    s.stop()
    #expect(stops == 1, "the brain without keys stops before the consent")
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

/// Plane OPA-ai-27: the brain's answer closed the first look, because no
/// consent was given yet. It goes on, only with the brain this app started,
/// and says so when that brain has no demo.
@MainActor @Test func theBrainsAnswerStartsTheDemoWithoutAConsent() throws {
    func answer(token: String?, undo: Bool) throws -> (AppState, Int, Int) {
        let (s, _) = firstRunState()
        var disclosures = 0, demos = 0
        s.showDisclosure = { disclosures += 1 }
        s.runFirstLook()
        var cfg = SessionConfig()
        cfg.ownerToken = token
        let session = ClientSession(config: cfg)
        s.wire(session)
        s.receipts.sendDemo = { demos += 1 }
        s.session = session
        let json = #"{"session":"s1","provider":"\#(AIList.spec)","decider":"local","undo":\#(undo)}"#
        session.events.connected(try JSONDecoder().decode(SessionCreated.self, from: Data(json.utf8)))
        return (s, demos, disclosures)
    }
    let good = try answer(token: "t", undo: true)
    #expect(good.0.firstLookState == .running)
    #expect(good.0.firstLook && good.1 == 1 && good.2 == 0)
    let old = try answer(token: "t", undo: false)
    #expect(old.1 == 0 && old.0.firstLookState == .failed("This version of Open PA has no demo. You can go on."))
    let foreign = try answer(token: nil, undo: true)
    #expect(foreign.1 == 0 && foreign.2 == 1, "any other brain still waits for the consent")
}
