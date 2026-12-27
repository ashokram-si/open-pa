import Foundation
import OpenPACore

/// The settings connection to the brain this app started (protocol/README.md,
/// "The settings connection"): the AI list, its consent and its limits. It has
/// no screen, voice or task, so it may open before the user allowed anyone.
/// Both sides prove the owner token first, as a task session does; a program
/// that can't is told nothing. Callbacks arrive on the main queue.
public final class SettingsLink {
    public var onState: ((ProvidersState) -> Void)?
    public var onChecked: ((ProvidersChecked) -> Void)?
    public var onProgress: ((OllamaProgress) -> Void)?
    /// What the brain refused, in plain words.
    public var onError: ((String) -> Void)?
    /// The connection ended (the brain stopped, or it was not our brain).
    public var onClosed: (() -> Void)?

    private var connection: BrainConnection?
    private var expectedProof: String?
    /// The brain proved it is ours: messages may go out.
    public private(set) var ready = false
    /// Messages asked for before it was ready, in order.
    private var waiting: [Envelope] = []
    /// How long the brain has to answer.
    var answerTimeout: TimeInterval = 10

    public init() {}

    public var isOpen: Bool { connection != nil }

    public func open(url: URL, token: String) {
        guard connection == nil else { return }
        let c = BrainConnection(url: url)
        connection = c
        ready = false
        c.onOpen = { [weak self, weak c] in
            guard let self, let c, self.connection === c else { return }
            let nonce = BrainLaunch.newOwnerToken()
            guard case .object(var data) = (try? JSONValue.from(SessionCreate.settings())) ?? [:] else { return }
            data["owner_nonce"] = .string(nonce)
            data["owner_proof"] = .string(BrainLaunch.ownerProof(token: token, role: .app, nonce: nonce))
            self.expectedProof = BrainLaunch.ownerProof(token: token, role: .brain, nonce: nonce)
            c.send(Envelope(type: EventType.sessionCreate, ts: Date().timeIntervalSince1970, data: .object(data)))
        }
        c.onEvent = { [weak self, weak c] env in
            if let self, let c, self.connection === c { self.received(env) }
        }
        c.onClose = { [weak self, weak c] _ in
            if let self, let c, self.connection === c { self.ended() }
        }
        c.connect()
        DispatchQueue.main.asyncAfter(deadline: .now() + answerTimeout) { [weak self, weak c] in
            if let self, let c, self.connection === c, !self.ready { self.close() }
        }
    }

    public func close() {
        guard let c = connection else { return }
        connection = nil
        c.close()
        c.session.finishTasksAndInvalidate()
        ended()
    }

    /// Sends a message of the AI list; kept until the brain proved itself.
    public func send<T: Encodable>(_ type: String, _ payload: T) {
        guard let data = try? JSONValue.from(payload) else { return }
        send(Envelope(type: type, ts: Date().timeIntervalSince1970, data: data))
    }

    public func send(_ env: Envelope) {
        if ready { connection?.send(env) } else { waiting.append(env) }
    }

    private func ended() {
        connection = nil
        ready = false
        waiting = []
        onClosed?()
    }

    func received(_ env: Envelope) {
        if env.type == EventType.sessionCreated {
            guard let expected = expectedProof, let c = try? env.payload(SessionCreated.self), let proof = c.owner_proof,
                  BrainLaunch.proofsMatch(proof, expected) else { close(); return }
            ready = true
            connection?.send(Envelope(type: EventType.providersList, ts: Date().timeIntervalSince1970))
            waiting.forEach { connection?.send($0) }
            waiting = []
            return
        }
        guard ready else { return }  // nothing counts before the proof
        switch env.type {
        case EventType.providersState: (try? env.payload(ProvidersState.self)).map { onState?($0) }
        case EventType.providersChecked: (try? env.payload(ProvidersChecked.self)).map { onChecked?($0) }
        case EventType.ollamaProgress: (try? env.payload(OllamaProgress.self)).map { onProgress?($0) }
        case EventType.error: (try? env.payload(ErrorEvent.self)).map { onError?($0.message) }
        default: break
        }
    }
}
