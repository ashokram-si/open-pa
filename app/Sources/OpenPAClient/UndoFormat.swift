import AppKit
import ApplicationServices
import Foundation

/// The formatting of a stretch of text, to compare and never to write: what
/// accessibility says of each part, and the same stretch as RTF, which also
/// holds the indents, tabs, spacing and lists that accessibility leaves out.
struct UndoFormat: Equatable {
    var seen: NSAttributedString
    var rtf: NSAttributedString

    /// Marks the Mac adds and removes by itself.
    static let passing: Set<String> = ["AXMisspelled", "AXMarkedMisspelled", "AXAutocorrected", "AXNaturalLanguage"]

    init(seen: NSAttributedString, rtf: NSAttributedString) {
        self.seen = seen
        self.rtf = rtf
    }

    /// nil when either can't be read: then nothing is known.
    init?(seen: NSAttributedString?, rtf data: Data?) {
        guard let seen, let data, let rtf = NSAttributedString(rtf: data, documentAttributes: nil) else { return nil }
        self.init(seen: Self.steady(seen), rtf: Self.steady(rtf))
    }

    /// The same text with values that compare equal from one read to the next.
    static func steady(_ text: NSAttributedString) -> NSAttributedString {
        let out = NSMutableAttributedString(string: text.string)
        text.enumerateAttributes(in: NSRange(location: 0, length: text.length)) { all, range, _ in
            var keep: [NSAttributedString.Key: Any] = [:]
            for (key, value) in all where !passing.contains(key.rawValue) {
                if CFGetTypeID(value as CFTypeRef) == AXUIElementGetTypeID() {
                    keep[key] = "element"  // a link or a picture: a new object at every read
                } else if let p = value as? NSParagraphStyle, !p.textLists.isEmpty {
                    let plain = p.mutableCopy() as! NSMutableParagraphStyle
                    plain.textLists = []
                    keep[key] = plain
                    keep[.init("lists")] = p.textLists.map { "\($0.markerFormat.rawValue) \($0.listOptions.rawValue) \($0.startingItemNumber)" }
                } else {
                    keep[key] = value
                }
            }
            out.setAttributes(keep, range: range)
        }
        return out
    }

    static func == (a: Self, b: Self) -> Bool { a.seen.isEqual(to: b.seen) && a.rtf.isEqual(to: b.rtf) }

    /// Do all parts look the same? Then setting the text again loses nothing.
    static func uniform(_ text: NSAttributedString) -> Bool {
        guard text.length > 0 else { return true }
        var range = NSRange()
        let first = text.attributes(at: 0, longestEffectiveRange: &range, in: NSRange(location: 0, length: text.length))
        return range.length == text.length && first[.link] == nil && first[.attachment] == nil && first[.init("lists")] == nil
    }
}

/// Text typed into a formatted text: where it went and how everything looked.
/// Undo takes out exactly that stretch, and only while all of it still looks
/// as it did right after.
struct UndoInsertion: Equatable {
    var at: Int
    var head: UndoFormat
    var tail: UndoFormat
    /// Set after the action: the typed stretch.
    var length = 0
    var ours: UndoFormat?
}

extension UndoNode {
    // A control that says nothing about formatting has none that can be put back.
    func undoFormat(_ range: NSRange) -> UndoFormat? { nil }
    func undoSelection() -> NSRange? { nil }
    func undoCanReplace() -> Bool { false }
    func undoReplace(_ range: NSRange, with text: String) -> Bool { false }
}

extension AXNode {
    private func ask(_ name: String, _ range: NSRange) -> CFTypeRef? {
        AXUIElementSetMessagingTimeout(element, 0.1)
        var r = CFRange(location: range.location, length: range.length)
        var out: CFTypeRef?
        guard let arg = AXValueCreate(.cfRange, &r),
              AXUIElementCopyParameterizedAttributeValue(element, name as CFString, arg, &out) == .success else { return nil }
        return out
    }

    func undoFormat(_ range: NSRange) -> UndoFormat? {
        if range.length == 0 { return UndoFormat(seen: NSAttributedString(), rtf: NSAttributedString()) }
        guard let seen = ask(kAXAttributedStringForRangeParameterizedAttribute, range) as? NSAttributedString, seen.length == range.length else { return nil }
        return UndoFormat(seen: seen, rtf: ask(kAXRTFForRangeParameterizedAttribute, range) as? Data)
    }

    func undoSelection() -> NSRange? {
        guard let raw = attr(kAXSelectedTextRangeAttribute), CFGetTypeID(raw) == AXValueGetTypeID() else { return nil }
        var r = CFRange()
        guard AXValueGetValue(raw as! AXValue, .cfRange, &r) else { return nil }
        return NSRange(location: r.location, length: r.length)
    }

    func undoCanReplace() -> Bool { isSettable(kAXSelectedTextRangeAttribute) && isSettable(kAXSelectedTextAttribute) }

    /// Replaces that stretch only; the rest keeps its formatting.
    func undoReplace(_ range: NSRange, with text: String) -> Bool {
        var r = CFRange(location: range.location, length: range.length)
        guard let value = AXValueCreate(.cfRange, &r) else { return false }
        let old = undoSelection()
        // Never write unless the app really selected that stretch.
        guard set(kAXSelectedTextRangeAttribute, value), undoSelection() == range else {
            if let old { _ = select(old) }
            return false
        }
        if set(kAXSelectedTextAttribute, text as CFString) { return true }
        // Leave nothing of the user's selected: the next key would replace it.
        if let old, undoSelection() == range { _ = select(old) }
        return false
    }

    private func select(_ range: NSRange) -> Bool {
        var r = CFRange(location: range.location, length: range.length)
        return AXValueCreate(.cfRange, &r).map { set(kAXSelectedTextRangeAttribute, $0) } ?? false
    }
}
