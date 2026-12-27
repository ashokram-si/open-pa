import CoreGraphics
import Foundation
import OpenPACore

/// What a control says about itself, without its value. For a password field
/// only the role is filled in: its names are never asked for.
struct UndoNodeInfo: Equatable {
    var role: String
    var subrole = ""
    var title = ""
    var label = ""
    var placeholder = ""
    var identifier = ""
    var enabled = true

    var isSecure: Bool { ElementContext.isSecure(role: role, subrole: subrole) }
}

/// Whether text holds formatting that plain text would lose.
enum UndoTextStyle { case plain, rich, unknown }

/// One control as undo reads and restores it: AXNode in the app, a small
/// fake in tests. Every read may fail; nothing here is guessed.
protocol UndoNode {
    var undoPID: pid_t { get }
    /// nil: gone, or it could not be read.
    func undoInfo() -> UndoNodeInfo?
    func undoValue() -> JSONValue?
    /// The length the app reports, without reading the text.
    func undoLength() -> Int?
    func undoStyle() -> UndoTextStyle
    /// The text of the label beside it, for a control with no name of its own.
    func undoTitleText() -> String?
    func undoParent() -> Self?
    func undoChildren() -> [Self]
    /// Of an application: its focused control and its windows.
    func undoFocused() -> Self?
    func undoWindows() -> [Self]
    func undoSame(_ other: Self) -> Bool
    func undoCanSetValue() -> Bool
    func undoSetText(_ text: String) -> Bool
    func undoPress() -> Bool
    /// The open menu of a pop-up button, and closing it without a pick.
    func undoOpenMenu() -> Self?
    func undoCloseMenu()
    /// How a stretch of the text looks, the cursor or selection, and
    /// replacing one stretch while the rest keeps its formatting.
    func undoFormat(_ range: NSRange) -> UndoFormat?
    func undoSelection() -> NSRange?
    func undoCanReplace() -> Bool
    func undoReplace(_ range: NSRange, with text: String) -> Bool
}

/// What undo asks about processes. Replaceable in tests.
struct UndoApps<Node: UndoNode> {
    var root: (pid_t) -> Node?
    var identity: (pid_t) -> ProcessIdentity?
    var name: (pid_t) -> String
    var bundle: (pid_t) -> String
    /// The running process of an app at a path.
    var running: (String) -> pid_t?
    var nameAt: (String) -> String
    var bundleAt: (String) -> String
    /// Asks an app to quit the normal way. Never forced.
    var quit: (pid_t) -> Bool
    /// On the list of apps Open PA never touches.
    var neverTouched: (pid_t) -> Bool = { _ in false }
}

/// Stops undo before it changes anything more. A change and the stop share
/// one lock: once `stop` returns, nothing is changed any more.
final class UndoGate: @unchecked Sendable {
    private let lock = NSLock()
    private var isStopped = false
    var stopped: Bool { lock.withLock { isStopped } }
    func stop() { lock.withLock { isStopped = true } }
    /// Runs `change` unless stopped; nil when it was.
    func change<T>(_ change: () -> T) -> T? { lock.withLock { isStopped ? nil : change() } }
}

/// Reads the old value before an action, the new one after it, and puts the
/// old one back. Capture changes nothing. Never called on the main thread.
struct UndoReader<Node: UndoNode> {
    enum Kind: String { case text, toggle, choice, app, none }

    /// What an action is about to touch. The closures find it again right
    /// before the action, so a moved focus is seen.
    enum Subject {
        /// Keys: whatever has keyboard focus.
        case keys(() -> Node?)
        /// A press on a named control or on what is under a point.
        case press(() -> Node?)
        /// Text into a named field.
        case field(() -> Node?)
        case open(OpenTarget?)
        case nothing
    }

    struct Capture {
        var id: String
        var kind: Kind
        /// The control that holds the value: the field, the checkbox, the
        /// pop-up button, or the group of radio buttons or tabs.
        var node: Node?
        /// The control the action lands on.
        var acted: Node?
        var before: JSONValue?
        /// The choice the action picks, when it picks one.
        var picks: String?
        var appPath: String?
        var prepared: UndoPrepared
        /// Typing into a formatted text (nil for everything else).
        var insertion: UndoInsertion?
        /// The new value the brain was told after the action.
        var told: JSONValue?
        /// Undo has put it back.
        var undone = false
        /// The window it is in: another one can have the same title.
        var window: Node?
    }

    static var maxText: Int { 100_000 }
    static var maxDepth: Int { 64 }

    var apps: UndoApps<Node>
    var now: () -> Double = { ProcessInfo.processInfo.systemUptime }
    var sleep: (Double) -> Void = { usleep(useconds_t(max(0, $0) * 1_000_000)) }
    /// How long a control gets to show its new value.
    var settle = 0.4
    /// How long an app gets to appear after `open`, and to quit.
    var launchWait = 1.0
    var quitWait = 5.0
    var restoreWait = 1.0

    // MARK: - Before

    /// `typing`: the text the action types.
    func capture(id: String, subject: Subject, typing: String? = nil, lastPopUp: Node? = nil, expired: () -> Bool = { false }) -> Capture {
        var typing = typing
        // Keys: Return and Tab do more than add a letter in a formatted text (the next bullet).
        if case .keys = subject, typing?.contains(where: { $0.isNewline || $0 == "\t" }) ?? false { typing = nil }
        switch subject {
        case .nothing: return refuse(id, "not_supported", facts: nil)
        case .open(let target): return captureOpen(id, target)
        case .keys(let find), .field(let find):
            guard let n = find(), let info = n.undoInfo() else { return refuse(id, "not_read", facts: nil) }
            return capture(id, n, info, typing: typing, lastPopUp: lastPopUp, expired: expired)
        case .press(let find):
            guard var n = find(), var info = n.undoInfo() else { return refuse(id, "not_read", facts: nil) }
            // A click lands on a control's title or image: the control is up to three levels above.
            var up = 0
            while !info.isSecure, !AXNode.textRoles.contains(info.role), !Self.pressable(info), up < 3,
                  let p = n.undoParent(), let pi = p.undoInfo(), !["AXWindow", "AXApplication", "AXWebArea"].contains(pi.role) {
                (n, info, up) = (p, pi, up + 1)
            }
            return capture(id, n, info, lastPopUp: lastPopUp, pressed: true, expired: expired)
        }
    }

    static func pressable(_ i: UndoNodeInfo) -> Bool {
        AXNode.pressRoles.contains(i.role) || isToggle(i) || ["AXRow", "AXCell"].contains(i.role)
    }
    static func isToggle(_ i: UndoNodeInfo) -> Bool {
        ["AXCheckBox", "AXSwitch"].contains(i.role) || ["AXSwitch", "AXToggle"].contains(i.subrole)
    }
    static func isOption(_ i: UndoNodeInfo) -> Bool { ["AXRadioButton", "AXTab"].contains(i.role) }

    private func refuse(_ id: String, _ why: String, facts: UndoFacts?, target: UndoTarget? = nil, node: Node? = nil) -> Capture {
        Capture(id: id, kind: .none, node: nil, acted: node, before: nil, picks: nil, appPath: nil,
                prepared: UndoPrepared(id: id, restorable: false, reason: why, before: nil, target: target, facts: facts))
    }

    private func capture(_ id: String, _ n: Node, _ info: UndoNodeInfo, typing: String? = nil, lastPopUp: Node?, pressed: Bool = false,
                         expired: () -> Bool) -> Capture {
        if info.isSecure {
            // No value, no length, no label: not even where it sits.
            let who = apps.identity(n.undoPID)
            let target = UndoTarget(app: apps.name(n.undoPID), bundle: apps.bundle(n.undoPID), pid: Int(n.undoPID), started: who.map(Self.started),
                                    role: info.role)
            return refuse(id, "password", facts: UndoFacts(role: info.role, password: true), target: target, node: n)
        }
        var holder = n, holderInfo = info
        var kind = Kind.none
        var picks: String?
        var facts = UndoFacts(role: AXSearch.reportedRole(role: info.role, subrole: info.subrole), label: name(n, info))
        if AXNode.textRoles.contains(info.role) {
            facts.search = facts.role == "AXSearchField" || Self.addressBarIDs.contains(info.identifier)
            if pressed { return refuse(id, "no_change", facts: facts, node: n) }  // only puts the cursor there
            kind = .text
        } else if Self.isToggle(info) {
            kind = .toggle
        } else if Self.isOption(info) {
            kind = .choice
            picks = facts.label
            guard let group = n.undoParent(), let gi = group.undoInfo(), options(group).count > 1 else {
                return refuse(id, "not_supported", facts: facts, node: n)
            }
            (holder, holderInfo) = (group, gi)
        } else if info.role == "AXPopUpButton" {
            kind = .choice  // opens its menu; the value stays
        } else if info.role == "AXMenuItem", let menu = n.undoParent(), menu.undoInfo()?.role == "AXMenu",
                  let button = popUp(of: menu, item: n, last: lastPopUp), let bi = button.undoInfo() {
            kind = .choice
            picks = facts.label
            facts.role = bi.role  // the name stays the item's: it says what the pick does
            (holder, holderInfo) = (button, bi)
            // A pull-down list of commands has no current choice.
            guard let current = button.undoValue()?.string, menu.undoChildren().contains(where: { itemName($0) == current }) else {
                return refuse(id, "not_supported", facts: facts, node: n)
            }
        } else {
            return refuse(id, "not_supported", facts: facts, node: n)
        }
        if expired() { return refuse(id, "timeout", facts: facts, node: n) }
        guard let place = place(holder, expired: expired) else {
            return refuse(id, expired() ? "timeout" : "not_read", facts: facts, node: n)
        }
        let who = apps.identity(holder.undoPID)
        let bundle = apps.bundle(holder.undoPID)
        let target = UndoTarget(app: apps.name(holder.undoPID), bundle: bundle, pid: Int(holder.undoPID), started: who.map(Self.started),
                                window: place.window, role: holderInfo.role, label: name(holder, holderInfo),
                                identifier: holderInfo.identifier, path: place.path)
        guard who != nil else { return refuse(id, "not_read", facts: facts, target: target, node: n) }
        var before: JSONValue?
        var insertion: UndoInsertion?
        switch kind {
        case .text:
            facts.editor = !place.inPage && Self.isEditor(role: info.role, label: facts.label, bundle: bundle)
            if (holder.undoLength() ?? 0) > Self.maxText * 2 { return refuse(id, "too_long", facts: facts, target: target, node: n) }
            guard let v = holder.undoValue()?.string else { return refuse(id, "not_read", facts: facts, target: target, node: n) }
            if v.unicodeScalars.count > Self.maxText { return refuse(id, "too_long", facts: facts, target: target, node: n) }
            facts.rich = style(holder, holderInfo, text: v, inPage: place.inPage) != .plain
            // Plain texts too: an emoji typed into one gives it a second font.
            if !place.inPage, info.role == "AXTextArea", typing?.isEmpty == false { insertion = insertionPoint(holder, text: v) }
            if facts.rich, insertion == nil || expired() { return refuse(id, "rich_text", facts: facts, target: target, node: n) }
            guard insertion != nil || holder.undoCanSetValue() else { return refuse(id, "read_only", facts: facts, target: target, node: n) }
            before = .string(v)
        case .toggle:
            guard let on = Self.onOff(holder.undoValue()) else { return refuse(id, "not_read", facts: facts, target: target, node: n) }
            before = .bool(on)
        case .choice:
            guard let v = choice(holder, holderInfo), !v.isEmpty else { return refuse(id, "not_read", facts: facts, target: target, node: n) }
            // Two options with one name can't be told apart later.
            if holderInfo.role != "AXPopUpButton", options(holder).filter({ optionName($0) == v }).count != 1 {
                return refuse(id, "not_supported", facts: facts, target: target, node: n)
            }
            before = .string(v)
        case .app, .none: break
        }
        if expired() { return refuse(id, "timeout", facts: facts, target: target, node: n) }
        return Capture(id: id, kind: kind, node: holder, acted: n, before: before, picks: picks, appPath: nil,
                       prepared: UndoPrepared(id: id, restorable: true, before: before, target: target, facts: facts), insertion: insertion, window: place.top)
    }

    /// Where typing into a formatted text would go, and how the text around
    /// it looks. nil when it would replace something, or when any of that
    /// can't be read: a formatted text that is gone can't be put back.
    private func insertionPoint(_ n: Node, text: String) -> UndoInsertion? {
        let length = text.utf16.count
        guard n.undoCanReplace(), let at = n.undoSelection(), at.length == 0, at.location <= length,
              let head = n.undoFormat(NSRange(location: 0, length: at.location)),
              let tail = n.undoFormat(NSRange(location: at.location, length: length - at.location)) else { return nil }
        return UndoInsertion(at: at.location, head: head, tail: tail)
    }

    /// The typed stretch, when what is there now is the old text, looking the
    /// same, plus exactly what was typed. A word the Mac corrected, a list it
    /// started or a letter the user typed meanwhile: nil.
    private func inserted(_ i: UndoInsertion, _ n: Node, before: String, now: String, typed: String) -> UndoInsertion? {
        let old = before as NSString, new = now as NSString
        let length = new.length - old.length
        guard length > 0, i.at <= old.length, new.substring(to: i.at) == old.substring(to: i.at),
              new.substring(from: i.at + length) == old.substring(from: i.at),
              Self.exact(new.substring(with: NSRange(location: i.at, length: length))) == Self.exact(typed) else { return nil }
        var out = i
        out.length = length
        guard let ours = n.undoFormat(NSRange(location: i.at, length: length)) else { return nil }
        out.ours = ours
        return looks(out, n, withOurs: true) ? out : nil
    }

    /// Every letter and space counts; only the shapes a Mac gives quotes and
    /// line ends as they are typed do not.
    static func exact(_ s: String) -> [UInt8] {
        var s = s.replacingOccurrences(of: "\r\n", with: "\n")
        for (shape, key) in ["\u{201C}": "\"", "\u{201D}": "\"", "\u{2018}": "'", "\u{2019}": "'", "\u{A0}": " "] {
            s = s.replacingOccurrences(of: shape, with: key)
        }
        return Array(s.utf8)
    }

    /// Does the text around the typed stretch, and that stretch, look as saved?
    private func looks(_ i: UndoInsertion, _ n: Node, withOurs: Bool) -> Bool {
        let length = withOurs ? i.length : 0
        guard n.undoFormat(NSRange(location: 0, length: i.at)) == i.head,
              n.undoFormat(NSRange(location: i.at + length, length: i.tail.seen.length)) == i.tail else { return false }
        return !withOurs || n.undoFormat(NSRange(location: i.at, length: i.length)) == i.ours
    }

    private func captureOpen(_ id: String, _ target: OpenTarget?) -> Capture {
        guard case .app(let path)? = target else { return refuse(id, "not_supported", facts: UndoFacts(role: "")) }
        let pid = apps.running(path)
        let facts = UndoFacts(role: "AXApplication", label: apps.nameAt(path), wasRunning: pid != nil)
        // The process does not exist yet, so it has no number or start time.
        // The place on disk says which copy was opened.
        let t = UndoTarget(app: apps.nameAt(path), bundle: apps.bundleAt(path), pid: pid.map(Int.init), started: pid.flatMap(apps.identity).map(Self.started),
                           role: "AXApplication", identifier: path)
        if pid != nil { return refuse(id, "already_running", facts: facts, target: t) }
        return Capture(id: id, kind: .app, node: nil, acted: nil, before: .bool(false), picks: nil, appPath: path,
                       prepared: UndoPrepared(id: id, restorable: true, before: .bool(false), target: t, facts: facts))
    }

    /// Right before the action: is it still the control that was read, with
    /// the value that was saved? nil when it is, else why not.
    func changed(_ c: Capture, subject: Subject) -> String? {
        switch subject {
        case .keys(let find):
            // The keys must still go to the control the brain was told about.
            if let then = c.acted, !(find().map { $0.undoSame(then) } ?? false) { return "the keyboard focus moved" }
        case .open:
            if let path = c.appPath, apps.running(path) != nil { return "the app was opened meanwhile" }
        case .press, .field, .nothing: break
        }
        guard c.prepared.restorable, let node = c.node, let before = c.before else { return nil }
        guard let v = read(node, c.kind) else { return "the control can't be read any more" }
        guard Self.same(v, before) else { return "the value changed meanwhile" }
        // Formatted words selected since would be typed over, and can't be put back.
        if c.prepared.facts?.rich == true, let i = c.insertion, node.undoSelection() != NSRange(location: i.at, length: 0) {
            return "the cursor moved"
        }
        return nil
    }

    // MARK: - After

    /// The new value, once the control settled, and whether the action
    /// happened. `typed`: the text the action typed. `stopped`: gives up.
    func after(_ c: Capture?, id: String, ok: Bool, posted: Bool, via: String, typed: String? = nil,
               insertion found: ((UndoInsertion?) -> Void)? = nil,
               stopped: () -> Bool = { false }) -> (outcome: UndoOutcome, launched: ProcessIdentity?) {
        func say(_ word: String, _ v: JSONValue? = nil) -> (UndoOutcome, ProcessIdentity?) {
            (UndoOutcome(id: id, after: v, outcome: word), nil)
        }
        if !ok && !posted, c?.node == nil { return say("failed") }
        if via == "dry-run" { return say("failed") }  // a dry run changes nothing
        guard let c, c.prepared.restorable else {
            // Nothing to read back. An app that took the press itself did it;
            // events sent to a point or a window may have gone nowhere.
            let secure = c?.prepared.facts?.password == true
            return say(ok && !secure && (via.hasPrefix("ax-") || via == "workspace") ? "done" : "unknown")
        }
        if c.kind == .app {
            guard let path = c.appPath else { return say("unknown") }
            let end = now() + launchWait
            while true {
                if let pid = apps.running(path), let who = apps.identity(pid) {
                    var t = c.prepared.target
                    t?.pid = Int(pid)
                    t?.started = Self.started(who)
                    return (UndoOutcome(id: id, after: .bool(true), outcome: "done", target: t), who)
                }
                if stopped() || now() >= end { return say("unknown") }
                sleep(0.02)
            }
        }
        guard let node = c.node, let before = c.before else { return say("unknown") }
        let checked = via.hasPrefix("ax-")  // the executor saw the text arrive
        let end = now() + settle
        var last: JSONValue?
        while true {
            if let v = read(node, c.kind) {
                let steady = last.map { Self.same($0, v) } ?? false
                last = v
                switch c.kind {
                case .toggle:
                    if !Self.same(v, before) { return say("done", v) }
                case .choice:
                    if c.picks == nil ? Self.same(v, before) : v.string == c.picks { return say("done", v) }
                case .text:
                    let moved = !Self.same(v, before)
                    if let typed {
                        if (moved || (ok && checked)), steady || (ok && checked), Self.holds(typed, v.string ?? "") {
                            let ours = Self.onlyOurs(before: before.string ?? "", typed: typed, now: v.string ?? "")
                            guard let i = c.insertion else { return ours ? say("done", v) : say("done") }
                            // It is there, but the new value is told only when
                            // undo can take out exactly this and nothing else.
                            guard let mine = inserted(i, node, before: before.string ?? "", now: v.string ?? "", typed: typed) else {
                                found?(nil)
                                return ours && c.prepared.facts?.rich != true ? say("done", v) : say("done")
                            }
                            found?(mine)
                            return say("done", v)
                        }
                    } else if moved, steady {
                        return Self.onlyOurs(before: before.string ?? "", typed: nil, now: v.string ?? "") ? say("done", v) : say("done")
                    }
                case .app, .none: break
                }
            } else {
                last = nil
            }
            // Refused before it posted anything: one look is enough.
            if !ok, !posted, let last, Self.same(last, before) { break }
            if stopped() || now() >= end { break }
            sleep(0.02)
        }
        // The action said it failed and the value is as it was: nothing changed.
        if !ok, let last, Self.same(last, before) { return say("failed", last) }
        // Formatted, and not exactly what was typed: no value, so undo leaves it alone.
        if c.insertion != nil, c.prepared.facts?.rich == true { return say("unknown") }
        return say("unknown", c.kind == .text && (last?.string?.unicodeScalars.count ?? 0) > Self.maxText ? nil : last)
    }

    /// Is the new text the old one with exactly what was typed in one place,
    /// or in place of one stretch? For a key (`typed` nil): one stretch less,
    /// or spaces and lines in one place. Anything more may be what the user
    /// typed at the same moment, and putting the old text back would lose it.
    static func onlyOurs(before: String, typed: String?, now: String) -> Bool {
        func plain(_ s: String) -> [UInt8] { exact(s.replacingOccurrences(of: "\r\n", with: "\n").replacingOccurrences(of: "\r", with: "\n")) }
        let old = plain(before), new = plain(now)
        let head = zip(old, new).prefix { $0 == $1 }.count
        let tail = zip(old.reversed(), new.reversed()).prefix { $0 == $1 }.count
        guard let typed else {
            let rest = min(tail, old.count - head, new.count - head)
            return new[head..<(new.count - rest)].allSatisfy { [9, 10, 32].contains($0) }
        }
        let ours = plain(typed), kept = new.count - ours.count
        guard kept >= 0, kept <= old.count, kept - tail <= head else { return false }
        return (max(0, kept - tail)...min(head, kept)).contains { new[$0..<($0 + ours.count)].elementsEqual(ours) }
    }

    /// The typed text is there. Fields that format what is typed (a phone
    /// number) keep its letters and digits in order.
    static func holds(_ typed: String, _ value: String) -> Bool {
        let t = Executor.normalizeAXText(typed), v = Executor.normalizeAXText(value)
        if v.contains(t) { return true }
        func core(_ s: String) -> String { String(String.UnicodeScalarView(s.unicodeScalars.filter(CharacterSet.alphanumerics.contains))) }
        let ct = core(t)
        return !ct.isEmpty && core(v).contains(ct)
    }

    // MARK: - Restore

    /// Finds the control by every part of the target, checks that nobody
    /// changed it, puts the value back and reads it again. `launched`: the
    /// process this action started, for `app`. `known`: the control as it was
    /// captured, and `window`: the one it was in, to tell twins apart.
    /// `insertion`: what was typed into a formatted text.
    func restore(_ r: UndoRestore, launched: ProcessIdentity?, known: Node?, window: Node? = nil, insertion: UndoInsertion? = nil, gate: UndoGate) -> UndoRestored {
        func say(_ word: String, _ v: JSONValue? = nil) -> UndoRestored {
            let long = (v?.string?.unicodeScalars.count ?? 0) > Self.maxText
            return UndoRestored(id: r.id, outcome: word, now: long ? nil : v)
        }
        guard let expect = r.expect, let value = r.value, let kind = Kind(rawValue: r.kind) else { return say("failed") }
        // Put on the list since the action: not even an undo touches it.
        let pid = kind == .app ? apps.running(r.target.identifier) : r.target.pid.flatMap { pid_t(exactly: $0) }
        if let pid, apps.neverTouched(pid) { return say("failed") }
        if kind == .app { return restoreApp(r, launched: launched, gate: gate) }
        guard let node = find(r.target, known: known, window: window) else { return say("gone") }
        guard let info = node.undoInfo() else { return say("gone") }
        guard Self.fits(kind, info) else { return say("failed") }
        guard let current = read(node, kind) else { return say(info.isSecure ? "failed" : "gone") }
        guard Self.same(current, expect) else { return say("conflict", current) }
        if Self.same(current, value) { return say("undone", current) }  // already as it was
        switch kind {
        case .text:
            guard let text = value.string else { return say("failed", current) }
            if let i = insertion {
                guard let done = gate.change({ () -> Bool? in
                    // Everything as it was right after the typing, words and looks, or nothing is touched.
                    guard let v = read(node, kind), Self.same(v, expect), looks(i, node, withOurs: true) else { return nil }
                    return node.undoReplace(NSRange(location: i.at, length: i.length), with: "")
                }) else { return say("failed", current) }
                guard done != nil else { return say("conflict", read(node, kind)) }
                let end = now() + restoreWait
                var seen: JSONValue?
                repeat {
                    seen = read(node, kind)
                    if let seen, Self.same(seen, value), looks(i, node, withOurs: false) { return say("undone", seen) }
                    sleep(0.02)
                } while now() < end && !gate.stopped
                return say("failed", seen)
            }
            // Formatted since: plain text would throw the formatting away.
            guard let place = place(node), style(node, info, text: current.string ?? "", inPage: place.inPage) == .plain else {
                return say("conflict", current)
            }
            guard node.undoCanSetValue() else { return say("failed", current) }
            // Checked and changed under one lock: a stop or a user's edit in between is seen.
            let done = gate.change { () -> UndoRestored? in
                guard let again = node.undoInfo(), !again.isSecure, let v = read(node, kind) else { return say("failed") }
                guard Self.same(v, expect) else { return say("conflict", v) }
                // A slow app can report a time-out and still do it: the read below decides.
                _ = node.undoSetText(text)
                return nil
            }
            guard let done else { return say("failed", current) }
            if let early = done { return early }
        case .toggle:
            guard info.enabled, let done = gate.change({ () -> UndoRestored? in
                guard let v = read(node, kind), Self.same(v, expect) else { return say("conflict", read(node, kind)) }
                _ = node.undoPress()
                return nil
            }) else { return say("failed", current) }
            if let early = done { return early }
        case .choice:
            guard let name = value.string, info.enabled else { return say("failed", current) }
            guard pick(name, in: node, info, gate: gate) else { return say("failed", read(node, kind)) }
        case .app, .none:
            return say("failed")
        }
        let end = now() + restoreWait
        var seen: JSONValue?
        repeat {
            seen = read(node, kind)
            if let seen, Self.same(seen, value) { return say("undone", seen) }
            sleep(0.02)
        } while now() < end && !gate.stopped
        return say("failed", seen)
    }

    private func restoreApp(_ r: UndoRestore, launched: ProcessIdentity?, gate: UndoGate) -> UndoRestored {
        func say(_ word: String, _ v: Bool? = nil) -> UndoRestored { UndoRestored(id: r.id, outcome: word, now: v.map(JSONValue.bool)) }
        // Undo only ever closes an app that an action opened.
        guard r.expect?.bool == true, let value = r.value?.bool, !r.target.identifier.isEmpty else { return say("failed") }
        guard let pid = apps.running(r.target.identifier) else { return say("gone", false) }
        guard apps.bundle(pid) == r.target.bundle, let who = apps.identity(pid) else { return say("gone") }
        if let p = r.target.pid, p != Int(pid) { return say("gone") }
        if let s = r.target.started, abs(s - Self.started(who)) > 0.001 { return say("gone") }
        // Quit and opened again since (by the user): that copy is theirs.
        // After a restart of Open PA nobody knows which copy this is.
        guard let mine = launched ?? (r.target.pid != nil && r.target.started != nil ? who : nil), mine == who else { return say("conflict", true) }
        if value { return say("undone", true) }  // only asked whether it is still ours
        guard let asked = gate.change({ apps.quit(pid) }), asked else { return say("failed", true) }
        let end = now() + quitWait
        repeat {
            if apps.identity(pid) != who { return say("undone", false) }
            sleep(0.05)
        } while now() < end && !gate.stopped
        return say("conflict", true)  // it asks to save, or stays open: never forced
    }

    /// The one control that matches every part of the target, or nil.
    /// `window`: the one it was in, so that a new window with the same title
    /// is never taken for a closed one.
    func find(_ t: UndoTarget, known: Node?, window: Node? = nil) -> Node? {
        guard let pid = t.pid.flatMap({ pid_t(exactly: $0) }), let started = t.started, let who = apps.identity(pid), abs(Self.started(who) - started) <= 0.001,
              apps.bundle(pid) == t.bundle, let root = apps.root(pid) else { return nil }
        var path = t.path[...]
        let tops: [Node]
        if path.hasPrefix("/") {
            path = path.dropFirst()
            tops = [root]
        } else {
            tops = root.undoWindows().filter { w in w.undoInfo()?.title == t.window && (window.map { w.undoSame($0) } ?? true) }
        }
        let steps = path.split(separator: ".").map { Int($0) }
        guard steps.count <= Self.maxDepth, !steps.contains(nil) else { return nil }
        let found = tops.compactMap { top -> Node? in
            var n = top
            for case let i? in steps {
                let kids = n.undoChildren()
                guard kids.indices.contains(i) else { return nil }
                n = kids[i]
            }
            guard n.undoPID == pid, let info = n.undoInfo(), !info.isSecure, info.role == t.role, info.identifier == t.identifier,
                  name(n, info) == t.label else { return nil }
            return n
        }
        // The control itself is still there, and this is another one like it.
        if let known, known.undoInfo() != nil { return found.first { $0.undoSame(known) } }
        if found.count == 1 { return found[0] }
        return nil
    }

    // MARK: - Reading

    /// The value now, never of a password field: a field can turn into one.
    func read(_ n: Node, _ kind: Kind) -> JSONValue? {
        guard let info = n.undoInfo(), !info.isSecure else { return nil }
        switch kind {
        case .text: return n.undoValue()?.string.map(JSONValue.string)
        case .toggle: return Self.onOff(n.undoValue()).map(JSONValue.bool)
        case .choice: return choice(n, info).map(JSONValue.string)
        case .app, .none: return nil
        }
    }

    /// Byte for byte: "é" typed two ways is not the same text.
    static func same(_ a: JSONValue, _ b: JSONValue) -> Bool {
        if case .string(let x) = a, case .string(let y) = b { return x.utf8.elementsEqual(y.utf8) }
        return a == b
    }

    static func fits(_ kind: Kind, _ i: UndoNodeInfo) -> Bool {
        switch kind {
        case .text: return AXNode.textRoles.contains(i.role)
        case .toggle: return isToggle(i)
        case .choice, .app, .none: return true  // checked when the choice is read
        }
    }

    /// On or off; nil for a half-checked box, which can't be put back by a press.
    static func onOff(_ v: JSONValue?) -> Bool? {
        switch v {
        case .bool(let b)?: return b
        case .number(let n)? where n == 0 || n == 1: return n == 1
        case .string("0")?: return false
        case .string("1")?: return true
        default: return nil
        }
    }

    static func started(_ p: ProcessIdentity) -> Double { Double(p.startSec) + Double(p.startUsec) / 1_000_000 }

    /// What the control is called. Never its value: a pop-up button that
    /// shows its choice as its title would change its name with every pick.
    func name(_ n: Node, _ i: UndoNodeInfo) -> String {
        let shown = i.role == "AXPopUpButton" ? n.undoValue()?.string : nil
        let own = [i.title, i.label, i.placeholder].first { !$0.trimmingCharacters(in: .whitespaces).isEmpty && $0 != shown }
        return String((own ?? n.undoTitleText() ?? "").prefix(ElementContext.nameLimit))
    }

    private func itemName(_ n: Node) -> String? { n.undoInfo().map { $0.title.isEmpty ? $0.label : $0.title } }
    private func optionName(_ n: Node) -> String? { n.undoInfo().map { name(n, $0) } }
    private func options(_ group: Node) -> [Node] { group.undoChildren().filter { $0.undoInfo().map(Self.isOption) ?? false } }

    private func choice(_ n: Node, _ i: UndoNodeInfo) -> String? {
        if i.role == "AXPopUpButton" { return n.undoValue()?.string }
        let on = options(n).filter { Self.onOff($0.undoValue()) == true }
        return on.count == 1 ? optionName(on[0]) : nil
    }

    private func popUp(of menu: Node, item: Node, last: Node?) -> Node? {
        if let p = menu.undoParent(), p.undoInfo()?.role == "AXPopUpButton" { return p }
        // Some apps hang the menu elsewhere: then the button that has focus, or the one just pressed.
        if let f = apps.root(item.undoPID)?.undoFocused(), f.undoInfo()?.role == "AXPopUpButton" { return f }
        return last.flatMap { $0.undoPID == item.undoPID ? $0 : nil }
    }

    /// Presses the option with this name; false when it isn't there exactly once.
    private func pick(_ name: String, in n: Node, _ i: UndoNodeInfo, gate: UndoGate) -> Bool {
        guard i.role == "AXPopUpButton" else {
            let hits = options(n).filter { optionName($0) == name }
            guard hits.count == 1 else { return false }
            return gate.change { _ = hits[0].undoPress() } != nil
        }
        // Pressing a pop-up button can report a time-out while its menu is open: the menu decides.
        guard gate.change({ _ = n.undoPress() }) != nil else { return false }
        let end = now() + 1
        while true {
            if let menu = n.undoOpenMenu() {
                let hits = menu.undoChildren().filter { itemName($0) == name }
                if hits.count == 1, gate.change({ _ = hits[0].undoPress() }) != nil { return true }
                if !hits.isEmpty || gate.stopped { break }
            }
            if now() >= end || gate.stopped { break }
            sleep(0.02)
        }
        n.undoCloseMenu()  // never leave a menu open
        return false
    }

    /// Where a control sits: its window's title and the child numbers from
    /// the window down. "/" starts at the application, for a control in no window.
    func place(_ n: Node, expired: () -> Bool = { false }) -> (window: String, path: String, inPage: Bool, top: Node?)? {
        var steps: [Int] = []
        var inPage = false
        var at = n
        for _ in 0..<Self.maxDepth {
            guard !expired(), let info = at.undoInfo() else { return nil }
            if info.role == "AXWebArea" { inPage = true }
            let path = steps.reversed().map(String.init).joined(separator: ".")
            if info.role == "AXWindow" { return (info.title, path, inPage, at) }
            if info.role == "AXApplication" { return ("", "/" + path, inPage, nil) }
            guard let up = at.undoParent(), let i = up.undoChildren().firstIndex(where: { $0.undoSame(at) }) else { return nil }
            steps.append(i)
            at = up
        }
        return nil
    }

    /// Plain only when that is known. In a web page a field that can hold
    /// formatting shows its content as children; an `<input>` never does.
    func style(_ n: Node, _ i: UndoNodeInfo, text: String, inPage: Bool) -> UndoTextStyle {
        if inPage {
            if !n.undoChildren().isEmpty { return .rich }
            if i.role == "AXTextArea", text.isEmpty || text == "\n" { return .unknown }  // an empty editor looks the same
            return n.undoStyle() == .rich ? .rich : .plain
        }
        return text.isEmpty ? .plain : n.undoStyle()
    }

    static var addressBarIDs: Set<String> { ["WEB_BROWSER_ADDRESS_AND_SEARCH_FIELD"] }

    /// A document's own text, where Return adds a line. A short list of
    /// document apps, and never a box named like a chat.
    static func isEditor(role: String, label: String, bundle: String) -> Bool {
        guard role == "AXTextArea" else { return false }
        let l = label.lowercased()
        if bundle.lowercased() == "com.apple.dt.xcode" { return l.hasPrefix("source editor") }
        let chat = ["chat", "message", "reply", "comment", "ask", "prompt", "send", "post"]
        return ["com.apple.textedit", "com.apple.notes", "com.apple.iwork.pages", "com.microsoft.word", "net.shinyfrog.bear"]
            .contains(bundle.lowercased()) && !chat.contains(where: l.contains)
    }
}
