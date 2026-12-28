import CoreGraphics
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// X02 on a simulated Mac: Stop at 50 different moments of a typed line, a
/// drag that carries a file, an AI wait and a frozen brain. Events go to a
/// recorder that takes as long as real ones; nothing reaches this Mac.
@MainActor @Suite(.serialized) struct StopDrillTests {
    static let tries = 50
    static let limitMs = 200.0

    /// Takes the time real input takes, and remembers when each event went out.
    final class SlowPoster: EventPoster, @unchecked Sendable {
        private let lock = NSLock()
        private var log: [(event: OSEvent, at: TimeInterval)] = []
        var events: [(event: OSEvent, at: TimeInterval)] { lock.withLock { log } }

        func post(_ e: OSEvent, to target: PostTarget) throws {
            if e.kind == .sleep {
                usleep(useconds_t(max(0, e.ms)) * 1000)
                return
            }
            lock.withLock { log.append((e, ProcessInfo.processInfo.systemUptime)) }
            usleep(2000)
        }
    }

    func session() -> (ClientSession, SlowPoster) {
        var cfg = SessionConfig()
        cfg.mode = .drive
        cfg.driveConsent = true
        cfg.captureMode = .screen
        cfg.confirmations = false
        cfg.inputTap = false
        cfg.captureEnabled = false
        let poster = SlowPoster()
        let s = ClientSession(config: cfg, poster: poster)
        s.frontPID = { 999 }
        let e = s.executor
        e.frontmostPID = { 999 }
        e.ownWindowAt = { _ in false }
        e.commandBoxHasKeyboard = { false }
        e.typesIntoSecureField = { false }
        return (s, poster)
    }

    let picture = Mapping(shotW: 1000, shotH: 1000,
                          display: DisplayGeometry(id: 1, x: 0, y: 0, widthPt: 1000, heightPt: 1000, scale: 1))

    func see(_ s: ClientSession) {
        s.frames[1] = picture
        s.history.record(seq: 1, ts: s.clock.now(), changedRect: nil, changedRects: [])
    }

    func run(_ s: ClientSession, _ lines: [String]) {
        see(s)
        s.queue += lines.enumerated().map { WireCommand(cmdID: "c\($0.offset)", line: $0.element, frameSeq: 1, mode: "drive") }
        s.pump()
    }

    struct Try {
        var midLine = false
        var lastInputMs = 0.0
        var after: [OSEvent] = []
        var all: [OSEvent] = []
    }

    /// Stop after `delay` ms, then look long enough to catch anything late.
    func stop(_ s: ClientSession, _ poster: SlowPoster, afterMs delay: Double, planned: Int) async throws -> Try {
        try await Task.sleep(for: .microseconds(Int(delay * 1000)))
        let before = poster.events.count
        let at = ProcessInfo.processInfo.systemUptime
        s.userStop()
        // On a busy Mac this thread may wait between the two lines above. The
        // time counts from the first, what still goes out from the second.
        let told = ProcessInfo.processInfo.systemUptime
        try await Task.sleep(for: .milliseconds(25))
        let all = poster.events
        let late = all.filter { $0.at > at }
        return Try(midLine: before > 0 && before < planned, lastInputMs: late.last.map { ($0.at - at) * 1000 } ?? 0,
                   after: late.filter { $0.at > told }.map(\.event), all: all.map(\.event))
    }

    func report(_ name: String, _ tries: [Try]) {
        let ms = tries.map(\.lastInputMs).sorted()
        let mid = tries.filter(\.midLine).count
        print("X02 mac \(name): \(tries.count) tries, \(mid) mid-line, stop to last input "
            + String(format: "median %.1f ms, worst %.1f ms", ms[ms.count / 2], ms.last ?? 0))
        #expect((ms.last ?? 0) < Self.limitMs, "\(name)")
    }

    @Test func aStopWhileAFileIsDraggedNeverDropsItOnTheTarget() async throws {
        var tries: [Try] = []
        for i in 0..<Self.tries {
            let (s, poster) = session()
            run(s, ["drag 100 100 900 900", "click 500 500"])
            let t = try await stop(s, poster, afterMs: 8 + Double(i) * 2.5, planned: 12)
            #expect(s.executor.held.isEmpty)
            // A drop anywhere but where the file was picked up.
            let dropped = t.after.filter { $0.kind == .mouseUp && (abs(($0.x ?? 0) - 100) > 1 || abs(($0.y ?? 0) - 100) > 1) }
            #expect(dropped.isEmpty, "try \(i): let go at \(dropped[0].x ?? -1) \(dropped[0].y ?? -1)")
            #expect(t.all.filter { $0.kind == .mouseDown }.count == t.all.filter { $0.kind == .mouseUp }.count, "try \(i)")
            // One event may already be on its way; then only the way back.
            #expect(t.after.count <= 3, "try \(i): \(t.after.map(\.kind))")
            tries.append(t)
        }
        #expect(tries.filter(\.midLine).count >= 40)
        report("drag", tries)
    }

    @Test func aStopWhileTypingTypesNoMore() async throws {
        let words = String(repeating: "Open PA types this long line. ", count: 40)
        var tries: [Try] = []
        for i in 0..<Self.tries {
            let (s, poster) = session()
            run(s, ["type \(words)", "press cmd s"])
            let t = try await stop(s, poster, afterMs: 5 + Double(i) * 1.5, planned: 60)
            #expect(s.executor.held.isEmpty)
            #expect(t.after.count <= 1, "try \(i): \(t.after.count) more pieces")
            #expect(!t.all.contains { $0.kind == .keyDown })
            tries.append(t)
        }
        #expect(tries.filter(\.midLine).count >= 40)
        report("typing", tries)
    }

    /// The next request after a stop runs whole, and the brain hears which
    /// key the stopped line let go.
    @Test func afterAStopTheNextLineRunsToItsEnd() throws {
        let poster = SlowPoster()
        let e = Executor(mode: .drive, poster: poster)
        e.ownWindowAt = { _ in false }
        e.frontmostPID = { 999 }
        e.typesIntoSecureField = { false }
        #expect(e.execute(.hold(key: "shift"), mapping: nil).ok)
        e.askStop()
        #expect(!e.execute(.drag(x1: 100, y1: 100, x2: 900, y2: 900), mapping: picture).ok)
        #expect(e.finishStop() == ["shift"] && e.held.isEmpty)
        #expect(!poster.events.contains { $0.event.kind == .mouseDown })
        #expect(e.execute(.drag(x1: 100, y1: 100, x2: 900, y2: 900), mapping: picture).ok)
        let up = try #require(poster.events.last?.event)
        #expect(up.kind == .mouseUp && abs((up.x ?? 0) - 900) < 1 && abs((up.y ?? 0) - 900) < 1)
    }

    @Test func aStopWhileTheAIThinksRunsNothingItSendsLater() async throws {
        var tries: [Try] = []
        for i in 0...Self.tries {
            let (s, poster) = session()
            see(s)
            s.handle(Envelope(type: EventType.labelUpdated, ts: 0, data: ["label": .string("Thinking")]))
            try await Task.sleep(for: .milliseconds(i % 5))
            let stops = i < Self.tries  // the last round has no stop: then the line does run
            if stops { s.userStop() }
            let late: JSONValue = .object(["cmd_id": .string("c1"), "line": .string("drag 100 100 900 900"), "mode": .string("drive"),
                                           "frame_seq": .number(1)])
            s.handle(Envelope(type: EventType.commands, ts: 0, data: ["cmds": .array([late])]))
            try await Task.sleep(for: .milliseconds(10))
            guard stops else {
                // It may start late on a busy Mac; the stopped rounds keep their 10 ms.
                for _ in 0..<200 where poster.events.isEmpty { try await Task.sleep(for: .milliseconds(10)) }
                #expect(!poster.events.isEmpty)
                s.userStop()
                break
            }
            #expect(poster.events.isEmpty && s.executor.held.isEmpty)
            tries.append(Try())
        }
        report("AI wait", tries)
    }

    /// The brain sent lines, one of them holds a key and the button, and then
    /// never says another word.
    @Test func aStopWithAFrozenBrainLetsEverythingGo() async throws {
        var tries: [Try] = []
        for i in 0..<Self.tries {
            let (s, poster) = session()
            run(s, ["hold shift", "move 100 100", "hold mouse", "move 700 700", "wait 5000", "click 500 500"])
            let t = try await stop(s, poster, afterMs: 30 + Double(i), planned: 1000)
            #expect(s.executor.held.isEmpty)
            #expect(!t.after.contains { $0.kind == .mouseDown || $0.kind == .keyDown }, "try \(i)")
            let downs = t.all.filter { $0.kind == .mouseDown }.count, ups = t.all.filter { $0.kind == .mouseUp }.count
            let keysDown = t.all.filter { $0.kind == .keyDown }.count, keysUp = t.all.filter { $0.kind == .keyUp }.count
            #expect(downs == ups && keysDown == keysUp && keysDown == 1, "try \(i)")
            tries.append(t)
        }
        report("frozen brain", tries)
    }
}
