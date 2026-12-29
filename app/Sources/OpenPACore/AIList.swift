import Foundation

/// The user's AI list on the app's side (protocol/README.md, "AI providers").
/// The brain keeps the list, the consent and the limits; the app only shows
/// them, keeps the keys in the Keychain and says which keys its brain gets.
public enum AIList {
    /// What the brain is always started with: the user's list, never one
    /// provider by name, so consent and limits always apply.
    public static let spec = "routes:"

    /// One AI the app can explain and take a key for.
    public struct Info: Equatable, Sendable, Identifiable {
        public let id: String
        /// Short name for buttons and the active line. Who receives the screen
        /// is `AIRoute.receiver`, never this.
        public let name: String
        /// Keychain account = the brain's environment variable; nil without a key.
        public var keyAccount: String?
        /// Where a key is made.
        public var keyPage: String?
        public var about: String
        /// The brain's name for a custom base URL (`OPENPA_<VENDOR>_BASE_URL`).
        public var vendor: String { id == "custom" ? "openai-compatible" : id }

        public init(id: String, name: String, keyAccount: String? = nil, keyPage: String? = nil, about: String) {
            self.id = id
            self.name = name
            self.keyAccount = keyAccount
            self.keyPage = keyPage
            self.about = about
        }
    }

    /// First run offers the first four kinds in this order.
    public static let known: [Info] = [
        Info(id: "openrouter", name: "OpenRouter", keyAccount: "OPENROUTER_API_KEY", keyPage: "https://openrouter.ai/settings/keys",
             about: "Free with your own key. Free models have a daily limit and can be slow or busy."),
        Info(id: "codex", name: "ChatGPT plan",
             about: "Uses your ChatGPT plan through the Codex app on this Mac. No key."),
        Info(id: "ollama", name: "Ollama",
             about: "Runs on this Mac. Free and private. Needs memory and disk space."),
        Info(id: "openai", name: "OpenAI", keyAccount: "OPENAI_API_KEY", keyPage: "https://platform.openai.com/api-keys",
             about: "You pay OpenAI for each request."),
        Info(id: "anthropic", name: "Anthropic", keyAccount: "ANTHROPIC_API_KEY", keyPage: "https://console.anthropic.com/settings/keys",
             about: "You pay Anthropic for each request. A Claude plan can't be used in other apps, so this needs a key."),
        Info(id: "gemini", name: "Google Gemini", keyAccount: "GEMINI_API_KEY", keyPage: "https://aistudio.google.com/apikey",
             about: "Free or paid. On the free tier, people at Google may read what you send."),
        Info(id: "deepseek", name: "DeepSeek", keyAccount: "DEEPSEEK_API_KEY", keyPage: "https://platform.deepseek.com/api_keys",
             about: "You pay DeepSeek for each request."),
        Info(id: "vercel", name: "Vercel AI Gateway", keyAccount: "AI_GATEWAY_API_KEY", keyPage: "https://vercel.com/docs/ai-gateway",
             about: "You pay Vercel for each request."),
        Info(id: "custom", name: "Another service", keyAccount: "OPENAI_COMPATIBLE_API_KEY",
             about: "Any service with an OpenAI-style address."),
        Info(id: "ollama-remote", name: "Ollama on another computer", keyAccount: "OLLAMA_API_KEY",
             about: "Your screen goes to that computer."),
        Info(id: "nvidia", name: "NVIDIA", keyAccount: "NVIDIA_API_KEY", keyPage: "https://build.nvidia.com",
             about: "For developer testing only."),
    ]

    public static func info(_ id: String) -> Info? { known.first { $0.id == id } }
    public static func name(_ id: String) -> String { info(id)?.name ?? id }
    /// Every Keychain account the app can store a key under.
    public static var keyAccounts: [String] { known.compactMap(\.keyAccount) }

    /// Said wherever a free model is offered (benchmarks/models/FREE-MODELS.md).
    public static let freeModelsNote =
        "Free models can be slow or busy, and no free model has passed our control test yet. For steady work, use another AI below."
    public static let privacyPage = "https://github.com/ashokram-si/open-pa/blob/main/PRIVACY.md"
    public static let screenNote = "It sees your screen and what you ask, while it works on a request."

    // MARK: - What is active

    /// The AI the next request goes to: the first in the list that is ready.
    public static func active(_ list: ProvidersState?) -> AIRoute? { list?.routes.first(where: \.ready) }

    /// "Ollama, on this computer" or "OpenRouter"; what is missing when none is ready.
    public static func activeLine(_ list: ProvidersState?) -> String {
        guard list != nil else { return L("AI not set up yet") }
        guard let r = active(list) else { return L("No AI is ready") }
        return r.leaves_computer ? name(r.id) : L("\(name(r.id)), on this computer")
    }

    /// Who may receive the screen now: every AI that is on and allowed, since
    /// the brain moves to the next one when the first can't start.
    public static func receivers(_ list: ProvidersState?) -> [String] {
        var out: [String] = []
        for r in list?.routes ?? [] where r.enabled && r.accepted && r.leaves_computer && !out.contains(r.receiver) {
            out.append(r.receiver)
        }
        return out
    }

    /// The keys the brain gets: one for each AI that is on and allowed, and
    /// for each voice service that is both picked (`voices`, its row's id) and
    /// allowed. Any other key stays in the Keychain.
    public static func keyAccounts(_ list: ProvidersState?, voices: [String] = []) -> [String] {
        guard let list else { return [] }
        let routes = list.routes.filter { $0.enabled && $0.accepted }.compactMap { info($0.id)?.keyAccount }
        let voice = list.voice.filter { $0.accepted && voices.contains($0.id) }.compactMap(\.key_env)
        var out: [String] = []
        for a in routes + voice where !out.contains(a) { out.append(a) }
        return out
    }

    /// Requests left today; nil when the AI has no daily count.
    public static func requestsLeft(_ r: AIRoute) -> Int? { r.requests_per_day.map { max(0, $0 - r.requests_today) } }

    /// "38 of 50 requests left today", "$0.12 of $2.00 used today", or nil.
    public static func usageLine(_ r: AIRoute) -> String? {
        if let left = requestsLeft(r), let all = r.requests_per_day { return L("\(left) of \(all) requests left today") }
        if r.kind == "paid", let limit = r.usd_per_day { return L("\(usd(r.usd_today)) of \(usd(limit)) used today") }
        return r.requests_today > 0 ? (r.requests_today == 1 ? L("1 request today") : L("\(r.requests_today) requests today")) : nil
    }

    public static func usd(_ v: Double) -> String {
        String(format: v > 0 && v < 0.01 ? "$%.4f" : "$%.2f", v)
    }

    /// The Live service a Live model of the app belongs to (`LiveProviders`).
    public static func liveID(_ spec: String) -> String {
        spec.lowercased().hasPrefix("gemini") ? "live:gemini" : "live:openai"
    }

    // MARK: - Changing the order

    /// The whole new order after moving `id` by `steps` places (keyboard and buttons).
    public static func order(_ list: ProvidersState, moving id: String, by steps: Int) -> [String]? {
        var ids = list.routes.map(\.id)
        guard let from = ids.firstIndex(of: id) else { return nil }
        let to = min(max(0, from + steps), ids.count - 1)
        guard to != from else { return nil }
        ids.remove(at: from)
        ids.insert(id, at: to)
        return ids
    }

    /// The whole new order after dropping `id` where `target` is.
    public static func order(_ list: ProvidersState, dropping id: String, on target: String) -> [String]? {
        let ids = list.routes.map(\.id)
        guard let from = ids.firstIndex(of: id), let to = ids.firstIndex(of: target) else { return nil }
        return order(list, moving: id, by: to - from)
    }

    // MARK: - The one thing that is missing

    public enum Next: Equatable, Sendable {
        /// Nothing is ready and nothing is turned on.
        case setUp
        /// This AI is on and only waits for the user's yes; `receiver` word for word.
        case allow(id: String, receiver: String)
        /// This AI is on but something else is missing.
        case fix(id: String, why: String)
    }

    /// What to ask for when no AI is ready; nil when one is. `keySaved`: a key
    /// that is saved but not passed yet is not missing.
    public static func next(_ list: ProvidersState?, keySaved: (String) -> Bool) -> Next? {
        guard let list, active(list) == nil else { return nil }
        guard let r = list.routes.first(where: \.enabled) else { return .setUp }
        let key = info(r.id)?.keyAccount
        if r.needs_key, let key, !keySaved(key) { return r.id == "openrouter" ? .setUp : .fix(id: r.id, why: L("\(name(r.id)) needs a key.")) }
        if r.leaves_computer, !r.accepted { return .allow(id: r.id, receiver: r.receiver) }
        return .fix(id: r.id, why: r.status)
    }

    // MARK: - A choice from an earlier version

    /// The provider names earlier versions stored, their id in the list and
    /// the models that were only defaults.
    static let earlier: [String: (id: String, defaults: Set<String>)] = [
        "OpenRouter": ("openrouter", ["anthropic/claude-haiku-5.5"]),
        "OpenAI": ("openai", ["gpt-6-luna"]),
        "Anthropic": ("anthropic", ["claude-haiku-5-5"]),
        "Gemini": ("gemini", ["gemini-3.1-flash-lite"]),
        "DeepSeek": ("deepseek", ["deepseek-flash"]),
        "Local": ("ollama", ["qwen3-vl:4b-instruct"]),
        "ChatGPT plan": ("codex", ["default"]),
    ]

    /// Turns an earlier version's choice into changes of the list: that AI on,
    /// first, with the model the user typed. It never contains a consent or a
    /// spending limit: the user gave neither to this list, so they are asked.
    /// Empty for the Demo model, when the app had picked for the user, or
    /// when the list already has the choice.
    public static func migration(provider: String?, model: String?, pickedForUser: Bool, list: ProvidersState) -> [ProvidersSet] {
        guard !pickedForUser, let provider, let old = earlier[provider],
              let row = list.routes.first(where: { $0.id == old.id }) else { return [] }
        let text = model?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let typed = text.isEmpty || old.defaults.contains(text) ? nil : text
        if row.enabled, list.routes.first?.id == old.id, typed == nil || typed == row.model { return [] }
        var out = [ProvidersSet(id: old.id, enabled: true, model: typed)]
        if old.id != "openrouter" { out.append(ProvidersSet(id: "openrouter", enabled: false)) }
        let rest = list.routes.map(\.id).filter { $0 != old.id }
        out.append(ProvidersSet(order: [old.id] + rest))
        return out
    }
}
