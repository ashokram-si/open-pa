import Foundation
import Testing
@testable import OpenPACore

/// A list as the brain sends it; every AI off, unaccepted and without a key unless named.
func sampleList(on: Set<String> = [], accepted: Set<String> = [], ready: Set<String> = [],
                voice: [AIVoice] = [], change: (inout AIRoute) -> Void = { _ in }) -> ProvidersState {
    let ids = ["openrouter", "codex", "ollama", "openai", "anthropic", "gemini", "custom"]
    let routes = ids.map { id -> AIRoute in
        var r = AIRoute(id: id, receiver: id == "ollama" ? "This computer" : "\(AIList.name(id)) Inc.",
                        kind: id == "openai" ? "paid" : "free", enabled: on.contains(id), ready: ready.contains(id),
                        status: ready.contains(id) ? "ready" : "Not ready.", accepted: accepted.contains(id),
                        leaves_computer: id != "ollama", model: "m", vision: true, needs_key: !["codex", "ollama"].contains(id),
                        has_key: false, requests_today: 0, usd_today: 0, region_ok: false, warning: "")
        change(&r)
        return r
    }
    return ProvidersState(active: true, routes: routes, voice: voice, usual_requests: 2, spending_unknown: false)
}

@Suite struct AIListTests {
    /// OPA-ai-15: a key goes to the brain only for an AI that is on and allowed.
    @Test func theBrainGetsTheKeysOfAllowedAIsAndNoOther() {
        #expect(AIList.keyAccounts(nil).isEmpty)
        #expect(AIList.keyAccounts(sampleList(on: ["openrouter", "openai"])).isEmpty, "on is not a yes")
        #expect(AIList.keyAccounts(sampleList(accepted: ["openai"])).isEmpty, "allowed but off")
        #expect(AIList.keyAccounts(sampleList(on: ["openrouter", "codex", "ollama", "openai"], accepted: ["openrouter", "codex", "openai", "gemini"]))
            == ["OPENROUTER_API_KEY", "OPENAI_API_KEY"])
        let speech = AIVoice(id: "speech:openai", job: "speech", receiver: "OpenAI", accepted: true, in_use: true,
                             key_env: "OPENAI_API_KEY", requests_today: 0)
        var live = AIVoice(id: "live:gemini", job: "live", receiver: "Google", accepted: false, in_use: true,
                           key_env: "GEMINI_API_KEY", requests_today: 0)
        #expect(AIList.keyAccounts(sampleList(voice: [speech, live]), voices: ["speech:openai", "live:gemini"]) == ["OPENAI_API_KEY"], "picked and allowed")
        #expect(AIList.keyAccounts(sampleList(voice: [speech, live])).isEmpty, "allowed, but not picked")
        live.accepted = true
        #expect(AIList.keyAccounts(sampleList(on: ["openai"], accepted: ["openai"], voice: [speech, live]), voices: ["speech:openai", "live:gemini"])
            == ["OPENAI_API_KEY", "GEMINI_API_KEY"], "each once")
    }

    @Test func whoReceivesIsEveryAllowedAIThatIsOnWordForWord() {
        let l = sampleList(on: ["openrouter", "ollama", "openai"], accepted: ["openrouter", "openai", "gemini"])
        #expect(AIList.receivers(l) == ["OpenRouter Inc.", "OpenAI Inc."])
        #expect(AIList.receivers(nil).isEmpty)
    }

    @Test func theActiveLineSaysWhereItRuns() {
        #expect(AIList.activeLine(nil) == "AI not set up yet")
        #expect(AIList.activeLine(sampleList(on: ["openrouter"])) == "No AI is ready")
        #expect(AIList.activeLine(sampleList(on: ["ollama", "openai"], ready: ["ollama", "openai"])) == "Ollama, on this computer")
        #expect(AIList.activeLine(sampleList(on: ["openai"], ready: ["openai"])) == "OpenAI")
    }

    @Test func theUsageLineCountsRequestsOrMoney() {
        func line(_ c: (inout AIRoute) -> Void) -> String? {
            AIList.usageLine(sampleList(change: c).routes[3])
        }
        #expect(line { $0.requests_per_day = 50; $0.requests_today = 12 } == "38 of 50 requests left today")
        #expect(line { $0.requests_per_day = 50; $0.requests_today = 60 } == "0 of 50 requests left today")
        #expect(line { $0.usd_per_day = 2; $0.usd_today = 0.123 } == "$0.12 of $2.00 used today")
        #expect(line { $0.usd_per_day = 2; $0.usd_today = 0.004 } == "$0.0040 of $2.00 used today")
        #expect(line { $0.requests_today = 1 } == "1 request today")
        #expect(line { _ in } == nil)
    }

    @Test func movingKeepsEveryAIAndStopsAtTheEnds() {
        let l = sampleList()
        #expect(AIList.order(l, moving: "openrouter", by: -1) == nil)
        #expect(AIList.order(l, moving: "codex", by: -1)?.prefix(2) == ["codex", "openrouter"])
        #expect(AIList.order(l, moving: "gemini", by: 99)?.last == "gemini")
        #expect(AIList.order(l, moving: "gone", by: 1) == nil)
        let dropped = AIList.order(l, dropping: "gemini", on: "codex")
        #expect(dropped == ["openrouter", "gemini", "codex", "ollama", "openai", "anthropic", "custom"])
        #expect(AIList.order(l, dropping: "openrouter", on: "ollama")?.prefix(3) == ["codex", "ollama", "openrouter"])
        #expect(AIList.order(l, dropping: "codex", on: "codex") == nil)
    }

    @Test func theNextStepNamesOneThing() {
        let none: (String) -> Bool = { _ in false }, saved: (String) -> Bool = { _ in true }
        #expect(AIList.next(nil, keySaved: none) == nil)
        #expect(AIList.next(sampleList(on: ["openai"], ready: ["openai"]), keySaved: none) == nil)
        #expect(AIList.next(sampleList(), keySaved: saved) == .setUp)
        #expect(AIList.next(sampleList(on: ["openrouter"]), keySaved: none) == .setUp)
        #expect(AIList.next(sampleList(on: ["openai"]), keySaved: none) == .fix(id: "openai", why: "OpenAI needs a key."))
        #expect(AIList.next(sampleList(on: ["openrouter"]), keySaved: saved) == .allow(id: "openrouter", receiver: "OpenRouter Inc."))
        #expect(AIList.next(sampleList(on: ["ollama"]), keySaved: none) == .fix(id: "ollama", why: "Not ready."))
    }

    // MARK: OPA-ai-16: a choice from an earlier version

    func move(_ provider: String?, _ model: String? = nil, picked: Bool = false, _ l: ProvidersState? = nil) -> [ProvidersSet] {
        AIList.migration(provider: provider, model: model, pickedForUser: picked, list: l ?? sampleList(on: ["openrouter"]))
    }

    @Test func anEarlierChoiceMovesToTheTopWithItsModel() {
        let m = move("OpenAI", "gpt-6-sol")
        #expect(m.first == ProvidersSet(id: "openai", enabled: true, model: "gpt-6-sol"))
        #expect(m.contains(ProvidersSet(id: "openrouter", enabled: false)), "the free default was not their choice")
        #expect(m.last?.order == ["openai", "openrouter", "codex", "ollama", "anthropic", "gemini", "custom"])
        #expect(move("OpenAI", "gpt-6-luna").first?.model == nil, "a default is not a typed model")
        #expect(move("Local").first?.id == "ollama" && move("ChatGPT plan").first?.id == "codex")
    }

    /// `ProvidersSet` can't carry a yes, and no limit is ever filled in.
    @Test func aMoveNeverGrantsConsentOrASpendingLimit() throws {
        for provider in AIList.earlier.keys {
            for change in move(provider, "x") {
                let keys = try #require(JSONSerialization.jsonObject(with: JSONEncoder().encode(change)) as? [String: Any]).keys
                #expect(Set(keys).isSubset(of: ["id", "enabled", "model", "order"]), "\(provider): \(keys)")
            }
        }
    }

    @Test func nothingMovesWhenThereIsNothingToMove() {
        #expect(move(nil).isEmpty && move("Demo").isEmpty && move("SomethingElse").isEmpty)
        #expect(move("OpenAI", picked: true).isEmpty, "the app had picked, not the user")
        #expect(move("OpenRouter", "anthropic/claude-haiku-5.5").isEmpty, "already first and on")
        #expect(move("OpenRouter", "own/model").first == ProvidersSet(id: "openrouter", enabled: true, model: "own/model"))
        #expect(move("OpenRouter", "m").isEmpty, "its model is there too: done")
    }

    @Test func everyKeyAccountIsStrippedFromAnInheritedEnvironment() {
        #expect(Set(AIList.keyAccounts).count == AIList.keyAccounts.count)
        #expect(AIList.keyAccounts.allSatisfy { BrainLaunch.isInheritedAPIKeyEnv($0) })
    }
}
