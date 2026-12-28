import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp
@testable import OpenPAClient

/// OPA-mac-13 and freefall 140. No brain runs: what the app sends is read.
@MainActor @Suite(.serialized) struct RoutineTests {
    final class Sent { var all: [Envelope] = []
        func of(_ type: String) -> [Envelope] { all.filter { $0.type == type } } }

    static let plan = try! JSONDecoder().decode(RoutinePlan.self, from: Data("""
    {"request": "search invoices", "target": "FixtureApp", "steps": [{"action": "press", "role": "AXButton", "label": "Export"},
     {"action": "type", "role": "AXSearchField", "label": "Search", "word": 2}, {"action": "plan"}]}
    """.utf8))

    func at(_ h: Int, _ m: Int, day: Int = 28) -> Date {
        Calendar.current.date(from: DateComponents(year: 2026, month: 12, day: day, hour: h, minute: m))!
    }

    func make(_ mode: InputMode = .background) -> (AppState, Sent) {
        let suite = "io.github.ashokram-si.openpa.routine-tests"
        let store = UserDefaults(suiteName: suite)!
        store.removePersistentDomain(forName: suite)
        let s = onboardingState(suite: suite), sent = Sent()
        s.captureMode = .app
        s.privateApp = "FixtureApp"
        s.mode = mode
        s.isAway = { false }
        s.readPermissions = { .init(screenRecording: true, accessibility: true, microphone: .allowed) }
        s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: false)))
        let session = ClientSession(config: SessionConfig(), overlay: s.overlay)
        session.connection.sentTap = { sent.all.append($0) }
        s.session = session
        s.wire(session)
        s.status = .connected
        return (s, sent)
    }

    func timed(_ s: AppState, _ minute: Int) {
        s.routines = [SavedRoutine(name: "weekly report", plan: Self.plan, minute: minute)]
    }

    @Test func aNameIsCheckedAndUsedOnce() {
        let one = [SavedRoutine(name: "Weekly  Report", plan: Self.plan)]
        #expect(RoutineRules.problem(name: "weekly report", in: one) != nil)
        #expect(RoutineRules.problem(name: "  ", in: []) != nil && RoutineRules.problem(name: "a\u{200D}b", in: []) != nil)
        #expect(RoutineRules.clean(" a\u{A0}b\n c ") == "a b c")
        #expect(RoutineRules.problem(name: String(repeating: "a", count: 81), in: []) != nil)
        #expect(RoutineRules.problem(name: "daily report", in: one) == nil)
        #expect(RoutineRules.steps(Self.plan) == ["Press \u{201C}Export\u{201D}", "Type \u{201C}invoices\u{201D} in \u{201C}Search\u{201D}", "Let the AI do the next part"])
    }

    @Test func aTimeIsNeverMadeUpLaterAndComesOnceADay() {
        let r = SavedRoutine(name: "a", plan: Self.plan, minute: 9 * 60)
        func due(_ h: Int, _ m: Int, _ r: SavedRoutine) -> [Int] {
            let d = RoutineRules.due([r], now: at(h, m)); return [d.now.count, d.missed.count]
        }
        #expect(due(8, 59, r) == [0, 0] && due(9, 0, r) == [1, 0] && due(9, 1, r) == [1, 0])
        #expect(due(9, 2, r) == [0, 1] && due(23, 0, r) == [0, 1])
        var done = r
        done.lastDay = RoutineRules.day(at(9, 0))
        #expect(due(9, 1, done) == [0, 0])
        #expect(RoutineRules.due([done], now: at(9, 0, day: 29)).now.count == 1)
        // Set at 10:00 for 09:00: tomorrow, neither now nor "missed".
        #expect(RoutineRules.lastDay(afterSetting: 540, now: at(10, 0)) == "2026-12-28" && RoutineRules.lastDay(afterSetting: 540, now: at(8, 0)) == nil)
    }

    @Test func savedStepsAreOfferedKeptAndSentToTheBrain() throws {
        let (s, sent) = make()
        var t = TaskUpdated(taskID: "1", state: "done", title: "search invoices", origin: "user")
        t.routine = Self.plan
        s.taskUpdated(t)
        #expect(s.routineOffer == Self.plan)
        #expect(s.saveRoutine(name: "") != nil && s.routines.isEmpty)
        #expect(s.saveRoutine(name: " invoices ") == nil && s.routineOffer == nil)
        #expect(AppState.loadRoutines(s.defaults).map(\.name) == ["invoices"])
        #expect(s.session?.capabilities.contains("routines") == true)
        #expect(s.session?.routines?.map(\.name) == ["invoices"])
        #expect(sent.of(EventType.routinesSet).isEmpty, "a brain that did not say it takes routines gets none")
    }

    @Test func aNewSessionGetsTheListBeforeTheWaitingRequest() throws {
        let (s, sent) = make()
        timed(s, 540)
        s.pendingText = [PendingText(text: "run weekly report", routine: true)]
        let session = try #require(s.session)
        session.handle(Envelope(type: EventType.sessionCreated, ts: 0, data: .object(["session": .string("x"), "routines": .bool(true)])))
        let kinds = sent.all.map(\.type).filter { $0 == EventType.routinesSet || $0 == EventType.inputTextAppend }
        #expect(kinds == [EventType.routinesSet, EventType.inputTextAppend])
        s.routines = []
        #expect(try sent.of(EventType.routinesSet).last?.payload(RoutinesSet.self).routines.isEmpty == true, "deleted here, gone there")
        session.close()
    }

    @Test func runSendsOnlyTheSavedName() throws {
        let (s, sent) = make()
        timed(s, 540)
        s.run(s.routines[0])
        let ask = try #require(sent.of(EventType.inputTextAppend).last).payload(InputTextAppend.self)
        #expect(ask.text == "run weekly report" && ask.routine_only == true)
        #expect(s.session?.stopsAtQuestion == false && s.timedRoutine == nil)
    }

    @Test func atItsTimeItRunsOnce() {
        let (s, sent) = make()
        timed(s, 540)
        s.now = { self.at(9, 0) }
        s.checkRoutines()
        s.checkRoutines()
        #expect(sent.of(EventType.inputTextAppend).count == 1 && s.session?.stopsAtQuestion == true)
        #expect(s.routines[0].note == "2026-12-28: Started")
        s.taskUpdated(TaskUpdated(taskID: "1", state: "done", title: "run weekly report", origin: "user"))
        #expect(s.timedRoutine == nil && s.session?.stopsAtQuestion == false)
    }

    @Test func oneThatWaitedForTheConnectionIsCheckedAgain() throws {
        let cases: [(String, Bool, (AppState) -> Void)] = [
            ("at once", true, { _ in }), ("a minute later", true, { $0.now = { self.at(9, 1) } }),
            ("hours later", false, { $0.now = { self.at(15, 0) } }), ("no questions", false, { $0.confirmRisky = false }),
            ("another mode", false, { $0.mode = .dryRun }), ("deleted", false, { $0.routines = [] }),
        ]
        for (name, runs, change) in cases {
            let (s, sent) = make()
            timed(s, 540)
            s.now = { self.at(9, 0) }
            s.status = .connecting
            s.checkRoutines()
            #expect(s.pendingText.first?.due != nil && sent.of(EventType.inputTextAppend).isEmpty, "\(name)")
            let session = try #require(s.session)
            change(s)
            s.session = session
            s.status = .connecting
            session.handle(Envelope(type: EventType.sessionCreated, ts: 0, data: .object(["session": .string("x"), "routines": .bool(true)])))
            #expect((sent.of(EventType.inputTextAppend).count == 1) == runs, "\(name)")
            #expect((s.timedRoutine != nil) == runs, "\(name)")
            session.close()
        }
    }

    @Test func itIsSkippedWhenItCouldSurpriseTheUser() {
        let cases: [(String, (AppState) -> Void)] = [
            ("locked", { $0.isAway = { true } }), ("another app", { $0.privateApp = "Notes" }), ("whole screen", { $0.captureMode = .screen }),
            ("no questions", { $0.confirmRisky = false }), ("guide", { $0.mode = .guide }), ("dry run", { $0.mode = .dryRun }),
            ("busy", { $0.taskUpdated(TaskUpdated(taskID: "9", state: "active", title: "other", origin: "user")) }),
        ]
        for (name, change) in cases {
            let (s, sent) = make()
            timed(s, 540)
            change(s)
            s.now = { self.at(9, 0) }
            s.checkRoutines()
            #expect(!sent.of(EventType.inputTextAppend).contains { (try? $0.payload(InputTextAppend.self).routine_only) == true }, "\(name)")
            #expect(s.routines[0].note?.contains("Skipped") == true, "\(name)")
            #expect(s.timedRoutine == nil, "\(name)")
        }
    }

    @Test func aQuestionGetsANoAndEndsIt() throws {
        let (s, sent) = make()
        timed(s, 540)
        s.now = { self.at(9, 0) }
        s.checkRoutines()
        let session = try #require(s.session)
        session.confirm(ConfirmRequest(confirmID: "c1", cmdID: nil, summary: "press Send", countdown: 5))
        let reply = try #require(sent.of(EventType.confirmReply).last).payload(ConfirmReply.self)
        #expect(reply.confirm_id == "c1" && reply.approved == false && session.stopped)
        #expect(s.routines[0].note == "2026-12-28: Stopped at a question: press Send" && s.overlay.model.confirm == nil)
        #expect(session.stopsAtQuestion == false, "the next task asks the user as always")
    }

    @Test func whatTheUserAsksNextMayAskThem() {
        let (s, _) = make()
        timed(s, 540)
        s.now = { self.at(9, 0) }
        s.checkRoutines()
        s.ask("open the report")
        #expect(s.timedRoutine == nil && s.session?.stopsAtQuestion == false)
    }

    @Test func noClockRunsWithoutATime() {
        let (s, _) = make()
        s.routines = [SavedRoutine(name: "a", plan: Self.plan)]
        #expect(s.routineClock == nil)
        s.setTime(540, for: "a")
        #expect(s.routineClock != nil)
        s.setTime(nil, for: "a")
        #expect(s.routineClock == nil)
    }
}
