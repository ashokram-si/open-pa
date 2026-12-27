import Foundation
import Testing
@testable import OpenPAApp
@testable import OpenPAClient
@testable import OpenPACore

/// Public #1250: a brain started by hand with a hosted planner and an OpenAI
/// key in its shell uses OpenAI for the safety check and speech-to-text. The
/// app names what the brain reports in `session.created`, and closes the
/// session before sending anything to a company the user has not accepted.
@MainActor
struct BrainReportedRecipientsTests {
    /// The app with nothing allowed yet, a session to a brain (`ours`: the one
    /// the app started) that reports `created`.
    func connected(_ created: SessionCreated, ours: Bool = false)
        -> (AppState, ClientSession, () -> Int) {
        let state = onboardingState()
        state.ai.received(Shots.aiList(accepted: [], keys: [], on: ["ollama"]))
        state.consent = Disclosure.Consent(accepted: [])
        #expect(state.disclosureAccepted)
        var disclosed = 0
        state.showDisclosure = { disclosed += 1 }
        state.pendingText = ["open Notes"]
        var config = SessionConfig()
        if ours { config.ownerToken = "token" }
        let s = ClientSession(config: config)
        state.session = s
        state.status = .connecting
        state.wire(s)
        s.events.connected(created)
        return (state, s, { disclosed })
    }

    @Test func aBrainUsingOpenAIClosesAndAsks() {
        let (state, _, disclosed) = connected(SessionCreated(
            session: "s-hand", provider: "ollama:qwen2.5vl:7b", decider: "openai:gpt-6-luna",
            stt: "openai:gpt-4o-mini-transcribe", voice_local: false))
        #expect(state.recipients(includeLive: false) == ["OpenAI"])
        #expect(state.disclosureText.contains("OpenAI"))
        #expect(!state.disclosureAccepted && state.needsDisclosure && disclosed() == 1)
        #expect(state.session == nil && state.status == .off)
        #expect(state.pendingText == ["open Notes"])  // not sent; waits for the answer

        // Accepting asks the brain again; this time OpenAI is accepted.
        state.consent.accept(state.shownRecipients)
        #expect(state.consent.covers(["OpenAI"]))
    }

    @Test func speechToTextAloneIsNamed() {
        let (state, _, _) = connected(SessionCreated(
            session: "s-stt", provider: "ollama:qwen2.5vl:7b", decider: "local",
            stt: "openai:gpt-4o-mini-transcribe", voice_local: false))
        #expect(state.recipients(includeLive: false) == ["OpenAI"])
        #expect(state.session == nil)
    }

    /// The app's own brain runs the user's list. It sends nothing without a yes
    /// of its own for each AI and voice service, so nothing it reports asks again.
    @Test func theAppsOwnBrainConnectsWithoutAskingAgain() {
        let created = SessionCreated(session: "s-app", provider: AIList.spec, decider: "local",
                                     stt: "openai:gpt-4o-mini-transcribe", voice_local: false)
        let (state, s, disclosed) = connected(created, ours: true)
        #expect(state.recipients(includeLive: false).isEmpty)
        #expect(state.disclosureAccepted && disclosed() == 0)
        #expect(state.status == .connected && state.session === s)
        // The same words from a brain someone else started are not trusted.
        let (other, _, asked) = connected(created)
        #expect(other.recipients(includeLive: false) == [Disclosure.otherBrainsList, "OpenAI"])
        #expect(other.session == nil && asked() == 1)
    }

    @Test func aBrainThatStaysHereConnects() {
        let (state, s, disclosed) = connected(SessionCreated(
            session: "s-loc", provider: "ollama:qwen2.5vl:7b", decider: "local",
            stt: "openai:gpt-4o-mini-transcribe", voice_local: true))
        #expect(state.recipients(includeLive: false).isEmpty)
        #expect(state.disclosureAccepted && disclosed() == 0)
        #expect(state.status == .connected && state.session === s)
        #expect(state.pendingText.isEmpty)  // sent
    }

    /// Public #2045: the menu bar and its tooltip tell a cloud planner from
    /// cloud speech-to-text alone, only on the brain's word.
    @Test func cloudSpeechToTextAloneReadsAsVoice() {
        func voice(screenLocal: Bool?, decider: String = "local", brain: String = OpenPA.defaultBrainURL) -> AppState {
            let state = onboardingState()
            state.ai.received(Shots.aiList(accepted: [], keys: [], on: ["ollama"]))
            state.voiceOn = false
            state.consent = Disclosure.Consent(accepted: ["OpenAI"])
            var config = SessionConfig()
            config.brainURL = URL(string: brain)!
            let s = ClientSession(config: config)
            state.session = s
            state.wire(s)
            var created = SessionCreated(session: "s-voice", provider: "ollama:qwen2.5vl:7b", decider: decider,
                                         stt: "openai:gpt-4o-mini-transcribe", voice_local: false)
            created.screen_local = screenLocal
            s.events.connected(created)
            state.label = .thinking
            return state
        }
        let state = voice(screenLocal: true)
        #expect(state.status == .connected)
        #expect(state.menuBarTitle == "Voice → OpenAI")
        #expect(state.sendingText == "Sending your voice to OpenAI; your screen and app text stay on this Mac")
        // Live with an OpenAI model streams the screen to the same company.
        state.liveProvider = "openai-realtime:gpt-realtime"
        state.live = true
        #expect(state.menuBarTitle == "Screen → OpenAI")
        state.live = false
        #expect(state.menuBarTitle == "Voice → OpenAI")
        // Replies read by the cloud voice send their text to OpenAI too.
        state.voiceOn = true
        state.voiceEngine = .openai
        #expect(state.menuBarTitle == "Screen → OpenAI")

        // The same names with the safety check in the cloud, and an older brain.
        #expect(voice(screenLocal: false, decider: "openai:gpt-6-luna").menuBarTitle == "Screen → OpenAI")
        #expect(voice(screenLocal: nil).sendingText == "Sending your screen, voice and app text to OpenAI")

        // A brain on another computer receives the frames, whatever it keeps there.
        let remote = voice(screenLocal: true, brain: "wss://gpu-box.lan:8765/v1/session")
        #expect(remote.menuBarTitle == "Screen → OpenAI")
        #expect(!remote.sendingText.contains("stay on this Mac"))
    }

    @Test func anOlderBrainWithoutSpeechToTextNamesItAsUnknown() {
        let (state, _, disclosed) = connected(SessionCreated(session: "s-old", provider: "ollama:qwen2.5vl:7b", decider: "local"))
        #expect(state.recipients(includeLive: false) == ["an unknown speech-to-text service"])
        #expect(state.session == nil && disclosed() == 1)
        // With the voice on this Mac it has nothing to name.
        let (here, s, _) = connected(SessionCreated(session: "s-old2", provider: "ollama:qwen2.5vl:7b", decider: "local",
                                                     voice_local: true))
        #expect(here.status == .connected && here.session === s)
    }
}
