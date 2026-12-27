import CoreGraphics
import Foundation

/// What the client remembers about an element when it lists it in an
/// `ax.elements` table, and reads again right before acting on it. Pure
/// value, so the stale check is testable without the Accessibility API.
public struct ElementSnapshot: Equatable, Sendable {
    public var role: String
    /// Title, description, placeholder and identifier: what the element is
    /// called. Its value (typed text, a label's text) is not part of it, so
    /// typing into a field does not make the field stale.
    public var name: String
    /// Frame in Quartz global points: x, y, w, h.
    public var frame: [Double]
    public var enabled: Bool
    public var pid: Int32

    public init(role: String, name: String, frame: [Double], enabled: Bool, pid: Int32) {
        self.role = role
        self.name = name
        self.frame = frame
        self.enabled = enabled
        self.pid = pid
    }

    public var center: (x: Double, y: Double)? {
        guard frame.count == 4 else { return nil }
        return (frame[0] + frame[2] / 2, frame[1] + frame[3] / 2)
    }
}

public enum ElementCheck {
    /// Frames may differ by this much (points) from rounding alone.
    public static let tolerance = 1.0

    /// nil when `now` is still the element the table listed; otherwise why
    /// not (the client reports any of these as `stale_target`).
    public static func changed(_ then: ElementSnapshot, _ now: ElementSnapshot?) -> String? {
        guard let now else { return "element gone" }
        if now.pid != then.pid { return "element in another process" }
        if now.role != then.role { return "role changed" }
        if now.name != then.name { return "label changed" }
        guard now.frame.count == 4, then.frame.count == 4 else { return "frame unknown" }
        for i in 0..<4 where abs(now.frame[i] - then.frame[i]) > tolerance { return "frame changed" }
        return nil
    }
}

/// One listed element: what goes on the wire, plus the client's handle and
/// snapshot for the re-check.
public struct ElementEntry<Ref> {
    public var info: AXElementInfo
    public var actionable: Bool
    public var snapshot: ElementSnapshot
    public var ref: Ref

    public init(info: AXElementInfo, actionable: Bool, snapshot: ElementSnapshot, ref: Ref) {
        self.info = info
        self.actionable = actionable
        self.snapshot = snapshot
        self.ref = ref
    }
}

public enum ElementOrdering {
    public static let defaultLimit = 150

    /// What sits in an open menu, popover, sheet or dialog first (`layer`):
    /// it is on top, and a cap must never cut it for controls behind it.
    /// Then, within each, visible and actionable first (enabled controls,
    /// then disabled ones, then text and images), each group in reading
    /// order; capped at `limit` and numbered from 1. Returns the entries and
    /// whether any were cut.
    public static func numbered<Ref>(_ items: [ElementEntry<Ref>], limit: Int = defaultLimit) -> ([ElementEntry<Ref>], Bool) {
        func group(_ e: ElementEntry<Ref>) -> Int {
            (e.info.layer == nil ? 3 : 0) + (e.actionable ? (e.snapshot.enabled ? 0 : 1) : 2)
        }
        let sorted = items.enumerated().sorted { a, b in
            let ka = (group(a.element), a.element.info.y / 8, a.element.info.x, a.offset)
            let kb = (group(b.element), b.element.info.y / 8, b.element.info.x, b.offset)
            return ka < kb
        }.map(\.element)
        var out = Array(sorted.prefix(max(0, limit)))
        for i in out.indices {
            out[i].info.n = i + 1
            out[i].info.enabled = out[i].snapshot.enabled ? nil : false
        }
        return (out, items.count > out.count)
    }

    /// Same elements, same names, same rects: the brain's table still holds.
    public static func sameTable<Ref>(_ a: [ElementEntry<Ref>], _ b: [ElementEntry<Ref>]) -> Bool {
        a.count == b.count && zip(a, b).allSatisfy { $0.info == $1.info }
    }
}

/// The client's last few tables, so a command written against a table the
/// brain showed a moment ago still resolves (and is then re-checked).
public struct ElementTableStore<Ref> {
    public var capacity: Int
    public private(set) var order: [String] = []
    var tables: [String: [Int: ElementEntry<Ref>]] = [:]
    var counter = 0

    public init(capacity: Int = 8) { self.capacity = capacity }

    /// Store a numbered table; returns its id.
    public mutating func add(_ entries: [ElementEntry<Ref>]) -> String {
        counter += 1
        let id = "e\(counter)"
        var byN: [Int: ElementEntry<Ref>] = [:]
        for e in entries { if let n = e.info.n { byN[n] = e } }
        tables[id] = byN
        order.append(id)
        while order.count > capacity { tables[order.removeFirst()] = nil }
        return id
    }

    public var latest: String? { order.last }

    public func lookup(table: String, n: Int) -> ElementEntry<Ref>? { tables[table]?[n] }

    public mutating func removeAll() {
        tables.removeAll()
        order.removeAll()
    }
}

/// Which elements of the app in front a whole-screen session may list, and how
/// much of their text: only what the picture sent with the list shows. An
/// element behind another window (the app's own too), scrolled away, or under
/// a black box of the picture is left out, also when only a part of it is
/// covered: the name of what lies below must never stand for the control on
/// top of it.
public enum FrontWindows {
    /// Where the walk found an element.
    public struct Place {
        /// The frame of the window, menu, sheet or popover it was reached through.
        public var box: CGRect
        /// That window's place in the CGWindowList answer (`match`); nil for
        /// a menu, sheet or popover, whose window is the one around it.
        public var window: Int?
        /// Reached through a menu, sheet or popover.
        public var transient: Bool
        /// What the scroll areas around it leave visible.
        public var clip: CGRect

        public init(box: CGRect, window: Int?, transient: Bool, clip: CGRect) {
            self.box = box
            self.window = window
            self.transient = transient
            self.clip = clip
        }
    }

    static func bounds(_ w: [String: Any]) -> CGRect? {
        (w[kCGWindowBounds as String] as? NSDictionary).flatMap { CGRect(dictionaryRepresentation: $0 as CFDictionary) }
    }

    static func owner(_ w: [String: Any]) -> pid_t? {
        (w[kCGWindowOwnerPID as String] as? NSNumber).map { pid_t($0.int32Value) }
    }

    /// For each Accessibility window of the app its on-screen window, by
    /// frame and, between windows with one frame, by title. nil: it is
    /// minimised, on another Space, or can't be told from one in front of it.
    public static func match(_ boxes: [(frame: CGRect, title: String)], of pid: pid_t, in windows: [[String: Any]]) -> [Int?] {
        var free = windows.indices.filter { owner(windows[$0]) == pid }
        func take(_ box: (frame: CGRect, title: String), named: Bool) -> Int? {
            guard let at = free.firstIndex(where: { i in
                guard let r = bounds(windows[i]), abs(r.minX - box.frame.minX) <= 2, abs(r.minY - box.frame.minY) <= 2,
                      abs(r.width - box.frame.width) <= 2, abs(r.height - box.frame.height) <= 2 else { return false }
                return !named || (windows[i][kCGWindowName as String] as? String ?? "") == box.title
            }) else { return nil }
            return free.remove(at: at)
        }
        var out = boxes.map { take($0, named: true) }
        for i in out.indices where out[i] == nil { out[i] = take(boxes[i], named: false) }
        return out
    }

    /// The part of `rect` (Quartz global points) the picture shows, or nil.
    /// `ask`: the windows can't tell, so the app has to say what is on top
    /// there (a window of its own that Accessibility doesn't list, or a menu
    /// drawn inside a window). `listed`: the windows `match` found.
    /// `windows`: a CGWindowList answer, front to back; `hidden` says a window
    /// is blacked out (password managers); `masks`: the picture's black boxes.
    /// A window above the normal layer that spans the display may be
    /// see-through (an overlay tool's) or a cover: `covered` then says the
    /// system must tell what is on top there. The `dock`'s covers nothing.
    public static func visible(_ rect: CGRect, of pid: pid_t, at place: Place, in windows: [[String: Any]], display: CGRect,
                               masks: [CGRect] = [], listed: Set<Int> = [], dock: pid_t? = nil, me: pid_t = ProcessInfo.processInfo.processIdentifier,
                               hidden: ([String: Any]) -> Bool) -> (rect: CGRect, ask: Bool, covered: Bool)? {
        var ask = false, covered = false
        let centre = CGPoint(x: rect.midX, y: rect.midY)
        let seen = rect.intersection(place.clip).intersection(display)
        guard !seen.isNull, seen.contains(centre), !masks.contains(where: { $0.insetBy(dx: -2, dy: -2).contains(centre) }) else { return nil }
        for (i, w) in windows.enumerated() {
            guard let owner = owner(w), owner != me, let r = bounds(w),
                  ((w[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1) > 0 else { continue }
            let layer = (w[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0
            if owner == pid {
                if i == place.window || place.transient && r.insetBy(dx: -4, dy: -4).contains(place.box) {
                    guard r.contains(centre), !hidden(w) else { return nil }
                    return (seen.intersection(r), ask || place.transient && layer == 0, covered)
                }
                if !listed.contains(i) {
                    if r.intersects(seen) { ask = true }
                    continue
                }
            } else {
                let part = r.intersection(display)
                if layer != 0, !part.isNull, part.width * part.height >= 0.9 * display.width * display.height {
                    if owner != dock, r.contains(centre) { covered = true }
                    continue
                }
            }
            if r.intersects(seen) { return nil }
        }
        return nil
    }

    // MARK: how much of a text

    /// About how many characters of small text fit in `size`.
    static func room(_ size: CGSize) -> Int { Int(max(0, size.width) / 6) * max(1, Int(size.height / 13)) }

    /// A name, cut to what its place can show. Never under 60 characters: an
    /// icon's name is not drawn at all, and the user has to be asked about
    /// "Delete" by its name.
    public static func name(_ text: String, seen: CGRect) -> String { String(text.prefix(max(60, room(seen.size)))) }

    /// The value the picture shows, at most `limit` characters, or "" when it
    /// may be scrolled away. `range`: what a text field says is visible.
    public static func value(_ text: String, frame: CGRect, seen: CGRect, editable: Bool, range: NSRange?, limit: Int = 120) -> String {
        guard !text.isEmpty else { return "" }
        guard editable else {
            // It starts at its top left corner; that corner must show.
            guard frame.minX >= seen.minX - 1, frame.minY >= seen.minY - 1 else { return "" }
            return String(text.prefix(min(limit, max(20, room(seen.size)))))
        }
        var shown = text
        if let range {
            let all = text as NSString
            let part = NSIntersectionRange(range, NSRange(location: 0, length: all.length))
            shown = all.substring(with: part)
        }
        // More than fits: it is scrolled, and nobody can say to where.
        return shown.count <= room(seen.size) ? String(shown.prefix(limit)) : ""
    }
}

/// The screen as the picture was taken: the list of elements may show
/// nothing that was not there.
public struct FrontView: @unchecked Sendable {
    public var front: pid_t?
    public var windows: [[String: Any]]
    public var masks: [CGRect]
    public init(front: pid_t?, windows: [[String: Any]], masks: [CGRect]) {
        self.front = front
        self.windows = windows
        self.masks = masks
    }
}
