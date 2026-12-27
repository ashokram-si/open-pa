import Foundation
import OpenPAClient
import OpenPACore

/// Where a pasted key is: not checked yet, being checked, or the answer.
enum KeyCheckPhase: Equatable {
    case idle, checking(UUID), saveFailed
    case done(KeyCheck.Verdict)
}

/// Editing invalidates the old verdict immediately. Give each submission its
/// own identity because a user can edit a key and then paste the same text again.
struct OnboardingKeyForm {
    private(set) var draft = KeychainDraft()
    private(set) var phase: KeyCheckPhase

    init(phase: KeyCheckPhase = .idle) { self.phase = phase }

    var value: String {
        get { draft.value }
        set {
            guard newValue != draft.value else { return }
            draft.value = newValue
            phase = .idle
        }
    }

    var checking: Bool {
        if case .checking = phase { return true }
        return false
    }

    mutating func beginReplacement() {
        draft.beginReplacement()
        phase = .idle
    }

    mutating func beginCheck() -> UUID? {
        guard draft.canSave, !checking else { return nil }
        let id = UUID()
        phase = .checking(id)
        return id
    }

    /// Returns true only when this draft was written to the Keychain.
    mutating func finish(_ id: UUID, verdict: KeyCheck.Verdict, using persist: (String) -> Bool) -> Bool {
        guard phase == .checking(id) else { return false }
        guard verdict.saves else { phase = .done(verdict); return false }
        return save(verdict, using: persist)
    }

    mutating func saveUnchecked(using persist: (String) -> Bool) -> Bool {
        save(.notVerified, using: persist)
    }

    private mutating func save(_ verdict: KeyCheck.Verdict, using persist: (String) -> Bool) -> Bool {
        let saved = draft.save(using: persist)
        phase = saved ? .done(verdict) : .saveFailed
        return saved
    }
}
