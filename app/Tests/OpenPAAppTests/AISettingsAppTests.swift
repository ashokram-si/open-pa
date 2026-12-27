import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp
@testable import OpenPAClient

/// The app's side of the AI list: which keys its brain gets and when it
/// restarts, how an older version's choice moves over, and that nothing but
/// the user's own press ever says yes.
@MainActor @Suite(.serialized) struct AISettingsAppTests {
    final class Calls {
        var sent: [Envelope] = []
        var starts: [[String]] = []  // the Keychain accounts of each start
        var stops = 0
        var disclosures = 0
        var running = true
        func changes() -> [ProvidersSet] { sent.filter { $0.type == EventType.providersSet }.compactMap { try? $0.payload(ProvidersSet.self) } }
        func yes() -> [ProvidersConsent] { sent.filter { $0.type == EventType.providersConsent }.compactMap { try? $0.payload(ProvidersConsent.self) } }
    }

    /// An install that finished onboarding, its own brain running without
    /// keys. No real brain, Keychain or connection is used.
    func user(_ store: [String: Any] = [:], saved: Set<String> = ["OPENROUTER_API_KEY", "OPENAI_API_KEY"], onboarded: Bool = true) -> (AppState, Calls) {
        KeychainStore.service = "io.github.ashokram-si.openpa.ai-settings-tests"
        let suite = "io.github.ashokram-si.openpa.ai-settings-tests"
        let d = UserDefaults(suiteName: suite)!
        d.removePersistentDomain(forName: suite)
        store.forEach { d.set($0.value, forKey: $0.key) }
        let s = AppState(store: d), calls = Calls()
        s.onboarded = onboarded
        s.autoStartBrain = true
        s.brainURL = "ws://127.0.0.1:8765/v1/session"
        s.chatgptSignIn = .missing
        s.keyIsSaved = { saved.contains($0) }
        s.consent = Disclosure.Consent(accepted: [])
        s.ai.transport = { calls.sent.append($0) }
        s.brainIsRunning = { calls.running }
        s.stopOwnBrain = { done in calls.stops += 1; calls.running = false; done() }
        s.ensureBrain = { [unowned s] _, _ in
            calls.starts.append(s.brainAccounts)
            s.keysGiven = Set(s.brainAccounts.filter(s.keyIsSaved))
            calls.running = true
        }
        s.showDisclosure = { calls.disclosures += 1 }
        return (s, calls)
    }

    // MARK: OPA-ai-15: keys

    @Test func anAllowedAIBringsItsKeyAndNoOther() {
        let (s, calls) = user()
        s.ai.received(Shots.aiList(accepted: [], keys: []))
        #expect(calls.starts.isEmpty && calls.stops == 0, "a saved key alone changes nothing")
        s.ai.received(Shots.aiList(accepted: ["openrouter"], keys: []))
        #expect(calls.stops == 1 && calls.starts == [["OPENROUTER_API_KEY"]])
        s.ai.received(Shots.aiList())
        #expect(calls.starts.count == 1, "the brain has it: no second restart")
        #expect(calls.disclosures == 0 && !s.needsDisclosure, "the list's yes is not asked for twice")
        // Taking the yes back takes the key away.
        s.ai.received(Shots.aiList(accepted: []))
        #expect(calls.starts.last == [] && calls.starts.count == 2)
    }

    @Test func everyAllowedAIsKeyIsPassedSoTheNextOneCanTakeOver() {
        let (s, calls) = user()
        s.ai.received(Shots.aiList(accepted: ["openrouter", "openai"], keys: [], on: ["openrouter", "openai"]))
        #expect(calls.starts == [["OPENROUTER_API_KEY", "OPENAI_API_KEY"]])
    }

    @Test func aRunningTaskIsNeverCutOffForAKey() {
        let (s, calls) = user()
        s.brainSession = "s1"
        s.taskUpdated(TaskUpdated(taskID: "1", state: "active", title: "x"))
        s.ai.received(Shots.aiList(accepted: ["openrouter"], keys: []))
        #expect(calls.stops == 0 && s.restartForKeysWaits)
        s.taskUpdated(TaskUpdated(taskID: "1", state: "done", title: "x"))
        s.aiKeysChanged(replaced: true)  // what the end of the task asks for
        #expect(calls.stops == 1 && !s.restartForKeysWaits)
    }

    @Test func aReplacedKeyOfAnAllowedAIRestartsAndOneOfAnotherDoesNot() {
        let (s, calls) = user()
        s.ai.received(Shots.aiList())
        let before = calls.starts.count
        s.keySaved(account: "OPENAI_API_KEY")
        #expect(calls.starts.count == before, "not allowed: the brain does not get it")
        s.keySaved(account: "OPENROUTER_API_KEY")
        #expect(calls.starts.count == before + 1)
    }

    /// Until onboarding ends a session would capture before the permissions page.
    @Test func duringTheFirstOnboardingAllowingAnAIOnlyStopsTheBrain() {
        let (s, calls) = user(onboarded: false)
        s.ai.received(Shots.aiList(accepted: ["openrouter"], keys: []))
        #expect(calls.stops == 1 && calls.starts.isEmpty && s.session == nil && s.status == .off)
    }

    @Test func aDownloadIsNotCutOffForAKey() {
        let (s, calls) = user()
        s.ai.received(OllamaProgress(model: "m", state: "downloading", doing: "Downloading", share: 0.1))
        s.ai.received(Shots.aiList(accepted: ["openrouter"], keys: []))
        #expect(calls.stops == 0)
        s.ai.received(OllamaProgress(model: "m", state: "cancelled", doing: ""))
        #expect(calls.stops == 1)
    }

    // MARK: OPA-ai-16: an older choice

    @Test func anOlderChoiceMovesOnceWithoutAYes() {
        let (s, calls) = user(["provider": "OpenAI", "model": "own-model", "onboarded": true])
        s.ai.received(Shots.aiList(accepted: [], keys: []))
        #expect(calls.changes().first == ProvidersSet(id: "openai", enabled: true, model: "own-model"))
        #expect(calls.changes().last?.order?.first == "openai")
        #expect(calls.yes().isEmpty, "the user is asked again")
        let count = calls.sent.count
        s.ai.received(Shots.aiList(accepted: [], keys: []))
        #expect(calls.sent.count == count, "sent once, even when the brain refused")
        #expect(s.defaults.string(forKey: "provider") == "OpenAI", "kept until the list has it")
        var moved = Shots.aiList(accepted: [], keys: [], on: ["openai"])
        moved.routes.sort { a, _ in a.id == "openai" }
        moved.routes[0].model = "own-model"
        s.ai.received(moved)
        #expect(s.defaults.object(forKey: "provider") == nil && s.defaults.bool(forKey: AISettings.movedKey))
        #expect(s.brainAccounts.isEmpty, "no key before the new yes")
    }

    @Test func aFreshInstallHasNothingToMove() {
        let (s, calls) = user(onboarded: false)
        s.ai.received(Shots.aiList(accepted: [], keys: []))
        #expect(calls.sent.isEmpty && s.defaults.bool(forKey: AISettings.movedKey))
    }

    // MARK: The user's presses

    @Test func allowSendsTheReceiverWordForWord() {
        let (s, calls) = user()
        s.ai.allow("openrouter", receiver: "OpenRouter, and others")
        #expect(calls.yes() == [ProvidersConsent(id: "openrouter", receiver: "OpenRouter, and others", accept: true)])
        s.ai.withdraw("openrouter")
        #expect(calls.yes().last?.accept == false)
    }

    @Test func movingAndDroppingSendTheWholeOrder() {
        let (s, calls) = user()
        s.ai.received(Shots.aiList(accepted: [], keys: []))
        s.ai.move("ollama", by: -1)
        #expect(calls.changes().last?.order == ["openrouter", "ollama", "codex", "openai", "anthropic", "gemini"])
        s.ai.drop("gemini", on: "openrouter")
        #expect(calls.changes().last?.order?.first == "gemini")
        s.ai.move("openrouter", by: -1)
        #expect(calls.changes().count == 2, "already first")
    }

    @Test func aFinishedDownloadPicksTheModelAndAFailedOneDoesNot() {
        let (s, calls) = user()
        s.ai.startDownload("qwen3-vl:4b-instruct", gb: 3.3)
        #expect(calls.sent.last?.type == EventType.ollamaPull && s.ai.busy)
        s.ai.received(OllamaProgress(model: "qwen3-vl:4b-instruct", state: "failed", doing: "No space left"))
        #expect(!s.ai.busy && calls.changes().isEmpty)
        s.ai.received(OllamaProgress(model: "qwen3-vl:4b-instruct", state: "done", doing: ""))
        #expect(calls.changes() == [ProvidersSet(id: "ollama", enabled: true, model: "qwen3-vl:4b-instruct")])
        #expect(s.ai.checking == ["ollama"])
    }

    /// The Live yes is given on the disclosure page; Live turns on only once
    /// the brain has written it down.
    @Test func liveWaitsForTheBrainToWriteTheYesDown() {
        let (s, calls) = user()
        s.speechModel = "openai:gpt-4o-mini-transcribe"  // Live is off while speech stays on this Mac
        s.liveProvider = LiveProviders.appDefault
        var liveOn = 0
        s.turnLiveOn = { liveOn += 1 }  // never the real microphone
        s.ai.received(Shots.aiList(accepted: [], keys: []))
        s.setLive(true)
        #expect(!s.live && calls.disclosures == 1)
        #expect(calls.yes().isEmpty)
        s.acceptDisclosure()
        #expect(calls.yes().map(\.id) == ["live:gemini"] && s.liveAfterYes && !s.live)
        var allowed = Shots.aiList(accepted: [], keys: [])
        allowed.voice[1].accepted = true
        s.ai.received(allowed)
        #expect(!s.liveAfterYes && liveOn == 1)
        #expect(s.brainAccounts == ["GEMINI_API_KEY"])
    }

    /// A yes given in Settings > Models for hosted speech is not asked for again.
    @Test func allowedSpeechNamesItsCompanyWithoutASecondQuestion() {
        let (s, _) = user()
        s.speechModel = "openai:gpt-4o-mini-transcribe"
        var l = Shots.aiList(accepted: [], keys: [])
        l.voice[0].accepted = true
        s.ai.received(l)
        #expect(s.recipients(includeLive: false) == ["OpenAI"] && s.disclosureAccepted)
        #expect(s.brainAccounts == ["OPENAI_API_KEY"])
    }

    @Test func aRefusalIsShownAndTheListIsAskedForOnlyOnce() {
        let (s, calls) = user()
        s.ai.link.onError?("Not that.")
        s.ai.link.onError?("Not the list either.")
        #expect(calls.sent.map(\.type) == [EventType.providersList], "a refused list is not asked for again and again")
        #expect(s.ai.problem == "Not the list either.")
        s.ai.received(Shots.aiList())
        s.ai.link.onError?("Not that.")
        #expect(calls.sent.count == 2)
    }

    @Test func theListIsKeptWithoutAnyKey() throws {
        let (s, _) = user()
        s.ai.received(Shots.aiList())
        let kept = try #require(s.defaults.data(forKey: AISettings.listKey))
        #expect(AISettings(defaults: s.defaults).list == s.ai.list)
        #expect(!String(decoding: kept, as: UTF8.self).contains("sk-"))
    }

    // MARK: Words

    @Test func theNextCardSaysWhoReceivesTheScreen() {
        let words = AINextCard.words(.allow(id: "openrouter", receiver: "OpenRouter, and others"))
        #expect(words?.contains("OpenRouter, and others") == true)
        #expect(AINextCard.words(nil) == nil && AINextCard.words(.setUp)?.contains("OpenRouter") == true)
    }

    @Test func onlyAmountsAreSavedAsAmounts() {
        #expect(AIAmountSetting.amount("2") == 2 && AIAmountSetting.amount("$ 2,50") == 2.5 && AIAmountSetting.amount("0") == 0)
        for bad in ["", "two", "-1", "nan", "inf", "1e9", "1.2.3"] { #expect(AIAmountSetting.amount(bad) == nil, "\(bad)") }
    }
}

/// One rule for every hosted voice service (OPA-ai-29): the user picked it by
/// name and allowed it. Only then does the brain get its key.
@MainActor @Test func aVoiceKeyNeedsTheChoiceAndTheYes() {
    let s = onboardingState()
    let openAI = "openai:gpt-4o-mini-transcribe"
    func voice(_ accepted: Bool) { s.ai.received(Shots.aiList(accepted: [], keys: [], voice: accepted)) }
    s.speechModel = SpeechChoice.thisMac
    voice(false)
    #expect(s.brainAccounts.isEmpty)
    s.speechModel = openAI
    #expect(s.brainAccounts.isEmpty, "picked, not allowed")
    voice(true)
    #expect(s.brainAccounts == ["OPENAI_API_KEY", "GEMINI_API_KEY"], "picked and allowed, and Live with it")
    #expect(s.recipients(includeLive: false).contains("OpenAI"))
    s.speechModel = SpeechChoice.thisMac
    #expect(s.brainAccounts.isEmpty, "allowed, not picked any more: neither speech nor Live")
    #expect(!s.recipients(includeLive: false).contains("OpenAI"))
    s.speechModel = openAI
    s.voiceLocal = true
    #expect(s.brainAccounts.isEmpty, "the switch Voice stays on this Mac wins")
}

/// Nothing is recorded for a company the user picked but did not allow.
@MainActor @Test func talkingToACompanyWithoutTheYesRecordsNothing() {
    let s = onboardingState()
    s.readPermissions = { .init(screenRecording: true, accessibility: true, microphone: .allowed) }
    s.speechModel = "openai:gpt-4o-mini-transcribe"
    s.ai.received(Shots.aiList(accepted: ["openai"], keys: ["openai"], on: ["openai"]))
    s.startListening()
    #expect(!s.listening)
    #expect(s.answer?.contains("nothing was recorded") == true)
}
