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
    /// The undo shortcut was pressed: `shown` waits for a yes to exactly this task.
    enum Asking: Equatable { case waiting, shown(task: String, since: Double) }
    @Published private(set) var asking: Asking?
    /// The undo shortcut, when it works on this Mac.
    @Published var keys: String?
    /// The connected brain keeps a journal.
    @Published private(set) var available = false

    var sendUndo: (String?) -> Void = { _ in }
    var sendPreview: () -> Void = {}
    var sendAskedUndo: (String) -> Void = { _ in }
    var sendKeep: (String) -> Void = { _ in }
    var sendAgain: (String) -> Void = { _ in }
    var sendDemo: () -> Void = {}
    var sendStop: () -> Void = {}
    /// Asks where to save the file, with this warning in the panel.
    var save: (ReceiptFile, String) -> Void = { _, _ in }
    /// The card has something new to show; or a task starts and it makes way.
    var show: () -> Void = {}
    var hide: () -> Void = {}
    /// Shows the card with the keyboard on it: only when the user asked for it.
    var focus: () -> Void = {}
    var now: () -> Double = { ProcessInfo.processInfo.systemUptime }
    var announce: (String) -> Void = { _ in }
    /// Ends the wait for a report that never comes. Replaceable in tests.
    var after: (Double, @escaping () -> Void) -> Void = { s, run in DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: run) }
    static let patience: Double = 90
    private var turn = 0
    private var undoing: String?  // the interrupted task being undone
    private var starting: String?  // the interrupted task being started again

    // MARK: From the brain

    func connected(undo: Bool) { available = undo }

    func disconnected() {
        available = false
        asking = nil
        starting = nil
        interrupted = []  // asked again after the next connection
        if working != nil { end(problem: Words.say("undo.problem.dropped", "The connection dropped. Check your apps to see what was undone.")) }
    }

    func received(_ r: Receipt) {
        if asking == .waiting { return askAbout(r) }
        // Something else than what was asked about happened: that yes is not for this.
        if case .shown(let task, _) = asking, task != r.task { asking = nil }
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
            announce("\(Words.say("receipt.title", "Receipt")). \(Self.changes(r.lines.count)). \(r.can_undo > 0 ? Words.say("undo.can", "\(r.can_undo) can be undone.", ["n": "\(r.can_undo)"]) : "")")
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
        starting = nil
        problem = nil
        guard let first = tasks.first else { return hide() }  // the last one was started again
        announce("\(Self.interruptedTitle). \(first.request)")
        show()
    }

    /// The brain could not finish the undo or the demo.
    func failed(_ why: String) {
        if asking == .waiting, working == nil {  // there is nothing to undo
            asking = nil
            return tell(why)
        }
        if starting != nil {  // the task and its question stay
            starting = nil
            return tell(why)
        }
        guard working != nil else { return }
        end(problem: why)
        show()
    }

    func taskStarted() {
        guard working == nil, interrupted.isEmpty else { return }
        asking = nil
        hide()
    }

    // MARK: The undo shortcut

    /// A yes counts only after this: a key that was on its way to another app
    /// when the card came up is not an answer.
    static let settle = 0.7
    static let previewPatience: Double = 3
    static let startPatience: Double = 10

    /// The shortcut only shows what the last task changed. Pressed again, or
    /// held, it still only shows it.
    func askUndo() {
        guard available else { return tell(Words.say("undo.problem.unavailable", "Open PA is not connected, so it can't undo now.")) }
        guard working == nil, interrupted.isEmpty else { return focus() }  // that card asks already
        switch asking {
        case .waiting: return
        case .shown: return focus()
        case nil: break
        }
        asking = .waiting
        turn += 1
        let mine = turn
        sendPreview()
        after(Self.previewPatience) { [weak self] in
            guard let self, self.turn == mine, self.asking == .waiting else { return }
            self.asking = nil
            self.tell(Words.say("undo.problem.no_preview", "No answer came back. Nothing was undone."))
        }
    }

    private func askAbout(_ r: Receipt) {
        receipt = r
        report = nil
        problem = nil
        asking = .shown(task: r.task, since: now())
        announce("\(Self.askTitle(r)) \(r.request). \(r.can_undo > 0 ? Words.say("undo.ask.keys", "Return undoes it. Escape keeps it.") : "")")
        focus()
    }

    private func tell(_ why: String) {
        report = nil
        problem = why
        announce(why)
        focus()
    }

    var canConfirm: Bool {
        guard case .shown(let task, let since) = asking, available, working == nil, let r = receipt else { return false }
        return r.task == task && r.can_undo > 0 && now() - since >= Self.settle
    }

    /// The yes. The brain asks once more when the change is over an hour old.
    func confirmAsked() {
        guard canConfirm, let task = receipt?.task else { return }
        asking = nil
        begin(.everything(task: task))
        sendAskedUndo(task)
        hide()  // gives the keyboard back to the user's app
        show()
    }

    func cancelAsked() {
        guard asking != nil else { return }
        asking = nil
        hide()
    }

    /// What a key does while the card asks. Anything typed closes it: the
    /// user was writing somewhere else.
    enum Key: Equatable { case undo, close, pass, nothing }

    static func key(_ code: UInt16, modifiers: Set<Shortcut.Modifier>, isRepeat: Bool, tabbed: Bool) -> Key {
        switch code {
        case 53: return .close
        case 36, 76: return isRepeat || !modifiers.isEmpty ? .nothing : .undo
        case 48: return .pass  // Tab moves between the buttons
        case 49 where tabbed: return isRepeat ? .nothing : .pass  // Space presses the one Tab went to
        default: return modifiers.isSubset(of: [.shift]) ? .close : .nothing
        }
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
        guard available, working == nil, starting == nil, let task = interrupted.first?.task else { return }
        undoing = task
        begin(.everything(task: task))
        sendUndo(task)
    }

    func keepInterrupted() {
        guard working == nil, starting == nil, let task = interrupted.first?.task else { return }
        interrupted.removeFirst()
        sendKeep(task)
        if interrupted.isEmpty, receipt == nil { hide() }
    }

    var canStartAgain: Bool { available && working == nil && starting == nil && interrupted.first?.again == true }

    /// Only from the user's click. The brain has the words, the mode and the
    /// app, and answers with the tasks that are left, or why it can't.
    func startAgain() {
        guard canStartAgain, let task = interrupted.first?.task else { return }
        starting = task
        problem = nil
        turn += 1
        let mine = turn
        hide()  // gives the keyboard back to the user's app
        after(Self.startPatience) { [weak self] in
            guard let self, self.turn == mine, self.starting != nil else { return }
            self.failed(Words.say("undo.again.no_answer", "No answer came back. Check if the task is running before you start it again."))
        }
        sendAgain(task)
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
        let what: String, key: String
        switch (f.holds.contains("text"), f.holds.contains("files")) {
        case (true, true): (what, key) = ("your own words and names of your files", "both")
        case (true, false): (what, key) = ("your own words and names from your screen", "text")
        case (false, true): (what, key) = ("names of your files", "files")
        default: return Words.say("receipt.save.holds.none", "The file holds nothing you wrote and no file names.")
        }
        return Words.say("receipt.save.holds.\(key)", "The file will hold \(what). Anyone who gets it can read them.")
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
        end(problem: Words.say("undo.problem.stopped", "Stopped. What was undone before that stays undone."))
    }

    private func begin(_ w: Working) {
        asking = nil
        working = w
        report = nil
        problem = nil
        turn += 1
        let mine = turn
        after(Self.patience) { [weak self] in
            guard let self, self.turn == mine, self.working != nil else { return }
            self.end(problem: Words.say("undo.problem.no_answer", "No answer came back. Check your apps to see what was undone."))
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

    static func askTitle(_ r: Receipt) -> String { r.can_undo > 0 ? Words.say("undo.ask.title", "Undo this?") : Words.say("undo.ask.final", "This can't be undone.") }

    static func askButton(_ r: Receipt) -> String { Words.say("undo.ask.yes", "Undo \(changes(r.can_undo))", ["changes": changes(r.can_undo)]) }

    static func changes(_ n: Int) -> String {
        n == 1 ? Words.say("undo.changes.one", "1 change") : Words.say("undo.changes.many", "\(n) changes", ["n": "\(n)"])
    }

    /// Changes that stay whatever the answer is.
    static func staying(_ r: Receipt) -> String? {
        let n = r.lines.filter { [.fixed, .unclear].contains(mark($0)) }.count
        guard n > 0, r.can_undo > 0 else { return nil }
        return n == 1 ? Words.say("undo.ask.stays.one", "1 change can't be undone and stays.") : Words.say("undo.ask.stays.many", "\(n) changes can't be undone and stay.", ["n": "\(n)"])
    }

    static func age(_ started: Double, now: Double = Date().timeIntervalSince1970) -> String {
        let m = Int(max(0, now - started) / 60)
        if m < 1 { return Words.say("undo.age.now", "Just now") }
        func ago(_ n: Int, _ one: String) -> String {
            Words.say("undo.age.\(one)\(n == 1 ? "" : "s")", "\(count(n, one)) ago", ["n": "\(n)"])
        }
        if m < 60 { return ago(m, "minute") }
        return m < 48 * 60 ? ago(m / 60, "hour") : ago(m / 60 / 24, "day")
    }

    /// The words that are heard best (benchmarks/speech/README.md), and the keys.
    static func hint(keys: String?) -> String {
        let english = "Later: say \u{201C}\(clearPhrase)\u{201D}" + (keys.map { " or press \($0)" } ?? "") + "."
        return Words.say(keys == nil ? "undo.hint" : "undo.hint.keys", english, ["phrase": clearPhrase, "keys": keys ?? ""])
    }
    static let clearPhrase = "roll back the last task"

    static var interruptedTitle: String { Words.say("undo.cut.title", "This task was cut off") }

    static var againHint: String {
        Words.say("undo.again.hint", "Start again uses your own words, from the beginning. Open PA looks at the screen again and asks you everything again.")
    }

    /// Said before the user chooses: what may be done twice.
    static func mayHaveHappened(_ r: Receipt) -> String? {
        let unclear = r.lines.filter { mark($0) == .unclear }.map(\.shown)
        guard r.again == true, let first = unclear.first else { return nil }
        let more = unclear.count > 1 ? " (and \(unclear.count - 1) more)" : ""
        return Words.say(more.isEmpty ? "undo.again.maybe" : "undo.again.maybe.more",
                         "Please check first: we can't tell if this happened: \(first)\(more). If you start again, Open PA asks before every change.",
                         ["what": first, "n": "\(unclear.count - 1)"])
    }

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
        case .done: return Words.say("receipt.mark.done", "Done")
        case .undone: return Words.say("receipt.mark.undone", "Undone")
        case .fixed: return Words.say("receipt.mark.fixed", "Can't be undone")
        case .notDone: return Words.say("receipt.mark.not_done", "Not done")
        case .unclear: return Words.say("receipt.mark.unclear", "Not sure. Please check.")
        }
    }

    static func spoken(_ l: ReceiptLine) -> String { "\(l.shown). \(words(mark(l)))\(l.approved ? ". \(Words.say("receipt.approved", "You said yes to this"))" : "")" }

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
        return newest.state == "unclear" ? Words.say("undo.blocked.unclear", "We can't tell if the last change happened.") : Words.say("undo.blocked.final", "The last change can't be undone.")
    }

    static func ending(_ r: Receipt) -> String? {
        switch r.outcome {
        case "finished", "done": return nil
        case "stopped": return Words.say("receipt.end.stopped", "Stopped before the end.")
        case "failed": return Words.say("receipt.end.failed", "It did not finish.")
        case "interrupted": return Words.say("receipt.end.interrupted", "Cut off before the end.")
        case "paused": return Words.say("receipt.end.paused", "Paused, its AI ran out. Ask the same again to go on.")
        case "still running": return Words.say("receipt.end.running", "Still running.")
        case "not recorded": return Words.say("receipt.end.unsaved", "How it ended was not saved.")
        default: return nil
        }
    }

    static func ai(_ r: Receipt) -> String {
        // "none, fixed rules" is the demo's.
        if r.provider.isEmpty || ["no AI", "none"].contains(r.provider) || (r.local && r.provider.hasPrefix("none,")) { return Words.say("receipt.ai.none", "No AI used") }
        return r.local ? Words.say("receipt.ai.local", "\(r.provider), on this computer", ["name": r.provider]) : r.provider
    }

    static func sent(_ r: Receipt) -> String {
        // Only about AI: the task itself may have sent a mail or opened a page.
        if r.local { return Words.say("receipt.sent.local", "Nothing was sent to an AI service") }
        guard let sent = r.sent else { return Words.say("receipt.sent.unknown", "Not counted, the task was cut off") }
        let what = sent.filter { $0.value > 0 }.sorted { $0.key < $1.key }
            .map { k, n in Words.table.texts["over.sent.\(k)"].map { "\($0): \(n)" } ?? "\(n) \(n == 1 && k.hasSuffix("s") ? String(k.dropLast()) : k)" }
        return what.isEmpty ? Words.say("receipt.sent.nothing", "Nothing") : what.joined(separator: ", ")
    }

    /// What it cost, only as the AI services said it. Nil: no line.
    static func cost(_ r: Receipt) -> String? {
        guard let c = r.cost else { return nil }
        var said: [String] = []
        if c.reported > 0 { said.append(c.usd > 0 ? Words.say("receipt.cost.usd", "\(dollars(c.usd)), reported by the AI service", ["usd": dollars(c.usd)]) : Words.say("receipt.cost.free", "Free, reported by the AI service")) }
        if c.plan > 0 { said.append(Words.say("receipt.cost.plan", "\(count(c.plan, "request")) counted toward your plan", ["n": "\(c.plan)"])) }
        if c.unknown > 0 { said.append(said.isEmpty ? Words.say("receipt.cost.unknown", "Not reported by the AI service")
            : Words.say("receipt.cost.rest", "not reported for \(count(c.unknown, "request"))", ["n": "\(c.unknown)"])) }
        return said.isEmpty ? nil : said.joined(separator: "; ")
    }

    static func dollars(_ usd: Double) -> String {
        if usd < 0.0001 { return Words.say("receipt.cost.tiny", "Less than $0.0001") }
        return String(format: usd < 0.1 ? "$%.4f" : "$%.2f", usd)
    }

    static func headline(_ r: UndoReport) -> String {
        func n(_ outcome: String) -> Int { r.rows.filter { $0.outcome == outcome }.count }
        let undone = Words.say("undo.head.undone", "\(changes(r.undone)) undone.", ["changes": changes(r.undone)])
        let left = n("conflict"), unsure = n("unknown"), final = n("not_possible")
        if left + unsure + final == 0 {
            if r.stopped { return (r.undone > 0 ? undone + " " : "") + Words.say("undo.head.partly", "Not everything went back.") }
            return r.undone == 0 ? Words.say("undo.head.nothing", "There was nothing to undo.") : undone
        }
        if r.undone == 0, left == 0 {
            if final == 0 { return unsure == 1 ? Words.say("undo.head.unsure.one", "We can't tell if this was undone.") : Words.say("undo.head.unsure.many", "We can't tell if these were undone.") }
            // "Undo last" stops there; "Undo everything" does not.
            if unsure == 0 { return r.stopped ? Words.say("undo.blocked.final", "The last change can't be undone.") : final == 1 ? Words.say("undo.head.final.one", "This can't be undone.") : Words.say("undo.head.final.many", "None of this can be undone.") }
        }
        var out = [r.undone == 0 ? Words.say("undo.head.none", "Nothing was undone.") : undone]
        if left > 0 { out.append(Words.say(left == 1 ? "undo.head.left.one" : "undo.head.left.many", "\(left) left as \(left == 1 ? "it is" : "they are").", ["n": "\(left)"])) }
        if unsure > 0 { out.append(Words.say("undo.head.unsure", "\(unsure) not sure.", ["n": "\(unsure)"])) }
        if final > 0 { out.append(Words.say("undo.head.final", "\(final) can't be undone.", ["n": "\(final)"])) }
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
            let why = row.reason.flatMap { $0.isEmpty ? nil : Words.said($0, row.say) } ?? (row.outcome == "conflict" ? Words.say("undo.kept.changed", "It changed since.") : Words.say("undo.head.unsure.one", "We can't tell if this was undone."))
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
        case .string(let s)?: return s.isEmpty ? Words.say("undo.value.empty", "(empty)") : s
        case .bool(let b)?: return app ? (b ? Words.say("undo.value.open", "Open") : Words.say("undo.value.closed", "Closed"))
            : (b ? Words.say("undo.value.on", "On") : Words.say("undo.value.off", "Off"))
        case .number(let n)?: return n == n.rounded() ? String(Int(n)) : String(n)
        case .null?, nil: return Words.say("undo.value.unknown", "(not known)")
        default: return Words.say("undo.value.hidden", "(not shown)")
        }
    }

    static func progress(_ w: Working) -> String {
        switch w {
        case .last: return Words.say("undo.working.last", "Undoing the last change")
        case .everything: return Words.say("undo.working.everything", "Undoing everything")
        case .demo: return Words.say("undo.working.demo", "Trying it with sample files")
        }
    }
}
