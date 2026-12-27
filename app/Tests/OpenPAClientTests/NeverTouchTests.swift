import CoreGraphics
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// OPA-oth-8: nothing is done in an app on the never-touch list, however the
/// line got here (the AI, an instant command, another program over MCP: all of
/// them end in `Executor`). The window owner and the front app are stubs and
/// events go to a RecordingPoster, never to the OS.
@Suite struct NeverTouchTests {
    static let vault: pid_t = 700
    let m = Mapping(shotW: 1000, shotH: 1000, display: DisplayGeometry(id: 1, x: 0, y: 0, widthPt: 1000, heightPt: 1000, scale: 1))

    func executor(_ mode: InputMode, front: pid_t = 501) -> (Executor, RecordingPoster) {
        let poster = RecordingPoster()
        let e = Executor(mode: mode, poster: poster)
        e.frontmostPID = { front }
        e.ownWindowAt = { _ in false }
        e.pointerLocation = { (5, 500) }
        e.typesIntoSecureField = { false }
        e.neverTouched = { $0 == Self.vault }
        e.windowOwnerAt = { $0.x > 500 ? Self.vault : 501 }
        e.displayTop = { _ in 0 }
        e.openMenuItemAt = { _ in nil }
        return (e, poster)
    }

    @Test func pointerInputOnAListedAppsWindowPostsNothing() {
        let (e, poster) = executor(.drive)
        for c in [Command.click(x: 600, y: 300, button: .left, count: 1), .click(x: 600, y: 300, button: .right, count: 1),
                  .double(x: 600, y: 300), .scroll(x: 600, y: 300, dx: 0, dy: -3), .drag(x1: 10, y1: 300, x2: 600, y2: 300)] {
            let out = e.execute(c, mapping: m)
            #expect(!out.ok && out.error == "never_touch" && out.via == "none", "\(c)")
        }
        #expect(poster.log.isEmpty && e.postedCount == 0)
        #expect(e.execute(.click(x: 100, y: 300, button: .left, count: 1), mapping: m).ok)
    }

    @Test func keysWhileAListedAppIsInFrontPostNothing() {
        for mode in [InputMode.drive, .background] {
            let (e, poster) = executor(mode, front: Self.vault)
            for c in [Command.type(text: "hello"), .press(keys: ["cmd", "c"]), .press(keys: ["return"])] {
                let out = e.execute(c, mapping: m, confirmed: true)
                #expect(!out.ok && out.error == "never_touch", "\(mode) \(c)")
            }
            #expect(poster.log.isEmpty)
        }
    }

    /// The bar at the top belongs to the app in front, not to the app whose window is below it.
    @Test func theMenuBarOfAListedAppIsNotClicked() {
        let (e, poster) = executor(.drive, front: Self.vault)
        #expect(e.execute(.click(x: 100, y: 10, button: .left, count: 1), mapping: m).error == "never_touch")
        #expect(poster.log.isEmpty)
        #expect(e.execute(.click(x: 100, y: 300, button: .left, count: 1), mapping: m).ok)
    }

    @Test func typingStopsWhenAListedAppComesForward() {
        let (e, _) = executor(.drive)
        var reads = 0
        e.frontmostPID = { reads += 1; return reads > 8 ? Self.vault : 501 }
        let out = e.execute(.type(text: String(repeating: "a long text ", count: 40)), mapping: m)
        #expect(!out.ok)
    }

    @Test func lettingGoAlwaysWorks() {
        let (e, _) = executor(.drive)
        #expect(e.execute(.hold(key: "shift"), mapping: m).ok)
        #expect(e.execute(.holdMouse(button: .left), mapping: m).ok)
        e.frontmostPID = { Self.vault }
        e.windowOwnerAt = { _ in Self.vault }
        #expect(e.execute(.releaseMouse, mapping: m).ok)
        #expect(e.execute(.release(key: "shift"), mapping: m).ok)
    }

    @Test func aListedAppIsNotOpened() {
        let (e, _) = executor(.background)
        var opened = 0
        e.performOpen = { _, _ in opened += 1; return nil }
        e.resolveOpen = { _ in .app(path: "/Applications/Bitwarden.app") }
        #expect(e.execute(.open(target: "Bitwarden"), mapping: nil).error == "never_touch")
        e.resolveOpen = { _ in .app(path: Bundle.main.bundlePath) }
        #expect(e.execute(.open(target: "Open PA"), mapping: nil).error == "never_touch")
        e.defaultHandler = { _ in URL(fileURLWithPath: "/Applications/Dashlane.app") }
        #expect(e.execute(.open(target: "https://example.com"), mapping: nil).error == "never_touch")
        #expect(opened == 0)
        e.resolveOpen = { _ in .app(path: "/Applications/Fixture Notes.app") }
        #expect(e.execute(.open(target: "Fixture Notes"), mapping: nil).ok && opened == 1)
    }

    @Test func nothingIsDoneAnywhereWhileTheListCannotBeRead() {
        for mode in [InputMode.drive, .background] {
            let (e, poster) = executor(mode)
            e.listUnreadable = { true }
            var opened = 0
            e.performOpen = { _, _ in opened += 1; return nil }
            for c in [Command.click(x: 100, y: 300, button: .left, count: 1), .type(text: "hello"), .press(keys: ["cmd", "c"]),
                      .scroll(x: 100, y: 300, dx: 0, dy: 3), .open(target: "Notes")] {
                #expect(e.execute(c, mapping: m, confirmed: true).error == "never_touch_unread", "\(mode) \(c)")
            }
            #expect(poster.log.isEmpty && opened == 0)
        }
    }

    @Test func undoLeavesAnAppThatIsOnTheListAlone() {
        var apps = UndoApps<AXNode>(root: { _ in nil }, identity: { _ in nil }, name: { _ in "" }, bundle: { _ in "b" },
                                    running: { _ in Self.vault }, nameAt: { _ in "" }, bundleAt: { _ in "" },
                                    quit: { _ in Issue.record("quit was called"); return true })
        apps.neverTouched = { $0 == Self.vault }
        let t = UndoTarget(app: "Fixture", bundle: "b", pid: 700, started: 1, role: "app", identifier: "/Applications/Fixture.app")
        let r = UndoRestore(id: "1", target: t, kind: "app", expect: .bool(true), value: .bool(false))
        #expect(UndoReader(apps: apps).restore(r, launched: nil, known: nil, gate: UndoGate()).outcome == "failed")
    }
}
