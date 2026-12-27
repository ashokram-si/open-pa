import AppKit
import Foundation
import OpenPACore

/// What the session asks of undo. One type in the app; tests pass a fake tree.
protocol UndoDesking: AnyObject {
    /// Reads the old value. `reply` runs once, on the main queue, within the
    /// deadline; after it the late read is thrown away.
    func prepare(id: String, command: Command, element: AXNode?, point: CGPoint?, reply: @escaping (UndoPrepared) -> Void)
    /// Right before the action, on the executor queue: why it must not run, or nil.
    func changed(id: String, command: Command, element: AXNode?, point: CGPoint?) -> String?
    /// After the action: reads the new value once it settled.
    func after(id: String, command: Command?, outcome: ExecOutcome, stopped: @escaping () -> Bool, reply: @escaping (UndoOutcome) -> Void)
    func restore(_ r: UndoRestore, reply: @escaping (UndoRestored) -> Void)
    /// Nothing is changed any more once this returns.
    func stop()
}

/// Runs the undo reads on their own queue, so a slow app holds neither the
/// main thread nor the executor queue (which Stop waits for), and keeps what
/// was read until the action and its undo.
final class UndoDesk<Node: UndoNode>: UndoDesking {
    typealias Reader = UndoReader<Node>

    let reader: Reader
    /// Command, table element, global point: what it will touch.
    let subject: (Command, AXNode?, CGPoint?) -> Reader.Subject
    /// What undo prepares on, before its own queue: the executor queue.
    let prepareOn: DispatchQueue
    let queue: DispatchQueue
    /// The contract's 300 ms, less the time a reply needs to leave.
    var deadline = 0.28
    /// Runs the block after that many seconds, off the main thread. Tests put
    /// their own here, so they need no real wait.
    var timer: (Double, @escaping () -> Void) -> Void = {
        DispatchQueue.global(qos: .userInitiated).asyncAfter(deadline: .now() + $0, execute: $1)
    }

    private let lock = NSLock()
    private var captures: [String: Reader.Capture] = [:]
    private var launched: [String: ProcessIdentity] = [:]
    private var order: [String] = []
    private var lastPopUp: Node?
    private var gate = UndoGate()
    /// How many actions keep their control: enough for a long task.
    static var kept: Int { 300 }

    init(reader: Reader, prepareOn: DispatchQueue, queue: DispatchQueue = DispatchQueue(label: "openpa.undo", qos: .userInitiated),
         subject: @escaping (Command, AXNode?, CGPoint?) -> Reader.Subject) {
        self.reader = reader
        self.prepareOn = prepareOn
        self.queue = queue
        self.subject = subject
    }

    private final class Once: @unchecked Sendable {
        private let lock = NSLock()
        private var taken = false
        func take() -> Bool { lock.withLock { defer { taken = true }; return !taken } }
        var used: Bool { lock.withLock { taken } }
    }

    func prepare(id: String, command: Command, element: AXNode?, point: CGPoint?, reply: @escaping (UndoPrepared) -> Void) {
        let once = Once()
        let gate = lock.withLock { self.gate }
        let end = reader.now() + deadline
        func answer(_ p: UndoPrepared) { DispatchQueue.main.async { reply(p) } }
        timer(deadline) {
            if once.take() { answer(UndoPrepared(id: id, restorable: false, reason: "timeout")) }
        }
        prepareOn.async { [self] in
            let what = subject(command, element, point)
            queue.async { [self] in
                let expired = { once.used || gate.stopped || self.reader.now() >= end }
                guard !once.used else { return }
                var c = reader.capture(id: id, subject: what, typing: Self.typed(command), lastPopUp: lock.withLock { lastPopUp }, expired: expired)
                if gate.stopped { c.prepared = UndoPrepared(id: id, restorable: false, reason: "stopped") }
                guard once.take() else { return }
                keep(c)
                answer(c.prepared)
            }
        }
    }

    static func typed(_ command: Command) -> String? {
        switch command {
        case .type(let t): return t
        case .typeElement(_, let t): return t
        default: return nil
        }
    }

    private func keep(_ c: Reader.Capture) {
        lock.withLock {
            if captures.updateValue(c, forKey: c.id) == nil { order.append(c.id) }
            if let n = c.node, c.picks == nil, c.kind == .choice { lastPopUp = n }
            while order.count > Self.kept {
                let old = order.removeFirst()
                captures[old] = nil
                launched[old] = nil
            }
        }
    }

    private func capture(_ id: String) -> Reader.Capture? { lock.withLock { captures[id] } }

    func changed(id: String, command: Command, element: AXNode?, point: CGPoint?) -> String? {
        guard let c = capture(id) else { return nil }
        return reader.changed(c, subject: subject(command, element, point))
    }

    func after(id: String, command: Command?, outcome out: ExecOutcome, stopped: @escaping () -> Bool,
               reply: @escaping (UndoOutcome) -> Void) {
        let c = capture(id)
        let typed = command.flatMap(Self.typed)
        queue.async { [self] in
            // A launch that timed out can still finish: not "nothing happened".
            let posted = out.via != "none" || out.postedAt != nil || out.error == "open_timeout"
            let r = reader.after(c, id: id, ok: out.ok, posted: posted, via: out.via, typed: typed, insertion: { i in self.lock.withLock { self.captures[id]?.insertion = i } }, stopped: stopped)
            lock.withLock {
                if let who = r.launched { launched[id] = who }
                captures[id]?.told = r.outcome.after
            }
            DispatchQueue.main.async { reply(r.outcome) }
        }
    }

    func restore(_ r: UndoRestore, reply: @escaping (UndoRestored) -> Void) {
        // Found by the target: the restore has an id of its own.
        let (gate, who, saved) = lock.withLock { () -> (UndoGate, ProcessIdentity?, [Reader.Capture]) in
            let ids = order.reversed().filter { captures[$0]?.prepared.target == r.target }
            return (self.gate, ids.lazy.compactMap { [self] in launched[$0] }.first, ids.compactMap { captures[$0] })
        }
        queue.async { [self] in
            // The step meant: it found this old value and left this new one.
            let steps = saved.filter { !$0.undone && $0.before == r.value && $0.told != nil && $0.told == r.expect }
            let likely = steps.isEmpty ? saved : steps
            // Two windows can look the same and hold the same text. Nothing
            // says which one is meant, so neither is touched.
            let live = likely.compactMap(\.node).filter { $0.undoInfo() != nil }
            let windows = likely.compactMap(\.window)
            let twins = live.dropFirst().contains { !$0.undoSame(live[0]) } || windows.dropFirst().contains { !$0.undoSame(windows[0]) }
            let out = gate.stopped ? UndoRestored(id: r.id, outcome: "failed")
                : twins ? UndoRestored(id: r.id, outcome: live.isEmpty ? "gone" : "failed", now: live.first.flatMap { reader.read($0, likely[0].kind) })
                : reader.restore(r, launched: who, known: live.first, window: windows.first, insertion: steps.lazy.compactMap(\.insertion).first { $0.ours != nil }, gate: gate)
            if out.outcome == "undone", r.expect != r.value {
                lock.withLock { for s in steps { captures[s.id]?.undone = true } }
            }
            DispatchQueue.main.async { reply(out) }
        }
    }

    func stop() {
        let old = lock.withLock { () -> UndoGate in
            defer { gate = UndoGate() }
            return gate
        }
        old.stop()
    }
}

// MARK: - The real controls

extension AXNode: UndoNode {
    /// Every read answers within 0.1 s: one hung app must not use up the 300 ms.
    private var quick: AXUIElement {
        AXUIElementSetMessagingTimeout(element, 0.1)
        return element
    }

    /// The same control as an object of undo's own. The short time-out above
    /// sticks to the object: on the one the executor presses, a press that
    /// opens a dialog would look failed after 0.1 s and be clicked again.
    var undoOwn: AXNode? { parent?.undoChildren().first { CFEqual($0.element, element) } }

    var undoPID: pid_t { pid }

    func undoInfo() -> UndoNodeInfo? {
        _ = quick
        let kind = attrs([kAXRoleAttribute, kAXSubroleAttribute])
        guard let role = AXNode.text(kind[0]), !role.isEmpty else { return nil }
        var i = UndoNodeInfo(role: role, subrole: AXNode.text(kind[1]) ?? "")
        guard !i.isSecure else { return i }
        let v = attrs([kAXTitleAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute, kAXIdentifierAttribute, kAXEnabledAttribute])
        i.title = AXNode.text(v[0]) ?? ""
        i.label = AXNode.text(v[1]) ?? ""
        i.placeholder = AXNode.text(v[2]) ?? ""
        i.identifier = AXNode.text(v[3]) ?? ""
        i.enabled = (v[4] as? Bool) ?? true
        return i
    }

    func undoValue() -> JSONValue? {
        _ = quick
        guard let v = attr(kAXValueAttribute) else { return nil }
        if let s = v as? String { return .string(s) }
        if let s = v as? NSAttributedString { return .string(s.string) }
        if CFGetTypeID(v) == CFBooleanGetTypeID() { return .bool(CFBooleanGetValue((v as! CFBoolean))) }
        if let n = v as? NSNumber { return .number(n.doubleValue) }
        return nil
    }

    func undoLength() -> Int? { (attr(kAXNumberOfCharactersAttribute) as? NSNumber)?.intValue }

    func undoStyle() -> UndoTextStyle {
        guard let n = undoLength(), n > 0 else { return .unknown }
        var range = CFRange(location: 0, length: n)
        var out: CFTypeRef?
        guard let arg = AXValueCreate(.cfRange, &range),
              AXUIElementCopyParameterizedAttributeValue(element, kAXAttributedStringForRangeParameterizedAttribute as CFString, arg, &out) == .success,
              let text = out as? NSAttributedString, text.length == n else { return .unknown }
        guard Self.style(of: text) == .plain else { return .rich }
        // Indents, spacing, alignment and lists show only in the RTF. An app
        // without it: known by its looks alone, as before.
        guard let all = undoFormat(NSRange(location: 0, length: n)) else { return .plain }
        return UndoFormat.uniform(all.rtf) ? .plain : .rich
    }

    /// Rich when two parts look different, or it holds a picture, a file or a
    /// link. Marks the Mac adds by itself (spelling, autocorrect) don't count.
    static func style(of text: NSAttributedString) -> UndoTextStyle {
        if text.string.unicodeScalars.contains("\u{FFFC}") { return .rich }
        let looks = ["AXFont", "AXForegroundColor", "AXBackgroundColor", "AXUnderline", "AXStrikethrough", "AXSuperscript", "AXShadow"]
        var first: NSDictionary?
        var rich = false
        text.enumerateAttributes(in: NSRange(location: 0, length: text.length)) { all, _, stop in
            let keyed = Dictionary(uniqueKeysWithValues: all.map { ($0.key.rawValue, $0.value) })
            let look = keyed.filter { looks.contains($0.key) } as NSDictionary
            if keyed["AXLink"] != nil || keyed["AXAttachment"] != nil || (first.map { !$0.isEqual(look) } ?? false) {
                rich = true
                stop.pointee = true
            }
            if first == nil { first = look }
        }
        return rich ? .rich : .plain
    }

    func undoTitleText() -> String? {
        guard let n = node(kAXTitleUIElementAttribute), let i = n.undoInfo(), i.role == "AXStaticText" else { return nil }
        let shown = i.title.isEmpty ? n.undoValue()?.string : i.title
        return (shown?.isEmpty ?? true) ? nil : shown
    }

    func undoParent() -> AXNode? {
        _ = quick
        return parent
    }
    func undoChildren() -> [AXNode] {
        _ = quick
        return children
    }
    func undoFocused() -> AXNode? {
        _ = quick
        return focused
    }
    func undoWindows() -> [AXNode] {
        _ = quick
        return allWindows
    }
    func undoSame(_ other: AXNode) -> Bool { CFEqual(element, other.element) }
    func undoCanSetValue() -> Bool { isSettable(kAXValueAttribute) }
    func undoSetText(_ text: String) -> Bool { set(kAXValueAttribute, text as CFString) }
    func undoPress() -> Bool { perform(kAXPressAction) }

    func undoOpenMenu() -> AXNode? {
        if let m = children.first(where: { $0.role == "AXMenu" }) { return m }
        return AXSearch.menuOver(self) ?? AXNode.application(pid: pid).children.first { $0.role == "AXMenu" }
    }

    func undoCloseMenu() { _ = undoOpenMenu()?.perform(kAXCancelAction) }
}

extension UndoApps where Node == AXNode {
    static func live(executor: Executor) -> UndoApps {
        UndoApps(root: { AXNode.application(pid: $0) }, identity: { ProcessIdentity.of($0) },
                 name: { NSRunningApplication(processIdentifier: $0)?.localizedName ?? "" },
                 bundle: { NSRunningApplication(processIdentifier: $0)?.bundleIdentifier ?? "" },
                 running: { executor.runningPID($0) },
                 nameAt: { URL(fileURLWithPath: $0).deletingPathExtension().lastPathComponent },
                 bundleAt: { Bundle(path: $0)?.bundleIdentifier ?? "" },
                 quit: { NSRunningApplication(processIdentifier: $0)?.terminate() ?? false },
                 neverTouched: { executor.neverTouched($0) })
    }
}

extension UndoDesk where Node == AXNode {
    static func live(executor: Executor, work: DispatchQueue) -> UndoDesk {
        UndoDesk(reader: Reader(apps: .live(executor: executor)), prepareOn: work) { command, element, point in
            subject(command, element: element, point: point, executor: executor)
        }
    }

    /// What a command will touch. Called on the executor queue; the reads
    /// themselves run where the closures are called.
    static func subject(_ c: Command, element: AXNode?, point: CGPoint?, executor: Executor) -> Reader.Subject {
        switch c {
        case .type, .press:
            guard let pid = executor.undoPID(at: nil), !executor.neverTouched(pid) else { return .keys({ nil }) }
            let last = executor.lastFocused.flatMap { $0.pid == pid ? $0 : nil }
            // Background types into the last field it focused when the app reports no text field.
            let fallback = executor.mode == .background ? last : nil
            return .keys({
                let f = AXNode.application(pid: pid).undoFocused()
                if let f, f.isText || fallback == nil { return f }
                return fallback?.undoOwn ?? f
            })
        case .pressElement: return .press({ element?.undoOwn })
        case .typeElement: return .field({ element?.undoOwn })
        case .click(_, _, .left, 1):
            guard let p = point, let pid = executor.undoPID(at: p), !executor.neverTouched(pid) else { return .press({ nil }) }
            return .press({
                let app = AXNode.application(pid: pid)
                AXUIElementSetMessagingTimeout(app.element, 0.1)
                return app.element(at: p)
            })
        case .open(let name):
            // A link or an e-mail address opens something nobody can close again for the user.
            if (try? OpenTarget.linkURL(name)) != nil { return .open(nil) }
            return .open(executor.resolveOpen(name))
        default: return .nothing
        }
    }
}
