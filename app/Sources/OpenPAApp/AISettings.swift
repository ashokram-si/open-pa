import Combine
import Foundation
import OpenPAClient
import OpenPACore

/// The AI list as the app shows it: what the brain last said, and the changes
/// the user makes. The brain owns the list, the consent, the limits and the
/// counts (protocol/README.md, "AI providers"); the app owns the keys.
final class AISettings: ObservableObject {
    static let listKey = "aiList"
    /// Set once an earlier version's provider and model moved to the list.
    static let movedKey = "aiListMoved"

    /// The brain's last answer. Kept between launches (it holds no key), so
    /// the app knows whose key its brain gets before the brain runs.
    @Published private(set) var list: ProvidersState?
    @Published private(set) var checked: [String: ProvidersChecked] = [:]
    /// Checks still waiting for an answer.
    @Published private(set) var checking: Set<String> = []
    @Published private(set) var download: OllamaProgress?
    /// What went wrong last, in plain words.
    @Published var problem: String?
    /// A settings page is open, so the connection is brought back after a restart.
    var wanted = false
    var movingSent = false
    /// The list was asked for after a refusal, and has not come yet.
    private var asking = false

    let link = SettingsLink()
    private let defaults: UserDefaults
    /// Told after each new list (AppState: keys, Live, the older choice).
    var changed: (ProvidersState) -> Void = { _ in }
    /// Asks the app to start the brain and open the connection.
    var needsLink: () -> Void = {}
    /// How a message leaves; tests read it here.
    lazy var transport: (Envelope) -> Void = { [unowned self] env in
        if !link.isOpen { needsLink() }
        link.send(env)
    }

    init(defaults: UserDefaults) {
        self.defaults = defaults
        list = defaults.data(forKey: Self.listKey).flatMap { try? JSONDecoder().decode(ProvidersState.self, from: $0) }
        link.onState = { [weak self] in self?.received($0) }
        link.onChecked = { [weak self] in self?.received($0) }
        link.onProgress = { [weak self] in self?.received($0) }
        link.onError = { [weak self] in
            self?.problem = $0
            self?.checking = []
            guard self?.asking == false else { return }  // the list itself was refused
            self?.asking = true
            self?.refresh()  // what is on screen again matches what the brain has
        }
        link.onClosed = { [weak self] in
            self?.checking = []
            self?.asking = false
            if self?.download?.running == true { self?.download = nil }
        }
    }

    var active: AIRoute? { AIList.active(list) }
    var activeLine: String { AIList.activeLine(list) }
    func route(_ id: String) -> AIRoute? { list?.routes.first { $0.id == id } }

    // MARK: - What the brain says

    func received(_ s: ProvidersState) {
        list = s
        asking = false
        if let d = try? JSONEncoder().encode(s) { defaults.set(d, forKey: Self.listKey) }
        changed(s)
    }

    /// Another speech-to-text was picked: which one runs is not known until
    /// the brain that was started with it says so.
    func speechChoiceChanged() {
        guard var l = list else { return }
        for i in l.voice.indices where l.voice[i].job == "speech" { l.voice[i].in_use = false }
        list = l
    }

    func received(_ c: ProvidersChecked) {
        checking.remove(c.id)
        checked[c.id] = c
    }

    func received(_ p: OllamaProgress) {
        download = p
        if p.state == "done" {  // the new model can be picked now
            set(ProvidersSet(id: "ollama", enabled: true, model: p.model))
            check("ollama")
        } else if !p.running, let list {
            changed(list)  // a restart that waited for the download
        }
    }

    // MARK: - What the user changes

    private func send<T: Encodable>(_ type: String, _ payload: T) {
        guard let data = try? JSONValue.from(payload) else { return }
        problem = nil
        transport(Envelope(type: type, ts: Date().timeIntervalSince1970, data: data))
    }

    func refresh() { transport(Envelope(type: EventType.providersList, ts: Date().timeIntervalSince1970)) }
    func set(_ change: ProvidersSet) { send(EventType.providersSet, change) }
    func turn(_ id: String, on: Bool) { set(ProvidersSet(id: id, enabled: on)) }

    /// The user read `receiver`, exactly as shown, and pressed Allow.
    func allow(_ id: String, receiver: String) {
        send(EventType.providersConsent, ProvidersConsent(id: id, receiver: receiver, accept: true))
    }

    func withdraw(_ id: String) { send(EventType.providersConsent, ProvidersConsent(id: id, accept: false)) }

    func check(_ id: String, ask: Bool? = nil) {
        guard !checking.contains(id) else { return }
        checking.insert(id)
        send(EventType.providersCheck, ProvidersCheck(id: id, ask: ask))
    }

    /// Turns `id` on and puts it first.
    func use(_ id: String) {
        turn(id, on: true)
        if let list, let order = AIList.order(list, moving: id, by: -list.routes.count) { set(ProvidersSet(order: order)) }
    }

    func move(_ id: String, by steps: Int) {
        if let list, let order = AIList.order(list, moving: id, by: steps) { set(ProvidersSet(order: order)) }
    }

    func drop(_ id: String, on target: String) {
        if let list, let order = AIList.order(list, dropping: id, on: target) { set(ProvidersSet(order: order)) }
    }

    /// Only after the user saw `gb` and pressed Download.
    func startDownload(_ model: String, gb: Double) {
        download = OllamaProgress(model: model, state: "downloading", doing: "Starting", share: nil)
        send(EventType.ollamaPull, OllamaPull(model: model, agreedGB: gb))
    }

    func cancelDownload() { transport(Envelope(type: EventType.ollamaCancel, ts: Date().timeIntervalSince1970)) }
}

extension AppState {
    /// This app starts its own brain here, so the AI list on screen is the one in use.
    var usesOwnBrain: Bool { autoStartBrain && BrainLaunch.localEndpoint(brainURL) != nil }

    func wireAI() {
        ai.changed = { [weak self] in self?.aiListChanged($0) }
        ai.needsLink = { [weak self] in self?.openAISettings() }
        aiWatch = ai.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }
    }

    /// A page with AI settings is on screen: start our brain when nothing
    /// runs yet (it gets only the keys the user allowed), then connect. The
    /// connection carries no screen and no voice, so it needs no consent.
    func openAISettings() {
        ai.wanted = true
        guard usesOwnBrain, !quietSessions, case .ok(let url) = brainURLCheck, !ai.link.isOpen else { return }
        if brainIsRunning() { openAILink(); return }
        ensureBrain(url.absoluteString) { [weak self] outcome in
            guard let self else { return }
            switch outcome {
            case .failed(let why): self.ai.problem = why
            case .alreadyRunning where !self.brainIsRunning():
                self.ai.problem = BrainLaunch.foreignListenerNote(url: url.absoluteString)
            default: self.openAILink()
            }
        }
    }

    func openAILink() {
        guard !quietSessions, case .ok(let url) = brainURLCheck, let own = brain.ownerConnection(for: url) else { return }
        ai.link.open(url: own.url, token: own.token)
    }

    /// The brain sent the list: move an older choice once, turn Live on after
    /// its yes, and restart our brain when it should have other keys.
    func aiListChanged(_ list: ProvidersState) {
        if !defaults.bool(forKey: AISettings.movedKey) {
            let moves = AIList.migration(provider: defaults.string(forKey: "provider"), model: defaults.string(forKey: "model"),
                                         pickedForUser: defaults.bool(forKey: "providerPickedForMe"), list: list)
            if moves.isEmpty {  // done: the list has it, or there was nothing to move
                defaults.set(true, forKey: AISettings.movedKey)
                for old in ["provider", "model", "providerPickedForMe", "providerBeforeChatGPT", "modelBeforeChatGPT"] {
                    defaults.removeObject(forKey: old)
                }
            } else if !ai.movingSent {  // once per launch: a refusal is shown, not repeated
                ai.movingSent = true
                moves.forEach { ai.set($0) }
            }
        }
        let live = liveAfterYes && liveService?.accepted == true
        if live { liveAfterYes = false }
        aiKeysChanged()
        if live { turnLiveOn() }  // connects by itself, with the key the restart brings
    }

    /// Restart our brain when the saved keys it should have are not the ones
    /// it has. Never under a task: that waits for the task's end.
    func aiKeysChanged(replaced: Bool = false) {
        guard brainIsRunning(), !firstLook else { return }
        guard replaced || Set(brainAccounts.filter(keyIsSaved)) != keysGiven else {
            restartForKeysWaits = false
            return
        }
        guard current == nil, demo != .running, !ai.busy else { restartForKeysWaits = true; return }
        restartForKeysWaits = false
        brainSettingsChanged()
    }

    func aiTaskEnded() {
        if ai.link.isOpen { ai.refresh() }  // requests left, for the popover
        if restartForKeysWaits { DispatchQueue.main.async { [weak self] in self?.aiKeysChanged(replaced: true) } }
    }

    /// A key was saved or removed. Our brain gets it only when its AI is allowed.
    func keySaved(account: String) {
        AppState.keyPresence.clear()
        objectWillChange.send()
        aiKeysChanged(replaced: brainAccounts.contains(account))
    }

    /// What a report and `openpa doctor` say about the AI in use, without a key.
    var activeForReport: (provider: String, key: String) {
        guard let r = ai.active ?? ai.list?.routes.first(where: \.enabled) else { return ("none", "not-needed") }
        guard let account = AIList.info(r.id)?.keyAccount else { return (r.id, "not-needed") }
        return (r.id, keyIsSaved(account) ? "saved" : "missing")
    }
}

extension AISettings {
    /// A download runs in the brain: a restart would cancel it.
    var busy: Bool { download?.running == true }
}
