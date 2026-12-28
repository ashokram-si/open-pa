import Foundation

/// A task the user saved from its receipt, and the time it runs by itself.
/// Kept on this Mac only; the brain gets the names and steps for one session.
public struct SavedRoutine: Codable, Equatable, Identifiable, Sendable {
    public var name: String
    public var plan: RoutinePlan
    /// Minutes after midnight, every day. Nil: only when the user runs it.
    public var minute: Int?
    /// The day ("2026-12-28") of its last timed start or skip: at most one a day.
    public var lastDay: String?
    /// How the last timed start went, for the user.
    public var note: String?
    public var id: String { name }

    public init(name: String, plan: RoutinePlan, minute: Int? = nil, lastDay: String? = nil, note: String? = nil) {
        self.name = name
        self.plan = plan
        self.minute = minute
        self.lastDay = lastDay
        self.note = note
    }

    public var clock: String? { minute.map { String(format: "%02d:%02d", $0 / 60, $0 % 60) } }
}

/// The list and its rules, without any interface (testable).
public enum RoutineRules {
    public static let most = 32, longestName = 80
    /// A start this late is skipped: nothing acts at a moment nobody expects.
    public static let lateMinutes = 2

    static func key(_ name: String) -> String {
        clean(name).precomposedStringWithCanonicalMapping
            .folding(options: .caseInsensitive, locale: nil)
    }

    /// One line with plain spaces, as it is kept.
    public static func clean(_ name: String) -> String { name.split(whereSeparator: \.isWhitespace).joined(separator: " ") }

    /// The brain refuses the whole list for one name with a hidden character.
    static func hidden(_ u: Unicode.Scalar) -> Bool {
        switch u.properties.generalCategory {
        case .control, .format, .surrogate, .privateUse, .unassigned, .lineSeparator, .paragraphSeparator: return true
        default: return false
        }
    }

    /// Why this name can't be used, or nil.
    public static func problem(name: String, in list: [SavedRoutine]) -> String? {
        let n = clean(name)
        if n.isEmpty { return "Give it a name, such as \u{201C}weekly report\u{201D}." }
        if n.unicodeScalars.count > longestName { return "The name can have up to \(longestName) characters." }
        if n.unicodeScalars.contains(where: hidden) {
            return "The name has a hidden character. Use letters, numbers and spaces."
        }
        if list.contains(where: { key($0.name) == key(n) }) { return "You already have a routine with this name." }
        if list.count >= most { return "You can save up to \(most) routines. Delete one first." }
        return nil
    }

    static func parts(_ now: Date, _ calendar: Calendar) -> (day: String, minute: Int) {
        let c = calendar.dateComponents([.year, .month, .day, .hour, .minute], from: now)
        return (String(format: "%04d-%02d-%02d", c.year ?? 0, c.month ?? 0, c.day ?? 0), (c.hour ?? 0) * 60 + (c.minute ?? 0))
    }

    public static func day(_ now: Date, calendar: Calendar = .current) -> String { parts(now, calendar).day }

    /// The routines whose time is now, and those whose time passed today
    /// without a start (the Mac slept, Open PA was closed).
    public static func due(_ list: [SavedRoutine], now: Date, calendar: Calendar = .current) -> (now: [SavedRoutine], missed: [SavedRoutine]) {
        let p = parts(now, calendar)
        let waiting = list.filter { $0.lastDay != p.day && $0.minute.map { $0 <= p.minute } == true }
        return (waiting.filter { p.minute - $0.minute! < lateMinutes }, waiting.filter { p.minute - $0.minute! >= lateMinutes })
    }

    /// A new time starts tomorrow when it has already passed today.
    public static func lastDay(afterSetting minute: Int?, now: Date, calendar: Calendar = .current) -> String? {
        let p = parts(now, calendar)
        return minute.map { $0 <= p.minute } == true ? p.day : nil
    }

    /// What the steps do, in words, for the review before saving.
    public static func steps(_ plan: RoutinePlan) -> [String] {
        plan.steps.map { s in
            let what = s.label.map { "\u{201C}\($0)\u{201D}" } ?? "an item"
            switch s.action {
            case "press": return "Press \(what)"
            case "focus": return "Go to \(what)"
            case "type":
                let words = plan.request.split(whereSeparator: \.isWhitespace)
                let word = s.word.flatMap { words.indices.contains($0 - 1) ? String(words[$0 - 1]) : nil }
                return "Type \(word.map { "\u{201C}\($0)\u{201D}" } ?? "a word") in \(what)"
            default: return "Let the AI do the next part"
            }
        }
    }
}
