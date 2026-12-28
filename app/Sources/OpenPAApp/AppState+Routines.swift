import Foundation
import OpenPAClient
import OpenPACore

/// Saved routines (OPA-mac-13) and routines at a set time (freefall 140).
extension AppState {
    static let routinesKey = "routines"

    static func loadRoutines(_ d: UserDefaults) -> [SavedRoutine] {
        d.data(forKey: routinesKey).flatMap { try? JSONDecoder().decode([SavedRoutine].self, from: $0) } ?? []
    }

    func routinesChanged() {
        if let data = try? JSONEncoder().encode(routines) { defaults.set(data, forKey: Self.routinesKey) }
        session?.routines = namedRoutines
        watchClock()
    }

    var namedRoutines: [NamedRoutine] { routines.map { NamedRoutine(name: $0.name, plan: $0.plan) } }

    /// Keeps the offered steps. Returns why not, or nil.
    func saveRoutine(name: String) -> String? {
        guard let plan = routineOffer else { return "There is nothing to save any more." }
        if let problem = RoutineRules.problem(name: name, in: routines) { return problem }
        routines.append(SavedRoutine(name: RoutineRules.clean(name), plan: plan))
        routineOffer = nil
        return nil
    }

    func setTime(_ minute: Int?, for name: String) {
        guard let i = routines.firstIndex(where: { $0.name == name }) else { return }
        var r = routines[i]
        r.minute = minute
        r.lastDay = RoutineRules.lastDay(afterSetting: minute, now: now())
        r.note = nil
        routines[i] = r
    }

    /// Why this routine can't run now, or nil. `timed`: nobody asked for it at
    /// this moment, so it must not take the keyboard or act without questions.
    func problem(running r: SavedRoutine, timed: Bool) -> String? {
        guard captureMode == .app, privateApp == r.plan.target else {
            return "It works in \(r.plan.target). Turn on Private mode for \(r.plan.target) in Settings > Privacy first."
        }
        if effectiveMode == .guide { return "Guide mode only shows and never acts. Pick another mode first." }
        guard timed else { return nil }
        if effectiveMode != .background { return "At a set time it runs only in Background mode, so it never takes your keyboard." }
        if !confirmRisky { return "At a set time it runs only when Open PA asks before risky steps (Settings > Safety)." }
        if isAway() { return "The screen was locked." }
        if listening || live || !pendingText.isEmpty || TaskBook.activeIndex(session: brainSession, in: tasks) != nil {
            return "Open PA was busy."
        }
        return nil
    }

    func run(_ r: SavedRoutine, timed: Bool = false) {
        if let why = problem(running: r, timed: timed) {
            if timed { note(r.name, "Skipped: \(why)") }
            notify(CompanionNotice(short: timed ? "A routine was skipped" : "The routine can't run now", full: "\(r.name): \(why)"), state: .error)
            return
        }
        timedRoutine = timed ? r.name : nil
        session?.stopsAtQuestion = timed
        if timed { note(r.name, "Started") }
        ask("run \(r.name)", routine: true)
    }

    /// A timed routine that waited for the connection or for an answer about a
    /// company is checked again: the time or the settings may have changed.
    func stillRuns(_ p: PendingText) -> Bool {
        guard let due = p.due else { return true }
        guard let name = timedRoutine else { return false }  // the user came back meanwhile, or it was stopped
        guard let r = routines.first(where: { $0.name == name }) else { endTimedRoutine(); return false }
        let late = now().timeIntervalSince(due) > Double(RoutineRules.lateMinutes * 60)
        guard let why = late ? "Open PA was not connected at that time." : problem(running: r, timed: true) else { return true }
        note(name, "Skipped: \(why)")
        endTimedRoutine()
        return false
    }

    private func note(_ name: String, _ text: String) {
        guard let i = routines.firstIndex(where: { $0.name == name }) else { return }
        routines[i].note = "\(RoutineRules.day(now())): \(text)"
    }

    /// A clock only while a routine has a time: nothing wakes up otherwise.
    func watchClock() {
        guard routines.contains(where: { $0.minute != nil }) else {
            routineClock?.invalidate()
            routineClock = nil
            return
        }
        guard routineClock == nil else { return }
        let t = Timer(timeInterval: 30, repeats: true) { [weak self] _ in MainActor.assumeIsolated { self?.checkRoutines() } }
        t.tolerance = 10
        RunLoop.main.add(t, forMode: .common)
        routineClock = t
    }

    func checkRoutines() {
        let due = RoutineRules.due(routines, now: now()), today = RoutineRules.day(now())
        for r in due.now + due.missed {
            // Marked first: whatever happens next, it starts at most once a day.
            if let i = routines.firstIndex(where: { $0.name == r.name }) { routines[i].lastDay = today }
        }
        for r in due.missed { note(r.name, "Skipped: the Mac was asleep or Open PA was closed.") }
        for r in due.now { run(r, timed: true) }
    }

    /// A timed routine came to a question: the answer was no and it stopped.
    func routineAsked(_ what: String) {
        guard let name = timedRoutine else { return }
        note(name, "Stopped at a question: \(what)")
        endTimedRoutine()
        notify(CompanionNotice(short: "A routine needs you", full: "\(name) stopped at a question: \(what). Run it yourself to answer."), state: .error)
        away.tell(.needsAnswer)
    }

    func endTimedRoutine() {
        timedRoutine = nil
        session?.stopsAtQuestion = false
    }
}
