import ApplicationServices
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// Background input that an app drops must not be reported as done
/// (freefall 214 and 1297). Only stubs and a recording poster.
@Suite struct BackgroundDeliveryTests {
    static let mapping = BackgroundWebClickTests.mapping

    func executor() -> (Executor, RecordingPoster) {
        let poster = RecordingPoster()
        let ex = Executor(mode: .background, poster: poster)
        ex.resolveOpen = { _ in .app(path: "/tmp/FixtureApp.app") }
        ex.performOpen = { _, _ in nil }
        ex.runningPID = { _ in 42 }
        ex.typesIntoSecureField = { false }
        _ = ex.execute(.open(target: "FixtureApp"), mapping: nil)  // input goes to the stub pid
        ex.webContentApp = { _ in false }
        ex.axClickAt = { _, _, _, _ in nil }
        ex.axTypeSettleTimeout = 0.02
        ex.typedReadback = { _ in 0.05 }
        return (ex, poster)
    }

    /// A field that shows the posted text after `reads` looks (nil: never).
    func field(secure: Bool = false, readable: Bool = true, shows reads: Int? = nil, caret: Bool = false) -> Executor.AXTextField {
        final class State { var looks = 0 }
        let s = State()
        let arrived = { reads.map { s.looks > $0 } ?? false }
        var f = Executor.AXTextField(isSecure: secure, readValue: {
            #expect(!secure, "a password field was read")
            s.looks += 1
            return readable ? (arrived() && !caret ? "old new" : "old") : nil
        }, isSettable: { _ in false }, set: { _, _ in false })
        f.readRange = { NSRange(location: caret && arrived() ? 3 : 0, length: caret && !arrived() ? 3 : 0) }
        return f
    }

    func type(_ f: Executor.AXTextField?) -> (ExecOutcome, RecordingPoster) {
        let (ex, poster) = executor()
        ex.typedField = { _ in f }
        return (ex.execute(.type(text: "new"), mapping: nil), poster)
    }

    @Test func typedKeysThatChangeNothingAreNotReportedDone() {
        let (out, poster) = type(field())
        #expect(!out.ok && out.error?.hasPrefix("type_no_effect") == true, "\(out)")
        #expect(!poster.log.isEmpty)
    }

    @Test func typedKeysThatArriveLateAreDone() {
        let (out, _) = type(field(shows: 2))
        #expect(out.ok && out.via == "pid-events")
    }

    /// The same words typed over themselves: only the selection changes.
    @Test func typingTheSelectedWordsAgainIsDone() {
        let (out, _) = type(field(shows: 1, caret: true))
        #expect(out.ok)
    }

    /// Nothing to compare: typing again could write the text twice, so this is
    /// not called a failure, and it says that nobody checked.
    @Test func aFieldThatCannotBeReadIsNotCalledAFailure() {
        for f in [field(readable: false), nil] {
            let (out, _) = type(f)
            #expect(out.ok && out.observed["unchecked"] != nil)
        }
        let (secret, _) = type(field(secure: true))
        #expect(secret.ok)
    }

    func click(_ row: Executor.AXRowTarget?) -> (ExecOutcome, RecordingPoster) {
        let (ex, poster) = executor()
        ex.rowAt = { _, _ in row }
        return (ex.execute(.click(x: 50, y: 50, button: .left, count: 1), mapping: Self.mapping), poster)
    }

    @Test func aSidebarRowIsSelectedThroughAccessibility() {
        var selected = false
        let (out, poster) = click(.init(isSelected: { selected }, select: { selected = true; return true }))
        #expect(out.ok && out.via == "ax-select" && selected)
        #expect(poster.log.isEmpty)
    }

    @Test func aRowThatStaysUnselectedIsNotReportedDone() {
        let (out, poster) = click(.init(isSelected: { false }, select: { true }))
        #expect(!out.ok && out.error?.hasPrefix("click_no_effect") == true, "\(out)")
        #expect(!poster.log.isEmpty)  // the events were tried too
    }

    @Test func aRowThatTakesTheEventsOrDoesNotSayIsDone() {
        var looks = 0
        #expect(click(.init(isSelected: { looks += 1; return looks > 3 }, select: { true })).0.ok)
        #expect(click(.init(isSelected: { false }, select: { false })).0.ok)  // a row nobody can select
        #expect(click(.init(isSelected: { nil }, select: { false })).0.ok)
        #expect(click(.init(isSelected: { true }, select: { Issue.record("already selected"); return true })).0.ok)
        #expect(click(nil).0.ok)
    }
}
