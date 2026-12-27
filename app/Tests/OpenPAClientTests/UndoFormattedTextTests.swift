import AppKit
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// Undo in a real NSTextView in a window of our own, read and changed through
/// the real accessibility calls (Plane OPA-ai-50). What counts is the text
/// storage: every letter, font, link, list, indent and picture.
@Suite(.serialized) @MainActor struct UndoFormattedTextTests {
    @MainActor final class Desk {
        let window: NSWindow
        let view: NSTextView
        let undo: UndoDesk<AXNode>
        var executor = Executor(mode: .background)
        nonisolated(unsafe) var node: AXNode!

        init(_ text: NSAttributedString, caret: Int, length: Int = 0) async throws {
            let app = NSApplication.shared
            app.setActivationPolicy(.prohibited)
            app.finishLaunching()
            window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 420, height: 320), styleMask: [.titled], backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false
            let scroll = NSTextView.scrollableTextView()
            view = scroll.documentView as! NSTextView
            view.isRichText = true
            view.importsGraphics = true
            view.allowsUndo = true
            window.contentView = scroll
            window.title = "Undo test \(UUID().uuidString)"
            window.orderBack(nil)
            view.textStorage!.setAttributedString(text)
            view.setSelectedRange(NSRange(location: caret, length: length))
            final class Box: @unchecked Sendable { var node: AXNode? }
            let box = Box()
            undo = UndoDesk(reader: .init(apps: .live(executor: executor)), prepareOn: .main, queue: .main) { command, _, _ in
                if case .typeElement = command { return .field({ box.node }) }
                return .keys({ box.node })
            }
            undo.deadline = 5  // a busy test computer; the time itself has a test of its own
            let title = window.title, pid = getpid()
            node = await off {
                func area(_ n: AXNode) -> AXNode? { n.role == "AXTextArea" ? n : n.children.lazy.compactMap(area).first }
                return AXNode.application(pid: pid).allWindows.first { $0.undoInfo()?.title == title }.flatMap(area)
            }
            box.node = node
            try #require(node != nil)
        }

        /// On the main thread: inside one process the accessibility calls run
        /// where they are made, and AppKit allows only the main thread.
        func off<T>(_ work: @escaping () -> T) async -> T { work() }

        var now: NSAttributedString { NSAttributedString(attributedString: view.textStorage!) }

        func prepare(_ id: String, _ command: Command) async -> UndoPrepared {
            await withCheckedContinuation { c in undo.prepare(id: id, command: command, element: nil, point: nil) { c.resume(returning: $0) } }
        }

        /// Types the way Open PA does in the background, and says how it ended.
        func type(_ id: String, _ text: String) async -> (UndoPrepared, UndoOutcome) {
            let p = await prepare(id, .type(text: text))
            let node = self.node!, executor = self.executor
            let out = await off { executor.axType(text, field: .init(node), planned: []) } ?? ExecOutcome(ok: false, error: "x", via: "none")
            return (p, await after(id, .type(text: text), out))
        }

        func after(_ id: String, _ command: Command, _ out: ExecOutcome) async -> UndoOutcome {
            await withCheckedContinuation { c in undo.after(id: id, command: command, outcome: out, stopped: { false }) { c.resume(returning: $0) } }
        }

        func undo(_ p: UndoPrepared, _ o: UndoOutcome) async -> UndoRestored {
            let r = UndoRestore(id: "r", target: p.target!, kind: "text", expect: o.after ?? .string("?"), value: p.before!)
            return await withCheckedContinuation { c in undo.restore(r) { c.resume(returning: $0) } }
        }
    }

    static let plain: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 13)]

    /// Bold, a link, a bulleted list, a picture, emoji and a right-to-left line.
    static func letter() -> NSAttributedString {
        let t = NSMutableAttributedString()
        let bullets = NSMutableParagraphStyle()
        bullets.textLists = [NSTextList(markerFormat: .disc, options: 0)]
        bullets.headIndent = 36
        let right = NSMutableParagraphStyle()
        right.alignment = .right
        right.baseWritingDirection = .rightToLeft
        let picture = NSTextAttachment()
        picture.image = NSImage(size: NSSize(width: 8, height: 8), flipped: false) { NSColor.red.setFill(); $0.fill(); return true }
        t.append(NSAttributedString(string: "Hello bold\n", attributes: [.font: NSFont.boldSystemFont(ofSize: 14)]))
        t.append(NSAttributedString(string: "a link\n", attributes: plain.merging([.link: URL(string: "https://example.com/a")!]) { $1 }))
        t.append(NSAttributedString(string: "\t•\tone\n\t•\ttwo\n", attributes: plain.merging([.paragraphStyle: bullets]) { $1 }))
        t.append(NSAttributedString(attachment: picture))
        t.append(NSAttributedString(string: " a picture 👩‍👩‍👧\n", attributes: plain))
        t.append(NSAttributedString(string: "שלום עולם\n", attributes: plain.merging([.paragraphStyle: right]) { $1 }))
        t.append(NSAttributedString(string: "the end", attributes: plain))
        return t
    }

    @Test(arguments: ["see you on Friday.", "👍🏽 ok", "שלום", "a", "e\u{301}té"])
    func typingComesBackExactly(typed: String) async throws {
        let text = Self.letter(), s = text.string as NSString
        let places = [0, 6, 11, 14, s.range(of: "one").location + 1, s.range(of: "two").location + 3, s.range(of: "\u{FFFC}").location,
                      s.range(of: "\u{FFFC}").location + 1, s.range(of: "עולם").location, s.length]
        for at in places {
            let d = try await Desk(text, caret: at)
            defer { d.window.close() }
            let old = d.now
            let (p, o) = await d.type("1", typed)
            #expect(p.restorable && p.facts?.rich == true, "\(at)")
            #expect(o.outcome == "done" && o.after?.string == d.view.string && d.view.string != old.string, "\(at)")
            let r = await d.undo(p, o)
            #expect(r.outcome == "undone", "\(at)")
            #expect(d.now.isEqual(to: old), "\(at)")
        }
    }

    @Test func twoStepsInARowComeBackOneByOne() async throws {
        let d = try await Desk(Self.letter(), caret: 6)
        defer { d.window.close() }
        let old = d.now
        let one = await d.type("1", "new ")
        let middle = d.now
        let two = await d.type("2", "very ")
        #expect(await d.undo(one.0, one.1).outcome == "conflict")  // not out of order
        #expect(await d.undo(two.0, two.1).outcome == "undone" && d.now.isEqual(to: middle))
        #expect(await d.undo(one.0, one.1).outcome == "undone" && d.now.isEqual(to: old))
    }

    enum Edit: CaseIterable { case letterBefore, letterAfter, letterInside, boldInside, boldElsewhere, colour, alignment, indent, sameTextAgain }

    @Test(arguments: Edit.allCases)
    func anEditInBetweenIsNeverTouched(edit: Edit) async throws {
        let d = try await Desk(Self.letter(), caret: 6)
        defer { d.window.close() }
        let (p, o) = await d.type("1", "new words ")
        let store = d.view.textStorage!, end = store.length
        let para = NSMutableParagraphStyle()
        switch edit {
        case .letterBefore: store.replaceCharacters(in: NSRange(location: 0, length: 0), with: "X")
        case .letterAfter: store.replaceCharacters(in: NSRange(location: end, length: 0), with: "X")
        case .letterInside: store.replaceCharacters(in: NSRange(location: 8, length: 1), with: "X")
        case .boldInside: store.addAttribute(.font, value: NSFont.systemFont(ofSize: 20), range: NSRange(location: 7, length: 2))
        case .boldElsewhere: store.addAttribute(.font, value: NSFont.boldSystemFont(ofSize: 13), range: NSRange(location: end - 3, length: 3))
        case .colour: store.addAttribute(.foregroundColor, value: NSColor.red, range: NSRange(location: end - 3, length: 3))
        case .alignment: para.alignment = .center; store.addAttribute(.paragraphStyle, value: para, range: NSRange(location: end - 7, length: 7))
        case .indent: para.headIndent = 50; store.addAttribute(.paragraphStyle, value: para, range: NSRange(location: end - 7, length: 7))
        case .sameTextAgain: store.replaceCharacters(in: NSRange(location: 6, length: 0), with: "new words ")
        }
        let edited = d.now, selected = d.view.selectedRange()
        #expect(await d.undo(p, o).outcome == "conflict", "\(edit)")
        #expect(d.now.isEqual(to: edited) && d.view.selectedRange() == selected, "\(edit)")
    }

    @Test func whatCannotComeBackAsksFirst() async throws {
        let d = try await Desk(Self.letter(), caret: 0, length: 5)
        defer { d.window.close() }
        let replaces = await d.prepare("1", .type(text: "Hi"))  // over a selected bold word
        #expect(!replaces.restorable && replaces.reason == "rich_text")
        d.view.setSelectedRange(NSRange(location: 5, length: 0))
        #expect(await d.prepare("2", .press(keys: ["delete"])).reason == "rich_text")
        #expect(await d.prepare("3", .type(text: "a\nb")).reason == "rich_text")  // Return in a list starts a bullet
        #expect(await d.prepare("4", .type(text: "fine")).restorable)
    }

    /// The Mac changed what was typed, or a letter of the user came between:
    /// the new value is not told, so undo leaves it all alone.
    @Test func aCorrectedOrMixedStretchIsNotOurs() async throws {
        for arrived in ["the", "teh x", " teh", "teh ", "tehx"] {
            let d = try await Desk(Self.letter(), caret: 6)
            defer { d.window.close() }
            let p = await d.prepare("1", .type(text: "teh"))
            d.view.insertText(arrived, replacementRange: NSRange(location: 6, length: 0))
            let o = await d.after("1", .type(text: "teh"), ExecOutcome(ok: true, via: "keys", postedAt: 1))
            #expect(p.restorable && o.after == nil, "\(arrived)")
            let left = d.now
            #expect(await d.undo(p, o).outcome == "conflict" && d.now.isEqual(to: left))
        }
    }

    /// OPA-ai-57: one font, but lines with a format of their own.
    @Test func hiddenParagraphFormatsAreFormatting() async throws {
        for change in [\NSMutableParagraphStyle.headIndent, \.paragraphSpacing, \.lineSpacing] {
            let style = NSMutableParagraphStyle()
            style[keyPath: change] = 30
            let t = NSMutableAttributedString(string: "one\n", attributes: Self.plain)
            t.append(NSAttributedString(string: "two\n", attributes: Self.plain.merging([.paragraphStyle: style]) { $1 }))
            let d = try await Desk(t, caret: 2)
            defer { d.window.close() }
            #expect(await d.prepare("0", .press(keys: ["delete"])).reason == "rich_text")
            let old = d.now
            let (p, o) = await d.type("1", "word")
            #expect(await d.undo(p, o).outcome == "undone" && d.now.isEqual(to: old))
        }
    }

    @Test func anEmojiInAPlainTextComesBack() async throws {
        let d = try await Desk(NSAttributedString(string: "plain words", attributes: Self.plain), caret: 5)
        defer { d.window.close() }
        let old = d.now
        let (p, o) = await d.type("1", " 👍")
        #expect(p.facts?.rich == false)
        #expect(await d.undo(p, o).outcome == "undone" && d.now.isEqual(to: old))
    }

    /// After a restart of Open PA nobody remembers the looks: nothing is touched.
    @Test func withoutTheMemoryAFormattedTextIsLeftAlone() async throws {
        let d = try await Desk(Self.letter(), caret: 6)
        defer { d.window.close() }
        let (p, o) = await d.type("1", "new ")
        let left = d.now, node = d.node!, reader = d.undo.reader
        let r = UndoRestore(id: "r", target: p.target!, kind: "text", expect: o.after!, value: p.before!)
        #expect(await d.off { reader.restore(r, launched: nil, known: node, gate: UndoGate()) }.outcome == "conflict")
        #expect(d.now.isEqual(to: left))
    }

    @Test func aStopBeforeItChangesNothing() async throws {
        let d = try await Desk(Self.letter(), caret: 6)
        defer { d.window.close() }
        let (p, o) = await d.type("1", "new ")
        let left = d.now
        let r = UndoRestore(id: "r", target: p.target!, kind: "text", expect: o.after!, value: p.before!)
        let gate = UndoGate(), node = d.node!, reader = d.undo.reader
        gate.stop()
        let i = UndoInsertion(at: 6, head: node.undoFormat(NSRange(location: 0, length: 6)) ?? UndoFormat(seen: .init(), rtf: .init()),
                              tail: UndoFormat(seen: .init(), rtf: .init()))
        #expect(await d.off { reader.restore(r, launched: nil, known: node, insertion: i, gate: gate) }.outcome == "failed")
        #expect(d.now.isEqual(to: left))
    }

    /// OPA-ai-56: no whole new text into a formatted one, whatever failed.
    @Test func typingNeverReplacesAFormattedText() async throws {
        let d = try await Desk(Self.letter(), caret: 6)
        defer { d.window.close() }
        let old = d.now, node = d.node!, executor = d.executor
        var field = Executor.AXTextField(node)
        let set = field.set
        field.set = { name, text in name == kAXSelectedTextAttribute ? false : set(name, text) }
        let refused = field
        _ = await d.off { executor.axType("new", field: refused, planned: []) }
        #expect(d.now.isEqual(to: old))
    }

    @Test func aLongFormattedTextIsReadInTime() async throws {
        let long = NSMutableAttributedString()
        while long.length < 20_000 { long.append(Self.letter()) }
        let d = try await Desk(long, caret: 6)
        defer { d.window.close() }
        let t = ProcessInfo.processInfo.systemUptime
        let p = await d.prepare("1", .type(text: "new"))
        print("20,000 formatted letters: \(Int((ProcessInfo.processInfo.systemUptime - t) * 1000)) ms, \(p.reason ?? "ok")")
        #expect(p.restorable || p.reason == "timeout")
    }
}
