import Foundation
import OpenPAClient
import OpenPACore

/// What the receipt and the undo buttons show. Every word the user reads
/// about undo is made here, from what the brain's journal says; nothing is
/// taken from what the AI said it did.
final class ReceiptModel: ObservableObject {
    enum Working: Equatable { case last, everything(task: String), demo }

    /// The newest finished task.
    @Published private(set) var receipt: Receipt?
    /// Tasks a crash or a quit cut off, oldest question first.
    @Published private(set) var interrupted: [Receipt] = []
    @Published private(set) var working: Working?
    @Published private(set) var report: UndoReport?
    /// Set when an undo ended without a report.
    @Published private(set) var problem: String?
    /// The connected brain keeps a journal.
    @Published private(set) var available = false

    var sendUndo: (String?) -> Void = { _ in }
    var sendKeep: (String) -> Void = { _ in }
    var sendDemo: () -> Void = {}
    var sendStop: () -> Void = {}
    /// Asks where to save the file, with this warning in the panel.
    var save: (ReceiptFile, String) -> Void = { _, _ in }
    /// The card has something new to show; or a task starts and it makes way.
    var show: () -> Void = {}
    var hide: () -> Void = {}
    var announce: (String) -> Void = { _ in }
    /// Ends the wait for a report that never comes. Replaceable in tests.
    var after: (Double, @escaping () -> Void) -> Void = { s, run in DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: run) }
    static let patience: Double = 90
    private var turn = 0
    private var undoing: String?  // the interrupted task being undone

    // MARK: From the brain

    func connected(undo: Bool) { available = undo }

    func disconnected() {
        available = false
        interrupted = []  // asked again after the next connection
        if working != nil { end(problem: "The connection dropped. Check your apps to see what was undone.") }
    }

    func received(_ r: Receipt) {
        // A task that changed nothing needs no card, unless it is the one shown.
        guard !r.lines.isEmpty || r.task == receipt?.task else { return }
        // A cut-off task that was partly undone: its card shows what is left.
        if let i = interrupted.firstIndex(where: { $0.task == r.task }) { interrupted[i] = r }
        let sameTask = r.task == receipt?.task
        receipt = r
        if working == .demo { end() }
        if !sameTask {
            if report?.task != r.task { report = nil }  // the demo reports first
            problem = nil
            announce("Receipt. \(Self.count(r.lines.count, "change")). \(r.can_undo > 0 ? "\(r.can_undo) can be undone." : "")")
        }
        show()
    }

    func received(_ r: UndoReport) {
        let task = undoing
        end()
        report = r
        if let task, !r.stopped { interrupted.removeAll { $0.task == task } }
        announce(Self.headline(r))
        show()
    }

    func received(interrupted tasks: [Receipt]) {
        interrupted = tasks
        guard let first = tasks.first else { return }
        announce("\(Self.interruptedTitle). \(first.request)")
        show()
    }

    /// The brain could not finish the undo or the demo.
    func failed(_ why: String) {
        guard working != nil else { return }
        end(problem: why)
        show()
    }

    func taskStarted() {
        guard working == nil, interrupted.isEmpty else { return }
        hide()
    }

    // MARK: Buttons

    var canUndo: Bool { available && working == nil && (receipt?.can_undo ?? 0) > 0 }
    var canUndoLast: Bool { canUndo && receipt.flatMap(Self.lastBlocked) == nil }
    var canStartDemo: Bool { available && working == nil }

    func undoLast() {
        guard canUndoLast else { return }
        begin(.last)
        sendUndo(nil)
    }

    func undoEverything() {
        guard canUndo, let task = receipt?.task else { return }
        begin(.everything(task: task))
        sendUndo(task)
    }

    func undoInterrupted() {
        guard available, working == nil, let task = interrupted.first?.task else { return }
        undoing = task
        begin(.everything(task: task))
        sendUndo(task)
    }

    func keepInterrupted() {
        guard working == nil, let task = interrupted.first?.task else { return }
        interrupted.removeFirst()
        sendKeep(task)
        if interrupted.isEmpty, receipt == nil { hide() }
    }

    /// The command box offers the demo unless its receipt would take the place
    /// of one that is still needed: a task to undo, or one that was cut off.
    var offersDemo: Bool { canStartDemo && interrupted.isEmpty && (receipt?.can_undo ?? 0) == 0 }

    var canSave: Bool { working == nil && receipt?.file != nil }

    func saveAsFile() {
        guard canSave, let file = receipt?.file else { return }
        save(file, Self.holds(file))
    }

    /// What the file tells about the user, said before it is saved.
    static func holds(_ f: ReceiptFile) -> String {
        let what: String
        switch (f.holds.contains("text"), f.holds.contains("files")) {
        case (true, true): what = "your own words and names of your files"
        case (true, false): what = "your own words and names from your screen"
        case (false, true): what = "names of your files"
        default: return "The file holds nothing you wrote and no file names."
        }
        return "The file will hold \(what). Anyone who gets it can read them."
    }

    /// Only a plain name, never a folder: the brain's when it is one.
    static func fileName(_ f: ReceiptFile) -> String {
        f.name.wholeMatch(of: #/Open PA receipt [0-9 .\-]{1,20}\.txt/#) == nil ? "Open PA receipt.txt" : f.name
    }

    func startDemo() {
        guard canStartDemo else { return }
        begin(.demo)
        sendDemo()
        show()
    }

    func stop() {
        guard working != nil else { return }
        sendStop()
        end(problem: "Stopped. What was undone before that stays undone.")
    }

    private func begin(_ w: Working) {
        working = w
        report = nil
        problem = nil
        turn += 1
        let mine = turn
        after(Self.patience) { [weak self] in
            guard let self, self.turn == mine, self.working != nil else { return }
            self.end(problem: "No answer came back. Check your apps to see what was undone.")
        }
    }

    private func end(problem: String? = nil) {
        working = nil
        undoing = nil
        turn += 1
        self.problem = problem
        if let problem { announce(problem) }
    }

    // MARK: Words

    static let interruptedTitle = "This task was cut off"

    static func count(_ n: Int, _ one: String) -> String { "\(n) \(one)\(n == 1 ? "" : "s")" }

    enum Mark: Equatable { case done, undone, fixed, notDone, unclear }

    static func mark(_ l: ReceiptLine) -> Mark {
        switch l.state {
        case "undone": return .undone
        case "not done": return .notDone
        case "unclear": return .unclear
        default: return l.can_undo ? .done : .fixed
        }
    }

    static func words(_ m: Mark) -> String {
        switch m {
        case .done: return "Done"
        case .undone: return "Undone"
        case .fixed: return "Can't be undone"
        case .notDone: return "Not done"
        case .unclear: return "Not sure. Please check."
        }
    }

    static func spoken(_ l: ReceiptLine) -> String { "\(l.text). \(words(mark(l)))\(l.approved ? ". You said yes to this" : "")" }

    /// The red stamp: every change that was made is undone. Anything kept,
    /// final or unclear is still there, so then there is no stamp.
    static func isStamped(_ r: Receipt) -> Bool {
        let made = r.lines.filter { $0.state != "not done" }
        return !made.isEmpty && made.allSatisfy { $0.state == "undone" }
    }

    /// Why "Undo last" can't be used while older changes still can: it is
    /// about the newest change and never undoes an older one instead.
    static func lastBlocked(_ r: Receipt) -> String? {
        guard r.can_undo > 0, let newest = r.lines.last(where: { !["undone", "not done"].contains($0.state) }), !newest.can_undo else { return nil }
        return newest.state == "unclear" ? "We can't tell if the last change happened." : "The last change can't be undone."
    }

    static func ending(_ r: Receipt) -> String? {
        switch r.outcome {
        case "finished", "done": return nil
        case "stopped": return "Stopped before the end."
        case "failed": return "It did not finish."
        case "interrupted": return "Cut off before the end."
        case "paused": return "Paused, its AI ran out. Ask the same again to go on."
        case "still running": return "Still running."
        case "not recorded": return "How it ended was not saved."
        default: return nil
        }
    }

    static func ai(_ r: Receipt) -> String {
        // "none, fixed rules" is the demo's.
        if r.provider.isEmpty || ["no AI", "none"].contains(r.provider) || (r.local && r.provider.hasPrefix("none,")) { return "No AI used" }
        return r.local ? "\(r.provider), on this computer" : r.provider
    }

    static func sent(_ r: Receipt) -> String {
        // Only about AI: the task itself may have sent a mail or opened a page.
        if r.local { return "Nothing was sent to an AI service" }
        guard let sent = r.sent else { return "Not counted, the task was cut off" }
        let what = sent.filter { $0.value > 0 }.sorted { $0.key < $1.key }
            .map { k, n in "\(n) \(n == 1 && k.hasSuffix("s") ? String(k.dropLast()) : k)" }
        return what.isEmpty ? "Nothing" : what.joined(separator: ", ")
    }

    static func headline(_ r: UndoReport) -> String {
        func n(_ outcome: String) -> Int { r.rows.filter { $0.outcome == outcome }.count }
        let left = n("conflict"), unsure = n("unknown"), final = n("not_possible")
        if left + unsure + final == 0 {
            if r.stopped { return (r.undone > 0 ? "\(count(r.undone, "change")) undone. " : "") + "Not everything went back." }
            return r.undone == 0 ? "There was nothing to undo." : "\(count(r.undone, "change")) undone."
        }
        if r.undone == 0, left == 0 {
            if final == 0 { return unsure == 1 ? "We can't tell if this was undone." : "We can't tell if these were undone." }
            // "Undo last" stops there; "Undo everything" does not.
            if unsure == 0 { return r.stopped ? "The last change can't be undone." : final == 1 ? "This can't be undone." : "None of this can be undone." }
        }
        var out = [r.undone == 0 ? "Nothing was undone." : "\(count(r.undone, "change")) undone."]
        if left > 0 { out.append("\(left) left as \(left == 1 ? "it is" : "they are").") }
        if unsure > 0 { out.append("\(unsure) not sure.") }
        if final > 0 { out.append("\(final) can't be undone.") }
        return out.joined(separator: " ")
    }

    /// Something that was left as it is, and why. With both versions when it
    /// changed since: what Open PA left, and what is there now.
    struct Kept: Equatable {
        var why: String
        var ours: String?
        /// Nil when it is gone.
        var now: String?
        var times = 1
    }

    static func kept(_ r: UndoReport) -> [Kept] {
        var out: [Kept] = []
        for row in r.rows where ["conflict", "unknown"].contains(row.outcome) {
            let app = row.kind == "ui.open" || row.kind == "app"
            func version(_ v: JSONValue?) -> String? { v == nil || v == .null ? nil : shown(v, app: app) }
            let why = row.reason.flatMap { $0.isEmpty ? nil : $0 } ?? (row.outcome == "conflict" ? "It changed since." : "We can't tell if this was undone.")
            let k = Kept(why: why, ours: version(row.ours), now: version(row.now))
            // The same reason again, with nothing to compare, is said once.
            if k.ours == nil, k.now == nil, let i = out.firstIndex(where: { $0.why == k.why && $0.ours == nil && $0.now == nil }) {
                out[i].times += 1
            } else {
                out.append(k)
            }
        }
        return out
    }

    static func shown(_ v: JSONValue?, app: Bool = false) -> String {
        switch v {
        case .string(let s)?: return s.isEmpty ? "(empty)" : s
        case .bool(let b)?: return app ? (b ? "Open" : "Closed") : (b ? "On" : "Off")
        case .number(let n)?: return n == n.rounded() ? String(Int(n)) : String(n)
        case .null?, nil: return "(not known)"
        default: return "(not shown)"
        }
    }

    static func progress(_ w: Working) -> String {
        switch w {
        case .last: return "Undoing the last change"
        case .everything: return "Undoing everything"
        case .demo: return "Trying it with sample files"
        }
    }
}
