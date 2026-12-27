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
    var canStartDemo: Bool { available && working == nil }

    func undoLast() {
        guard canUndo else { return }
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

    /// The red stamp: something was undone, and nothing is left that could be.
    static func isStamped(_ r: Receipt) -> Bool { r.can_undo == 0 && r.lines.contains { $0.state == "undone" } }

    static func ending(_ r: Receipt) -> String? {
        switch r.outcome {
        case "finished", "done": return nil
        case "stopped": return "Stopped before the end."
        case "failed": return "It did not finish."
        case "interrupted": return "Cut off before the end."
        case "still running": return "Still running."
        default: return nil
        }
    }

    static func ai(_ r: Receipt) -> String {
        if r.provider.isEmpty || ["no AI", "none"].contains(r.provider) { return "No AI used" }
        return r.local ? "\(r.provider), on this computer" : r.provider
    }

    static func sent(_ r: Receipt) -> String {
        if r.local { return "Nothing left this computer" }
        guard let sent = r.sent else { return "Not counted, the task was cut off" }
        let what = sent.filter { $0.value > 0 }.sorted { $0.key < $1.key }
            .map { k, n in "\(n) \(n == 1 && k.hasSuffix("s") ? String(k.dropLast()) : k)" }
        return what.isEmpty ? "Nothing" : what.joined(separator: ", ")
    }

    static func headline(_ r: UndoReport) -> String {
        if r.rows.isEmpty, r.undone == 0 { return "There was nothing to undo." }
        if r.rows.contains(where: { $0.outcome == "conflict" }) {
            return r.undone == 0 ? "Not undone. It changed since." : "\(count(r.undone, "change")) undone, one was not."
        }
        if r.stopped { return r.undone == 0 ? "We can't tell if this was undone." : "\(count(r.undone, "change")) undone. One is not sure." }
        if r.undone == 0 { return "This can't be undone." }
        let left = r.rows.filter { $0.outcome == "not_possible" }.count
        return "\(count(r.undone, "change")) undone." + (left > 0 ? " \(left) can't be undone." : "")
    }

    /// Both versions of something that changed since: what Open PA left, and what is there now.
    struct Conflict: Equatable {
        var why: String
        var ours: String
        /// Nil when it is gone.
        var now: String?
    }

    static func conflicts(_ r: UndoReport) -> [Conflict] {
        r.rows.filter { $0.outcome == "conflict" }.map {
            let app = $0.kind == "ui.open" || $0.kind == "app"
            return Conflict(why: $0.reason ?? "It changed since.", ours: shown($0.ours, app: app), now: $0.now == nil || $0.now == .null ? nil : shown($0.now, app: app))
        }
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
