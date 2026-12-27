import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp

/// OPA-oth-1. No real notification is sent: the center is a stand-in.
@MainActor @Suite(.serialized) struct AwayNoticeTests {
    final class Fake {
        var says = true, posts: [String] = [], cleared = 0, idle = 100.0, later: [() -> Void] = []
        var center: AwayNotice.Center {
            .init(allow: { $0(self.says) }, allowed: { $0(self.says) }, post: { self.posts.append($0) }, clear: { self.cleared += 1 })
        }
    }

    func app(on: Bool = true) -> (AppState, Fake) {
        let f = Fake(), s = onboardingState(suite: "io.github.ashokram-si.openpa.away-tests")
        s.away.center = f.center
        s.away.idleSeconds = { f.idle }
        s.away.after = { _, run in f.later.append(run) }
        if on { s.away.set(true) }
        s.brainSession = "b1"
        return (s, f)
    }

    func task(_ s: AppState, _ state: String, outcome: String? = nil, id: String = "1") {
        var t = TaskUpdated(taskID: id, state: state, title: "Mail Ana the salary list", notes: ["Which Ana?"], origin: "user")
        t.outcome = outcome
        s.taskUpdated(t)
    }

    @Test func itIsOffUntilTheUserAndMacOSSayYes() {
        let (s, f) = app(on: false)
        task(s, "active"); task(s, "done", outcome: "completed")
        #expect(!s.away.isOn && f.posts.isEmpty)
        f.says = false
        s.away.set(true)
        #expect(!s.away.isOn && s.away.note == AwayNotice.refused)
        f.says = true
        s.away.set(true)
        #expect(s.away.isOn && s.away.note == nil)
        f.says = false  // turned off in System Settings later
        s.away.check()
        #expect(!s.away.isOn && s.away.note == AwayNotice.refused)
    }

    @Test func itSaysThatATaskEndedOrWaitsAndNothingAboutIt() {
        let (s, f) = app()
        task(s, "active"); task(s, "done", outcome: "completed")
        task(s, "active", id: "2"); task(s, "done", outcome: "needs_input", id: "2")
        task(s, "active", id: "3"); task(s, "stopped", id: "3")
        #expect(f.posts == ["A task has ended.", "A task waits for your answer.", "A task has ended."])
        s.questionShown()
        #expect(f.posts.last == "A task waits for your answer.")
        for p in f.posts { for w in ["Ana", "salary", "Mail"] { #expect(!p.contains(w)) } }
    }

    @Test func notWhileTheUserIsThereAndNotForAStepOfAList() {
        let (s, f) = app()
        f.idle = 3
        task(s, "active"); task(s, "done", outcome: "completed")
        s.questionShown()
        #expect(f.posts.isEmpty && f.later.count == 2)
        f.later.forEach { $0() }  // 30 s later they still use the Mac
        #expect(f.posts.isEmpty)
        f.idle = 100
        task(s, "queued", id: "3"); task(s, "active", id: "2"); task(s, "done", outcome: "completed", id: "2")
        #expect(f.posts.isEmpty)  // the next one starts now
        task(s, "active", id: "3"); task(s, "done", outcome: "completed", id: "3")
        #expect(f.posts == ["A task has ended."])
    }

    @Test func theUserLeftJustBeforeItHappened() {
        let (s, f) = app()
        f.idle = 5
        s.questionShown()
        f.idle = 31
        f.later.removeFirst()()
        #expect(f.posts == ["A task waits for your answer."])
        f.idle = 5
        s.questionShown()
        s.questionOver()  // answered: nothing is left to tell
        f.idle = 31
        f.later.removeFirst()()
        #expect(f.posts.count == 1 && f.cleared == 1)
    }

    @Test func theSameEndIsToldOnce() {
        let (s, f) = app()
        task(s, "active"); task(s, "done", outcome: "completed"); task(s, "done", outcome: "completed")
        #expect(f.posts.count == 1)
    }

    @Test func aLockedScreenShowsOneLineOnlyWhenATaskWaits() {
        let (s, f) = app()
        s.userLeft(true)
        #expect(f.posts.isEmpty)
        s.userLeft(false)
        task(s, "active")
        s.userLeft(true); s.userLeft(true)
        #expect(f.posts == ["Open PA needs you"])
        s.questionShown(); task(s, "done", outcome: "completed")
        #expect(f.posts == ["Open PA needs you"])
        s.userLeft(false)
        #expect(f.cleared == 1)
    }

    @Test func aProgramWithoutABundleHasNone() {
        var ok = true
        AwayNotice.Center.system().allow { ok = $0 }
        #expect(!ok)
    }
}
