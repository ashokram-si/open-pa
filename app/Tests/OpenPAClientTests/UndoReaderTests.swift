import AppKit
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// A control in a fake app. It counts every change made to it, so a test can
/// prove that reading changed nothing.
final class FakeControl: UndoNode {
    var info: UndoNodeInfo
    var value: JSONValue?
    var style: UndoTextStyle = .plain
    var length: Int?
    var settable = true
    var children: [FakeControl] = []
    var windows: [FakeControl] = []
    weak var parent: FakeControl?
    var focused: FakeControl?
    var pid: pid_t = 41
    var gone = false
    var beside: String?
    var changes = 0
    var valueReads = 0
    var onPress: (FakeControl) -> Void = { _ in }
    var onSet: (FakeControl, String) -> Void = { n, t in n.value = .string(t) }
    var onRead: () -> Void = {}
    var openMenu: FakeControl?

    init(_ role: String, _ title: String = "", value: JSONValue? = nil, subrole: String = "", identifier: String = "", _ children: [FakeControl] = []) {
        info = UndoNodeInfo(role: role, subrole: subrole, title: title, identifier: identifier)
        self.value = value
        self.children = children
        children.forEach { $0.parent = self }
    }

    convenience init(_ role: String, _ children: [FakeControl]) { self.init(role, "", children) }

    var undoPID: pid_t { pid }
    func undoInfo() -> UndoNodeInfo? { gone ? nil : info }
    func undoValue() -> JSONValue? {
        valueReads += 1
        onRead()
        return gone ? nil : value
    }
    func undoLength() -> Int? { length ?? value?.string?.utf16.count }
    func undoStyle() -> UndoTextStyle { style }
    func undoTitleText() -> String? { beside }
    func undoParent() -> FakeControl? { parent }
    func undoChildren() -> [FakeControl] { children }
    func undoFocused() -> FakeControl? { focused }
    func undoWindows() -> [FakeControl] { windows }
    func undoSame(_ other: FakeControl) -> Bool { self === other }
    func undoCanSetValue() -> Bool { settable }
    func undoSetText(_ text: String) -> Bool { changes += 1; onSet(self, text); return true }
    func undoPress() -> Bool { changes += 1; onPress(self); return true }
    func undoOpenMenu() -> FakeControl? { openMenu }
    func undoCloseMenu() { openMenu = nil }
}

/// One fake app with a window, and a clock that moves only when undo sleeps.
final class FakeMac {
    let app: FakeControl
    var time = 0.0
    var who: [pid_t: ProcessIdentity] = [41: ProcessIdentity(pid: 41, startSec: 1000, startUsec: 500_000)]
    var bundles: [pid_t: String] = [41: "com.example.app"]
    var paths: [String: pid_t] = [:]
    var quits: [pid_t] = []
    var onQuit: (pid_t) -> Void = { _ in }

    init(_ controls: [FakeControl], window: String = "Main") {
        let w = FakeControl("AXWindow", window, controls)
        app = FakeControl("AXApplication", "App", [w])
        app.windows = [w]
    }

    var reader: UndoReader<FakeControl> {
        UndoReader(apps: UndoApps(root: { $0 == 41 ? self.app : nil }, identity: { self.who[$0] }, name: { _ in "App" },
                                  bundle: { self.bundles[$0] ?? "" }, running: { self.paths[$0] }, nameAt: { _ in "Notes" },
                                  bundleAt: { _ in "com.example.notes" },
                                  quit: { self.quits.append($0); self.onQuit($0); return true }),
                   now: { self.time }, sleep: { self.time += max($0, 0.001) })
    }
}

@Suite struct UndoReaderTests {
    func restore(_ c: UndoReader<FakeControl>.Capture, expect: JSONValue, value: JSONValue? = nil, kind: String? = nil) throws -> UndoRestore {
        UndoRestore(id: c.id, target: try #require(c.prepared.target), kind: kind ?? c.kind.rawValue, expect: expect,
                    value: try #require(value ?? c.before))
    }

    // MARK: Text

    @Test func typingIsReadThenPutBack() throws {
        let field = FakeControl("AXTextField", "Name", value: "Ann", identifier: "name")
        let mac = FakeMac([FakeControl("AXGroup", [field])])
        let r = mac.reader
        let c = r.capture(id: "j1", subject: .field({ field }))
        #expect(c.prepared.restorable && c.before == "Ann" && field.changes == 0)
        #expect(c.prepared.target == UndoTarget(app: "App", bundle: "com.example.app", pid: 41, started: 1000.5, window: "Main",
                                                role: "AXTextField", label: "Name", identifier: "name", path: "0.0"))
        #expect(c.prepared.facts?.password == false && c.prepared.facts?.rich == false)
        #expect(r.changed(c, subject: .field({ field })) == nil)
        field.value = "Ann Lee"
        let after = r.after(c, id: "j1", ok: true, posted: true, via: "pid-events", typed: " Lee").outcome
        #expect(after == UndoOutcome(id: "j1", after: "Ann Lee", outcome: "done"))
        #expect(field.changes == 0)
        let back = r.restore(try restore(c, expect: "Ann Lee"), launched: nil, known: field, gate: UndoGate())
        #expect(back == UndoRestored(id: "j1", outcome: "undone", now: "Ann") && field.value == "Ann")
    }

    @Test func theNewTextIsReadOnceItSettles() {
        let field = FakeControl("AXTextField", "Name", value: "")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        var n = 0
        field.onRead = {
            n += 1
            field.value = .string(String("hello".prefix(n)))
        }
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "pid-events", typed: "hello").outcome
            == UndoOutcome(id: "j", after: "hello", outcome: "done"))
    }

    @Test func typingNobodyCanSeeIsUnknown() {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "pid-events", typed: "b").outcome.outcome == "unknown")
        #expect(mac.time < 1)
        // Something else arrived, not what was typed.
        field.value = "zzz"
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "pid-events", typed: "b").outcome.outcome == "unknown")
        field.gone = true
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "pid-events", typed: "b").outcome == UndoOutcome(id: "j", outcome: "unknown"))
    }

    @Test func aRefusedLineChangedNothing() {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        #expect(mac.reader.after(c, id: "j", ok: false, posted: false, via: "none", typed: "b").outcome
            == UndoOutcome(id: "j", after: "a", outcome: "failed"))
        #expect(mac.reader.after(nil, id: "j", ok: false, posted: false, via: "none").outcome.outcome == "failed")
        // It said it failed, but the text is there.
        field.value = "ab"
        #expect(mac.reader.after(c, id: "j", ok: false, posted: true, via: "pid-events", typed: "b").outcome.outcome == "done")
    }

    @Test func aPasswordFieldGivesNothingAway() throws {
        for info in [UndoNodeInfo(role: "AXSecureTextField", title: "PIN"), UndoNodeInfo(role: "AXTextField", subrole: "AXSecureTextField", title: "PIN")] {
            let field = FakeControl("AXTextField", value: "hunter2")
            field.info = info
            field.info.identifier = "pin-field"
            let mac = FakeMac([field])
            let c = mac.reader.capture(id: "j", subject: .field({ field }))
            #expect(!c.prepared.restorable && c.prepared.reason == "password" && c.before == nil && field.valueReads == 0)
            let sent = String(data: try JSONEncoder().encode(c.prepared), encoding: .utf8)!
            for secret in ["hunter2", "PIN", "pin-field", "7"] { #expect(!sent.contains(secret)) }
            #expect(c.prepared.facts?.password == true)
            // The result says nothing either.
            #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "ax-insert", typed: "x").outcome == UndoOutcome(id: "j", outcome: "unknown"))
            #expect(field.valueReads == 0)
        }
    }

    @Test func aFieldThatBecameAPasswordFieldIsNeverWritten() throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        field.value = "b"
        field.info.subrole = "AXSecureTextField"
        let reads = field.valueReads
        let out = mac.reader.restore(try restore(c, expect: "b"), launched: nil, known: field, gate: UndoGate())
        #expect(out == UndoRestored(id: "j", outcome: "gone") && field.changes == 0 && field.valueReads == reads)
    }

    @Test func formattedTextIsNotRestored() {
        func ask(_ n: FakeControl, in page: Bool = false) -> UndoPrepared {
            let mac = FakeMac(page ? [FakeControl("AXWebArea", [n])] : [n])
            return mac.reader.capture(id: "j", subject: .field({ n })).prepared
        }
        let rich = FakeControl("AXTextArea", value: "bold text")
        rich.style = .rich
        #expect(ask(rich).reason == "rich_text" && ask(rich).facts?.rich == true && ask(rich).before == nil)
        let unknown = FakeControl("AXTextArea", value: "text")
        unknown.style = .unknown
        #expect(ask(unknown).restorable == false)
        // Web: an editor shows its content as children; an empty one can't be told apart.
        #expect(ask(FakeControl("AXTextArea", value: "hi", [FakeControl("AXStaticText", value: "hi")]), in: true).reason == "rich_text")
        #expect(ask(FakeControl("AXTextArea", value: ""), in: true).reason == "rich_text")
        let input = FakeControl("AXTextField", value: "hi")
        input.style = .unknown
        #expect(ask(input, in: true).restorable)
    }

    @Test func oneLookIsPlainAndTwoAreRich() {
        let key = NSAttributedString.Key("AXFont")
        let text = NSMutableAttributedString(string: "hello there", attributes: [key: ["AXFontName": "Helvetica"]])
        #expect(AXNode.style(of: text) == .plain)
        text.addAttribute(NSAttributedString.Key("AXMarkedMisspelled"), value: true, range: NSRange(location: 0, length: 5))
        #expect(AXNode.style(of: text) == .plain)
        text.addAttribute(key, value: ["AXFontName": "Helvetica-Bold"], range: NSRange(location: 0, length: 5))
        #expect(AXNode.style(of: text) == .rich)
        #expect(AXNode.style(of: NSAttributedString(string: "a\u{FFFC}")) == .rich)
    }

    @Test func veryLongTextIsNotKept() {
        let field = FakeControl("AXTextArea", value: .string(String(repeating: "a", count: 100_000)))
        #expect(FakeMac([field]).reader.capture(id: "j", subject: .field({ field })).prepared.restorable)
        field.value = .string(String(repeating: "a", count: 100_001))
        let c = FakeMac([field]).reader.capture(id: "j", subject: .field({ field }))
        #expect(c.prepared.reason == "too_long" && c.prepared.before == nil)
        let huge = FakeControl("AXTextArea", value: "x")
        huge.length = 5_000_000
        #expect(FakeMac([huge]).reader.capture(id: "j", subject: .field({ huge })).prepared.reason == "too_long" && huge.valueReads == 0)
    }

    @Test func aTextSomeoneChangedIsLeftAlone() throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        field.value = "my own words"
        let out = mac.reader.restore(try restore(c, expect: "ab"), launched: nil, known: field, gate: UndoGate())
        #expect(out == UndoRestored(id: "j", outcome: "conflict", now: "my own words") && field.changes == 0)
        // The same letters written another way are another text.
        field.value = "e\u{301}"
        #expect(mac.reader.restore(try restore(c, expect: "\u{e9}"), launched: nil, known: field, gate: UndoGate()).outcome == "conflict")
        // Formatted since.
        field.value = "ab"
        field.style = .rich
        #expect(mac.reader.restore(try restore(c, expect: "ab"), launched: nil, known: field, gate: UndoGate()).outcome == "conflict")
    }

    @Test func aFieldThatRefusesTheTextFails() throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        field.value = "ab"
        field.onSet = { _, _ in }
        #expect(mac.reader.restore(try restore(c, expect: "ab"), launched: nil, known: field, gate: UndoGate())
            == UndoRestored(id: "j", outcome: "failed", now: "ab"))
        field.settable = false
        #expect(mac.reader.restore(try restore(c, expect: "ab"), launched: nil, known: field, gate: UndoGate()).outcome == "failed")
    }

    // MARK: Finding it again

    @Test func everyPartOfTheTargetMustMatch() throws {
        let field = FakeControl("AXTextField", "Name", value: "a", identifier: "name")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        field.value = "ab"
        let good = try restore(c, expect: "ab")
        let wrong: [(inout UndoTarget) -> Void] = [
            { $0.bundle = "com.example.other" }, { $0.pid = 42 }, { $0.pid = nil }, { $0.started = 1001 }, { $0.started = nil },
            { $0.window = "Other" }, { $0.role = "AXTextArea" }, { $0.label = "Email" }, { $0.identifier = "mail" }, { $0.path = "1" },
            { $0.path = "0.0" }, { $0.path = "x" },
        ]
        for edit in wrong {
            var r = good
            edit(&r.target)
            #expect(mac.reader.restore(r, launched: nil, known: field, gate: UndoGate()).outcome == "gone", "\(r.target)")
        }
        #expect(field.changes == 0)
        #expect(mac.reader.restore(good, launched: nil, known: field, gate: UndoGate()).outcome == "undone")
    }

    @Test func twoWindowsWithOneNameAreToldApartOnlyWhenSeenBefore() throws {
        let one = FakeControl("AXTextField", "Name", value: "ab"), two = FakeControl("AXTextField", "Name", value: "ab")
        let mac = FakeMac([one])
        let w = FakeControl("AXWindow", "Main", [two])
        w.parent = mac.app
        mac.app.windows.append(w)
        mac.app.children.append(w)
        one.value = "a"
        let c = mac.reader.capture(id: "j", subject: .field({ one }))
        one.value = "ab"
        let r = try restore(c, expect: "ab")
        #expect(mac.reader.restore(r, launched: nil, known: nil, gate: UndoGate()).outcome == "gone")
        #expect(mac.reader.restore(r, launched: nil, known: one, gate: UndoGate()).outcome == "undone")
        #expect(one.value == "a" && two.value == "ab")
    }

    // MARK: Checkbox

    @Test func aCheckboxGoesBack() throws {
        let box = FakeControl("AXCheckBox", "Wrap lines", value: 0)
        box.onPress = { $0.value = $0.value == 1 ? 0 : 1 }
        let mac = FakeMac([box])
        let c = mac.reader.capture(id: "j", subject: .press({ box }))
        #expect(c.prepared.before == .bool(false) && box.changes == 0)
        _ = box.undoPress()
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "ax-press").outcome == UndoOutcome(id: "j", after: true, outcome: "done"))
        #expect(mac.reader.restore(try restore(c, expect: true), launched: nil, known: box, gate: UndoGate())
            == UndoRestored(id: "j", outcome: "undone", now: false))
        #expect(box.value == 0)
        // Someone turned it off already.
        #expect(mac.reader.restore(try restore(c, expect: true), launched: nil, known: box, gate: UndoGate()).outcome == "conflict")
        box.value = 2
        #expect(!mac.reader.capture(id: "j", subject: .press({ box })).prepared.restorable)
    }

    @Test func aClickOnACheckboxsTextCounts() {
        let text = FakeControl("AXStaticText", value: "Wrap lines")
        let box = FakeControl("AXCheckBox", "Wrap lines", value: 1, [text])
        let mac = FakeMac([box])
        let c = mac.reader.capture(id: "j", subject: .press({ text }))
        #expect(c.kind == .toggle && c.before == .bool(true))
    }

    @Test func aPlainButtonCannotBeUndone() {
        let send = FakeControl("AXButton", "Send")
        let mac = FakeMac([send])
        let c = mac.reader.capture(id: "j", subject: .press({ send }))
        #expect(!c.prepared.restorable && c.prepared.facts?.label == "Send" && c.prepared.facts?.role == "AXButton")
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "ax-press").outcome.outcome == "done")
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "hid-events").outcome.outcome == "unknown")
    }

    // MARK: Selection

    func radios() -> (mac: FakeMac, group: FakeControl) {
        let all = ["Small", "Medium", "Large"].map { FakeControl("AXRadioButton", $0, value: $0 == "Small" ? 1 : 0) }
        let group = FakeControl("AXRadioGroup", "Size", all)
        for r in all { r.onPress = { me in all.forEach { $0.value = $0 === me ? 1 : 0 } } }
        return (FakeMac([group]), group)
    }

    @Test func aRadioChoiceGoesBackToTheOldOne() throws {
        let (mac, group) = radios()
        let c = mac.reader.capture(id: "j", subject: .press({ group.children[2] }))
        #expect(c.before == "Small" && c.prepared.target?.role == "AXRadioGroup" && c.prepared.facts?.label == "Large")
        _ = group.children[2].undoPress()
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "ax-press").outcome == UndoOutcome(id: "j", after: "Large", outcome: "done"))
        #expect(mac.reader.restore(try restore(c, expect: "Large"), launched: nil, known: group, gate: UndoGate()).outcome == "undone")
        #expect(group.children[0].value == 1)
        // The old choice is no longer offered.
        _ = group.children[2].undoPress()
        group.children.removeFirst()
        #expect(mac.reader.restore(try restore(c, expect: "Large"), launched: nil, known: group, gate: UndoGate()).outcome == "failed")
    }

    func popUp() -> (mac: FakeMac, button: FakeControl) {
        let items = ["Light", "Dark"].map { FakeControl("AXMenuItem", $0) }
        let menu = FakeControl("AXMenu", items)
        let button = FakeControl("AXPopUpButton", "Light", value: "Light")
        menu.parent = button
        button.beside = "Theme"
        button.onPress = { $0.openMenu = menu }
        for i in items {
            i.onPress = { me in
                button.value = .string(me.info.title)
                button.info.title = me.info.title  // as AppKit does: the title is the choice
                button.openMenu = nil
            }
        }
        return (FakeMac([button]), button)
    }

    @Test func aPopUpGoesBackToTheOldChoice() throws {
        let (mac, button) = popUp()
        let open = mac.reader.capture(id: "j0", subject: .press({ button }))
        #expect(open.before == "Light" && open.picks == nil && open.prepared.target?.label == "Theme")
        _ = button.undoPress()
        #expect(mac.reader.after(open, id: "j0", ok: true, posted: true, via: "ax-press").outcome.after == "Light")
        let item = try #require(button.openMenu?.children[1])
        let c = mac.reader.capture(id: "j", subject: .press({ item }))
        #expect(c.before == "Light" && c.prepared.target?.role == "AXPopUpButton" && c.prepared.facts?.label == "Dark")
        _ = item.undoPress()
        #expect(mac.reader.after(c, id: "j", ok: true, posted: true, via: "ax-press").outcome.after == "Dark")
        #expect(mac.reader.restore(try restore(c, expect: "Dark"), launched: nil, known: button, gate: UndoGate())
            == UndoRestored(id: "j", outcome: "undone", now: "Light"))
        #expect(button.openMenu == nil)
        // The old choice is gone from the menu: nothing is picked, and the menu closes.
        _ = button.undoPress()
        button.openMenu!.children[1].onPress(button.openMenu!.children[1])
        button.onPress = { $0.openMenu = FakeControl("AXMenu", [FakeControl("AXMenuItem", "Dark")]) }
        #expect(mac.reader.restore(try restore(c, expect: "Dark"), launched: nil, known: button, gate: UndoGate()).outcome == "failed")
        #expect(button.openMenu == nil)
    }

    @Test func aMenuCommandIsNotAChoice() {
        let item = FakeControl("AXMenuItem", "Delete")
        let menu = FakeControl("AXMenu", [item])
        let mac = FakeMac([FakeControl("AXMenuButton", "More", [menu])])
        #expect(!mac.reader.capture(id: "j", subject: .press({ item })).prepared.restorable)
    }

    // MARK: Keys

    @Test func aMovedFocusStopsTheAction() {
        let one = FakeControl("AXTextField", "One", value: "a"), two = FakeControl("AXTextField", "Two", value: "b")
        let mac = FakeMac([one, two])
        mac.app.focused = one
        let r = mac.reader
        let keys = UndoReader<FakeControl>.Subject.keys({ mac.app.focused })
        let c = r.capture(id: "j", subject: keys)
        #expect(c.before == "a" && r.changed(c, subject: keys) == nil)
        mac.app.focused = two
        #expect(r.changed(c, subject: keys) != nil)
        mac.app.focused = one
        one.value = "typed by the user"
        #expect(r.changed(c, subject: keys) != nil)
    }

    // MARK: Apps

    @Test func anAppThatWasOpenedIsAskedToQuit() throws {
        let mac = FakeMac([])
        let c = mac.reader.capture(id: "j", subject: .open(.app(path: "/Applications/Notes.app")))
        #expect(c.prepared.restorable && c.before == .bool(false) && c.prepared.facts?.was_running == false)
        mac.paths["/Applications/Notes.app"] = 50
        mac.who[50] = ProcessIdentity(pid: 50, startSec: 2000, startUsec: 0)
        mac.bundles[50] = "com.example.notes"
        let after = mac.reader.after(c, id: "j", ok: true, posted: true, via: "workspace")
        let opened = try #require(after.outcome.target)
        #expect(after.outcome == UndoOutcome(id: "j", after: true, outcome: "done", target: opened) && after.launched == mac.who[50])
        // The same app, now with its process: enough for undo after a restart.
        var same = try #require(c.prepared.target)
        #expect(same.pid == nil && same.started == nil && opened.pid == 50 && opened.started == 2000)
        same.pid = 50
        same.started = 2000
        #expect(opened == same)
        let r = try restore(c, expect: true)
        #expect(mac.reader.restore(try restore(c, expect: true, value: true), launched: after.launched, known: nil, gate: UndoGate()).outcome == "undone")
        #expect(mac.quits.isEmpty)  // the same value twice only checks
        // It asks to save and stays open: a conflict, asked once, never forced.
        #expect(mac.reader.restore(r, launched: after.launched, known: nil, gate: UndoGate()) == UndoRestored(id: "j", outcome: "conflict", now: true))
        #expect(mac.quits == [50])
        mac.onQuit = { mac.who[$0] = nil; mac.paths = [:] }
        #expect(mac.reader.restore(r, launched: after.launched, known: nil, gate: UndoGate()) == UndoRestored(id: "j", outcome: "undone", now: false))
        #expect(mac.reader.restore(r, launched: after.launched, known: nil, gate: UndoGate()).outcome == "gone")
    }

    /// After a restart of Open PA only the target can say which copy it was.
    @Test func afterARestartOnlyTheExactProcessIsAskedToQuit() throws {
        let mac = FakeMac([])
        mac.paths["/N.app"] = 50
        mac.who[50] = ProcessIdentity(pid: 50, startSec: 2000, startUsec: 500_000)
        mac.bundles[50] = "com.example.notes"
        mac.onQuit = { mac.who[$0] = nil; mac.paths = [:] }
        func ask(pid: Int?, started: Double?, path: String = "/N.app") -> String {
            let t = UndoTarget(app: "App", bundle: "com.example.notes", pid: pid, started: started, role: "AXApplication", identifier: path)
            return mac.reader.restore(UndoRestore(id: "r", target: t, kind: "app", expect: true, value: false), launched: nil, known: nil, gate: UndoGate()).outcome
        }
        #expect(ask(pid: nil, started: nil) == "conflict")
        #expect(ask(pid: 50, started: nil) == "conflict" && ask(pid: nil, started: 2000.5) == "conflict")
        #expect(ask(pid: 51, started: 2000.5) == "gone" && ask(pid: 50, started: 1999) == "gone")
        #expect(ask(pid: 50, started: 2000.5, path: "/Other.app") == "gone")
        #expect(mac.quits.isEmpty)
        #expect(ask(pid: 50, started: 2000.5) == "undone" && mac.quits == [50])
    }

    @Test func anAppTheUserOpenedIsNeverClosed() throws {
        let mac = FakeMac([])
        mac.paths["/N.app"] = 41
        let running = mac.reader.capture(id: "j", subject: .open(.app(path: "/N.app")))
        #expect(!running.prepared.restorable && running.prepared.facts?.was_running == true)
        mac.paths = [:]
        let c = mac.reader.capture(id: "j", subject: .open(.app(path: "/N.app")))
        // Opened by Open PA, quit, and opened again by the user.
        mac.paths["/N.app"] = 51
        mac.bundles[51] = "com.example.notes"
        mac.who[51] = ProcessIdentity(pid: 51, startSec: 3000, startUsec: 0)
        let r = try restore(c, expect: true)
        #expect(mac.reader.restore(r, launched: ProcessIdentity(pid: 50, startSec: 2000, startUsec: 0), known: nil, gate: UndoGate()).outcome == "conflict")
        #expect(mac.reader.restore(r, launched: nil, known: nil, gate: UndoGate()).outcome == "conflict")
        #expect(mac.quits.isEmpty)
        #expect(!mac.reader.capture(id: "j", subject: .open(.folder(path: "/tmp"))).prepared.restorable)
    }

    // MARK: Time and Stop

    @Test func aSlowAppIsNotRestorable() {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let c = FakeMac([field]).reader.capture(id: "j", subject: .field({ field }), expired: { true })
        #expect(c.prepared.reason == "timeout" && c.prepared.before == nil)
    }

    @Test func stopKeepsTheTextAsItIs() throws {
        let field = FakeControl("AXTextField", "Name", value: "a")
        let mac = FakeMac([field])
        let c = mac.reader.capture(id: "j", subject: .field({ field }))
        field.value = "ab"
        let gate = UndoGate()
        var reads = 0
        field.onRead = {
            reads += 1
            if reads == 1 { gate.stop() }  // the user stops while undo looks at the field
        }
        #expect(mac.reader.restore(try restore(c, expect: "ab"), launched: nil, known: field, gate: gate).outcome == "failed")
        #expect(field.changes == 0 && field.value == "ab")
    }

    @Test func stopClosesTheMenuWithoutAPick() throws {
        let (mac, button) = popUp()
        _ = button.undoPress()
        let c = mac.reader.capture(id: "j", subject: .press({ button.openMenu!.children[1] }))
        _ = button.openMenu!.children[1].undoPress()
        let gate = UndoGate()
        var slow = mac.reader
        slow.sleep = { mac.time += $0; usleep(1000) }
        let menu = FakeControl("AXMenu", [])
        button.onPress = { b in b.openMenu = menu; DispatchQueue.global().async { gate.stop() } }
        #expect(slow.restore(try restore(c, expect: "Dark"), launched: nil, known: button, gate: gate).outcome == "failed")
        #expect(button.openMenu == nil && button.value == "Dark")
    }
}
