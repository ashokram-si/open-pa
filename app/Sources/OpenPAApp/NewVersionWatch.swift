import Foundation
import OpenPACore

/// Looks for a new version while Settings > Startup says so. Off: the brain is
/// not even asked. How often GitHub is asked is the brain's rule, once a day.
final class NewVersionWatch {
    static let every: TimeInterval = 6 * 3600
    private let state: AppState
    private let ask: (@escaping (NewVersion?) -> Void) -> Void
    private var timer: Timer?

    init(state: AppState, ask: @escaping (@escaping (NewVersion?) -> Void) -> Void) {
        self.state = state
        self.ask = ask
    }

    /// `runner`: the brain's own Python, as for the notes.
    convenience init(state: AppState, current: String, runner: @escaping () -> UpdateCheck.Runner?) {
        let work = DispatchQueue(label: "io.github.ashokram-si.openpa.new-version")
        self.init(state: state) { done in
            work.async {
                let out = runner()?.run(NewVersion.arguments(current: current), timeout: 40)
                let found = out.flatMap { NewVersion.parse($0, current: current) }
                DispatchQueue.main.async { done(found) }
            }
        }
    }

    func start() {
        state.tellNewVersionChanged = { [weak self] in self?.look() }
        timer = Timer.scheduledTimer(withTimeInterval: Self.every, repeats: true) { [weak self] _ in self?.look() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 30) { [weak self] in self?.look() }
    }

    func look() {
        guard state.tellNewVersion else { return state.newVersion = nil }
        ask { [weak self] found in
            guard let self else { return }
            // Turned off, or put away with Later, while it looked.
            let show = self.state.tellNewVersion && found?.version != self.state.newVersionSeen
            self.state.newVersion = show ? found : nil
        }
    }
}
