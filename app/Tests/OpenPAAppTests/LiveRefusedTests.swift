import OpenPACore
import Testing
@testable import OpenPAApp

/// #1237: Live is refused while the voice stays on this Mac, and the refusal
/// names the setting that keeps it there. It used to name the "Voice stays on
/// this Mac" switch every time, also when that switch was off.
@MainActor
@Suite struct LiveRefusedTests {
    /// Live asked for and refused: nothing opened, no consent asked.
    func refused(model: String = "openai:gpt-4o-mini-transcribe", voiceLocal: Bool = false, brain: Bool? = nil) -> (short: String, full: String) {
        let state = onboardingState()
        state.speechModel = model
        state.voiceLocal = voiceLocal
        state.brainReportsVoiceLocal = brain
        state.setLive(true)
        #expect(!state.live && !state.wantsLive && !state.needsDisclosure)
        #expect(state.overlay.model.state == .error && state.answerIsProblem)
        return (state.overlay.model.labelText, state.answer ?? "")
    }

    @Test func aSpeechModelIsNamedInsteadOfTheSwitch() {
        for brain in [nil, false, true] as [Bool?] {
            let said = refused(model: "whisper:small", brain: brain)
            #expect(said.short == "Whisper Small is picked: Live is off")
            #expect(said.full.contains("Settings > Voice > Speech recognition") && said.full.contains("pick a company"))
            #expect(!said.full.contains("Voice stays on this Mac"))  // that switch is off already
            // A brain someone else started ignores the picked model: no promise about where the voice goes.
            #expect(!said.full.contains("on this Mac"))
        }
    }

    @Test func speechOnThisMacKeepsLiveOff() {
        let said = refused(model: SpeechChoice.thisMac)
        #expect(said.short == "macOS dictation is picked: Live is off")
        #expect(said.full.contains("pick a company, such as OpenAI"))
    }

    @Test func theSwitchIsNamedWhenItIsOn() {
        let said = refused(voiceLocal: true, brain: true)
        #expect(said.short == "Voice stays on this Mac: Live is off")
        #expect(said.full.contains("turn off Voice stays on this Mac") && !said.full.contains("Speech recognition"))
    }

    /// Changing only one of them would leave Live refused.
    @Test func bothAreNamedWhenBothAreOn() {
        let said = refused(model: "parakeet:v3", voiceLocal: true)
        #expect(said.short == "Parakeet v3 is picked: Live is off")
        #expect(said.full.contains("pick a company") && said.full.contains("turn off Voice stays on this Mac"))
    }

    /// Both settings are off and the connected brain keeps the voice here by
    /// its own choice: no setting in the app to send the user to.
    @Test func theBrainIsNamedWhenNoSettingHereKeepsTheVoice() {
        let said = refused(brain: true)
        #expect(said.short == "The brain keeps voice local: Live is off")
        #expect(said.full.contains("--stt") && said.full.contains("config.toml"))
        #expect(!said.full.contains("turn off") && !said.full.contains("pick a company"))
    }

    @Test func onboardingSaysASpeechModelKeepsLiveOff() {
        let state = onboardingState()
        state.speechModel = "openai:gpt-4o-mini-transcribe"
        #expect(OnboardingView(state: state, flow: .walked(to: .voice)).speechNote.contains("sent to OpenAI"))
        state.speechModel = SpeechChoice.thisMac
        #expect(OnboardingView(state: state, flow: .walked(to: .voice)).speechNote.contains("Live mode stays off"))
    }
}
