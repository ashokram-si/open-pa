import CoreGraphics
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// Faults reported for Freefall that this copy also had. The numbers are
/// Freefall issue numbers.
@Suite struct UpstreamExecutorFaultsTests {
    func executor(_ mode: InputMode) -> (Executor, () -> [OpenTarget]) {
        let e = Executor(mode: mode)
        var opened: [OpenTarget] = []
        e.resolveOpen = { $0 == "Safari" ? .app(path: "/Applications/Safari.app") : nil }
        e.performOpen = { t, _ in opened.append(t); return nil }
        e.defaultHandler = { _ in URL(fileURLWithPath: "/Applications/Other Browser.app") }
        e.runningPID = { _ in nil }
        e.launchWait = 0.1
        return (e, { opened })
    }

    /// 3238: keys after a link went to the app in front while the browser launched.
    @Test func keysAfterABackgroundLinkWaitForItsBrowser() {
        let (e, _) = executor(.background)
        #expect(e.execute(.open(target: "https://example.com"), mapping: nil).ok)
        #expect(e.launchingPath == "/Applications/Other Browser.app")
        #expect(e.targetPID(at: nil) == nil)
        e.runningPID = { $0 == "/Applications/Other Browser.app" ? 4242 : nil }
        #expect(e.targetPID(at: nil) == 4242 && e.launchingPath == nil)
    }

    /// 3444: a state report waited for a launch on the main thread.
    @Test func aStateReportNeverWaitsForALaunch() {
        let (e, _) = executor(.background)
        e.launchWait = 1
        #expect(e.execute(.open(target: "Safari"), mapping: nil).ok)
        let t = Date()
        #expect(e.targetPID(at: nil, waitForLaunch: false) == nil)
        #expect(Date().timeIntervalSince(t) < 0.5)
        #expect(e.launchingPath == "/Applications/Safari.app")
    }

    /// 3366: a page asked for in Safari opened in the default browser.
    @Test func aPageOpensInTheBrowserTheTaskJustOpened() throws {
        let (e, opened) = executor(.drive)
        let url = try #require(URL(string: "https://example.com"))
        e.isBrowser = { app, _ in app.lastPathComponent == "Safari.app" }
        #expect(e.execute(.open(target: url.absoluteString), mapping: nil).ok)
        #expect(opened().last == .link(url: url, browser: nil))
        #expect(e.execute(.open(target: "Safari"), mapping: nil).ok)
        #expect(e.execute(.open(target: url.absoluteString), mapping: nil).ok)
        #expect(opened().last == .link(url: url, browser: URL(fileURLWithPath: "/Applications/Safari.app")))
        e.isBrowser = { _, _ in false }  // the app opened last is not a browser
        #expect(e.execute(.open(target: url.absoluteString), mapping: nil).ok)
        #expect(opened().last == .link(url: url, browser: nil))
    }

    /// 3379: on a small picture the changed area could leave out the pixel that changed.
    @Test func aChangedAreaHoldsThePixelThatWasRead() throws {
        for (w, h) in [(40, 30), (100, 77), (321, 201), (1280, 800)] {
            for (c, r) in [(0, 0), (7, 5), (FrameGate.cols / 2, FrameGate.rows / 2), (FrameGate.cols - 1, FrameGate.rows - 1)] {
                var gate = FrameGate()
                var grid = [UInt8](repeating: 0, count: FrameGate.cols * FrameGate.rows)
                _ = gate.feed(grid, width: w, height: h)
                grid[r * FrameGate.cols + c] = 200
                let changed = gate.feed(grid, width: w, height: h)
                let rect = try #require(changed)
                let x = min(w - 1, (c * w + w / 2) / FrameGate.cols), y = min(h - 1, (r * h + h / 2) / FrameGate.rows)
                #expect(rect[0] <= x && x < rect[0] + rect[2] && rect[1] <= y && y < rect[1] + rect[3], "\(w)x\(h) cell \(c),\(r)")
            }
        }
    }
}

/// 1812: text heard after a stop still started a task.
@MainActor @Suite struct UpstreamLateSpeechTests {
    final class SlowRecognizer: OnDeviceRecognizer {
        var release: CheckedContinuation<String, Never>?
        func supportsOnDevice(_ locale: Locale) -> Bool { true }
        func authorize() async -> Bool { true }
        @MainActor func transcribe(_ pcm: Data, locale: Locale) async throws -> String {
            await withCheckedContinuation { release = $0 }
        }
    }

    @Test(arguments: [false, true]) func textHeardAfterAStopIsDropped(stop: Bool) async throws {
        let r = SlowRecognizer()
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.inputTap = false
        cfg.captureEnabled = false
        cfg.onDeviceSpeech = r
        let s = ClientSession(config: cfg, overlay: OverlayController())
        var sent: [Envelope] = []
        s.connection.sentTap = { sent.append($0) }
        s.beginTalk()
        s.sendAudio(PCMChunker.littleEndian([100, -100]), seq: 1)
        s.endAudio()
        s.handle(Envelope(type: EventType.error, ts: 0, data: [
            "code": .string("audio"), "message": .string("No key."), "speech_fallback": .bool(true)]))
        for _ in 0..<200 where r.release == nil { try await Task.sleep(nanoseconds: 5_000_000) }
        if stop { s.userStop() }
        let release = try #require(r.release)
        release.resume(returning: "open safari")
        try await Task.sleep(nanoseconds: 100_000_000)
        #expect(sent.contains { $0.type == EventType.inputTextAppend } == !stop)
    }

    /// 2274: a query's own app is ignored.
    @Test func aQueryNeverPicksTheApp() {
        #expect(ClientSession.axTarget(session: "Notes", query: "Mail") == "Notes")
        #expect(ClientSession.axTarget(session: nil, query: "Mail") == nil)
    }
}
