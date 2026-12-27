import CoreGraphics
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// Whole-screen sessions read the buttons of the app in front (C01), beside
/// the frame's encoding instead of after it. Fake reads and a fake poster: no
/// app is read, nothing is posted.
@MainActor @Suite struct FrontAppTableTests {
    static let display = DisplayGeometry(id: 1, x: 0, y: 0, widthPt: 1000, heightPt: 500, scale: 2)
    let m = Mapping(shotW: 1000, shotH: 500, display: FrontAppTableTests.display)

    // MARK: what may be listed

    func window(_ pid: Int32, _ r: CGRect, layer: Int = 0, alpha: Double = 1, name: String = "") -> [String: Any] {
        [kCGWindowOwnerPID as String: NSNumber(value: pid), kCGWindowBounds as String: r.dictionaryRepresentation,
         kCGWindowLayer as String: NSNumber(value: layer), kCGWindowAlpha as String: NSNumber(value: alpha), kCGWindowName as String: name]
    }

    func shows(_ r: CGRect, _ windows: [[String: Any]], hidden: ([String: Any]) -> Bool = { _ in false }) -> Bool {
        FrontWindows.shows(r, of: 42, in: windows, display: CGRect(x: 0, y: 0, width: 1000, height: 500), me: 7, hidden: hidden)
    }

    @Test func onlyWhatThePictureShowsIsListed() {
        let app = window(42, CGRect(x: 0, y: 0, width: 600, height: 400)), button = CGRect(x: 100, y: 100, width: 80, height: 20)
        #expect(shows(button, [app]))
        #expect(!shows(button, []))  // minimised, or on another Space
        #expect(!shows(CGRect(x: 700, y: 100, width: 80, height: 20), [app]))
        // Another app's window over it, or over a corner of it: the control on
        // top there must not take this one's name.
        #expect(!shows(button, [window(9, CGRect(x: 90, y: 90, width: 200, height: 100)), app]))
        #expect(!shows(button, [window(9, CGRect(x: 170, y: 110, width: 200, height: 100), layer: 8), app]))
        #expect(shows(button, [app, window(9, CGRect(x: 90, y: 90, width: 200, height: 100))]))  // behind it
        // Open PA's own overlay, the Dock's window and an unseen one cover nothing.
        let all = CGRect(x: 0, y: 0, width: 1000, height: 500)
        #expect(shows(button, [window(7, all, layer: 25), window(9, all, layer: 20), window(9, button, alpha: 0), app]))
        #expect(!shows(button, [window(9, all), app]))
        // The app's own menu, above its window.
        #expect(shows(button, [window(42, CGRect(x: 90, y: 90, width: 200, height: 300), layer: 101), app]))
        // A password manager's window is black in the picture.
        #expect(!shows(button, [app], hidden: { _ in true }))
    }

    // MARK: when a line may run

    let who = ProcessIdentity(pid: 1, startSec: 5, startUsec: 0)
    let snap = ElementSnapshot(role: "AXButton", name: "Send", frame: [0, 0, 10, 10], enabled: true, pid: 1)

    func press(_ e: Executor, readIn: ProcessIdentity?) -> ExecOutcome {
        // launchd: a process without elements; reading it again says "gone".
        e.executeElement(.pressElement(n: 1), node: AXNode.application(pid: 1), expected: snap, mapping: m, readIn: readIn)
    }

    @Test func aLineRunsOnlyInTheProcessItWasReadFromAndInFront() {
        let poster = RecordingPoster()
        for mode in [InputMode.drive, .background, .dryRun] {
            let e = Executor(mode: mode, poster: poster)
            var front: pid_t = 1, alive = true
            e.frontmostPID = { front }
            e.targetAlive = { alive && $0 == who }
            #expect(press(e, readIn: nil).error == "no_target_app")
            // In front and alive: it gets as far as reading the element again.
            #expect(press(e, readIn: who).observed["detail"] == "element gone")
            front = 999
            #expect(press(e, readIn: who).observed["detail"] == (mode == .background ? "element gone" : "another app is in front"))
            front = 1
            alive = false
            let out = press(e, readIn: who)
            #expect(out.error == "stale_target" && out.observed["detail"] == "the app exited")
            // A table of another process than the element's.
            alive = true
            e.targetAlive = { _ in true }
            front = 2
            #expect(press(e, readIn: ProcessIdentity(pid: 2, startSec: 1, startUsec: 0)).error == "off_target_element")
            #expect(e.postedCount == 0)
        }
        #expect(poster.log.isEmpty)
    }

    // MARK: the read beside the frame

    final class Reads: @unchecked Sendable {
        private let lock = NSLock()
        private var n = 0
        let gate = DispatchSemaphore(value: 0)
        var held = false
        var count: Int { lock.withLock { n } }
        func next() -> Int { lock.withLock { n += 1; return n } }
    }

    func session(target: String? = nil, held: Bool = false) -> (ClientSession, Reads, UndoSessionTests.Sent) {
        var cfg = SessionConfig()
        cfg.targetApp = target
        cfg.captureEnabled = false
        cfg.inputTap = false
        let s = ClientSession(config: cfg, overlay: nil)
        let sent = UndoSessionTests.Sent(), reads = Reads()
        reads.held = held
        s.connection.sentTap = { sent.all.append($0) }
        s.connection.isOpen = true
        s.readTable = { _, _ in
            let n = reads.next()
            if reads.held { reads.gate.wait() }
            let info = AXElementInfo(role: "AXButton", title: "B\(n)", x: 1, y: 1, w: 10, h: 10)
            let snap = ElementSnapshot(role: "AXButton", name: "B", frame: [1, 1, 10, 10], enabled: true, pid: 1)
            return .init(entries: [ElementEntry(info: info, actionable: true, snapshot: snap, ref: AXNode.application(pid: 1))], owner: who)
        }
        return (s, reads, sent)
    }

    func frame(_ seq: UInt32, coming: Int?) -> CapturedFrame {
        CapturedFrame(jpeg: Data([0xFF, 0xD8]), seq: seq, ts: 0, width: 1000, height: 500, display: Self.display, coming: coming)
    }

    func settle(_ s: ClientSession) async {
        for _ in 0..<3 {
            await withCheckedContinuation { c in s.axWork.async { c.resume() } }
            await withCheckedContinuation { c in DispatchQueue.main.async { c.resume() } }
        }
    }

    func tables(_ sent: UndoSessionTests.Sent) throws -> [(seq: UInt32, title: String?)] {
        try sent.all.filter { $0.type == EventType.axElements }.map {
            let t = try $0.payload(AXElements.self)
            return (t.frame_seq, t.elements?.first?.title)
        }
    }

    @Test func theListIsReadWhileTheFrameIsEncodedAndLeavesRightAfterIt() async throws {
        let (s, reads, sent) = session()
        s.frameComing(1, mapping: m)
        await settle(s)
        #expect(reads.count == 1 && sent.all.isEmpty)  // never before its frame
        s.sendFrame(frame(1, coming: 1))
        // In the same step as the picture's own message: nothing left to wait for.
        #expect(try tables(sent).map(\.seq) == [1] && reads.count == 1)
        #expect(sent.all.map(\.type) == [EventType.mediaFrameMeta, EventType.axElements])
    }

    @Test func aReadThatBeganWithAnEarlierFrameIsNeverUsedForALaterOne() async throws {
        let (s, reads, sent) = session()
        s.frameComing(1, mapping: m)  // this frame is held back (a password field without bounds)
        await settle(s)
        s.frameComing(2, mapping: m)
        s.sendFrame(frame(1, coming: 2))
        await settle(s)
        #expect(reads.count == 2)
        #expect(try tables(sent).map(\.title) == ["B2"])
        // A frame nothing announced (the gray self-test frames) is read for as before.
        s.sendFrame(frame(2, coming: nil))
        await settle(s)
        #expect(try tables(sent).map(\.seq) == [1, 2] && reads.count == 3)
    }

    @Test func aSlowReadKeepsOneWaitingAndTheNewestFrameGetsItsOwnRead() async throws {
        let (s, reads, sent) = session(held: true)
        s.frameComing(1, mapping: m)
        s.sendFrame(frame(1, coming: 1))
        for n in 2...4 {
            s.frameComing(n, mapping: m)
            s.sendFrame(frame(UInt32(n), coming: n))
        }
        for _ in 0..<4 { reads.gate.signal() }
        await settle(s)
        #expect(try tables(sent).map(\.seq) == [1, 4] && reads.count == 2)
    }

    @Test func nothingIsReadAfterAStopOrBeforeTheBrainIsKnown() async {
        let (s, reads, _) = session()
        s.userStop()
        s.frameComing(1, mapping: m)
        s.refreshElements(seq: 1, mapping: m)
        await settle(s)
        #expect(reads.count == 0)
    }

    @Test func aPrivateSessionReadsNothingBeforeItsProcessIsKnown() async {
        var cfg = SessionConfig()
        cfg.captureEnabled = false
        cfg.inputTap = false
        cfg.targetApp = "FixtureApp"
        cfg.captureMode = .app
        let s = ClientSession(config: cfg, overlay: nil)
        #expect(s.config.isPrivate)
        let reads = Reads()
        s.connection.isOpen = true
        s.readTable = { _, _ in _ = reads.next(); return .init() }
        s.frameComing(1, mapping: m)
        s.refreshElements(seq: 1, mapping: m)
        await settle(s)
        #expect(reads.count == 0)
    }

    /// Two apps with equal lists: the second is a new table, so its lines run
    /// in the second app.
    @Test func equalListsOfTwoAppsAreTwoTables() async throws {
        let (s, _, sent) = session()
        s.publishTable(seq: 1, mapping: m, entries: [], truncated: false, owner: who)
        s.publishTable(seq: 2, mapping: m, entries: [], truncated: false, owner: who)
        s.publishTable(seq: 3, mapping: m, entries: [], truncated: false, owner: ProcessIdentity(pid: 2, startSec: 1, startUsec: 0))
        let all = try sent.all.map { try $0.payload(AXElements.self) }
        #expect(all.map(\.unchanged) == [nil, true, nil] && all[2].table != all[0].table)
        #expect(s.tableOwners[all[2].table]?.pid == 2)
    }
}
