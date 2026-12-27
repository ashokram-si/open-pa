import AppKit
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// OPA-sec-82: the screen is locked, or another user has the Mac.
@Suite(.serialized) struct ScreenLockTests {
    final class Sent { var all: [Envelope] = [] }

    func session(_ mode: InputMode = .dryRun) -> (ClientSession, Sent) {
        var cfg = SessionConfig()
        cfg.mode = mode
        cfg.captureEnabled = false
        cfg.inputTap = false
        let s = ClientSession(config: cfg, overlay: nil)
        let sent = Sent()
        s.connection.sentTap = { sent.all.append($0) }
        return (s, sent)
    }

    func event<T: Encodable>(_ type: String, _ v: T) throws -> Envelope { Envelope(type: type, ts: 0, data: try JSONValue.from(v)) }

    func run(_ s: ClientSession, _ lines: [String], mode: String = "dry-run") throws {
        let cmds = lines.enumerated().map { WireCommand(cmdID: "c-\($0.offset)-\(UUID().uuidString)", line: $0.element, mode: mode) }
        s.handle(try event(EventType.commands, CommandsEvent(cmds: cmds)))
    }

    func results(_ sent: Sent) throws -> [CommandResult] {
        try sent.all.filter { $0.type == EventType.commandResults }.flatMap { try $0.payload(CommandResults.self).results }
    }

    @MainActor @Test func theBrainIsToldFirstAndNoLineRuns() async throws {
        let (s, sent) = session()
        s.setAway(true)
        #expect(sent.all.map(\.type) == [EventType.screenLock])
        try run(s, ["click 10 10", "type \"x\""])
        for _ in 0..<500 where try results(sent).count < 2 { try await Task.sleep(nanoseconds: 3_000_000) }
        let got = try results(sent)
        #expect(got.map(\.error) == [ClientSession.heldAway, ClientSession.heldAway] && !got.contains { $0.ok })
        #expect(s.simulation.held.isEmpty)
        s.close()
    }

    @Test func nothingSeenHeardOrAnsweredGoesOut() throws {
        let (s, sent) = session()
        s.setAway(true)
        sent.all.removeAll()
        var said: [String] = []
        s.events.error = { said.append($0.code) }
        s.sendText("hi")
        #expect(said == ["screen_locked"], "the user is told")
        s.publishState(force: true)
        s.send(EventType.axElements, [String: String]())
        s.send(EventType.confirmReply, ConfirmReply(confirmID: "a", approved: true))
        s.requestUndo(task: nil)
        s.startCapture()
        s.continueTask()
        #expect(sent.all.isEmpty && s.capturer == nil)
        s.userStop()
        #expect(sent.all.map(\.type) == [EventType.inputNack], "Stop always works")

        s.setAway(false)
        s.continueTask()
        #expect(sent.all.suffix(2).map(\.type) == [EventType.screenLock, EventType.taskContinue])
        s.close()
    }

    @Test func aLineUnderWayPostsNothingMoreButLetsGo() {
        let poster = RecordingPoster()
        let e = Executor(mode: .drive, poster: poster)
        var left = false
        e.userLeft = { left }
        let down = OSEvent(.keyDown, key: "shift")
        try? e.postAll([down], to: .system)
        left = true
        #expect(throws: Executor.UserLeft.self) { try e.postAll([OSEvent(.unicode, text: "secret")], to: .system) }
        #expect(!poster.log.contains { $0.0.kind == .unicode })
        #expect(poster.log.contains { $0.0.kind == .keyUp } && e.held.isEmpty)
    }

    /// OPA-sec-84: held between two steps, so no line is there to let go.
    @Test func aHeldKeyIsLetGoAtTheLock() throws {
        let poster = RecordingPoster()
        var cfg = SessionConfig()
        cfg.mode = .drive
        cfg.captureEnabled = false
        cfg.inputTap = false
        let s = ClientSession(config: cfg, overlay: nil, poster: poster)
        try s.executor.postAll([OSEvent(.keyDown, key: "shift"), OSEvent(.mouseDown, x: 5, y: 6), OSEvent(.mouseDrag, x: 90, y: 90)], to: .system)
        poster.clear()
        s.setAway(true)
        s.work.sync {}
        #expect(poster.log.map(\.0.kind) == [.mouseDrag, .mouseUp, .keyUp] && s.executor.held.isEmpty)
        #expect(poster.log[1].0.x == 5 && poster.log[1].0.y == 6, "back where it was picked up")
        s.close()
    }

    @Test func aQuestionGoesAwayWithoutAnAnswer() {
        let m = BuddyModel()
        var answers = 0
        m.onConfirm = { _, _, _ in answers += 1 }
        m.requestConfirm(id: "a", summary: "Send", countdown: 60)
        m.withdrawConfirm()
        #expect(m.confirm == nil && answers == 0)
    }

    @Test func theUserIsBackOnlyWhenLockAndSwitchAreOver() {
        let locks = NotificationCenter(), users = NotificationCenter()
        var said: [Bool] = []
        let w = LockWatch(locks: locks, users: users) { said.append($0) }
        users.post(name: NSWorkspace.sessionDidResignActiveNotification, object: nil)
        locks.post(name: LockWatch.lockedName, object: nil)
        users.post(name: NSWorkspace.sessionDidBecomeActiveNotification, object: nil)
        #expect(said.last == true)
        locks.post(name: LockWatch.unlockedName, object: nil)
        #expect(said.last == false)
        withExtendedLifetime(w) {}
        #expect(LockWatch.isAway(["CGSSessionScreenIsLocked": true]) && LockWatch.isAway([kCGSessionOnConsoleKey as String: false]))
        #expect(!LockWatch.isAway([kCGSessionOnConsoleKey as String: true]) && !LockWatch.isAway(nil))
    }
}
