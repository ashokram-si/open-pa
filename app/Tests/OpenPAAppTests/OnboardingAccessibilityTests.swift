import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI
import Testing
@testable import OpenPAApp

// MARK: - Contrast (WCAG 2.1 AA)

@Test func onboardingTextMeetsAAContrastInLightAndDark() {
    #expect(abs(Theme.contrast(0x000000, 0xFFFFFF) - 21) < 0.01)
    for p in OB.textPairs {
        let light = Theme.contrast(p.text.light, p.on.light)
        let dark = Theme.contrast(p.text.dark, p.on.dark)
        #expect(light >= 4.5, "\(p.name), light: \(light)")
        #expect(dark >= 4.5, "\(p.name), dark: \(dark)")
    }
}

@Test func heroTextAndControlsStandOut() {
    // The welcome's words sit on the sky; every stop of it passes AA.
    for stop in OB.skyLight { #expect(Theme.contrast(OB.heroInkHex.light, stop) >= 4.5) }
    for stop in OB.skyDark { #expect(Theme.contrast(OB.heroInkHex.dark, stop) >= 4.5) }
    // Buttons and selected borders against the page: 3:1 for non-text (WCAG 1.4.11).
    #expect(Theme.contrast(OB.actionHex.light, OB.surfaceHex.light) >= 3)
    #expect(Theme.contrast(OB.actionHex.dark, OB.surfaceHex.dark) >= 3)
    #expect(Theme.contrast(OB.okHex.light, OB.cardHex.light) >= 3)
    #expect(Theme.contrast(OB.okHex.dark, OB.cardHex.dark) >= 3)
}

// MARK: - VoiceOver labels on every screen
//
// SwiftUI builds its AppKit accessibility tree only for a connected
// accessibility client, so a test process sees an empty tree. Instead every
// onboarding control sets its label and hint through `obControl` (and every
// heading or status through `obLabel`), which records what it set while the
// real view body runs. Each screen is rendered once and the record checked.

@MainActor
func onboardingState(suite: String = "io.github.ashokram-si.openpa.onboarding-tests") -> AppState {
    KeychainStore.service = "io.github.ashokram-si.openpa.onboarding-tests"  // never the real keys
    let store = UserDefaults(suiteName: suite)!  // never the real settings
    store.removePersistentDomain(forName: suite)
    let s = AppState(store: store)
    s.keyIsSaved = { _ in false }
    s.chatgptSignIn = .chatgpt  // no `codex` process in tests
    s.speechModel = ""
    s.ai.received(Shots.aiList(accepted: ["openai"], keys: ["openai"], on: ["openai"]))
    s.ai.transport = { _ in }  // nothing is sent: no brain runs
    s.captureMode = .screen
    s.voiceOn = true
    s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: false)))
    return s
}

/// Renders one screen and returns what it gave VoiceOver. Yields the main
/// actor first, so tests in other suites waiting on the main queue keep running.
@MainActor
func spoken(_ step: OnboardingStep, _ state: AppState,
            grants: [Bool] = [true, false, false]) async -> [OBAccessibilityLog.Entry] {
    try? await Task.sleep(nanoseconds: 2_000_000)
    _ = NSApplication.shared
    OBAccessibilityLog.entries = []
    OBAccessibilityLog.recording = true
    defer { OBAccessibilityLog.recording = false }
    var install = SpeechInstall()  // no brain is asked in tests
    for m in LocalSpeechModel.all { install.status(line: "\(m.id) missing") }
    let r = ImageRenderer(content: OnboardingView(state: state, flow: .walked(to: step), previewGrants: grants,
                                                  speechPreview: install)
        .environment(\.onboardingStatic, true))
    r.scale = 0.25  // only the view bodies matter here, not the pixels
    let image = r.cgImage
    #expect(image != nil, "\(step.name): did not render")
    return OBAccessibilityLog.entries
}

/// What each screen must give VoiceOver, controls and text.
let expectedLabels: [OnboardingStep: [String]] = [
    .demo: ["Before the three steps: see it work", "See it work first", "Make a sample folder with mixed files", "Undo it all", "Skip", "Tidy and undo"],
    .agent: ["Step 1 of 3: Agent", "Pick your AI", "Free key from OpenRouter", "Your ChatGPT plan",
             "Ollama, on this Mac", "Your own paid key", "OpenAI key", "Stop allowing OpenAI", "Skip", "Continue"],
    .share: ["Step 1 of 3: Agent, what is sent", "What is sent, and to whom", "Open PA sends your screen",
             "Share: Whole screen", "Share: Private mode: one app", "Back", "Set up later", "I understand"],
    .permissions: ["Step 2 of 3: Permissions", "Let Open PA see, hear and act", "\(ControlPermission.name()): ", "Screen Recording: ",
                   "Microphone: ", "Input Monitoring: ", "Without it: ", "Not now: ", "Back", "Set up later", "Continue"],
    .voice: ["Step 3 of 3: Voice", "Talk to it", "to talk, in any app", "Speech to text", "Download Parakeet v3",
             "macOS dictation", "Also speak replies", "Skip", "Continue"],
    .practice: ["Practice, optional", "Try it safely", "Show me", "Practice: ", "dry run on your own screen", "Mode: Background",
                "Mode: Guide", "Press Escape twice to stop everything", "asks first", "to open Open PA from any app",
                "Open Open PA at login", "Remember my recent tasks", "Back", "Done"],
]

@MainActor
@Test func everyOnboardingScreenGivesVoiceOverLabelsAndHints() async {
    let state = onboardingState()
    for step in OnboardingStep.allCases {
        let entries = await spoken(step, state)
        let labels = entries.map(\.label)
        #expect(entries.contains { $0.control }, "\(step.name): no controls")
        for want in expectedLabels[step] ?? [] {
            #expect(labels.contains { $0.contains(want) }, "\(step.name): nothing labelled \"\(want)\"")
        }
        for e in entries {
            #expect(!e.label.isEmpty, "\(step.name): an element with no label")
            if e.control { #expect(!(e.hint ?? "").isEmpty, "\(step.name): \"\(e.label)\" has no hint") }
        }
    }
}

@MainActor
@Test func skipIsNeverOfferedOnTheDisclosureOrPermissions() async {
    let state = onboardingState()
    for step in OnboardingStep.allCases {
        let offersSkip = await spoken(step, state).contains { $0.control && $0.label == "Skip" }
        #expect(offersSkip == OnboardingFlow.walked(to: step).canSkip, "\(step.name)")
        if step == .share || step == .permissions { #expect(!offersSkip, "\(step.name) offers Skip") }
    }
}

@MainActor
@Test func theDisclosureShownIsTheDisclosureTextWordForWord() async {
    let state = onboardingState()
    let entries = await spoken(.share, state)
    #expect(entries.contains { $0.label == state.disclosureText })
}

/// The order of the first run: the free key first and open, with its steps
/// and an honest word on free models; Codex only when it is on this Mac.
@MainActor
@Test func theAgentPageOffersTheFreeKeyFirstWithItsSteps() async {
    let state = onboardingState()
    state.ai.received(Shots.aiList(accepted: [], keys: []))
    #expect(state.ai.active == nil)
    var entries = await spoken(.agent, state)
    func places(_ titles: [String]) -> [Int] { titles.compactMap { t in entries.firstIndex { $0.control && $0.label == t } } }
    let order = places(["Free key from OpenRouter", "Your ChatGPT plan", "Ollama, on this Mac", "Your own paid key"])
    #expect(order.count == 4 && order == order.sorted())
    for step in 1...3 { #expect(entries.contains { $0.label.hasPrefix("Step \(step). ") }) }
    #expect(entries.contains { $0.label == AIList.freeModelsNote })
    #expect(AIList.freeModelsNote.contains("slow or busy") && AIList.freeModelsNote.contains("no free model has passed our control test yet"))
    // The yes names the receiver word for word, before the button.
    let receiver = state.ai.list!.routes[0].receiver
    #expect(entries.contains { $0.label == "Who receives it: \(receiver)" })
    #expect(entries.contains { $0.control && $0.label == "Allow \(receiver)" })
    state.chatgptSignIn = .missing
    entries = await spoken(.agent, state)
    #expect(places(["Your ChatGPT plan"]).isEmpty)
}

/// Public #1582: the hint of the control-permission button says where the
/// link leads on this macOS, not always Privacy & Security > Accessibility.
@MainActor
@Test func theControlPermissionHintNamesThePageTheLinkOpens() async {
    let entries = await spoken(.permissions, onboardingState(), grants: [false, false, false])
    let control = entries.first { $0.label == "Open System Settings for \(ControlPermission.name())" }
    #expect(control?.hint == ControlPermission.settingsHint())
}

/// The voice page as speech works now: this Mac by default with nothing to
/// download, and replies are not spoken until the user turns them on.
@MainActor
@Test func theVoicePageStartsOnThisMacWithRepliesOff() async {
    let store = UserDefaults(suiteName: "io.github.ashokram-si.openpa.voice-page-tests")!
    store.removePersistentDomain(forName: "io.github.ashokram-si.openpa.voice-page-tests")
    #expect(!AppState(store: store).voiceOn && AppState(store: store).speechModel == SpeechChoice.thisMac)
    let state = onboardingState()
    state.voiceOn = false
    let labels = await spoken(.voice, state).map(\.label)
    #expect(labels.contains("macOS dictation: in use") && !labels.contains("Play a test reply"))
    #expect(!labels.contains { $0.contains("Allow ") }, "no company is offered here")
}
