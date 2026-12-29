import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI

typealias Paper = Theme.Paper

/// The paper receipt: what changed, what can be undone, and the buttons.
/// First any task that was cut off, then the newest task.
struct ReceiptStack: View {
    @ObservedObject var model: ReceiptModel
    var close: (() -> Void)?

    static func hasCard(_ m: ReceiptModel) -> Bool { !m.interrupted.isEmpty || m.receipt != nil || m.working != nil || m.report != nil || m.problem != nil }

    var body: some View {
        VStack(spacing: 12) {
            if let r = model.interrupted.first {
                InterruptedCard(model: model, receipt: r, more: model.interrupted.count - 1)
            } else if Self.hasCard(model) {
                ReceiptCard(model: model, close: close)
            }
        }
        .frame(width: 332)
    }
}

struct ReceiptCard: View {
    @ObservedObject var model: ReceiptModel
    var close: (() -> Void)?
    var fits = ReceiptLines.fits

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Text(Words.say("receipt.title", "RECEIPT")).font(.system(size: 15, weight: .bold, design: .monospaced)).tracking(Words.isEnglish ? 2 : 0)
                    .accessibilityLabel(Words.say("receipt.title", "Receipt")).accessibilityAddTraits(.isHeader)
                Spacer()
                if let r = model.receipt {
                    // Formatted here: Text would use the Mac's own language.
                    Text(Date(timeIntervalSince1970: r.started).formatted(.dateTime.day().month().hour().minute().locale(Words.locale)))
                        .font(T.mono).foregroundStyle(Paper.ink2)
                }
                if let close {
                    Button(action: close) { Image(systemName: "xmark").font(.system(size: 11, weight: .bold)).frame(width: 22, height: 22).contentShape(Rectangle()) }
                        .buttonStyle(.plain).keyboardShortcut(.cancelAction).accessibilityLabel(Words.say("receipt.close", "Close the receipt"))
                }
            }
            if let r = asked {
                Text(ReceiptModel.askTitle(r)).font(T.title)
                    .padding(.horizontal, 6).padding(.vertical, 2).background(Paper.mark).padding(.horizontal, -6)
                    .accessibilityAddTraits(.isHeader)
                Text(ReceiptModel.age(r.started)).font(T.callout).foregroundStyle(Paper.ink2)
            }
            if let r = model.receipt {
                Text(r.request).font(T.headline).fixedSize(horizontal: false, vertical: true)
                if let end = ReceiptModel.ending(r) { Text(end).font(T.callout).foregroundStyle(Paper.ink2) }
                PaperRule()
                ReceiptLines(lines: r.lines, fits: fits).id(r.task)
                PaperRule()
                Facts(receipt: r)
            }
            UndoResult(model: model)
            buttons
        }
        .padding(16).padding(.bottom, 6)
        .frame(maxWidth: .infinity, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)
        .paperSheet()
        .animation(Theme.Motion.reduce ? nil : Theme.Motion.snappy, value: model.receipt)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Words.say("receipt.title", "Receipt"))
    }

    /// The receipt the undo shortcut asks about.
    private var asked: Receipt? {
        guard case .shown(let task, _) = model.asking, let r = model.receipt, r.task == task else { return nil }
        return r
    }

    @ViewBuilder private var buttons: some View {
        if model.working != nil {
            Working(model: model)
        } else if let r = asked {
            VStack(alignment: .leading, spacing: 6) {
                if let s = ReceiptModel.staying(r) { Text(s).font(T.callout).foregroundStyle(Paper.ink2) }
                PaperButtons {
                    if r.can_undo > 0 {
                        Button(ReceiptModel.askButton(r)) { model.confirmAsked() }.buttonStyle(PaperButton(strong: true))
                            .accessibilityHint(Words.say("undo.ask.keys", "Return does this too."))
                    }
                    Button(r.can_undo > 0 ? Words.say("undo.ask.keep", "Keep") : Words.say("undo.ask.close", "Close")) { model.cancelAsked() }.buttonStyle(PaperButton())
                }
                if r.can_undo > 0 { Text(Words.say("undo.ask.keys", "Return undoes, Esc keeps.")).font(T.callout).foregroundStyle(Paper.ink2).accessibilityHidden(true) }
            }
        } else if let r = model.receipt, r.can_undo > 0 {
            let blocked = ReceiptModel.lastBlocked(r)
            VStack(alignment: .leading, spacing: 6) {
                PaperButtons {
                    Button(Words.say("undo.last", "Undo last")) { model.undoLast() }.buttonStyle(PaperButton(strong: blocked == nil))
                        .disabled(!model.canUndoLast).accessibilityHint(blocked ?? "")
                    Button(Words.say("undo.all", "Undo everything")) { model.undoEverything() }.buttonStyle(PaperButton(strong: blocked != nil))
                        .disabled(!model.canUndo)
                }
                if let blocked { Text(blocked).font(T.callout).foregroundStyle(Paper.ink2) }
                Text(ReceiptModel.hint(keys: model.keys)).font(T.callout).foregroundStyle(Paper.ink2)
                    .fixedSize(horizontal: false, vertical: true)
            }
        } else if let r = model.receipt, ReceiptModel.isStamped(r) {
            Stamp().frame(maxWidth: .infinity, alignment: .trailing).padding(.vertical, 6).padding(.trailing, 18)  // its own row: it never covers words
        }
        if model.canSave {
            Button(Words.say("receipt.save", "Save as file…")) { model.saveAsFile() }
                .buttonStyle(.plain).font(T.callout.weight(.semibold)).underline()
        }
    }
}

/// A task a crash or a quit cut off: what it had done, and what to do about it.
struct InterruptedCard: View {
    @ObservedObject var model: ReceiptModel
    let receipt: Receipt
    var more = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(ReceiptModel.interruptedTitle).font(T.title)
                .padding(.horizontal, 6).padding(.vertical, 2).background(Paper.mark).padding(.horizontal, -6)
                .accessibilityAddTraits(.isHeader)
            Text(receipt.request).font(T.headline).fixedSize(horizontal: false, vertical: true)
            PaperRule()
            ReceiptLines(lines: receipt.lines).id(receipt.task)
            PaperRule()
            UndoResult(model: model)
            if model.working != nil {
                Working(model: model)
            } else {
                Text(Words.say("undo.cut.ask", "Undo these changes, or keep them?")).font(T.callout).foregroundStyle(Paper.ink2)
                HStack(spacing: 8) {
                    Button(Words.say("undo.cut.undo", "Undo")) { model.undoInterrupted() }.buttonStyle(PaperButton(strong: true))
                        .disabled(!model.available || receipt.can_undo == 0)
                    Button(Words.say("undo.cut.keep", "Keep")) { model.keepInterrupted() }.buttonStyle(PaperButton())
                    Spacer(minLength: 0)
                    if more > 0 { Text(Words.say("undo.cut.more", "\(more) more", ["n": "\(more)"])).font(T.callout).foregroundStyle(Paper.ink2) }
                }
                if receipt.again == true {
                    PaperRule()
                    if let warning = ReceiptModel.mayHaveHappened(receipt) {
                        Text(warning).font(T.callout.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
                    }
                    Text(ReceiptModel.againHint).font(T.callout).foregroundStyle(Paper.ink2).fixedSize(horizontal: false, vertical: true)
                    Button(Words.say("undo.again", "Start again")) { model.startAgain() }.buttonStyle(PaperButton())
                        .disabled(!model.canStartAgain)
                        .accessibilityHint(ReceiptModel.mayHaveHappened(receipt) ?? ReceiptModel.againHint)
                }
            }
        }
        .padding(16).padding(.bottom, 6)
        .frame(maxWidth: .infinity, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)
        .paperSheet()
        .accessibilityElement(children: .contain)
        .accessibilityLabel(ReceiptModel.interruptedTitle)
    }
}

struct ReceiptLines: View {
    let lines: [ReceiptLine]
    @ViewState var open = false
    /// Up to this many are shown at once: the newest, which "Undo last" is
    /// about. A button opens the rest.
    static let fits = 6
    var fits = Self.fits

    var body: some View {
        if lines.isEmpty {
            Text(Words.say("receipt.nothing", "Nothing was changed.")).font(T.body)
        } else if lines.count <= fits + 1 {  // no button to hide a single line
            list(lines)
        } else if open {
            FadingScroll(height: 280) { list(lines).padding(.trailing, 10) }
        } else {
            VStack(alignment: .leading, spacing: 9) {
                Button(Words.say("receipt.more", "Show \(lines.count - fits) more, from before these", ["n": "\(lines.count - fits)"])) { open = true }
                    .buttonStyle(.plain).font(T.callout.weight(.semibold)).underline()
                list(Array(lines.suffix(fits)))
            }
        }
    }

    private func list(_ lines: [ReceiptLine]) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, l in row(l) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func row(_ l: ReceiptLine) -> some View {
        let m = ReceiptModel.mark(l)
        return VStack(alignment: .leading, spacing: 1) {
            Text(l.shown).font(T.body).strikethrough(m == .undone).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 6) {
                Text(ReceiptModel.words(m)).font(T.callout.weight(m == .done ? .regular : .semibold))
                    .foregroundStyle(m == .undone ? Paper.stamp : m == .done || m == .notDone ? Paper.ink2 : Paper.ink)
                if l.approved { Text(Words.say("receipt.approved", "You said yes")).font(T.callout).foregroundStyle(Paper.ink2) }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(ReceiptModel.spoken(l))
    }
}

private struct Facts: View {
    let receipt: Receipt
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            fact(Words.say("receipt.ai", "AI"), ReceiptModel.ai(receipt))
            fact(Words.say("receipt.sent", "Sent"), ReceiptModel.sent(receipt))
            if let cost = ReceiptModel.cost(receipt) { fact(Words.say("receipt.cost", "Cost"), cost) }
        }
    }
    private func fact(_ name: String, _ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(name).font(T.callout).foregroundStyle(Paper.ink2).frame(width: Words.isEnglish ? 34 : 92, alignment: .leading)
            Text(text).font(T.callout).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }
}

private struct Working: View {
    @ObservedObject var model: ReceiptModel
    var body: some View {
        HStack(spacing: 8) {
            // Reduced motion: the words alone say it, nothing spins.
            if !Theme.Motion.reduce { ProgressView().controlSize(.small) }
            Text(model.working.map(ReceiptModel.progress) ?? "").font(T.headline)
            Spacer(minLength: 0)
            Button(Words.say("undo.stop", "Stop")) { model.stop() }.buttonStyle(PaperButton())
        }
    }
}

/// How the undo went: what was left as it is and why, with both versions
/// when it changed since.
private struct UndoResult: View {
    @ObservedObject var model: ReceiptModel
    var body: some View {
        if let p = model.problem {
            Text(p).font(T.headline).foregroundStyle(Paper.stamp).fixedSize(horizontal: false, vertical: true)
        }
        if let r = model.report {
            VStack(alignment: .leading, spacing: 8) {
                Text(ReceiptModel.headline(r)).font(T.headline).fixedSize(horizontal: false, vertical: true)
                let kept = ReceiptModel.kept(r)
                if kept.count > 2 { FadingScroll(height: Words.isEnglish ? 200 : 130) { boxes(kept).padding(.trailing, 10) } } else { boxes(kept) }
            }
        }
    }

    private func boxes(_ kept: [ReceiptModel.Kept]) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(Array(kept.enumerated()), id: \.offset) { _, k in box(k) }
        }
    }

    private func box(_ k: ReceiptModel.Kept) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(k.times > 1 ? Words.say("undo.kept.times", "\(k.why) (\(k.times) changes)", ["why": k.why, "n": "\(k.times)"]) : k.why).font(T.callout).fixedSize(horizontal: false, vertical: true)
            if let now = k.now { version(Words.say("undo.kept.now", "There now (kept)"), now) }
            if let ours = k.ours { version(Words.say("undo.kept.ours", "From Open PA"), ours) }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(Rectangle().strokeBorder(Paper.ink, lineWidth: 1))
    }

    private func version(_ name: String, _ text: String) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(name).font(T.callout).foregroundStyle(Paper.ink2)
            Text(text).font(T.headline).lineLimit(4).help(text).frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Buttons side by side, or under each other when the words are too long.
private struct PaperButtons<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 8) { content }
            VStack(alignment: .leading, spacing: 8) { content }
        }
    }
}

/// The red rubber stamp.
struct Stamp: View {
    @ViewState private var landed = Theme.Motion.reduce
    var body: some View {
        Text(Words.say("receipt.stamp", "UNDONE")).font(.system(size: Words.isEnglish ? 20 : 15, weight: .heavy)).tracking(Words.isEnglish ? 2 : 0)
            .foregroundStyle(Paper.stamp)
            .padding(.horizontal, 8).padding(.vertical, 3)
            .overlay(RoundedRectangle(cornerRadius: 3).strokeBorder(Paper.stamp, lineWidth: 2.5))
            .rotationEffect(.degrees(-8))
            .scaleEffect(landed ? 1 : 1.25)
            .onAppear { withAnimation(Theme.Motion.reduce ? nil : Theme.Motion.pop) { landed = true } }
            .allowsHitTesting(false)
            .accessibilityHidden(true)  // every line says it
    }
}

/// The window the card floats in after a task: top right, over the user's
/// app, without taking the keyboard. Like the command box it drops input Open
/// PA posted, so the agent can't press Undo or Keep, and it is left out of the
/// pictures the AI sees.
final class ReceiptPanel {
    private var panel: Panel?
    private let model: ReceiptModel
    /// The card hangs from its top edge: it grows down, and the user may drag it.
    private var top: CGFloat = 0
    private var watch: [NSObjectProtocol] = []

    init(_ model: ReceiptModel) { self.model = model }

    final class Panel: NSPanel {
        weak var model: ReceiptModel?
        private var tabbed = false
        override var canBecomeKey: Bool { true }
        override func sendEvent(_ event: NSEvent) {
            if CommandBoxPanel.drops(event) { return }
            if event.type == .keyDown, let model, model.asking != nil {
                let mods = Shortcut.modifiers(fromFlags: UInt64(event.modifierFlags.rawValue))
                switch ReceiptModel.key(event.keyCode, modifiers: mods, isRepeat: event.isARepeat, tabbed: tabbed) {
                case .undo: return model.confirmAsked()
                case .close: return model.cancelAsked()
                case .nothing: return
                case .pass: tabbed = true
                }
            }
            super.sendEvent(event)
        }
        override func becomeKey() {
            tabbed = false
            super.becomeKey()
        }
        /// The user went on elsewhere: the question is over.
        override func resignKey() {
            super.resignKey()
            model?.cancelAsked()
        }
    }

    static func make(_ model: ReceiptModel, close: @escaping () -> Void) -> Panel {
        let p = Panel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        p.model = model
        p.isOpaque = false
        p.backgroundColor = .clear
        p.hasShadow = false  // the paper draws its own
        p.level = .floating
        p.isReleasedWhenClosed = false
        p.hidesOnDeactivate = false
        p.becomesKeyOnlyIfNeeded = true
        p.isMovableByWindowBackground = true
        p.sharingType = .none
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        p.title = "Receipt"
        let host = NSHostingController(rootView: ReceiptStack(model: model, close: close).padding(16))
        host.sizingOptions = [.preferredContentSize]
        p.contentViewController = host
        return p
    }

    /// Top right of the visible part of the screen, whatever its height.
    static func origin(size: CGSize, visible v: CGRect) -> CGPoint {
        CGPoint(x: max(v.minX, v.maxX - size.width), y: max(v.minY, v.maxY - size.height))
    }

    /// A new height keeps the top edge, inside the visible part of the screen.
    static func hung(_ f: CGRect, top: CGFloat, visible v: CGRect) -> CGPoint {
        CGPoint(x: max(v.minX, min(f.minX, v.maxX - f.width)), y: max(v.minY, min(top, v.maxY) - f.height))
    }

    private func follow(_ p: Panel) {
        let center = NotificationCenter.default
        watch = [
            center.addObserver(forName: NSWindow.didMoveNotification, object: p, queue: .main) { [weak self, weak p] _ in
                if let p { self?.top = p.frame.maxY }
            },
            // On the next turn: moving a window inside AppKit's layout pass can abort it.
            center.addObserver(forName: NSWindow.didResizeNotification, object: p, queue: .main) { [weak self] _ in
                DispatchQueue.main.async { [weak self] in
                    guard let self, let p = self.panel, p.isVisible, let v = (p.screen ?? NSScreen.main)?.visibleFrame else { return }
                    let to = Self.hung(p.frame, top: self.top, visible: v)
                    if to != p.frame.origin { p.setFrameOrigin(to) }
                }
            },
        ]
    }

    func show(key: Bool = false) {
        let p = panel ?? Self.make(model) { [weak self] in self?.hide() }
        if panel == nil { follow(p) }
        panel = p
        p.contentView?.layoutSubtreeIfNeeded()
        if !p.isVisible, let s = NSScreen.main ?? NSScreen.screens.first {
            p.setFrameOrigin(Self.origin(size: p.contentViewController?.preferredContentSize ?? p.frame.size, visible: s.visibleFrame))
            top = p.frame.maxY
        }
        p.orderFrontRegardless()
        if key { p.makeKey() }
    }

    func hide() { panel?.orderOut(nil) }
}

/// Undo in the menu-bar menu. Nothing while the brain keeps no journal.
enum UndoMenu {
    static func items(_ m: ReceiptModel, target: AnyObject?, showReceipt: Selector, undoLast: Selector, undoEverything: Selector,
                      demo: Selector) -> [NSMenuItem] {
        guard m.available || ReceiptStack.hasCard(m) else { return [] }
        func item(_ title: String, _ action: Selector, _ on: Bool) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: "")
            i.target = target
            i.isEnabled = on
            return i
        }
        var out: [NSMenuItem] = []
        if let w = m.working { out.append(item(ReceiptModel.progress(w), showReceipt, false)) }
        if let r = m.receipt, r.can_undo > 0 {
            let last = Words.say("undo.last", "Undo last")
            let title = ReceiptModel.lastBlocked(r).map { "\(last) (\($0))" } ?? last
            out += [item(title, undoLast, m.canUndoLast), item(Words.say("undo.all", "Undo everything"), undoEverything, m.canUndo)]
        }
        out += [item(Words.say("undo.menu.show", "Show receipt"), showReceipt, ReceiptStack.hasCard(m)),
                item(Words.say("undo.menu.demo", "Try undo with sample files"), demo, m.canStartDemo), .separator()]
        return out
    }
}
