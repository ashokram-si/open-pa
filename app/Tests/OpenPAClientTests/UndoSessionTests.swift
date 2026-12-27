import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// The undo messages through a whole session, over a fake app: no real app
/// is read, opened or closed.
@Suite(.serialized) struct UndoSessionTests {
    final class Sent { var all: [Envelope] = [] }

    func waitUntil(_ timeout: Double = 30, _ cond: () -> Bool) async {
        let end = Date().addingTimeInterval(timeout)
        while !cond() && Date() < end { try? await Task.sleep(nanoseconds: 3_000_000) }
    }

    /// `mac` answers with its own clock unless a test needs real time.
    func session(_ mac: FakeMac, find: @escaping (Command) -> UndoReader<FakeControl>.Subject,
                 real: Bool = false) -> (ClientSession, UndoDesk<FakeControl>, Sent) {
        var cfg = SessionConfig()
        cfg.mode = .background
        cfg.captureEnabled = false
        cfg.inputTap = false
        let s = ClientSession(config: cfg, overlay: nil)
        var r = mac.reader
        if real {
            r.now = { ProcessInfo.processInfo.systemUptime }
            r.sleep = { usleep(useconds_t($0 * 1_000_000)) }
        }
        let desk = UndoDesk(reader: r, prepareOn: s.work) { c, _, _ in find(c) }
        s.undo = desk
        let sent = Sent()
        s.connection.sentTap = { sent.all.append($0) }
        return (s, desk, sent)
    }

    func event<T: Encodable>(_ type: String, _ v: T) throws -> Envelope { Envelope(type: type, ts: 0, data: try JSONValue.from(v)) }
    func cmd(_ line: String, journal: String? = nil) -> WireCommand {
        var w = WireCommand(cmdID: "c-\(UUID().uuidString)", line: line, mode: "background")
        w.journal_id = journal
        return w
    }

    @MainActor @Test func anAppOpenIsPreparedRunAndUndone() async throws {
        let mac = FakeMac([])
        let path = "/Applications/Notes.app"
        let (s, _, sent) = session(mac, find: { _ in .open(.app(path: path)) })
        s.executor.resolveOpen = { _ in .app(path: path) }
        s.executor.runningPID = { mac.paths[$0] }
        s.executor.performOpen = { _, _ in
            mac.bundles[50] = "com.example.notes"
            mac.who[50] = ProcessIdentity(pid: 50, startSec: 2000, startUsec: 0)
            mac.paths[path] = 50
            return nil
        }
        s.handle(try event(EventType.undoPrepare, UndoPrepare(id: "j1", cmd: cmd("open \"Notes\""))))
        await waitUntil { sent.all.count == 1 }
        let p = try #require(sent.all.first).payload(UndoPrepared.self)
        #expect(sent.all[0].type == EventType.undoPrepared && p.restorable && p.before == false)
        s.queue = [cmd("open \"Notes\"", journal: "j1")]
        s.pump()
        await waitUntil { sent.all.count == 2 }
        let result = try #require(sent.all.last).payload(CommandResults.self).results[0]
        var opened = try #require(p.target)
        #expect(opened.pid == nil && opened.started == nil)
        opened.pid = 50
        opened.started = 2000
        #expect(result.ok && result.undo == UndoOutcome(id: "j1", after: true, outcome: "done", target: opened))
        // On the wire the process number is a whole number: the brain takes nothing else.
        let wire = String(decoding: try JSONEncoder().encode(opened), as: UTF8.self)
        #expect(wire.contains("\"pid\":50,") || wire.contains("\"pid\":50}"))
        mac.onQuit = { mac.who[$0] = nil; mac.paths = [:] }
        s.handle(try event(EventType.undoRestore, UndoRestore(id: "r-7", target: try #require(p.target), kind: "app", expect: true, value: false)))
        await waitUntil { sent.all.count == 3 }
        #expect(try #require(sent.all.last).payload(UndoRestored.self) == UndoRestored(id: "r-7", outcome: "undone", now: false))
        #expect(mac.quits == [50])
    }

    /// Open PA restarted: a new session remembers no launch, only the target
    /// from the journal. Another process of the app is left open.
    @MainActor @Test func anAppOpenedBeforeARestartIsClosed() async throws {
        let mac = FakeMac([])
        let path = "/Applications/Notes.app"
        mac.paths[path] = 50
        mac.bundles[50] = "com.example.notes"
        mac.who[50] = ProcessIdentity(pid: 50, startSec: 2000, startUsec: 0)
        mac.onQuit = { mac.who[$0] = nil; mac.paths = [:] }
        let (s, _, sent) = session(mac, find: { _ in .open(.app(path: path)) })
        s.executor.runningPID = { mac.paths[$0] }
        var t = UndoTarget(app: "App", bundle: "com.example.notes", pid: 51, started: 2000, role: "AXApplication", identifier: path)
        s.handle(try event(EventType.undoRestore, UndoRestore(id: "r1", target: t, kind: "app", expect: true, value: false)))
        await waitUntil { sent.all.count == 1 }
        #expect(try #require(sent.all.last).payload(UndoRestored.self).outcome == "gone")
        #expect(mac.quits.isEmpty)
        t.pid = 50
        s.handle(try event(EventType.undoRestore, UndoRestore(id: "r2", target: t, kind: "app", expect: true, value: false)))
        await waitUntil { sent.all.count == 2 }
        #expect(try #require(sent.all.last).payload(UndoRestored.self) == UndoRestored(id: "r2", outcome: "undone", now: false))
        #expect(mac.quits == [50])
    }

    @MainActor @Test func aValueThatMovedStopsTheLineBeforeItTypes() async throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let mac = FakeMac([field])
        let (s, _, sent) = session(mac, find: { _ in .keys({ field }) })
        s.handle(try event(EventType.undoPrepare, UndoPrepare(id: "j1", cmd: cmd("type \"b\""))))
        await waitUntil { sent.all.count == 1 }
        field.value = "the user typed"
        s.queue = [cmd("type \"b\"", journal: "j1")]
        s.pump()
        await waitUntil { sent.all.count == 2 }
        let result = try #require(sent.all.last).payload(CommandResults.self).results[0]
        #expect(!result.ok && result.error == "stale_target")
        #expect(result.undo?.outcome == "failed" && s.executor.postedCount == 0)
    }

    /// The promise is an answer within 0.6 s, however long the app hangs. The
    /// timer is the test's own, so a busy computer cannot change the result:
    /// what counts is what was asked of the timer, and that the answer needs
    /// nothing else, least of all the read, which is still hanging.
    @MainActor @Test func aHungAppAnswersInTimeAndOffTheMainThread() async throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let gate = DispatchSemaphore(value: 0), reading = DispatchSemaphore(value: 0)
        nonisolated(unsafe) var onMain = false
        field.onRead = {
            onMain = onMain || Thread.isMainThread
            reading.signal()
            gate.wait()
        }
        let (s, desk, sent) = session(FakeMac([field]), find: { _ in .keys({ field }) }, real: true)
        var timers: [(delay: Double, fire: () -> Void)] = []
        desk.timer = { timers.append(($0, $1)) }
        s.handle(try event(EventType.undoPrepare, UndoPrepare(id: "j1", cmd: cmd("type \"b\""))))
        // Set before the read starts, and it leaves half the promise for the way back.
        #expect(timers.count == 1 && timers[0].delay == 0.28 && timers[0].delay <= 0.6 / 2)
        await waitUntil { reading.wait(timeout: .now()) == .success }
        #expect(sent.all.isEmpty)
        try #require(timers.first).fire()
        await waitUntil { !sent.all.isEmpty }
        #expect(try #require(sent.all.first).payload(UndoPrepared.self) == UndoPrepared(id: "j1", restorable: false, reason: "timeout"))
        #expect(!onMain)
        // The late read is thrown away, not sent.
        for _ in 0..<50 { gate.signal() }
        desk.queue.sync {}
        await withCheckedContinuation { c in DispatchQueue.main.async { c.resume() } }
        #expect(sent.all.count == 1)
    }

    /// The app's own timer: it fires by itself, off the main thread, never early.
    @Test func theDeadlineTimerFiresOffTheMainThread() async {
        let desk = UndoDesk(reader: FakeMac([]).reader, prepareOn: DispatchQueue(label: "test")) { _, _, _ in .nothing }
        let start = DispatchTime.now().uptimeNanoseconds
        let main = await withCheckedContinuation { c in desk.timer(0.02) { c.resume(returning: Thread.isMainThread) } }
        #expect(!main && DispatchTime.now().uptimeNanoseconds - start >= 20_000_000)
    }

    @MainActor @Test func stopDuringACaptureAnswersStopped() async throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let gate = DispatchSemaphore(value: 0), reading = DispatchSemaphore(value: 0)
        field.onRead = {
            reading.signal()
            gate.wait()
        }
        let (s, desk, sent) = session(FakeMac([field]), find: { _ in .keys({ field }) }, real: true)
        desk.deadline = 20
        s.handle(try event(EventType.undoPrepare, UndoPrepare(id: "j1", cmd: cmd("type \"b\""))))
        await waitUntil { reading.wait(timeout: .now()) == .success }
        s.userStop()  // returns while the read still hangs: Stop never waits for it
        gate.signal()
        gate.signal()
        let answers = { sent.all.filter { $0.type == EventType.undoPrepared } }
        await waitUntil { !answers().isEmpty }
        #expect(try #require(answers().first).payload(UndoPrepared.self) == UndoPrepared(id: "j1", restorable: false, reason: "stopped"))
        #expect(field.changes == 0)
    }

    @MainActor @Test func stopDuringARestoreChangesNothingMore() async throws {
        let field = FakeControl("AXTextField", "Name", value: "ab")
        let gate = DispatchSemaphore(value: 0), reading = DispatchSemaphore(value: 0)
        let mac = FakeMac([field])
        let target = UndoTarget(app: "App", bundle: "com.example.app", pid: 41, started: 1000.5, window: "Main", role: "AXTextField",
                                label: "Name", path: "0")
        field.onRead = {
            reading.signal()
            gate.wait()
        }
        let (s, _, sent) = session(mac, find: { _ in .nothing }, real: true)
        let ask = UndoRestore(id: "j1", target: target, kind: "text", expect: "ab", value: "a")
        s.handle(try event(EventType.undoRestore, ask))
        await waitUntil { reading.wait(timeout: .now()) == .success }
        s.userStop()
        for _ in 0..<10 { gate.signal() }
        let answers = { sent.all.filter { $0.type == EventType.undoRestored } }
        await waitUntil { !answers().isEmpty }
        #expect(try #require(answers().first).payload(UndoRestored.self).outcome == "failed")
        #expect(field.changes == 0 && field.value == "ab")
        // Stopped: the rest is refused until the user asks again.
        s.handle(try event(EventType.undoRestore, ask))
        #expect(answers().count == 2 && field.changes == 0)
        field.onRead = {}
        s.requestUndo(task: nil)
        s.handle(try event(EventType.undoRestore, ask))
        await waitUntil { answers().count == 3 }
        #expect(field.value == "a")
    }

    @MainActor @Test func aBrokenMessageIsAnsweredAndChangesNothing() throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let (s, _, sent) = session(FakeMac([field]), find: { _ in .keys({ field }) })
        s.handle(Envelope(type: EventType.undoPrepare, ts: 0, data: ["id": "j1"]))
        s.handle(Envelope(type: EventType.undoRestore, ts: 0, data: ["id": "j2", "kind": "text"]))
        #expect(try sent.all[0].payload(UndoPrepared.self) == UndoPrepared(id: "j1", restorable: false, reason: "bad_message"))
        #expect(try sent.all[1].payload(UndoRestored.self) == UndoRestored(id: "j2", outcome: "failed"))
        var shown = 0
        s.events.receipt = { _ in shown += 1 }
        s.handle(Envelope(type: EventType.receiptShow, ts: 0, data: ["receipt": ["task": "t"]]))
        #expect(shown == 0 && sent.all.count == 2)
    }

    @MainActor @Test func theButtonsSendWhatTheContractSays() throws {
        let (s, _, sent) = session(FakeMac([]), find: { _ in .nothing })
        s.requestUndo(task: nil)
        s.requestUndo(task: "t1")
        s.keepTask("t1")
        s.startAgain("t1")
        s.getReceipt("t1")
        s.startDemo()
        #expect(sent.all.map(\.type) == ["undo.request", "undo.request", "undo.keep", "task.again", "receipt.get", "demo.start"])
        #expect(sent.all[0].data == ["scope": "last", "task": nil] && sent.all[1].data == ["scope": "task", "task": "t1"])
        #expect(sent.all[2].data == ["task": "t1"] && sent.all[3].data == ["task": "t1"] && sent.all[4].data == ["task": "t1"] && sent.all[5].data == [:])
    }
}
