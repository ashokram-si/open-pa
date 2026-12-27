import Foundation
import Testing
@testable import OpenPACore

@Suite struct DisclosureTests {
    @Test func firstRunTextNamesTheProvider() {
        #expect(Disclosure.firstRun(recipients: ["OpenAI"])
            == "Open PA sends your screen, your voice and the text of the app you are using to OpenAI, while it is running.")
        #expect(Disclosure.firstRun(recipients: ["OpenRouter", "Google", "OpenAI"])
            == "Open PA sends your screen, your voice and the text of the app you are using to OpenRouter, Google and OpenAI, while it is running.")
        #expect(Disclosure.firstRun(recipients: []).contains("on this Mac only"))
    }

    @Test func voiceThatStaysOnTheMacIsNotListedAsSent() {
        #expect(Disclosure.firstRun(recipients: ["OpenAI"], voiceLocal: true)
            == "Open PA sends your screen and the text of the app you are using to OpenAI, while it is running. Your voice stays on this Mac.")
        // Live is refused while voice stays local, so its company is not a recipient.
        #expect(Disclosure.recipients(planner: ["Anthropic"], live: "Google", voiceLocal: true) == ["Anthropic"])
        #expect(Disclosure.recipients(planner: ["Anthropic"], live: "Google") == ["Anthropic", "Google"])
        #expect(Disclosure.indicator(capture: .screen, targetApp: nil, recipients: ["OpenAI"], voiceLocal: true)
            == "Sending your screen and app text to OpenAI; your voice stays on this Mac")
        #expect(Disclosure.indicator(capture: .app, targetApp: "Safari", recipients: ["OpenAI"], active: false, voiceLocal: true)
            == "Private: Safari only, shared with OpenAI when you ask; your voice stays on this Mac")
        #expect(!Disclosure.indicator(capture: .screen, targetApp: nil, recipients: ["OpenAI"], voiceLocal: true).contains("voice and"))
    }

    @Test func firstRunMentionsMemoryOnlyWhenOn() {
        let off = Disclosure.firstRun(recipients: ["OpenAI"], memoryOn: false)
        let on = Disclosure.firstRun(recipients: ["OpenAI"], memoryOn: true)
        #expect(off == Disclosure.firstRun(recipients: ["OpenAI"]))  // unchanged when off
        #expect(!off.contains("Memory"))
        #expect(on == off + " " + Disclosure.memorySent)
        #expect(on.contains("recent tasks and stated preferences") && on.contains("~/.openpa"))
        // A model on this Mac: memory stays there too.
        let local = Disclosure.firstRun(recipients: [], memoryOn: true)
        #expect(local.hasSuffix(Disclosure.memoryLocal))
        #expect(local.contains("stay on this Mac"))
    }

    /// Stored as the accepted set; an install that accepted the old plain
    /// flag counts as accepted for the current recipients (Live off).
    @Test func consentLoadsTheSetOrMigratesTheOldFlag() {
        #expect(Disclosure.Consent.load(stored: ["OpenAI"], legacyAccepted: true, legacyRecipients: { ["X"] }).stored == ["OpenAI"])
        let migrated = Disclosure.Consent.load(stored: nil, legacyAccepted: true, legacyRecipients: { ["OpenAI"] })
        #expect(migrated.covers(["OpenAI"]))
        #expect(!migrated.covers(["OpenAI", "Google"]))  // Live on still asks
        #expect(Disclosure.Consent.load(stored: nil, legacyAccepted: false, legacyRecipients: { ["OpenAI"] }).accepted == nil)
        #expect(Disclosure.Consent.load(stored: [], legacyAccepted: false, legacyRecipients: { [] }).covers([]))
    }

    /// Idle: frames stay with the brain on this Mac until you ask.
    @Test func idleIndicatorSaysSharedWhenYouAsk() {
        #expect(Disclosure.menuBarTitle(capture: .screen, targetApp: nil, recipients: ["OpenAI"], active: false)
            == "Shared with OpenAI when you ask")
        #expect(Disclosure.menuBarTitle(capture: .app, targetApp: "Safari", recipients: ["OpenAI", "Google"], active: false)
            == "Shared with OpenAI and Google when you ask")
        #expect(Disclosure.indicator(capture: .screen, targetApp: nil, recipients: ["OpenAI"], active: false)
            .hasPrefix("Shared with OpenAI when you ask"))
        #expect(!Disclosure.indicator(capture: .screen, targetApp: nil, recipients: ["OpenAI"], active: false).contains("Sending"))
        #expect(Disclosure.menuBarTitle(capture: .app, targetApp: nil, recipients: ["OpenAI"]) == "Private: no app picked")
        #expect(Disclosure.menuBarTitle(capture: .screen, targetApp: nil, recipients: []) == "Stays on this Mac")
    }

    @Test func indicatorSaysWhatAndToWhom() {
        #expect(Disclosure.indicator(capture: .screen, targetApp: nil, recipients: ["OpenAI"])
            == "Sending your screen, voice and app text to OpenAI")
        #expect(Disclosure.indicator(capture: .app, targetApp: "Safari", recipients: ["OpenAI", "Google"])
            == "Private: sending only Safari to OpenAI and Google")
        #expect(Disclosure.indicator(capture: .app, targetApp: nil, recipients: ["OpenAI"]).contains("pick an app"))
        #expect(Disclosure.indicator(capture: .screen, targetApp: nil, recipients: []) == "Your screen, voice and app text stay on this Mac")
        #expect(Disclosure.menuBarTitle(capture: .screen, targetApp: nil, recipients: ["OpenAI", "Google"]) == "Screen → OpenAI, Google")
        #expect(Disclosure.menuBarTitle(capture: .app, targetApp: "Safari", recipients: ["OpenAI"]) == "Safari → OpenAI")
    }

    /// Public #2045: a local planner with cloud speech-to-text read "Screen →
    /// OpenAI", the same as a cloud planner.
    @Test func cloudSpeechToTextAloneNamesTheVoice() {
        #expect(Disclosure.menuBarTitle(capture: .screen, targetApp: nil, recipients: ["OpenAI"], voiceOnly: true) == "Voice → OpenAI")
        #expect(Disclosure.menuBarTitle(capture: .screen, targetApp: nil, recipients: ["OpenAI"], active: false, voiceOnly: true)
            == "Voice shared with OpenAI when you talk")
        #expect(Disclosure.indicator(capture: .screen, targetApp: nil, recipients: ["OpenAI"], voiceOnly: true)
            == "Sending your voice to OpenAI; your screen and app text stay on this Mac")
        #expect(Disclosure.indicator(capture: .screen, targetApp: nil, recipients: ["OpenAI"], active: false, voiceOnly: true)
            == "Your voice is shared with OpenAI when you talk; your screen and app text stay on this Mac")
        #expect(Disclosure.indicator(capture: .app, targetApp: "Safari", recipients: ["OpenAI"], voiceOnly: true)
            == "Private: only Safari, and it stays on this Mac; sending your voice to OpenAI")
        #expect(Disclosure.indicator(capture: .app, targetApp: "Safari", recipients: ["OpenAI"], active: false, voiceOnly: true)
            == "Private: only Safari, and it stays on this Mac; your voice is shared with OpenAI when you talk")
        #expect(Disclosure.menuBarTitle(capture: .app, targetApp: nil, recipients: ["OpenAI"], voiceOnly: true) == "Private: no app picked")
    }

    /// Anything else that could go out, or is not known, keeps the full sentence.
    @Test func voiceOnlyNeedsTheBrainsWordAndNothingElseGoingOut() {
        let stt = "openai:gpt-4o-mini-transcribe"
        func only(_ names: [String] = ["OpenAI"], stt: String? = stt, screenLocal: Bool? = true,
                  live: Bool = false, cloudReplies: Bool = false) -> Bool {
            Disclosure.onlyVoiceLeaves(recipients: names, stt: stt, screenLocal: screenLocal, live: live, cloudReplies: cloudReplies)
        }
        #expect(only())
        #expect(!only(screenLocal: nil), "an older brain does not say")
        #expect(!only(screenLocal: false), "a hosted planner, safety check or pointer")
        #expect(!only(live: true), "Live streams the screen")
        #expect(!only(cloudReplies: true), "the cloud voice gets the reply text")
        #expect(!only(["Anthropic", "OpenAI"]), "the app's settings name another company")
        #expect(!only([], stt: nil) && !only([], stt: "off"), "nothing leaves: the all-local sentence")
        #expect(!only([], stt: "whisper-local"))
    }

    @Test func sessionCreateCarriesCaptureAndConfirmations() throws {
        let d = DisplayInfo(id: 1, widthPt: 100, heightPt: 100, scale: 2, originX: 0, originY: 0)
        let screen = try JSONSerialization.jsonObject(with: JSONEncoder().encode(
            SessionCreate(displays: [d], mode: .background, inputBackend: "ax+pid"))) as? [String: Any]
        #expect(screen?["capture"] as? String == "screen")
        #expect(screen?["confirmations"] == nil)  // default on: not sent
        let priv = try JSONSerialization.jsonObject(with: JSONEncoder().encode(
            SessionCreate(displays: [d], mode: .background, inputBackend: "ax+pid", targetApp: "FixtureApp",
                          capture: .app, confirmations: false))) as? [String: Any]
        #expect(priv?["capture"] as? String == "app")
        #expect(priv?["confirmations"] as? Bool == false)
    }

    /// The AIs of the list, then Live, then what a foreign brain says; each once.
    @Test func recipientsAreEveryoneWhoGetsData() {
        #expect(Disclosure.recipients(planner: ["OpenAI"], live: "OpenAI") == ["OpenAI"])
        #expect(Disclosure.recipients(planner: ["OpenRouter", "OpenAI"], live: "Google") == ["OpenRouter", "OpenAI", "Google"])
        #expect(Disclosure.recipients(planner: []).isEmpty)
        #expect(Disclosure.list(["A", "B"]) == "A and B")
        #expect(Disclosure.firstRun(recipients: ["OpenAI"], voiceLocal: true, memoryOn: true)
            == "Open PA sends your screen and the text of the app you are using to OpenAI, while it is running. Your voice stays on this Mac. "
            + Disclosure.memorySent)
    }

    @Test func aNewRecipientIsAskedForAndAnOldOneIsNot() {
        var consent = Disclosure.Consent()
        #expect(!consent.covers([]))  // first run: always asks
        consent.accept([])
        #expect(consent.covers([]))
        #expect(!consent.covers(["Google"]) && consent.unaccepted(["Google"]) == ["Google"])
        #expect(Disclosure.newRecipientsLine(["Google"]) == "New since you last agreed: Google.")
        #expect(Disclosure.newRecipientsLine([]) == nil)
        consent.accept(["Google"])
        consent.accept(["OpenAI"])
        #expect(consent.covers(["Google"]) && consent.stored == ["Google", "OpenAI"])
    }

    /// Public #1250: the planner, safety check and speech-to-text of a brain
    /// the app did not start are named, so a brain started by hand with an
    /// OpenAI key in its shell never sends to OpenAI under "Stays on this Mac".
    @Test func whatAForeignBrainReportsIsNamed() {
        func r(_ specs: [String], baseURL: @escaping (String) -> String? = { _ in nil }) -> [String] {
            Disclosure.recipients(planner: [], brainSpecs: specs, baseURL: baseURL)
        }
        #expect(r(["ollama:qwen2.5vl:7b", "local", "off"]).isEmpty)
        #expect(r(["ollama:qwen2.5vl:7b", "heuristic", "whisper-local", "parakeet:v3"]).isEmpty)
        #expect(r(["ollama:qwen2.5vl:7b", "openai:gpt-6-luna", "openai:gpt-4o-mini-transcribe"]) == ["OpenAI"])
        #expect(r(["anthropic:claude-sonnet-5", "openai:gpt-6-luna"]) == ["Anthropic", "OpenAI"])
        #expect(r(["chatgpt:default"]) == ["OpenAI"])
        #expect(r(["structured:openrouter:google/gemini-2.5-flash"]) == ["OpenRouter (Google model)"])
        #expect(r(["openrouter:someone-new/model"]) == ["OpenRouter"])
        #expect(r(["jev:openrouter:typesafe/jev-1.14"]) == ["OpenRouter"])
        #expect(r(["jev"]) == ["TypeSafe"])
        #expect(r(["gemini-decision:gemini-decision-2"]) == ["Google"])
        #expect(r(["groq:whisper-large-v3"]) == ["Groq"])
        #expect(r(["someco:model"]) == ["someco"])  // unknown here: named by its id, never left out
        #expect(r([Disclosure.unknownSpeechSpec]) == ["an unknown speech-to-text service"])
        #expect(r(["nemotron"]).isEmpty)  // its default address is this Mac
        #expect(r(["nemotron"], baseURL: { _ in "http://127.0.0.1:8000/v1" }).isEmpty)
        #expect(r(["nemotron"], baseURL: { _ in "http://gpu-box.lan:8000/v1" }) == ["the Nemotron server at gpu-box.lan"])
        #expect(r([AIList.spec]) == [Disclosure.otherBrainsList], "a foreign brain's own list never reads as staying here")
    }

    @Test func aModelServerOffThisMacIsNamed() {
        func r(_ url: String?) -> [String] { Disclosure.recipients(planner: [], brainSpecs: ["ollama:m"], baseURL: { _ in url }) }
        for url in [nil, "http://localhost:11434/v1", "http://127.0.0.1:11434/v1", "http://[::1]:11434/v1"] { #expect(r(url).isEmpty) }
        #expect(r("https://gpu-box.example.net/v1") == ["the Ollama server at gpu-box.example.net"])
        #expect(!Disclosure.isLoopback(host: "127.example.com") && Disclosure.isLoopback(host: "127.0.0.2"))
        // Where the brain reads it: the variable first, then the config file.
        let toml = "provider = \"ollama:x\"\n[base_urls]\nollama = \"http://gpu-box.example.net:11434/v1\" # remote\n"
        #expect(Disclosure.baseURL(vendor: "ollama", env: [:], configText: toml) == "http://gpu-box.example.net:11434/v1")
        #expect(Disclosure.baseURL(vendor: "ollama", env: ["OPENPA_OLLAMA_BASE_URL": "http://10.0.0.5/v1"], configText: toml)
            == "http://10.0.0.5/v1")
        #expect(Disclosure.baseURL(vendor: "ollama", env: [:], configText: "base_urls.ollama = 'http://h/v1'\n") == "http://h/v1")
        #expect(Disclosure.baseURL(vendor: "ollama", env: [:], configText: "[base_urls]\nopenai = \"x\"\n") == nil)
    }
}
